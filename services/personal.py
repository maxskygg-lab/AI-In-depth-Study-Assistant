"""个人文库的可持久化字段。原件、临时路径、组件状态和凭据不进入快照。"""

import streamlit as st

from .access import personal_active
from .library import LibraryError
from .log import get_logger

logger = get_logger("personal")


def dataset(state, names=None):
    topics = state["topics"]
    if names is None:
        names = list(topics)
        # 删除了论文主题仍可按原主题导出保留的笔记。
        names.extend(dict.fromkeys(n["topic"] for n in state["notes"] if n["topic"] not in topics))
    selected = set(names)
    journal = {
        "format": 1,
        "topics": [name for name in names if name in topics],
        "active_topic": state["active_topic"],
        "notes": [n for n in state["notes"] if n["topic"] in selected],
        "chat_history": [
            msg
            for msg in state["chat_history"]
            if msg.get("topic") in selected and msg["role"] in ("user", "assistant")
        ],
        "paper_manifests": {},
        "paper_digests": {},
    }
    papers = {}
    for name in journal["topics"]:
        papers[name] = {file: [] for file in topics[name]["files"]}
        for file in papers[name]:
            key = f"{name}::{file}"
            for field in ("paper_manifests", "paper_digests"):
                if key in state.get(field, {}):
                    journal[field][key] = state[field][key]
        for chunk in topics[name]["chunks"]:
            meta = chunk.metadata
            file = meta.get("source_paper")
            if file in papers[name]:
                papers[name][file].append(
                    {
                        "text": chunk.page_content,
                        "page": int(meta.get("page") or 0),
                        "chunk_index": int(meta.get("chunk_index") or 0),
                        "file_hash": meta.get("file_hash") or "",
                    }
                )
    return journal, papers


def _unpack(data):
    from langchain_core.documents import Document

    journal, papers = data
    if journal["format"] != 1 or journal["active_topic"] not in papers:
        raise LibraryError("文库格式不匹配，已停止加载以保护原资料。")
    topics = {}
    for name in journal["topics"]:
        chunks = []
        for file, pieces in papers[name].items():
            for piece in pieces:
                meta = {k: piece[k] for k in ("page", "chunk_index", "file_hash")}
                meta.update(topic=name, source_paper=file)
                chunks.append(Document(page_content=piece["text"], metadata=meta))
        topics[name] = {"files": list(papers[name]), "chunks": chunks, "db": None}
    return {
        "topics": topics,
        **{
            k: journal[k]
            for k in ("active_topic", "notes", "chat_history", "paper_manifests", "paper_digests")
        },
    }


def enter(session, data=None, keep_guest=False):
    restored = _unpack(data) if data else {}
    if keep_guest:
        # 只有首次创建的新文库可接收当前访客内容。登录已有文库绝不合并。
        if st.session_state.get("_bound_workspace", (None, None))[1] != "guest" or session.catalog:
            raise LibraryError("仅可将访客资料带入新建文库。")
        st.session_state.pop("_issued_code", None)
        st.session_state.pop("project_notice", None)
    else:
        st.session_state.clear()
        st.session_state.update(restored)
    st.session_state["_personal_session"] = session
    st.session_state["_bound_workspace"] = (session.workspace, "personal")
    st.rerun()


def sync_personal():
    if not personal_active():
        return False
    state = st.session_state
    try:
        state["_personal_session"].save(dataset(state))
        state.pop("_personal_error", None)
        return True
    except LibraryError as exc:
        state["_personal_error"] = str(exc)
    except Exception as exc:
        logger.warning("library_save_failed error=%s", type(exc).__name__)
        state["_personal_error"] = "云端暂时不可用，请重试或下载本页资料。"
    return False
