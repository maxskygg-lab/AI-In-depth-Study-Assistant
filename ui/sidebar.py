"""左侧控制台：主题管理、PDF 上传。"""

import os
import tempfile

import streamlit as st

from services.access import auth0_issuer, cloud_allowed, legacy_owner, personal_active
from services.config import get_secret, PINECONE_API_KEY
from services.context import drop_topic_chat_history
from services.digests import delete_digests_for_topic
from services.log import get_logger
from services.manifests import delete_manifests_for_topic
from services.pdf import process_and_add_to_topic, remove_paper_from_topic
from services.topics import discover_topics_from_cloud, save_topics_to_cloud
from services.vectorstore import (
    active_topic_data,
    delete_topic_vectors,
    make_namespace,
    migrate_legacy_namespaces,
    rebuild_topic_index,
    restore_topic_from_pinecone,
)
from ui.archive import render_archive
from ui.layout import confirm_destructive
from ui.personal import render_personal
from ui.workspace import READ, navigate

logger = get_logger("ui.sidebar")


def _persist_topics(removed=None):
    if PINECONE_API_KEY and cloud_allowed():
        save_topics_to_cloud(removed=removed)


def _clear_local_topic_caches(topic_name):
    for key in ("paper_manifests", "paper_digests"):
        cache = st.session_state.get(key)
        if isinstance(cache, dict):
            prefix = f"{topic_name}::"
            for k in [k for k in cache if k.startswith(prefix)]:
                cache.pop(k, None)


def _render_account(cloud):
    """站内登录码和可选的第三方登录分别绑定独立文库。"""
    auth0 = bool(auth0_issuer())
    logged_in = getattr(getattr(st, "user", None), "is_logged_in", False) is True
    if personal_active():
        render_personal()
        return
    if (
        not logged_in
        and PINECONE_API_KEY
        and get_secret("PERSONAL_LOGIN", not get_secret("auth", {})) in (True, "true")
    ):
        render_personal()
        if st.session_state.get("_issued_code"):
            return
    if logged_in:
        if hasattr(st, "logout"):
            st.button("退出登录", on_click=st.logout, help="退出前请确认笔记已同步或导出。")
        if not cloud_allowed():
            if (
                auth0
                and str(getattr(st.user, "sub", "")).startswith("auth0|")
                and getattr(st.user, "email_verified", False) is not True
            ):
                st.warning("请查收验证邮件。验证完成后，退出并重新登录才能使用个人文库。")
            else:
                st.warning("登录已过期或身份无法确认，请退出后重新登录。")
        elif not cloud:
            st.warning("已登录，本站尚未配置云端存储。请在离开前导出记录。")
    elif get_secret("auth", {}) and hasattr(st, "login"):
        if st.button(
            "登录 / 注册" if auth0 else "登录个人工作区",
            help="登录会开启新会话。请先导出临时记录。",
            type="primary",
            use_container_width=True,
        ):
            st.login()
        if auth0:
            st.caption("使用邮箱注册或登录，也可选择 GitHub。不同登录方式的文库相互独立。")

    if cloud:
        if auth0 and legacy_owner():
            st.success("GitHub 登录成功 · 已关联原文库")
        st.caption("个人工作区 · 论文文本和笔记可同步，PDF 原件仅在本会话保留。")
    else:
        st.info(
            "临时工作区 · 刷新后清空。请先下载资料，或创建个人文库保存进度。"
            if PINECONE_API_KEY and not get_secret("auth", {})
            else "临时工作区 · 刷新或登录前请先下载资料。"
        )


