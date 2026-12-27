"""按论文构建结构化摘要，作为对比/综述与跨论文问答的上下文层。"""

import hashlib
import re

import streamlit as st

from .evidence import (
    build_evidence_pool as _build_evidence_pool,
    expand_to_pages as _expand_to_pages,
    strip_overlap,
)
from .llm import get_deepseek_llm
from .log import get_logger
from .retrieval import select_representative_chunks
from .semantic_scholar import fetch_ss_paper_details_by_title

logger = get_logger("context")

DIGEST_CHUNKS = 24
DIGEST_PROMPT_VERSION = "v2"
# 提问时带给模型的最近几轮对话（用于追问）；更多轮次会显著增加 token 消耗
CHAT_HISTORY_MESSAGES = 12


def filter_chat_history(messages, topic_name, limit=None, roles=None):
    """按主题筛选对话记录，切换主题后不再混入其它主题的对话。

    没有记录主题的旧消息只归入历史中第一个出现的主题，避免在每个主题下重复出现；
    若整段历史都没有主题标记，则归入当前主题。roles 用于只取用户与助手消息。
    """
    legacy_topic = next((m["topic"] for m in messages if m.get("topic")), topic_name)
    selected = [
        m
        for m in messages
        if m.get("topic", legacy_topic) == topic_name and (roles is None or m.get("role") in roles)
    ]
    return selected if limit is None else selected[-limit:]


def chat_history_for_llm(messages, topic_name, scope=None):
    """检索和生成仅使用同一阅读范围的历史，移除只在上一轮有效的编号。"""
    history = [
        m
        for m in filter_chat_history(messages, topic_name, roles=("user", "assistant"))
        if not m.get("retired")
    ]
    if scope is not None:
        history = [m for m in history if m.get("scope") == scope]
    result = []
    for m in history[-CHAT_HISTORY_MESSAGES:]:
        content = m["content"]
        if m["role"] == "assistant":
            content = re.sub(r"\[S\d+(?:,\s*S\d+)*\]", "", content, flags=re.I)
        result.append({"role": m["role"], "content": content})
    return result


def drop_topic_chat_history(topic_name):
    """删除或清空主题时，一并移除它的对话记录。"""
    st.session_state.get("reader_views", {}).pop(topic_name, None)
    for name in ("reader_originals", "reader_selections"):
        cache = st.session_state.get(name, {})
        for key in list(cache):
            if key[0] == topic_name:
                cache.pop(key)
    st.session_state.get("review_reports", {}).pop(topic_name, None)
    st.session_state.get("argument_work", {}).pop(topic_name, None)
    st.session_state.chat_history = [
        m for m in st.session_state.chat_history if m.get("topic") != topic_name
    ]


def _page(chunk):
    try:
        return int(chunk.metadata.get("page", 0) or 0) + 1
    except (TypeError, ValueError):
        return 1


def _chunk_index(chunk):
    try:
        return int(chunk.metadata.get("chunk_index", 0) or 0)
    except (TypeError, ValueError):
        return 0


_CITE_PATTERNS = (
    re.compile(r"P\s*(\d{1,3})", re.I),
    re.compile(r"第\s*(\d{1,3})\s*页"),
    re.compile(r"page\s*(\d{1,3})", re.I),
)


def _pages_in_text(text):
    pages = []
    for pattern in _CITE_PATTERNS:
        for raw in pattern.findall(text):
            page = int(raw)
            if page not in pages:
                pages.append(page)
    return pages


_WORD_RE = re.compile(r"[a-z][a-z0-9\-\.]*", re.I)
_CJK_RE = re.compile(r"[\u4e00-\u9fff]+")


def _tokens(text):
    text = (text or "").lower()
    tokens = set(_WORD_RE.findall(text))
    for block in _CJK_RE.findall(text):
        if len(block) == 1:
            tokens.add(block)
        else:
            tokens.update(block[i : i + 2] for i in range(len(block) - 1))
    return tokens


def _citation_queries(digest):
    """返回 {页码: 摘要中该页的引用上下文}，关键证据优先。"""
    queries = {}
    key_section = ""
    match = re.search(r"#{2,4}\s*关键证据(.*)$", digest, re.S)
    if match:
        key_section = match.group(1)
    for text in (key_section, digest):
        for line in text.splitlines():
            pages = _pages_in_text(line)
            if not pages:
                continue
            for page in pages:
                queries.setdefault(page, line.strip())
    return queries


def _score_chunk(query_tokens, chunk):
    if not query_tokens:
        return 0
    return len(query_tokens & _tokens(chunk.page_content))


