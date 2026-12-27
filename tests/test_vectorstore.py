import types

from services import access, vectorstore


def test_namespace_stable_and_topic_scoped(fake_state):
    ns_a1 = vectorstore.make_namespace("topic-a")
    ns_a2 = vectorstore.make_namespace("topic-a")
    ns_b = vectorstore.make_namespace("topic-b")

    assert ns_a1 == ns_a2
    assert ns_a1 != ns_b
    assert len(ns_a1) == 40
    assert fake_state["wm_workspace_id"] != "default"


def test_guest_workspace_is_temporary_and_never_shared(fake_state, monkeypatch):
    monkeypatch.setattr(vectorstore.st, "user", None)
    monkeypatch.setattr(vectorstore.st, "experimental_user", None, raising=False)
    first = vectorstore.make_namespace("t")
    assert not access.cloud_allowed()
    fake_state.clear()
    assert first != vectorstore.make_namespace("t")


def test_workspace_secret_does_not_override_login_email_isolation(fake_state, monkeypatch):
    fake_state_secret = {"WORKSPACE_ID": "shared-workspace"}
    monkeypatch.setattr(vectorstore.st, "secrets", fake_state_secret)
    monkeypatch.setattr(
        vectorstore.st,
        "user",
        types.SimpleNamespace(is_logged_in=True, email_verified=True, email="alice@example.com"),
        raising=False,
    )
    monkeypatch.setattr(vectorstore.st, "experimental_user", None, raising=False)

    wid_alice = vectorstore.get_workspace_id()
    ns_alice = vectorstore.make_namespace("t")
    assert access.cloud_allowed()

    monkeypatch.setattr(
        vectorstore.st,
        "user",
        types.SimpleNamespace(is_logged_in=True, email_verified=True, email="bob@example.com"),
        raising=False,
    )
    wid_bob = vectorstore.get_workspace_id()
    ns_bob = vectorstore.make_namespace("t")

    assert wid_alice != wid_bob
    assert ns_alice != ns_bob
    assert access.cloud_allowed()


def test_delete_topic_vectors_clears_only_topic_namespace(fake_state, monkeypatch):
    deleted = []

    class _Index:
        def delete(self, delete_all=None, namespace=None, **kwargs):
            deleted.append((delete_all, namespace))

    monkeypatch.setattr(vectorstore, "PINECONE_API_KEY", "key")
    monkeypatch.setattr(vectorstore, "_pinecone_index", lambda: _Index())

    assert vectorstore.delete_topic_vectors("topic-a") is True
    assert vectorstore.delete_topic_vectors("topic-b") is True

    assert [d[0] for d in deleted] == [True, True]
    assert deleted[0][1] == vectorstore.make_namespace("topic-a")
    assert deleted[1][1] != deleted[0][1]


def test_delete_topic_vectors_reports_failure(fake_state, monkeypatch):
    def _boom():
        raise RuntimeError("offline")

    monkeypatch.setattr(vectorstore, "PINECONE_API_KEY", "key")
    monkeypatch.setattr(vectorstore, "_pinecone_index", _boom)

    assert vectorstore.delete_topic_vectors("topic-a") is False


class _FakeIndex:
    def __init__(self):
        self.calls = []

    def fetch(self, ids, namespace):
        self.calls.append(list(ids))

        class _Resp:
            vectors = {vid: {"id": vid} for vid in ids}

        return _Resp()


def test_fetch_vectors_batches_all_ids_without_loss():
    ids = [f"{i:04d}-" + "x" * 20 for i in range(2500)]
    idx = _FakeIndex()

    got = vectorstore._fetch_vectors(idx, ids, "ns", max_url_chars=3000)

    assert len(got) == 2500
    assert set(got) == set(ids)
    assert len(idx.calls) > 1
    assert sum(len(call) for call in idx.calls) == 2500
    for call in idx.calls:
        assert sum(len(vid) + 5 for vid in call) <= 3000
    all_ids = [vid for call in idx.calls for vid in call]
    assert len(all_ids) == len(set(all_ids)) == 2500
