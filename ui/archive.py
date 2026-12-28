"""下载入口。只在用户点击时打包，不缓存其他账号的资料。"""

import streamlit as st

from services.archive import build_archive
from services.log import get_logger
from services.vectorstore import restore_topic_from_pinecone

logger = get_logger("ui.archive")


def _prepare(cloud, topic, originals):
    state = st.session_state
    warnings = []
    if cloud:
        if state.get("notes_last_error") or not state.get("topics_sync", {}).get("ok"):
            warnings.append("主题或笔记未完全同步，仅打包本页可见记录。")
        names = [topic] if topic is not None else list(state.topics)
        for name in names:
            data = state.topics[name]
            if data.get("restore_incomplete") or (
                not data["files"] and not restore_topic_from_pinecone(name)
            ):
                warnings.append(f"主题「{name}」的云端论文可能不完整，请重新同步后再导出。")
    for message in warnings:
        st.warning(message)
    data, report = build_archive(state, topic, originals, warnings)
    st.caption(
        f"{report['topics']} 个主题 · {report['papers']} 篇论文 · "
        f"{report['notes']} 条笔记 · {report['answers']} 轮问答"
    )
    if originals and report["pdfs"] < report["papers"]:
        st.caption(f"可用原件 {report['pdfs']} 份，其余论文仅含文字。")
    st.download_button(
        "下载 ZIP 资料包",
        data,
        file_name="research-library.zip",
        mime="application/zip",
        type="primary",
        on_click="ignore",
        use_container_width=True,
    )


def render_archive(cloud):
    with st.popover("下载我的数据", use_container_width=True):
        st.markdown("**研究资料包**")
        st.caption("含论文文字、笔记、问答、筛选清单和结构化数据。不会包含登录码。")
        current = st.session_state.active_topic
        scope = st.radio("下载范围", ["所有主题", "仅当前主题"], horizontal=True)
        originals = st.checkbox("附上本次会话仍可用的 PDF 原件")
        if st.button("生成资料包", use_container_width=True):
            with st.spinner("正在整理资料…"):
                try:
                    _prepare(cloud, current if scope == "仅当前主题" else None, originals)
                except Exception as exc:
                    logger.warning("archive_failed error=%s", type(exc).__name__)
                    st.error("本次打包未完成。请尝试单独导出当前主题或在笔记页下载 Markdown。")
