"""站内登录，无跨站跳转。"""

import streamlit as st

from services.access import personal_active
from services.library import LibraryError, create_library, generate_code, open_library
from services.log import get_logger
from services.personal import enter

logger = get_logger("ui.personal")


def _has_work():
    return bool(
        st.session_state.get("notes")
        or st.session_state.get("chat_history")
        or any(t.get("files") for t in st.session_state.get("topics", {}).values())
        or set(st.session_state.get("topics", {})) - {"default_topic"}
    )


def _account_form():
    if st.session_state.get("_issued_code"):
        st.markdown("**复制并妥善保管个人登录码**")
        st.code(st.session_state["_issued_code"], language=None)
        st.warning("只在此处显示。持码人能读写全部资料，遗失后无法找回，请存入密码管理器。")
        st.caption(
            "创建后，当前主题、论文文字、问答与已存笔记会同步到境外云端。PDF 原件仅留在本次会话。"
        )
        if st.button("已保存登录码，创建并进入", type="primary", use_container_width=True):
            with st.spinner("正在创建个人文库…"):
                session = create_library(st.session_state["_issued_code"])
                enter(session, keep_guest=True)
        if st.button("取消创建"):
            del st.session_state["_issued_code"]
            st.rerun()
        return

    with st.expander("登录个人文库"):
        has_work = _has_work()
        if has_work:
            st.warning("登录已有文库会清空本页临时资料。可先下载，或新建文库保留这些资料。")
        with st.form("personal_login", clear_on_submit=True):
            code = st.text_input(
                "个人登录码", type="password", placeholder="粘贴 YK 开头的登录码", max_chars=80
            )
            confirmed = not has_work or st.checkbox("已备份或不再需要临时资料")
            if st.form_submit_button("登录", type="primary", use_container_width=True):
                if confirmed:
                    with st.spinner("正在恢复文库…"):
                        session, data = open_library(code)
                        enter(session, data)
                else:
                    st.warning("请先确认临时资料已备份。")
    if st.button(
        "创建个人文库", use_container_width=True, help="免注册，复制登录码即可跨设备使用。"
    ):
        st.session_state["_issued_code"] = generate_code()
        st.rerun()


def render_personal():
    if personal_active():
        error = st.session_state.get("_personal_error")
        st.markdown("**个人文库**")
        if error:
            st.warning("本页改动尚未确认保存。" + error)
            st.button("重试保存", use_container_width=True)
        else:
            st.caption("已同步 · 论文文字、问答和已存笔记")
        st.caption("刷新或换设备后凭码登录。PDF 原件只在本次会话保留。")
        can_leave = not error or st.checkbox("已备份，允许放弃未同步的改动")
        if st.button("退出登录", disabled=not can_leave):
            st.session_state.clear()
            st.rerun()
        return
    try:
        _account_form()
    except LibraryError as exc:
        st.error(str(exc))
    except Exception as exc:
        logger.warning("library_open_failed error=%s", type(exc).__name__)
        st.error("暂时无法连接个人文库。临时资料仍在本页，请稍后重试。")
