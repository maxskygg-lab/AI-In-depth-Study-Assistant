"""PDF 下载、解析与主题入库。"""

import hashlib
import os
import re
import tempfile
import time
from pathlib import Path

import requests
import streamlit as st

from .access import cloud_allowed
from .config import PINECONE_API_KEY
from .log import get_logger
from .digests import delete_digest_for_paper
from .manifests import delete_manifest_for_paper, save_manifest_to_cloud
from .vectorstore import get_vectorstore, make_namespace

logger = get_logger("pdf")

# 解析产物至少要有这些字符才认为提取成功
MIN_CHUNK_CHARS = 20

# 页级体检阈值：过短或乱码比例过高都会进入提示
MANIFEST_SHORT_CHARS = 80
MANIFEST_GARBLED_RATIO = 0.05


def _text_stats(text):
    """返回 (长度, 有效字符数, 替换字符数)，用于识别空页/乱码页。"""
    text = text or ""
    stripped = text.strip()
    good = sum(1 for ch in stripped if ch.isalnum() or "\u4e00" <= ch <= "\u9fff")
    bad = stripped.count("\ufffd")
    return len(stripped), good, bad


def format_pages(pages, limit=10):
    """把页码列表压成一行，避免空页很多时提示过长。"""
    pages = list(pages)
    if not pages:
        return "无"
    text = "、".join(f"P{p}" for p in pages[:limit])
    if len(pages) > limit:
        text += f" 等 {len(pages)} 页"
    return text


def build_pdf_manifest(file_path, file_name, docs, total_pages=None):
    """生成页级清单：总页数、有文本页、空页、过短页、疑似乱码页。

    total_pages 允许注入，便于测试；生产环境从 PyMuPDF 读取真实页数。
    """
    if total_pages is None:
        try:
            import pymupdf as fitz

            with fitz.open(file_path) as pdf:
                total_pages = pdf.page_count
        except Exception:
            total_pages = max((_page_of_doc(d, i) + 1 for i, d in enumerate(docs)), default=0)

    text_pages = set()
    short_pages = set()
    garbled_pages = set()
    for index, doc in enumerate(docs):
        page = _page_of_doc(doc, index) + 1
        text = doc.page_content or ""
        length, _good, bad = _text_stats(text)
        if length == 0:
            continue
        text_pages.add(page)
        if length < MANIFEST_SHORT_CHARS:
            short_pages.add(page)
        if bad and bad / max(1, length) > MANIFEST_GARBLED_RATIO:
            garbled_pages.add(page)

    all_pages = set(range(1, int(total_pages or 0) + 1))
    return {
        "file": file_name,
        "total_pages": int(total_pages or 0),
        "text_pages": sorted(text_pages),
        "empty_pages": sorted(all_pages - text_pages),
        "short_pages": sorted(short_pages),
        "garbled_pages": sorted(garbled_pages),
        "chunks": 0,
        "dropped_chunks": 0,
        "chars": sum(len((d.page_content or "").strip()) for d in docs),
    }


def reconstruct_manifest_from_chunks(file_name, chunks):
    """旧数据没有 manifest 时，从已入库 chunk 反推一个下界清单。"""
    paper_chunks = [c for c in chunks if c.metadata.get("source_paper") == file_name]
    pages = sorted({_page_of_doc(c, 0) + 1 for c in paper_chunks})
    return {
        "file": file_name,
        "total_pages": max(pages, default=0),
        "text_pages": pages,
        "empty_pages": [],
        "short_pages": [],
        "garbled_pages": [],
        "chunks": len(paper_chunks),
        "dropped_chunks": 0,
        "chars": sum(len(c.page_content) for c in paper_chunks),
        "reconstructed": True,
    }


def get_paper_manifest(topic_name, file_name):
    return st.session_state.get("paper_manifests", {}).get(f"{topic_name}::{file_name}")


def manifest_key(topic_name, file_name):
    return f"{topic_name}::{file_name}"