def extract_cited_pages(digest, limit=12):
    """从摘要中提取引用页码，优先解析“关键证据”段。"""
    if not digest:
        return []
    key_section = ""
    match = re.search(r"#{2,4}\s*关键证据(.*)$", digest, re.S)
    if match:
        key_section = match.group(1)
    pages = []
    for text in (key_section, digest):
        for page in _pages_in_text(text):
            if page not in pages:
                pages.append(page)
        if len(pages) >= limit:
            break
    return pages[:limit]


def collect_cited_chunks(paper, chunks, digest, max_chunks=8, max_per_page=2):
    """按摘要引用页码取回原文，保证页码引用有原文可核对。"""
    paper_chunks = [c for c in chunks if c.metadata.get("source_paper") == paper]
    cited_pages = extract_cited_pages(digest, limit=max_chunks)
    if not cited_pages:
        return select_representative_chunks(paper_chunks, max_chunks=min(6, max_chunks))

    by_page = {}
    for chunk in paper_chunks:
        page = _page(chunk)
        if page in cited_pages:
            by_page.setdefault(page, []).append(chunk)

    cites = _citation_queries(digest)

    def ranked(page):
        query_tokens = _tokens(cites.get(page, ""))
        return sorted(
            by_page.get(page, []),
            key=lambda c: (-_score_chunk(query_tokens, c), _chunk_index(c)),
        )

    result = []
    # 先保证每个引用页至少一段，再补同页的第二段
    for page in cited_pages:
        page_chunks = ranked(page)
        if page_chunks and len(result) < max_chunks:
            result.append(page_chunks[0])
    for page in cited_pages:
        page_chunks = ranked(page)
        for chunk in page_chunks[1:max_per_page]:
            if len(result) >= max_chunks:
                break
            result.append(chunk)
        if len(result) >= max_chunks:
            break
    if not result:
        return select_representative_chunks(paper_chunks, max_chunks=min(6, max_chunks))
    result.sort(key=lambda c: (_page(c), _chunk_index(c)))
    return result[:max_chunks]


def cited_page_coverage(chunks, digest):
    """返回 (引用页数, 有原文的页数, 缺失页列表)。"""
    cited = set(extract_cited_pages(digest))
    available = {_page(c) for c in chunks}
    missing = sorted(cited - available)
    return len(cited), len(cited & available), missing


_COMPLETENESS_HINTS = (
    "资料完整",
    "完整吗",
    "是否完整",
    "齐全",
    "缺页",
    "漏页",
    "资料够",
    "够不够",
    "覆盖哪些页",
    "有没有缺",
)


def is_completeness_question(query):
    """识别“资料完整吗”这类元问题，交给页级体检报告回答。"""
    text = (query or "").lower()
    return any(hint in text for hint in _COMPLETENESS_HINTS)


def expand_to_pages(docs, chunks, max_pages=8, max_chars_per_page=4000, max_total_chars=30000):
    """委托给纯证据层，保留 context 命名空间兼容旧调用方。"""
    return _expand_to_pages(docs, chunks, max_pages, max_chars_per_page, max_total_chars)


def build_evidence_pool(
    retrieved,
    cited_docs,
    chunks,
    max_pages=8,
    max_chars_per_page=4000,
    max_total_chars=30000,
    min_retrieved_pages=None,
):
    """委托给纯证据层：检索命中保底、摘要引用页补槽，与离线评测共用同一实现。"""
    return _build_evidence_pool(
        retrieved,
        cited_docs,
        chunks,
        max_pages=max_pages,
        max_chars_per_page=max_chars_per_page,
        max_total_chars=max_total_chars,
        min_retrieved_pages=min_retrieved_pages,
    )


def _format_pages(pages, limit=10):
    pages = list(pages)
    if not pages:
        return "无"
    text = "、".join(f"P{p}" for p in pages[:limit])
    if len(pages) > limit:
        text += f" 等 {len(pages)} 页"
    return text


