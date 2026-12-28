"""向量库与主题空间：稳定的工作区标识、云端恢复、旧数据迁移。"""

import hashlib
import os
import time

import streamlit as st

from .access import cloud_allowed, get_workspace_id, legacy_owner
from .config import PINECONE_API_KEY, PINECONE_INDEX_NAME
from .embeddings import get_embeddings_model
from .log import get_logger

logger = get_logger("vectorstore")


def paper_namespace_prefix(workspace):
    # 新个人库在读取论文元数据前就能按工作区过滤。旧库保留原有名称。
    return f"{workspace}-" if workspace.startswith("oidc-") else ""


def make_namespace(topic_name):
    workspace = get_workspace_id()
    digest = hashlib.sha1(f"{workspace}:{topic_name}".encode("utf-8")).hexdigest()
    return paper_namespace_prefix(workspace) + digest


def get_vectorstore(namespace):
    if not cloud_allowed():
        raise PermissionError("临时会话不访问云端向量库")
    return _cached_store(namespace)


@st.cache_resource
def _cached_store(namespace):
    from langchain_pinecone import PineconeVectorStore

    return PineconeVectorStore(
        index_name=PINECONE_INDEX_NAME, embedding=get_embeddings_model(), namespace=namespace
    )


def _vector_id(v):
    """不同 pinecone SDK 版本返回的向量对象形状不同，统一取出字符串 id。"""
    if isinstance(v, str):
        return v
    if hasattr(v, "id"):
        return v.id
    return str(v)


def _ns_vector_count(v):
    """兼容 describe_index_stats().namespaces 的两种返回形状：dict / NamespaceDescription 对象。"""
    if isinstance(v, dict):
        return int(v.get("vector_count", 0) or 0)
    return int(getattr(v, "vector_count", 0) or 0)


def _int_meta(value, default=0):
    try:
        return int(value or default)
    except (TypeError, ValueError):
        return default


def _list_namespace_ids(idx, ns):
    """版本兼容地列出 namespace 下全部向量 id（优先新版 list_paginated）。"""
    ids = []
    try:
        # 新版 SDK (>=5.x)：list_paginated 返回分页响应
        token = None
        while True:
            resp = (
                idx.list_paginated(namespace=ns, limit=1000)
                if token is None
                else idx.list_paginated(namespace=ns, limit=1000, pagination_token=token)
            )
            vecs = getattr(resp, "vectors", None) or getattr(resp, "ids", None) or []
            for v in vecs:
                ids.append(_vector_id(v))
            token = getattr(getattr(resp, "pagination", None), "next", None)
            if not token or len(ids) >= 20000:
                break
        return ids
    except Exception as e:
        logger.debug("list_paginated_unavailable ns=%s error=%s", ns, e)
    # 旧版 SDK (<5.x)：list() 直接迭代
    ids = []
    for batch in idx.list(namespace=ns):
        if isinstance(batch, (list, tuple)):
            for item in batch:
                ids.append(_vector_id(item))
        else:
            ids.append(_vector_id(batch))
        if len(ids) >= 20000:
            break
    return ids


def _fetch_vectors(idx, ids, ns, max_url_chars=3000):
    """批量取向量。Pinecone 的 fetch 走 GET，id 全部拼在 URL 上，
    500 个 UUID 约 20KB，会超过网关上限直接返回 414，故按 URL 长度分组。"""
    vectors = {}
    batch, size = [], 0
    for vid in ids:
        cost = len(str(vid)) + 5  # "&ids=" + id
        if batch and size + cost > max_url_chars:
            got = idx.fetch(ids=batch, namespace=ns)
            vectors.update(getattr(got, "vectors", None) or {})
            batch, size = [], 0
        batch.append(vid)
        size += cost
    if batch:
        got = idx.fetch(ids=batch, namespace=ns)
        vectors.update(getattr(got, "vectors", None) or {})
    return vectors


