"""在 Streamlit 建立会话时选择访客或已验证身份的工作区。"""

import hashlib
import time
import uuid

import streamlit as st

from .config import get_secret


def verified_email():
    # 仅信任 Streamlit 的身份提供方，不接受 URL、表单或未验证邮箱。
    for attr in ("user", "experimental_user"):
        try:
            user = getattr(st, attr, None)
            if user is None:
                continue
            if getattr(user, "is_logged_in", False) is not True:
                return ""
            if getattr(user, "email_verified", False) is not True:
                return ""
            expires = getattr(user, "exp", None)
            if expires is not None and not float(expires) > time.time():
                return ""
            email = getattr(user, "email", "")
            return email.strip() if isinstance(email, str) else ""
        except (AttributeError, KeyError, TypeError, ValueError, RuntimeError):
            return ""
    return ""


def _identity():
    email = verified_email()
    salt = str(get_secret("WORKSPACE_ID") or "").strip()
    owner = str(get_secret("LEGACY_WORKSPACE_OWNER") or "").strip()
    if email and owner and email.casefold() == owner.casefold():
        # 仅向管理员明确指定的已验证账号保留旧版匿名空间。
        return (hashlib.sha1(salt.encode()).hexdigest()[:16] if salt else "default"), "owner"
    if email:
        key = f"{email}:{salt}" if salt else email
        return hashlib.sha1(key.encode()).hexdigest()[:16], "email"
    return st.session_state.setdefault("_guest_workspace", uuid.uuid4().hex), "guest"


def get_workspace_id():
    wid, source = _identity()
    st.session_state["wm_workspace_id"] = wid
    st.session_state["wm_workspace_source"] = source
    return wid


def bind_workspace():
    """身份切换或从旧版热更新时，先移除旧会话中的文档、草稿、控件和同步队列。"""
    previous = st.session_state.get("_bound_workspace")
    wid, source = _identity()
    if previous != (wid, source) and (previous is not None or "topics" in st.session_state):
        st.session_state.clear()
        if source == "guest":
            st.session_state["_guest_workspace"] = wid
        st.session_state["_bound_workspace"] = (wid, source)
        st.rerun()
    st.session_state["_bound_workspace"] = (wid, source)


def cloud_allowed():
    identity = _identity()
    return identity[1] != "guest" and st.session_state.get("_bound_workspace", identity) == identity


def legacy_owner():
    return cloud_allowed() and _identity()[1] == "owner"
