from types import SimpleNamespace

import pytest
import streamlit as st

from services import access, digests, manifests, notes, topics, vectorstore
from services.llm import model_error


def _login(monkeypatch, email, **kwargs):
    claims = dict(email=email, email_verified=True, is_logged_in=True)
    claims.update(kwargs)
    monkeypatch.setattr(st, "user", SimpleNamespace(**claims))


@pytest.mark.parametrize(
    "claims",
    [
        {"is_logged_in": False},
        {"email_verified": False},
        {"email_verified": "false"},
        {"exp": 1},
        {"exp": "bad"},
    ],
)
def test_anonymous_session_cannot_touch_cloud(fake_state, monkeypatch, claims):
    _login(monkeypatch, "user@example.org", **claims)
    monkeypatch.setattr(
        st, "secrets", {"WORKSPACE_ID": "same", "LEGACY_WORKSPACE_OWNER": "user@example.org"}
    )

    def blocked(*args, **kwargs):
        pytest.fail("Guest touched persistence backend")

    for module in (vectorstore, topics, notes, digests, manifests):
        monkeypatch.setattr(module, "_pinecone_index", blocked)
        if hasattr(module, "PINECONE_API_KEY"):
            monkeypatch.setattr(module, "PINECONE_API_KEY", "configured")
    access.bind_workspace()
    assert not access.cloud_allowed()
    assert not access.legacy_owner()
    assert not topics.load_topics_from_cloud()
    assert not topics.save_topics_to_cloud()
    assert not topics.discover_topics_from_cloud()
    assert not notes.load_notes_from_cloud()
    assert not notes.save_note_to_cloud({"id": "a"})
    assert notes.delete_notes_in_cloud(["a"])
    assert not manifests.save_manifest_to_cloud("a", "b", {})
    assert not digests.save_digest_to_cloud("a", "b", {})
    assert not vectorstore.migrate_legacy_namespaces("a")
    assert vectorstore.delete_topic_vectors("a")
    with pytest.raises(PermissionError):
        vectorstore.get_vectorstore("test")


def test_identity_switch_forgets_private_state(fake_state, monkeypatch):
    class Reset(Exception):
        pass

    def restart():
        raise Reset

    monkeypatch.setattr(st, "rerun", restart)
    monkeypatch.setattr(st, "secrets", {"LEGACY_WORKSPACE_OWNER": "alice@example.org"})
    _login(monkeypatch, "alice@example.org")
    access.bind_workspace()
    assert access.legacy_owner() and access.get_workspace_id() == "default"

    def spaces():
        return (
            vectorstore.make_namespace("same"),
            topics._topics_namespace(),
            notes._notes_namespace(),
            manifests._manifests_namespace(),
            digests._digests_namespace(),
        )

    old = spaces()
    fake_state.update(
        topics={"same": {}},
        reader_originals={("same", "file"): b"secret"},
        notes=[{"id": "n"}],
        chat_history=["private"],
        notes_unsynced=["draft"],
    )
    _login(monkeypatch, "bob@example.org")
    assert not access.cloud_allowed()
    with pytest.raises(Reset):
        access.bind_workspace()
    assert access.cloud_allowed() and not access.legacy_owner()
    assert not set(fake_state).intersection(
        ("reader_originals", "notes", "chat_history", "topics", "notes_unsynced")
    )
    assert all(a != b for a, b in zip(old, spaces()))
    fake_state.notes = ["bob"]
    _login(monkeypatch, "bob@example.org", is_logged_in=False)
    with pytest.raises(Reset):
        access.bind_workspace()
    assert not access.cloud_allowed() and "notes" not in fake_state


def test_unbound_old_session_reset_on_upgrade(fake_state, monkeypatch):
    fake_state.topics = {"legacy": {}}
    monkeypatch.setattr(st, "rerun", lambda: None)
    _login(monkeypatch, "", is_logged_in=False)
    access.bind_workspace()
    assert "topics" not in fake_state and not access.cloud_allowed()
    assert fake_state["_bound_workspace"] == (access.get_workspace_id(), "guest")


def test_model_error_hides_failure_payload():
    exc = RuntimeError("private text")
    exc.status_code = 401
    message = model_error(exc, "fallback")
    assert "401" in message and "private" not in message
    assert model_error(ValueError("private text"), "fallback") == "fallback"