def download_arxiv_pdf_direct(arxiv_id):
    started = time.perf_counter()
    # 下载筛选时看到的具体版本，旧编号保留学科前缀。
    clean_id = arxiv_id.split("/abs/")[-1].split("?")[0].split("#")[0]
    if not re.fullmatch(r"(?:\d{4}\.\d{4,5}|[a-zA-Z.-]+/\d{7})(?:v\d+)?", clean_id):
        raise ValueError("无法识别 arXiv 编号")
    pdf_url = f"https://arxiv.org/pdf/{clean_id}.pdf"
    r = requests.get(pdf_url, timeout=15)
    # arXiv 出错时会返回 HTML 错误页，不校验就会把错误页当成 PDF 存下来
    r.raise_for_status()
    content_type = (r.headers.get("Content-Type") or "").lower()
    if "pdf" not in content_type and "octet-stream" not in content_type:
        raise ValueError(f"arXiv 未返回 PDF 文件（Content-Type: {content_type or '未知'}）")
    with tempfile.NamedTemporaryFile(suffix=".pdf", delete=False) as f:
        pdf_path = f.name
        f.write(r.content)
    logger.debug(
        "pdf_downloaded arxiv_id=%s bytes=%d elapsed_ms=%.0f",
        clean_id,
        len(r.content),
        (time.perf_counter() - started) * 1000,
    )
    return pdf_path


def add_arxiv_paper(entry, title, api_key, topic_name=None):
    path = download_arxiv_pdf_direct(entry)
    try:
        return process_and_add_to_topic(path, title, api_key, topic_name=topic_name)
    finally:
        os.remove(path)


def has_extractable_text(docs):
    """判断解析结果里是否存在非空正文。"""
    return bool(docs) and any(d.page_content.strip() for d in docs)


def _extract_text_with_fitz(file_path, file_name, topic_name):
    """PyPDF 提取不到文字时回退到 PyMuPDF，兼容扫描版/特殊编码 PDF。"""
    import pymupdf as fitz
    from langchain_core.documents import Document

    docs = []
    with fitz.open(file_path) as pdf:
        for i, page in enumerate(pdf):
            txt = page.get_text()
            if txt and txt.strip():
                docs.append(
                    Document(
                        page_content=txt,
                        metadata={"source_paper": file_name, "topic": topic_name, "page": i},
                    )
                )
    return docs


def _page_of_doc(doc, default=0):
    try:
        return int(doc.metadata.get("page", default) or default)
    except (TypeError, ValueError):
        return default


def _merge_fitz_fallback(docs, fitz_docs, min_chars=200):
    """用 PyMuPDF 的页面文本补齐 PyPDF 提取过短的页面。"""
    if not fitz_docs:
        return docs
    by_page = {_page_of_doc(d): d for d in fitz_docs}
    merged = []
    for index, doc in enumerate(docs):
        page = _page_of_doc(doc, index)
        alt = by_page.get(page)
        if (
            alt
            and len(doc.page_content.strip()) < min_chars
            and len(alt.page_content.strip()) > len(doc.page_content.strip())
        ):
            merged.append(alt)
        else:
            merged.append(doc)

    known_pages = {_page_of_doc(d, i) for i, d in enumerate(merged)}
    for alt in fitz_docs:
        if _page_of_doc(alt) not in known_pages:
            merged.append(alt)
    merged.sort(key=lambda d: _page_of_doc(d))
    return merged


def load_pdf_documents(file_path, file_name, topic_name):
    from langchain_community.document_loaders import PyPDFLoader

    loader = PyPDFLoader(file_path)
    docs = loader.load()
    for doc in docs:
        doc.metadata["source_paper"] = file_name
        doc.metadata["topic"] = topic_name

    total_pages = len(docs)
    nonempty_pages = sum(1 for doc in docs if doc.page_content.strip())
    # pypdf 只抽出少量页面时（如大部分页面解析失败），用 PyMuPDF 补齐
    if total_pages and nonempty_pages / total_pages < 0.6:
        logger.info(
            "pdf_text_coverage_low file=%s pages=%d nonempty=%d",
            file_name,
            total_pages,
            nonempty_pages,
        )
        docs = _merge_fitz_fallback(docs, _extract_text_with_fitz(file_path, file_name, topic_name))

    # 若 pypdf 完全未能提取文字（如扫描版 PDF），回退到 PyMuPDF
    if not has_extractable_text(docs):
        docs = _extract_text_with_fitz(file_path, file_name, topic_name)
    return docs