def restore_topic_from_pinecone(topic_name, verbose=False):
    """从 Pinecone 云端恢复某主题已入库的论文清单与切片，支持重开页面继续研读。"""
    if not cloud_allowed():
        return
    t = st.session_state.topics.get(topic_name)
    if not t:
        logger.debug("restore_skipped topic=%s reason=no_topic", topic_name)
        return
    if t.get("chunks") and t.get("files"):
        return True
    ns = make_namespace(topic_name)
    api_key = PINECONE_API_KEY or ""
    started = time.perf_counter()
    try:
        from pinecone import Pinecone
        from langchain_core.documents import Document

        os.environ.setdefault("PINECONE_API_KEY", api_key)
        idx = Pinecone(api_key=api_key).Index(PINECONE_INDEX_NAME)
        ids = _list_namespace_ids(idx, ns)

        if not ids:
            logger.info("restore_empty topic=%s ns=%s", topic_name, ns)
            if verbose:
                st.info(f"云端主题「{topic_name}」暂无数据。")
            t["db"] = get_vectorstore(ns)
            return True

        docs, files = [], []
        vectors = _fetch_vectors(idx, ids, ns)
        for v in vectors.values():
            md = dict(getattr(v, "metadata", None) or {})
            text = md.pop("text", "") or ""
            if not text:
                continue
            docs.append(Document(page_content=text, metadata=md))
            sp = md.get("source_paper")
            if sp and sp not in files:
                files.append(sp)

        if docs:
            # 云端返回顺序不稳定，按论文、页码、切片序号恢复文档顺序
            docs.sort(
                key=lambda d: (
                    str(d.metadata.get("source_paper", "")),
                    _int_meta(d.metadata.get("page")),
                    _int_meta(d.metadata.get("chunk_index")),
                )
            )
            t["chunks"], t["files"] = docs, files
            t["db"] = get_vectorstore(ns)
            st.success(f"已从云端恢复 {len(files)} 篇论文、{len(docs)} 个切片。")
            logger.info(
                "restore_ok topic=%s ns=%s files=%d chunks=%d elapsed_ms=%.0f",
                topic_name,
                ns,
                len(files),
                len(docs),
                (time.perf_counter() - started) * 1000,
            )
            t["restore_incomplete"] = len(docs) < len(ids) or len(ids) >= 20000
            return not t["restore_incomplete"]
        else:
            st.warning(f"云端找到 {len(ids)} 条向量，但未能还原正文（metadata 缺少 text 字段）。")
            t["db"] = get_vectorstore(ns)
            logger.warning("restore_no_text topic=%s ns=%s vectors=%d", topic_name, ns, len(ids))
    except Exception as e:
        st.warning(f"从 Pinecone 恢复失败：{e}")
        logger.warning(
            "restore_failed topic=%s ns=%s error=%s elapsed_ms=%.0f",
            topic_name,
            ns,
            e,
            (time.perf_counter() - started) * 1000,
        )
        try:
            t["db"] = get_vectorstore(ns)
        except Exception as e2:
            logger.debug("restore_db_init_failed ns=%s error=%s", ns, e2)


def delete_topic_vectors(topic_name):
    """清空主题在云端的全部切片向量。

    成功返回 True；失败返回 False，由调用方决定是否保留主题，
    否则「从云端发现已有主题」会把这些向量重新扫成一个主题。
    """
    if not PINECONE_API_KEY or not cloud_allowed():
        # 没有密钥时云端无法读写，本地主题可以直接删除
        return True
    ns = make_namespace(topic_name)
    started = time.perf_counter()
    try:
        _pinecone_index().delete(delete_all=True, namespace=ns)
        logger.info(
            "topic_vectors_deleted topic=%s ns=%s elapsed_ms=%.0f",
            topic_name,
            ns,
            (time.perf_counter() - started) * 1000,
        )
        return True
    except Exception as e:
        logger.warning("topic_vectors_delete_failed topic=%s ns=%s error=%s", topic_name, ns, e)
        return False