def format_manifest_report(papers, chunks, digests, manifests, topic_name):
    """生成确定性的页级体检报告，供“资料完整吗”类问题使用。"""
    lines = []
    for paper in papers:
        paper_chunks = [c for c in chunks if c.metadata.get("source_paper") == paper]
        manifest = (manifests or {}).get(f"{topic_name}::{paper}")
        if not manifest:
            pages = sorted({_page(c) for c in paper_chunks})
            manifest = {
                "total_pages": max(pages, default=0),
                "text_pages": pages,
                "empty_pages": [],
                "short_pages": [],
                "garbled_pages": [],
                "chunks": len(paper_chunks),
                "reconstructed": True,
            }
        lines.append(f"《{paper}》")
        if manifest.get("reconstructed"):
            pages = manifest.get("text_pages") or []
            span = f"P{pages[0]}–P{pages[-1]}" if pages else "无"
            page_set = set(pages)
            gaps = [p for p in range(pages[0], pages[-1] + 1) if p not in page_set] if pages else []
            gap_text = "未发现中间缺页" if not gaps else f"中间缺页 {_format_pages(gaps)}"
            lines.append(
                f"- 页级索引：旧数据，按已入库 chunk 推断覆盖 {span}，{gap_text}；"
                f"总页数需重新上传确认；{manifest.get('chunks', 0)} 个 chunk"
            )
        else:
            low_quality = len(manifest.get("short_pages") or []) + len(
                manifest.get("garbled_pages") or []
            )
            lines.append(
                f"- 页级索引：总页数 {manifest.get('total_pages', 0)}，"
                f"有文本 {len(manifest.get('text_pages') or [])} 页，"
                f"空页 {len(manifest.get('empty_pages') or [])} 页，"
                f"低质量 {low_quality} 页，{manifest.get('chunks', 0)} 个 chunk"
            )
            if manifest.get("empty_pages"):
                lines.append(
                    f"- 空页：{_format_pages(manifest['empty_pages'])}"
                    "（可能是图片/扫描页，需要 OCR）"
                )
            if manifest.get("garbled_pages"):
                lines.append(f"- 疑似乱码：{_format_pages(manifest['garbled_pages'])}")
            if manifest.get("short_pages"):
                lines.append(f"- 文本过短：{_format_pages(manifest['short_pages'])}")
        digest = (digests.get(paper) or {}).get("digest", "")
        if digest:
            cited_total, cited_matched, missing = cited_page_coverage(paper_chunks, digest)
            if cited_total:
                lines.append(
                    f"- 摘要引用页：{cited_matched}/{cited_total} 有原文；"
                    f"缺失 {_format_pages(missing)}"
                )
            missing_fields = [
                line.strip()
                for line in digest.splitlines()
                if "论文未报告" in line or "资料未覆盖" in line
            ]
            if missing_fields:
                lines.append("- 摘要中的缺失项：" + "；".join(missing_fields[:5]))
        lines.append("")
    return "\n".join(lines).strip()


def _paper_meta(paper, ss_key):
    title = paper.replace(".pdf", "").strip()
    meta = {"title": title, "authors": "", "year": "", "venue": "", "tldr": ""}
    if not ss_key:
        return meta
    try:
        data = fetch_ss_paper_details_by_title(paper, ss_key, timeout=4)
    except Exception as e:
        logger.debug("paper_meta_failed paper=%s error=%s", paper, e)
        return meta
    if not data:
        return meta

    authors = [a.get("name", "") for a in (data.get("authors") or []) if a.get("name")]
    if authors:
        meta["authors"] = ", ".join(authors[:5]) + (" 等" if len(authors) > 5 else "")
    meta["title"] = data.get("title") or title
    meta["year"] = str(data.get("year") or "")
    meta["venue"] = data.get("venue") or ""
    tldr = data.get("tldr") or {}
    meta["tldr"] = tldr.get("text", "") if isinstance(tldr, dict) else ""
    return meta


def build_digest_prompt(paper, chunks, meta):
    """把代表性片段拼成结构化摘要提示词（纯函数，便于测试）。"""
    meta_line = "；".join(
        part
        for part in [
            f"标题：{meta.get('title', paper)}",
            f"作者：{meta.get('authors')}" if meta.get("authors") else "",
            f"年份：{meta.get('year')}" if meta.get("year") else "",
            f"发表处：{meta.get('venue')}" if meta.get("venue") else "",
        ]
        if part
    )
    lines = [
        "你是一名严谨的学术论文信息抽取助手。请只根据下面提供的论文片段，输出结构化摘要。",
        "要求：",
        "1. 只使用片段中明确出现的信息，不得臆测或补全。"
        "若片段明确说明论文未报告某项（如定性研究没有定量结果），写“论文未报告”；"
        "否则写“资料未覆盖”。",
        "2. 每条结论后附页码，格式 [P12]；不要编造页码。",
        "3. 每个字段用 1-3 句话，保持紧凑。",
        "4. 请特别完整地提取基准数据集、SOTA 指标与局限性；片段中有数字时保留数字。",
        "",
        "输出格式：",
        "## 基本信息",
        "## 研究问题",
        "## 核心方法",
        "## 数据集 / 实验设置",
        "## 主要结果与指标",
        "## 创新点",
        "## 局限性",
        "## 关键证据（3-5 条，含页码与短引文）",
        "",
        f"【论文】{paper}",
        f"【元信息】{meta_line}",
        "",
        "【原文片段】",
    ]
    previous = ""
    for chunk in chunks:
        text = chunk.page_content.replace("\n", " ").strip()
        text = strip_overlap(previous, text)
        previous = chunk.page_content.replace("\n", " ").strip()
        label = f"P{_page(chunk)}"
        chunk_no = chunk.metadata.get("chunk_index")
        if chunk_no is not None:
            label += f" | 片段{int(chunk_no) + 1}"
        lines.append(f"[{label}] {text}")
    return "\n".join(lines)