def split_documents_with_stats(docs):
    """切块并返回丢弃数量，便于页级体检说明“有没有静默丢内容”。"""
    from langchain_text_splitters import RecursiveCharacterTextSplitter

    splitter = RecursiveCharacterTextSplitter(
        chunk_size=600, chunk_overlap=200, separators=["\n\n", "\n", "。", ".", " ", ""]
    )
    chunks = []
    dropped = 0
    for index, chunk in enumerate(splitter.split_documents(docs)):
        if len(chunk.page_content.strip()) <= MIN_CHUNK_CHARS:
            dropped += 1
            continue
        chunk.metadata["chunk_index"] = index
        chunks.append(chunk)
    return chunks, dropped


def split_documents(docs):
    chunks, _ = split_documents_with_stats(docs)
    return chunks


def file_fingerprint(file_path):
    """文件内容指纹：同一篇论文即使改了文件名，也能识别出重复入库。"""
    digest = hashlib.sha256()
    with open(file_path, "rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()[:16]


def find_existing_paper(chunks, file_hash):
    """按内容指纹查找已入库的同一篇论文，返回其文件名；未找到返回 None。"""
    if not file_hash:
        return None
    for chunk in chunks:
        if chunk.metadata.get("file_hash") == file_hash:
            return chunk.metadata.get("source_paper")
    return None


MAX_ORIGINAL_BYTES = 64 * 1024**2


def retain_original(topic, paper, raw):
    """按会话限制 PDF 原件预算，逐出最早保留的文件时不影响切片。"""
    files = st.session_state.setdefault("reader_originals", {})
    files.pop((topic, paper), None)
    if len(raw) > MAX_ORIGINAL_BYTES:
        return False
    while files and sum(map(len, files.values())) + len(raw) > MAX_ORIGINAL_BYTES:
        old = next(iter(files))
        files.pop(old)
        views = st.session_state.get("reader_views", {})
        if views.get(old[0], {}).get("paper") == old[1]:
            views.pop(old[0], None)
    files[topic, paper] = raw
    return True


def remove_paper_from_topic(topic_name, file_name):
    """移除一篇论文的切片：先删云端向量，成功后再更新本地状态。返回是否成功。"""
    t = st.session_state.topics[topic_name]
    if t["db"] and cloud_allowed():
        try:
            t["db"].delete(filter={"source_paper": file_name})
        except Exception as e:
            logger.warning(
                "paper_cloud_delete_failed topic=%s file=%s error=%s", topic_name, file_name, e
            )
            return False
    st.session_state.get("reader_originals", {}).pop((topic_name, file_name), None)
    st.session_state.get("reader_views", {}).pop(topic_name, None)
    st.session_state.get("reader_selections", {}).pop((topic_name, file_name), None)
    st.session_state.get("review_reports", {}).pop(topic_name, None)
    st.session_state.get("argument_work", {}).pop(topic_name, None)
    for msg in st.session_state.get("chat_history", []):
        if msg.get("topic") == topic_name and (
            msg.get("scope") == file_name
            or any(c.get("paper") == file_name for c in msg.get("sources", []))
        ):
            msg["retired"] = True
    t["chunks"] = [c for c in t["chunks"] if c.metadata.get("source_paper") != file_name]
    if file_name in t["files"]:
        t["files"].remove(file_name)
    # 同步失效本地与云端的页级清单、结构化摘要，避免重传同名新文件时命中旧缓存
    manifests_cache = st.session_state.get("paper_manifests") or {}
    manifests_cache.pop(manifest_key(topic_name, file_name), None)
    digests_cache = st.session_state.get("paper_digests") or {}
    digests_cache.pop(f"{topic_name}::{file_name}", None)
    delete_manifest_for_paper(topic_name, file_name)
    delete_digest_for_paper(topic_name, file_name)
    logger.info("paper_removed topic=%s file=%s", topic_name, file_name)
    return True


def process_and_add_to_topic(file_path, file_name, api_key, topic_name=None):
    started = time.perf_counter()
    topic_name = topic_name or st.session_state.active_topic
    t = st.session_state.topics[topic_name]
    try:
        file_hash = file_fingerprint(file_path)
        duplicate = find_existing_paper(t["chunks"], file_hash)
        if duplicate:
            st.session_state["latest_import"] = (topic_name, duplicate)
            if Path(file_path).stat().st_size <= MAX_ORIGINAL_BYTES:
                retain_original(topic_name, duplicate, Path(file_path).read_bytes())
            st.info(f"ℹ️ 《{file_name}》与已入库的《{duplicate}》内容相同，已跳过重复入库。")
            return True

        cloud = bool(PINECONE_API_KEY) and cloud_allowed()
        if cloud:
            os.environ["PINECONE_API_KEY"] = PINECONE_API_KEY
        docs = load_pdf_documents(file_path, file_name, topic_name)
        for doc in docs:
            doc.metadata["file_hash"] = file_hash
        manifest = build_pdf_manifest(file_path, file_name, docs)
        chunks, dropped = split_documents_with_stats(docs)
        manifest["chunks"] = len(chunks)
        manifest["dropped_chunks"] = dropped

        if not chunks:
            logger.warning(
                "pdf_empty_text topic=%s file=%s pages=%d empty_pages=%d elapsed_ms=%.0f",
                topic_name,
                file_name,
                manifest["total_pages"],
                len(manifest["empty_pages"]),
                (time.perf_counter() - started) * 1000,
            )
            st.error(
                f"🚫 《{file_name}》未能提取到任何文字（可能是扫描版 PDF 或文件已损坏），已跳过入库，未加入可检索内容。"
                f"体检结果：共 {manifest['total_pages']} 页，空页 {format_pages(manifest['empty_pages'])}。"
            )
            return False

        if cloud and t["db"] is None:
            safe_namespace = make_namespace(topic_name)
            t["db"] = get_vectorstore(safe_namespace)

        # 同名论文重新上传：用新内容替换旧切片（旧数据没有内容指纹，靠这一步去重）
        if file_name in t["files"] and not remove_paper_from_topic(topic_name, file_name):
            st.error(f"🚫 《{file_name}》旧切片删除失败，已停止入库，请稍后重试。")
            return False

        if manifest["empty_pages"]:
            st.warning(
                f"《{file_name}》共 {manifest['total_pages']} 页，"
                f"其中 {format_pages(manifest['empty_pages'])} 没有可提取文字（可能是图片/扫描页）。"
                "这些页已记录在资料体检中，需要内容时可做 OCR。"
            )

        if cloud:
            batch = 10
            for i in range(0, len(chunks), batch):
                t["db"].add_documents(chunks[i : i + batch])
                time.sleep(0.1)

        t["chunks"].extend(chunks)
        st.session_state.setdefault("paper_manifests", {})[
            manifest_key(topic_name, file_name)
        ] = manifest
        if Path(file_path).stat().st_size <= MAX_ORIGINAL_BYTES:
            retain_original(topic_name, file_name, Path(file_path).read_bytes())
        if file_name not in t["files"]:
            t["files"].append(file_name)
        st.session_state.chat_history.append(
            {
                "role": "system_notice",
                "content": f"📚 《{file_name}》已加入主题「{topic_name}」。",
                "topic": topic_name,
            }
        )
        if cloud:
            save_manifest_to_cloud(topic_name, file_name, manifest)
        st.session_state["latest_import"] = (topic_name, file_name)
        logger.info(
            "paper_ingested topic=%s file=%s chunks=%d elapsed_ms=%.0f",
            topic_name,
            file_name,
            len(chunks),
            (time.perf_counter() - started) * 1000,
        )
        return True
    except Exception as e:
        logger.exception("paper_ingest_failed topic=%s file=%s error=%s", topic_name, file_name, e)
        st.error(f"处理失败: {e}")
        return False
