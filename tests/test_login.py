"""使用模拟的 Streamlit 身份验证工作区选择，不连接任何外部账号或数据库。"""

import hashlib
from types import SimpleNamespace

import pytest
import streamlit as st
from streamlit.testing.v1 import AppTest

from services import access, digests, manifests, notes, topics, vectorstore
from ui import sidebar

ISSUER = "https://example.us.auth0.com/"
AUTH = {
    "server_metadata_url": ISSUER + ".well-known/openid-configuration",
    "client_id": "study-app",
}


def _user(**changes):
    claims = dict(
        is_logged_in=True,
        iss=ISSUER,
        aud=AUTH["client_id"],
        exp=4102444800,
        sub="github|123456",
    )
    return SimpleNamespace(**{**claims, **changes})


@pytest.fixture
def configured(fake_state, monkeypatch):
    monkeypatch.setattr(st, "user", _user())
    monkeypatch.setattr(
        st,
        "secrets",
        {
            "auth": AUTH.copy(),
            "LEGACY_GITHUB_USER_ID": "123456",
            "LEGACY_WORKSPACE_OWNER": "identical@example.org",
        },
    )
    return fake_state


def _paths():
    return (
        vectorstore.make_namespace("同名主题"),
        topics._topics_namespace(),
        notes._notes_namespace(),
        manifests._manifests_namespace(),
        digests._digests_namespace(),
    )


@pytest.mark.parametrize("salt", ["", "old-library"])
def test_github_owner_opens_exact_original_paths_without_public_email(configured, salt):
    st.secrets["WORKSPACE_ID"] = salt
    access.bind_workspace()
    expected = hashlib.sha1(salt.encode()).hexdigest()[:16] if salt else "default"
    assert access.legacy_owner()
    assert access.get_workspace_id() == expected
    assert _paths() == (
        hashlib.sha1(f"{expected}:同名主题".encode()).hexdigest(),
        "topics-" + hashlib.sha1(f"{expected}:topics".encode()).hexdigest()[:32],
        "notes-" + hashlib.sha1(f"{expected}:notes".encode()).hexdigest()[:32],
        "manifests-" + hashlib.sha1(f"{expected}:manifests".encode()).hexdigest()[:32],
        "digests-" + hashlib.sha1(f"{expected}:digests".encode()).hexdigest()[:32],
    )


def test_equal_email_and_display_name_do_not_merge_workspaces(configured, monkeypatch):
    paths = []
    for sub in ("github|123456", "auth0|123456", "github|654321", "auth0|new-user"):
        configured.clear()
        account = _user(
            sub=sub,
            email="identical@example.org",
            email_verified=True,
            nickname="same-name",
            name="same-name",
        )
        monkeypatch.setattr(st, "user", account)
        access.bind_workspace()
        assert access.cloud_allowed()
        assert access.legacy_owner() == (sub == "github|123456")
        paths.append(_paths())
        account.email = "changed@example.org"
        assert _paths() == paths[-1]
    assert all(len(set(group)) == 4 for group in zip(*paths))


@pytest.mark.parametrize(
    "changes",
    [
        {"is_logged_in": False},
        {"iss": "https://other.us.auth0.com/"},
        {"iss": None},
        {"aud": "different-app"},
        {"aud": None},
        {"exp": None},
        {"exp": 1},
        {"exp": "inf"},
        {"sub": None},
        {"sub": "github|123456|other"},
        {"sub": "github|0123456"},
        {"sub": "github|user-name"},
        {"sub": "google-oauth2|123456"},
        {"sub": "auth0|123456", "email_verified": False},
        {"sub": "auth0|123456", "email_verified": "true"},
        {"sub": "auth0|123456", "email": ""},
    ],
)
def test_invalid_or_unverified_signin_stays_temporary(configured, monkeypatch, changes):
    claims = {"email": "identical@example.org", "email_verified": True, **changes}
    monkeypatch.setattr(st, "user", _user(**claims))
    access.bind_workspace()
    assert not access.cloud_allowed()
    assert not access.legacy_owner()
    assert configured["_bound_workspace"][1] == "guest"


