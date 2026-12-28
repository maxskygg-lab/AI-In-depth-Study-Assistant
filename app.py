import streamlit as st

from services.access import bind_workspace, cloud_allowed
from services.config import PINECONE_API_KEY, SS_API_KEY, USER_API_KEY
from services.digests import load_digests_from_cloud
from services.log import get_logger, setup_logging
from services.manifests import load_manifests_from_cloud
from services.notes import retry_unsynced_notes, sync_notes_from_cloud
from services.personal import sync_personal
from services.topics import load_topics_from_cloud
from ui.argument_tab import render_argument_tab
from ui.layout import setup_page
from ui.notes_tab import render_notes_tab
from ui.read_tab import render_read_tab
from ui.home import render_home
from ui.workspace import HOME, SEARCH, READ, ARGUE, NOTES
from ui.sidebar import render_sidebar

setup_logging()
logger = get_logger("app")
setup_page()
bind_workspace()
use_cloud = bool(PINECONE_API_KEY) and cloud_allowed()

# ================= 2. 状态初始化 =================
defaults = {
    "search_results": [],
    "search_generator": None,
    "citations_loaded": False,
    "citations_global_cache": {},
    "suggested_query": "",
    "focus_paper_id": None,
    "contributions_cache": {},
    "score_cache": {},
    "chat_history": [],
    "topics": {"default_topic": {"files": [], "chunks": [], "db": None}},
    "active_topic": "default_topic",
    "notes": [],
    "notes_synced": False,  # 本次会话是否已从云端拉取过笔记
    "notes_unsynced": [],  # 尚未成功写入云端、待重试的笔记
    "notes_last_error": None,
    "preload_done_ids": set(),
    "paper_digests": {},
    "paper_manifests": {},
    "topics_loaded": False,
    "manifests_loaded": False,
}
for k, v in defaults.items():
    if k not in st.session_state:
        st.session_state[k] = v

# 主题切换、导入、删除均会重跑。只在数据变化时发起保存，先提交再显示同步结果。
sync_personal()

# --- 启动时恢复云端主题列表（每个会话一次；失败不阻塞应用启动） ---
if use_cloud and not st.session_state.get("topics_loaded"):
    load_topics_from_cloud()
    st.session_state["topics_loaded"] = True

# --- 启动时恢复页级清单（每个会话一次；失败不阻塞应用启动） ---
if use_cloud and not st.session_state.get("manifests_loaded"):
    load_manifests_from_cloud()
    st.session_state["manifests_loaded"] = True

# --- 启动时取回云端论文摘要（每个会话一次；命中签名即复用，首问不再重新生成） ---
if use_cloud and not st.session_state.get("digests_loaded"):
    load_digests_from_cloud()
    st.session_state["digests_loaded"] = True

# --- 启动时同步云端笔记（每个会话一次；失败不阻塞应用启动） ---
if use_cloud and not st.session_state.get("notes_synced"):
    try:
        with st.spinner("正在同步云端笔记..."):
            sync_notes_from_cloud()
        retry_unsynced_notes()
    except Exception as e:
        # 标记已尝试，避免每次交互都重复联网；失败后可点「同步云端笔记」手动重试
        logger.warning("startup_notes_sync_failed error=%s", e)
        st.session_state["notes_synced"] = True
        st.session_state["notes_last_error"] = str(e)

# ================= 3. 侧边栏 =================
user_api_key, ss_api_key = render_sidebar(USER_API_KEY, SS_API_KEY)

# ================= 4. 主界面 =================
topic = st.session_state.active_topic
if st.session_state.get("current_workspace_topic", topic) != topic:
    st.session_state.update(
        search_results=[],
        search_generator=None,
        focus_paper_id=None,
        suggested_query="",
        last_search=None,
        workspace_page=HOME,
        search_page=1,
    )
    for key in (
        "use_live_matrix",
        "launch_query",
        "launch_paper",
        "launch_review",
        "project_notice",
        "ready_zip_path",
        "ready_zip_name",
        "search_box",
    ):
        st.session_state.pop(key, None)
st.session_state.current_workspace_topic = topic
if st.session_state.get("project_notice"):
    st.warning(st.session_state.project_notice)

page = st.radio(
    "工作区导航",
    [HOME, SEARCH, READ, ARGUE, NOTES],
    key="workspace_page",
    horizontal=True,
    label_visibility="collapsed",
)
if page == HOME:
    render_home(user_api_key)
elif page == SEARCH:
    from ui.search_tab import render_search_tab

    render_search_tab(user_api_key, ss_api_key)
elif page == READ:
    render_read_tab(user_api_key, ss_api_key)
elif page == ARGUE:
    render_argument_tab(user_api_key)
else:
    render_notes_tab()