def _digest_cache_key(topic_name, paper):
    return f"{topic_name}::{paper}"


def get_paper_digest(paper, chunks, api_key, ss_key="", with_meta=True, topic_name=None):
    """生成并缓存单篇论文摘要；失败时退回代表性原文摘录。

    缓存键包含主题名，签名哈希全部代表片段全文与提示词版本，避免跨主题同名文件互串。
    """
    topic_name = topic_name if topic_name is not None else st.session_state.get("active_topic", "")
    selected = select_representative_chunks(chunks, max_chunks=DIGEST_CHUNKS)
    signature = hashlib.sha1(
        "\n".join(
            [
                f"{topic_name}::{paper}",
                str(len(chunks)),
                DIGEST_PROMPT_VERSION,
                "meta" if with_meta else "plain",
                *[hashlib.sha1(c.page_content.encode("utf-8")).hexdigest() for c in selected],
            ]
        ).encode("utf-8")
    ).hexdigest()
    cache = st.session_state.setdefault("paper_digests", {})
    cache_key = _digest_cache_key(topic_name, paper)
    cached = cache.get(cache_key)
    if cached and cached.get("signature") == signature:
        return cached

    try:
        meta = _paper_meta(paper, ss_key) if with_meta else {"title": paper.replace(".pdf", "")}
    except Exception as e:
        logger.debug("paper_meta_parse_failed paper=%s error=%s", paper, e)
        meta = {"title": paper.replace(".pdf", "")}
    pages = sorted({_page(c) for c in selected})
    if not selected:
        result = {
            "digest": "（没有可用片段，可能是扫描版或解析失败）",
            "meta": meta,
            "pages": [],
            "chunk_count": 0,
            "signature": signature,
        }
        cache[cache_key] = result
        return result

    try:
        llm = get_deepseek_llm(api_key, temperature=0.0)
        response = llm.invoke(build_digest_prompt(paper, selected, meta))
        digest = response.content.strip()
    except Exception as e:
        logger.warning("paper_digest_failed paper=%s error=%s", paper, type(e).__name__)
        # 失败兜底只供本轮降级使用：不写缓存、不上云，避免失败结果被后续提问一直复用
        return {
            "digest": "（摘要生成失败，以下为代表性原文摘录）\n"
            + "\n".join(f"[P{_page(c)}] {c.page_content[:300]}" for c in selected[:8]),
            "meta": meta,
            "pages": pages,
            "chunk_count": len(selected),
            "signature": signature,
        }

    result = {
        "digest": digest,
        "meta": meta,
        "pages": pages,
        "chunk_count": len(selected),
        "signature": signature,
    }
    cache[cache_key] = result
    # 摘要上云：新会话启动时取回复用，避免每次首问都重新调用大模型
    try:
        from .digests import save_digest_to_cloud

        save_digest_to_cloud(topic_name, paper, result)
    except Exception as e:
        logger.debug("digest_cloud_save_skipped paper=%s error=%s", paper, e)
    logger.info("paper_digest_ok paper=%s chunks=%d pages=%d", paper, len(selected), len(pages))
    return result


def get_paper_digests(papers, chunks, api_key, ss_key="", with_meta=True, topic_name=None):
    """批量生成摘要，供矩阵、综述和跨论文问答共用。"""
    result = {}
    for paper in papers:
        paper_chunks = [c for c in chunks if c.metadata.get("source_paper") == paper]
        result[paper] = get_paper_digest(
            paper, paper_chunks, api_key, ss_key, with_meta, topic_name=topic_name
        )
    return result


def format_digests(digests, max_chars=None):
    """把摘要字典拼成 LLM 上下文；max_chars 限制总注入长度。"""
    parts = []
    for paper, info in digests.items():
        meta = info.get("meta", {})
        header = meta.get("title") or paper
        parts.append(f"【论文：{header}】\n{info.get('digest', '')}")
    text = "\n\n".join(parts)
    if max_chars and len(text) > max_chars:
        text = text[:max_chars] + "\n…（摘要背景已按长度预算截断）"
    return text
