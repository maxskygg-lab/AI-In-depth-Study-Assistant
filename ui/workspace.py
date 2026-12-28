"""论文工作台、学术检索和研读页共用的操作。"""

import streamlit as st

from services.access import cloud_allowed, personal_active
from services.personal import sync_personal
from services.config import PINECONE_API_KEY
from services.notes import save_note_to_cloud
from services.project import DECISIONS, screening_note

HOME, SEARCH, READ, ARGUE, NOTES = (
    "论文工作台",
    "学术检索与图谱",
    "研读空间",
    "选题论证",
    "我的笔记",
)


def navigate(page, query=None, plan=None, paper=None):
    st.session_state.workspace_page = page
    if query:
        st.session_state.launch_query = (st.session_state.active_topic, query)
    if paper:
        st.session_state.launch_paper = (st.session_state.active_topic, paper)
    if plan:
        st.session_state.launch_review = (st.session_state.active_topic, plan)


def argue_current_matrix():
    st.session_state.use_live_matrix = True
    navigate(ARGUE)


def save_project_note(note):
    notes = st.session_state.notes
    notes[:] = [n for n in notes if n["id"] != note["id"]]
    notes.append(note)
    if personal_active():
        st.session_state.project_notice = ""
        if sync_personal():
            st.toast("已保存至个人文库")
    elif not PINECONE_API_KEY or not cloud_allowed():
        st.session_state.project_notice = "当前为临时工作区，记录仅在本次会话保留，请下载备份。"
    elif not save_note_to_cloud(note):
        st.session_state.project_notice = (
            "云端同步失败，记录暂存在本次会话。可在「我的笔记」重试同步。"
        )
    else:
        st.session_state.project_notice = ""
        st.toast("已保存至当前主题的笔记")
    st.rerun()


def screening_controls(record, previous, query, key):
    """在检索卡片和工作台修改同一篇论文的决定。"""
    data = previous["project"] if previous else {}
    options = list(DECISIONS)
    decision = st.selectbox(
        "筛选决定",
        options,
        index=options.index(data.get("decision", options[0])),
        key="decision_" + key,
    )
    reason = st.text_input(
        "理由或阅读重点",
        value=data.get("reason", ""),
        max_chars=500,
        placeholder="例如，区分了即时成绩与独立后测",
        key="reason_" + key,
    )
    if st.button(
        "更新筛选" if previous else "加入清单", key="screen_" + key, use_container_width=True
    ):
        if decision == "排除" and not reason.strip():
            st.warning("请记录排除原因，方便之后复查。")
            return
        save_project_note(
            screening_note(st.session_state.active_topic, record, decision, reason, query, previous)
        )
