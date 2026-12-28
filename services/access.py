"""隔离访客、站内登录码和 Streamlit OIDC 用户的工作区。"""

import hashlib
import math
import re
import time
import uuid
from collections.abc import Mapping

import streamlit as st

from .config import get_secret

_AUTH0_METADATA = re.compile(
    r"(https://(?:[a-z0-9-]+\.)+auth0\.com/)\.well-known/openid-configuration"
)
_GITHUB_ID = re.compile(r"[1-9][0-9]*")


def _auth():
    config = get_secret("auth", {})
    return config if isinstance(config, Mapping) else {}


def auth0_issuer():
    """只接受管理员配置的 Auth0 租户。不能由浏览器传入签发方。"""
    match = _AUTH0_METADATA.fullmatch(str(_auth().get("server_metadata_url", "")))
    return match[1] if match else ""


def _user():
    user = getattr(st, "user", None)
    if user is None:
        user = getattr(st, "experimental_user", None)
    return user if getattr(user, "is_logged_in", False) is True else None


def _verified_email(user):
    if getattr(user, "email_verified", False) is not True:
        return ""
    email = getattr(user, "email", "")
    return email.strip() if isinstance(email, str) else ""


def _valid_time(user, required):
    expires = getattr(user, "exp", None)
    if expires is None:
        return not required
    try:
        timestamp = float(expires)
        return math.isfinite(timestamp) and timestamp > time.time()
    except (ValueError, TypeError, OverflowError):
        return False


def _original_workspace(salt):
    # 保留 4675f64 之前的命名方式。所有文档和笔记均留在原位置。
    return hashlib.sha1(salt.encode()).hexdigest()[:16] if salt else "default"


def _auth0_identity(user, issuer, salt, github_id):
    # Streamlit 完成 OIDC 登录并验证 ID token。检查当前应用、租户和有效期，
    # 防止配置切换后旧登录状态继续作为本应用的身份。
    client = _auth().get("client_id")
    if (
        not issuer
        or getattr(user, "iss", None) != issuer
        or not isinstance(client, str)
        or not client.strip()
        or getattr(user, "aud", None) != client
        or not _valid_time(user, required=True)
    ):
        return None
    sub = getattr(user, "sub", None)
    if not isinstance(sub, str):
        return None
    provider, _, subject = sub.partition("|")
    if not subject or subject != subject.strip() or "|" in subject:
        return None
    if provider == "github" and _GITHUB_ID.fullmatch(subject):
        # GitHub 的邮箱可以隐藏。仅按提供方签发的账号 ID 认领，不用昵称或邮箱。
        if subject == github_id:
            return _original_workspace(salt), "owner"
        source = "github"
    elif provider == "auth0" and _verified_email(user):
        source = "email"
    else:
        return None
    # 邮箱变更不换库。同一邮箱注册、GitHub 登录和不同租户互不合并。
    key = f"{issuer}\0{sub}\0{salt}".encode()
    return "oidc-" + hashlib.sha256(key).hexdigest()[:32], source


def _authenticated_identity():
    user = _user()
    if user is None:
        return None
    salt = str(get_secret("WORKSPACE_ID") or "").strip()
    github_id = str(get_secret("LEGACY_GITHUB_USER_ID") or "").strip()
    issuer = auth0_issuer()
    if issuer or github_id:
        return _auth0_identity(user, issuer, salt, github_id)

    # 保留其他单一 OIDC 登录的既有命名。Auth0 或 GitHub 配置不会进入邮箱归属逻辑。
    if not _valid_time(user, required=False):
        return None
    email = _verified_email(user)
    if not email:
        return None
    owner = str(get_secret("LEGACY_WORKSPACE_OWNER") or "").strip()
    if owner and email.casefold() == owner.casefold():
        return _original_workspace(salt), "owner"
    key = f"{email}:{salt}" if salt else email
    return hashlib.sha1(key.encode()).hexdigest()[:16], "email"


def _identity():
    if _user() is None and st.session_state.get("_personal_session"):
        return st.session_state["_personal_session"].workspace, "personal"
    return _authenticated_identity() or (
        st.session_state.setdefault("_guest_workspace", uuid.uuid4().hex),
        "guest",
    )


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
    """仅 OIDC 使用原向量库。登录码的保存、恢复走单独的文库接口。"""
    identity = _identity()
    return (
        identity[1] not in ("guest", "personal")
        and st.session_state.get("_bound_workspace", identity) == identity
    )


def personal_active():
    session = st.session_state.get("_personal_session")
    return bool(
        session
        and _user() is None
        and st.session_state.get("_bound_workspace") == (session.workspace, "personal")
    )


def legacy_owner():
    return cloud_allowed() and _identity()[1] == "owner"