def migrate_legacy_namespaces(topic_name):
    """把散落在旧 namespace 的向量，按正文去重后搬到当前稳定 namespace（不动旧数据）。"""
    if not legacy_owner():
        return 0
    started = time.perf_counter()
    ns = make_namespace(topic_name)
    api_key = PINECONE_API_KEY or ""
    os.environ.setdefault("PINECONE_API_KEY", api_key)
    from pinecone import Pinecone

    idx = Pinecone(api_key=api_key).Index(PINECONE_INDEX_NAME)
    stats = idx.describe_index_stats()
    ns_map = getattr(stats, "namespaces", None) or {}
    legacy_ns = {topic_name.encode("utf-8").hex(), "ns_" + topic_name.encode("utf-8").hex()}

    src = [k for k in legacy_ns if k in ns_map and _ns_vector_count(ns_map[k]) > 0]
    unique = {}
    for s in src:
        try:
            ids = _list_namespace_ids(idx, s)
            vecs = _fetch_vectors(idx, ids, s)
            for _vid, v in vecs.items():
                md = dict(getattr(v, "metadata", None) or {})
                text = (md.get("text") or "").strip()
                if not text:
                    continue
                # 只迁移属于当前主题的数据，避免把其它主题搬进来
                if md.get("topic") and md.get("topic") != topic_name:
                    continue
                h = hashlib.sha1(text.encode("utf-8")).hexdigest()
                if h in unique:
                    continue
                sp = md.get("source_paper") or "迁移论文"
                new_md = {"source_paper": sp, "topic": topic_name, "text": text}
                if isinstance(md.get("page"), (int, float)):
                    new_md["page"] = int(md["page"])
                if isinstance(md.get("chunk_index"), (int, float)):
                    new_md["chunk_index"] = int(md["chunk_index"])
                vals = getattr(v, "values", None)
                if not vals:
                    continue
                unique[h] = {"id": "mig_" + h[:32], "values": list(vals), "metadata": new_md}
        except Exception as e:
            logger.warning("migrate_namespace_skipped ns=%s error=%s", s, e)
            st.warning(f"跳过旧 namespace {s[:8]}…：{e}")

    if not unique:
        logger.info(
            "migrate_noop topic=%s ns=%s elapsed_ms=%.0f",
            topic_name,
            ns,
            (time.perf_counter() - started) * 1000,
        )
        return 0
    items = list(unique.values())
    for i in range(0, len(items), 100):
        batch = items[i : i + 100]
        try:
            idx.upsert(vectors=batch, namespace=ns)
        except Exception:
            idx.upsert(vectors=[(b["id"], b["values"], b["metadata"]) for b in batch], namespace=ns)
    logger.info(
        "migrate_ok topic=%s ns=%s migrated=%d elapsed_ms=%.0f",
        topic_name,
        ns,
        len(items),
        (time.perf_counter() - started) * 1000,
    )
    return len(items)


def active_topic_data():
    return st.session_state.topics[st.session_state.active_topic]


def _pinecone_index():
    """统一获取 Pinecone Index 句柄（与主题数据共用同一索引）。"""
    if not cloud_allowed():
        raise PermissionError("临时会话不访问云端索引")
    from pinecone import Pinecone

    os.environ.setdefault("PINECONE_API_KEY", PINECONE_API_KEY or "")
    return Pinecone(api_key=PINECONE_API_KEY or "").Index(PINECONE_INDEX_NAME)


def rebuild_topic_index(topic_name, api_key):
    t = st.session_state.topics[topic_name]
    if not t["chunks"] or not cloud_allowed() or not PINECONE_API_KEY:
        t["db"] = None
        return

    if PINECONE_API_KEY:
        os.environ["PINECONE_API_KEY"] = PINECONE_API_KEY
    safe_namespace = make_namespace(topic_name)
    t["db"] = get_vectorstore(safe_namespace)
