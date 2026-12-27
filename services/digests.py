"""论文结构化摘要（Digest）的云端持久化。

摘要生成需要逐篇调用大模型，较慢且耗 token。把生成结果按「主题 + 论文 + 内容签名」
写入独立 namespace，新会话启动时一次性取回，命中签名即复用，避免每次首问都重新生成。
与 manifests/notes 相同的「占位向量 + metadata」存储模式；失败只记日志，不打断问答主流程。
"""

import hashlib
import json
import time

import streamlit as st

from .access import cloud_allowed

from .config import PINECONE_API_KEY
from .embeddings import get_embeddings_model
from .log import get_logger
from .vectorstore import (
    _fetch_vectors,
    _list_namespace_ids,
    _pinecone_index,
    get_workspace_id,
)

logger = get_logger("digests")


def _digests_namespace():
    return "digests-" + hashlib.sha1(f"{get_workspace_id()}:digests".encode()).hexdigest()[:32]


def digest_vector_id(topic_name, paper):
    return hashlib.sha1(f"{topic_name}::{paper}".encode("utf-8")).hexdigest()


def _digest_to_metadata(topic_name, paper, result):
    return {
        "type": "paper_digest",
        "topic": str(topic_name),
        "file": str(paper),
        "signature": str(result.get("signature") or ""),
        "digest": str(result.get("digest") or ""),
        "meta": json.dumps(result.get("meta") or {}, ensure_ascii=False),
        "pages": json.dumps(list(result.get("pages") or [])),
        "chunk_count": int(result.get("chunk_count") or 0),
    }


def _metadata_to_digest(md):
    try:
        meta = json.loads(md.get("meta") or "{}")
    except (TypeError, ValueError):
        meta = {}
    try:
        pages = [int(p) for p in json.loads(md.get("pages") or "[]")]
    except (TypeError, ValueError):
        pages = []
    return {
        "digest": md.get("digest") or "",
        "meta": meta,
        "pages": pages,
        "chunk_count": int(md.get("chunk_count") or 0),
        "signature": md.get("signature") or "",
    }


def save_digest_to_cloud(topic_name, paper, result):
    """写入单篇论文摘要；失败只记日志，不打断问答。"""
    if not cloud_allowed():
        return False
    started = time.perf_counter()
    ns = ""
    try:
        ns = _digests_namespace()
        vec = get_embeddings_model().embed_query(f"{topic_name}::{paper}")
        vid = digest_vector_id(topic_name, paper)
        md = _digest_to_metadata(topic_name, paper, result)
        idx = _pinecone_index()
        try:
            idx.upsert(vectors=[{"id": vid, "values": vec, "metadata": md}], namespace=ns)
        except Exception as e:
            logger.debug("digest_upsert_legacy_payload file=%s error=%s", paper, e)
            idx.upsert(vectors=[(vid, vec, md)], namespace=ns)
        logger.debug(
            "digest_saved ns=%s topic=%s file=%s elapsed_ms=%.0f",
            ns,
            topic_name,
            paper,
            (time.perf_counter() - started) * 1000,
        )
        return True
    except Exception as e:
        logger.warning(
            "digest_save_failed ns=%s topic=%s file=%s error=%s", ns, topic_name, paper, e
        )
        return False


def _vector_metadata(vector):
    md = vector.get("metadata") if isinstance(vector, dict) else getattr(vector, "metadata", None)
    return dict(md or {})


def load_digests_from_cloud():
    """启动时把云端摘要合并进 session_state['paper_digests']，键为 topic::paper。

    返回加载数量；失败不阻塞启动。不同主题下的同名论文分别缓存，互不覆盖。
    """
    if not cloud_allowed():
        return 0
    started = time.perf_counter()
    try:
        ns = _digests_namespace()
        idx = _pinecone_index()
        ids = _list_namespace_ids(idx, ns)
        if not ids:
            return 0
        cache = st.session_state.setdefault("paper_digests", {})
        loaded = 0
        for v in _fetch_vectors(idx, ids, ns).values():
            md = _vector_metadata(v)
            if md.get("type") != "paper_digest":
                continue
            topic_name = str(md.get("topic") or "")
            paper = str(md.get("file") or "")
            if not topic_name or not paper:
                continue
            digest_text = str(md.get("digest") or "")
            if digest_text.startswith("（摘要生成失败"):
                continue
            # 不覆盖本会话已生成的更新结果
            cache.setdefault(f"{topic_name}::{paper}", _metadata_to_digest(md))
            loaded += 1
        logger.debug(
            "digests_loaded ns=%s count=%d elapsed_ms=%.0f",
            ns,
            loaded,
            (time.perf_counter() - started) * 1000,
        )
        return loaded
    except Exception as e:
        logger.warning("digests_load_failed error=%s", e)
        return 0


def delete_digest_for_paper(topic_name, paper):
    """删除单篇论文的云端摘要（按确定性 ID 直接删除，无需全表扫描）。"""
    if not cloud_allowed():
        return True
    if not PINECONE_API_KEY:
        return True
    try:
        ns = _digests_namespace()
        _pinecone_index().delete(ids=[digest_vector_id(topic_name, paper)], namespace=ns)
        return True
    except Exception as e:
        logger.warning("digest_delete_failed topic=%s paper=%s error=%s", topic_name, paper, e)
        return False


def delete_digests_for_topic(topic_name):
    """删除某主题下全部论文摘要（删除主题时同步清理）。"""
    if not cloud_allowed():
        return True
    try:
        ns = _digests_namespace()
        idx = _pinecone_index()
        vectors = _fetch_vectors(idx, _list_namespace_ids(idx, ns), ns)
        ids = [
            str(vid) for vid, v in vectors.items() if _vector_metadata(v).get("topic") == topic_name
        ]
        if ids:
            idx.delete(ids=ids, namespace=ns)
        logger.info("digests_deleted topic=%s count=%d", topic_name, len(ids))
        return True
    except Exception as e:
        logger.warning("digests_delete_failed topic=%s error=%s", topic_name, e)
        return False