def render_sidebar(user_api_key, ss_api_key):
    cloud = bool(PINECONE_API_KEY) and cloud_allowed()
    with st.sidebar:
        st.markdown(
            """
            <div class="wb-brand">
              <div class="wb-brand__mark">🎛️</div>
              <div>
                <div class="wb-brand__name">控制台</div>
                <div class="wb-brand__role">主题 · 论文 · 云端同步</div>
              </div>
            </div>
            """,
            unsafe_allow_html=True,
        )
        _render_account(cloud)
        render_archive(cloud)
        if not ss_api_key:
            st.caption("⚠️ 未配置 SS_API_KEY，引用数与关联图谱可能受限流影响")

        cache_sz = len(st.session_state.citations_global_cache)
        if cache_sz:
            st.info(f"⚡ 引用数缓存：{cache_sz} 篇")

        st.markdown("---")
        st.subheader("🗂️ 研究主题")
        tnames = list(st.session_state.topics.keys())
        aidx = (
            tnames.index(st.session_state.active_topic)
            if st.session_state.active_topic in tnames
            else 0
        )
        chosen = st.selectbox(
            "当前主题",
            tnames,
            index=aidx,
            format_func=lambda t: "默认主题" if t == "default_topic" else t,
        )
        if chosen != st.session_state.active_topic:
            st.session_state.active_topic = chosen
            _persist_topics()
            st.rerun()

        cn, ca = st.columns([3, 1])
        with cn:
            new_tn = st.text_input("新建主题", placeholder="输入名称", label_visibility="collapsed")
        with ca:
            if st.button("➕") and new_tn.strip():
                nm = new_tn.strip()
                if nm not in st.session_state.topics:
                    st.session_state.topics[nm] = {"files": [], "chunks": [], "db": None}
                    st.session_state.active_topic = nm
                    _persist_topics()
                    st.rerun()

        if len(st.session_state.topics) > 1:
            allow_delete = confirm_destructive(
                "我确认删除主题与论文，保留计划、清单和笔记", "confirm_topic_delete"
            )
            st.caption("删除主题会保留笔记、计划和筛选记录。需要移除时请前往「我的笔记」。")
            if st.button(f"🗑️ 删除「{st.session_state.active_topic}」", disabled=not allow_delete):
                deleted = st.session_state.active_topic
                # 先清云端数据；失败则保留主题，否则会被「发现已有主题」重新扫回来
                if not (delete_topic_vectors(deleted) and delete_manifests_for_topic(deleted)):
                    st.error("云端数据删除失败，主题已保留，请稍后重试。")
                else:
                    del st.session_state.topics[deleted]
                    st.session_state.active_topic = list(st.session_state.topics.keys())[0]
                    drop_topic_chat_history(deleted)
                    st.session_state.get("plan_drafts", {}).pop(deleted, None)
                    delete_digests_for_topic(deleted)  # 摘要缓存可再生，尽力清理，不阻塞删除
                    _clear_local_topic_caches(deleted)
                    _persist_topics(removed=[deleted])
                    st.rerun()

        sync = st.session_state.get("topics_sync")
        if sync and cloud:
            if sync.get("ok"):
                st.caption(f"☁️ 主题同步：{sync.get('action')} {sync.get('count', 0)} 个")
            else:
                st.caption(f"⚠️ 主题同步失败：{sync.get('error') or '未知错误'}")

        if cloud and st.button(
            "🔎 从云端发现已有主题",
            help="扫描已入库论文的 topic 元数据，找回未出现在主题列表中的主题",
        ):
            with st.spinner("正在扫描云端主题..."):
                found = discover_topics_from_cloud()
            if found:
                st.success(f"发现 {len(found)} 个主题：{', '.join(found[:5])}")
                st.rerun()
            else:
                st.info("没有发现新的主题。")

        ts = active_topic_data()
        # 启动时从云端自动恢复一次本主题的已入库论文（重开页面可继续研读）
        _rk = f"_restored_{st.session_state.active_topic}"
        if cloud and not ts["files"] and not st.session_state.get(_rk):
            st.session_state[_rk] = True
            with st.spinner("正在从云端恢复已入库论文..."):
                restore_topic_from_pinecone(st.session_state.active_topic)
                ts = active_topic_data()
        if cloud and not ts["files"]:
            if st.button("🔄 从云端恢复本主题", help="重开页面后拉取已入库论文"):
                with st.spinner("恢复中..."):
                    restore_topic_from_pinecone(st.session_state.active_topic, verbose=True)
                st.rerun()
            if legacy_owner() and st.button(
                "🛠 迁移旧数据到当前主题",
                help="把散落在旧 namespace 的论文去重后搬入本主题（一次性维护）",
            ):
                with st.spinner("正在迁移旧 namespace 数据..."):
                    _n = migrate_legacy_namespaces(st.session_state.active_topic)
                if _n:
                    st.success(f"迁移完成：写入 {_n} 个唯一切片")
                with st.spinner("正在恢复..."):
                    restore_topic_from_pinecone(st.session_state.active_topic, verbose=True)
                st.rerun()
        if ts["files"]:
            st.markdown(f"**已入库（{len(ts['files'])}篇）**")
            for f in list(ts["files"]):
                c1, c2 = st.columns([4, 1])
                with c1:
                    st.button(
                        f"📄 {f[:16]}…" if len(f) > 18 else f"📄 {f}",
                        help="打开精读 · " + f,
                        key=f"open_{f}",
                        on_click=navigate,
                        args=(READ,),
                        kwargs={"paper": f},
                        use_container_width=True,
                    )
                with c2:
                    if st.button("🗑️", key=f"del_{f}"):
                        # 先删云端切片，成功后再移除本地数据，避免刷新后论文又出现
                        if not remove_paper_from_topic(st.session_state.active_topic, f):
                            st.error(f"《{f}》云端切片删除失败，论文已保留，请稍后重试。")
                            st.rerun()
                        rebuild_topic_index(st.session_state.active_topic, user_api_key)
                        st.rerun()
            allow_clear = confirm_destructive("我确认清空当前主题的全部论文", "confirm_topic_clear")
            if st.button("🗑️ 清空主题", type="primary", disabled=not allow_clear):
                if cloud and ts["db"]:
                    try:
                        safe_namespace = make_namespace(st.session_state.active_topic)
                        ts["db"].delete(delete_all=True, namespace=safe_namespace)
                    except Exception as e:
                        logger.warning(
                            "topic_clear_failed topic=%s error=%s",
                            st.session_state.active_topic,
                            e,
                        )
                        st.error("云端切片清空失败，请稍后重试。")
                        st.rerun()
                ts["files"], ts["chunks"], ts["db"] = [], [], None
                cleared_topic = st.session_state.active_topic
                drop_topic_chat_history(cleared_topic)
                _clear_local_topic_caches(cleared_topic)
                delete_manifests_for_topic(cleared_topic)
                delete_digests_for_topic(cleared_topic)
                st.rerun()

        st.markdown("---")
        st.subheader("📥 上传 PDF")
        uploaded_file = st.file_uploader(
            "拖入 PDF", type="pdf", key=f"upload_{st.session_state.active_topic}"
        )
        if uploaded_file and st.button("确认加载"):
            with st.spinner("解析中..."):
                with tempfile.NamedTemporaryFile(delete=False, suffix=".pdf") as tmp:
                    tmp.write(uploaded_file.getvalue())
                    path = tmp.name
                try:
                    if process_and_add_to_topic(path, uploaded_file.name, user_api_key):
                        _persist_topics()
                        navigate(READ, paper=st.session_state.pop("latest_import")[1])
                        st.rerun()
                finally:
                    os.remove(path)

        return user_api_key, ss_api_key