@pytest.mark.parametrize("owner", ["", "github|123456", "not-a-number", "789"])
def test_wrong_or_unset_owner_never_falls_back_to_email(configured, monkeypatch, owner):
    st.secrets["LEGACY_GITHUB_USER_ID"] = owner
    monkeypatch.setattr(st, "user", _user(email="identical@example.org", email_verified=True))
    access.bind_workspace()
    assert not access.legacy_owner()
    assert access.cloud_allowed()
    assert access.get_workspace_id() != "default"


def test_github_owner_requires_expected_provider(configured, monkeypatch):
    st.secrets["auth"][
        "server_metadata_url"
    ] = "https://other.example/.well-known/openid-configuration"
    monkeypatch.setattr(
        st,
        "user",
        _user(iss="https://other.example/", email="identical@example.org", email_verified=True),
    )
    access.bind_workspace()
    assert not access.cloud_allowed()


def test_switch_clears_owner_session_and_pending_changes(configured, monkeypatch):
    access.bind_workspace()
    configured.update(notes=["old"], notes_unsynced=["pending"], reader_originals={"doc": b"demo"})
    monkeypatch.setattr(
        st, "user", _user(sub="auth0|different", email="same@a.test", email_verified=True)
    )
    assert not access.cloud_allowed()
    monkeypatch.setattr(st, "rerun", lambda: None)
    access.bind_workspace()
    assert not ({"notes", "notes_unsynced", "reader_originals"} & configured.keys())
    assert access.cloud_allowed()
    assert not access.legacy_owner()


def test_discovery_reads_only_current_personal_library(configured, monkeypatch):
    owner_path = vectorstore.make_namespace("same")
    monkeypatch.setattr(st, "user", _user(sub="github|7"))
    other_path = vectorstore.make_namespace("same")
    monkeypatch.setattr(st, "user", _user(sub="github|8"))
    my_path = vectorstore.make_namespace("same")
    access.bind_workspace()
    configured["topics"] = {}
    reads = []

    class Index:
        def describe_index_stats(self):
            return SimpleNamespace(namespaces={owner_path: {}, other_path: {}, my_path: {}})

        def list_paginated(self, namespace, limit):
            reads.append(namespace)
            return SimpleNamespace(ids=["v1"])

        def fetch(self, ids, namespace):
            return SimpleNamespace(vectors={"v1": {"metadata": {"topic": "same"}}})

    monkeypatch.setattr(topics, "_pinecone_index", Index)
    monkeypatch.setattr(topics, "PINECONE_API_KEY", "stub")
    monkeypatch.setattr(topics, "save_topics_to_cloud", lambda: True)
    assert topics.discover_topics_from_cloud() == ["same"]
    assert reads == [my_path]


def test_account_panel_guides_users_through_hosted_login(monkeypatch):
    calls = []
    monkeypatch.setattr(st, "login", lambda: calls.append("login"), raising=False)
    monkeypatch.setattr(st, "logout", lambda: calls.append("logout"), raising=False)
    monkeypatch.setattr(st, "user", _user(is_logged_in=False), raising=False)
    values = {"auth": AUTH, "LEGACY_GITHUB_USER_ID": "123456"}
    monkeypatch.setattr(access, "get_secret", values.get)
    monkeypatch.setattr(sidebar, "get_secret", values.get)
    app = AppTest.from_string(
        """
from services.access import bind_workspace, cloud_allowed
from ui.sidebar import _render_account
bind_workspace()
_render_account(cloud_allowed())
"""
    ).run()
    assert not app.exception
    assert app.button[0].label == "登录 / 注册"
    assert not app.text_input
    app.button[0].click().run()
    assert calls == ["login"]

    monkeypatch.setattr(st, "user", _user(sub="auth0|123456", email_verified=False))
    app.run()
    assert not app.exception
    assert "验证邮件" in app.warning[0].value and "临时工作区" in app.info[0].value

    monkeypatch.setattr(st, "user", _user())
    app.run()
    assert not app.exception
    assert "原文库" in app.success[0].value
    assert app.button[0].label == "退出登录"
    app.button[0].click().run()
    assert calls == ["login", "logout"]
