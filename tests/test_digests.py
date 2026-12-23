import json
import types

from services import digests


class _Index:
    def __init__(self):
        self.upserts = []

    def upsert(self, vectors, namespace):
        self.upserts.append((vectors, namespace))


def _result():
    return {
        "digest": "## 核心方法\n某方法 [P3]",
        "meta": {"title": "某论文"},
        "pages": [1, 3, 5],
        "chunk_count": 24,
        "signature": "sig123",
    }


def test_save_digest_to_cloud_writes_signature_and_text(fake_state, monkeypatch):
    idx = _Index()
    monkeypatch.setattr(digests, "get_workspace_id", lambda: "ws")
    monkeypatch.setattr(digests, "_pinecone_index", lambda: idx)
    monkeypatch.setattr(
        digests,
        "get_embeddings_model",
        lambda: types.SimpleNamespace(embed_query=lambda text: [0.1, 0.2]),
    )

    assert digests.save_digest_to_cloud("topic", "paper.pdf", _result()) is True

    vectors, namespace = idx.upserts[0]
    md = vectors[0]["metadata"]
    assert namespace.startswith("digests-")
    assert md["type"] == "paper_digest"
    assert md["topic"] == "topic"
    assert md["file"] == "paper.pdf"
    assert md["signature"] == "sig123"
    assert md["chunk_count"] == 24
    assert json.loads(md["pages"]) == [1, 3, 5]
    assert json.loads(md["meta"])["title"] == "某论文"


def test_load_digests_from_cloud_restores_session_cache(fake_state, monkeypatch):
    fake_state["paper_digests"] = {}
    monkeypatch.setattr(digests, "get_workspace_id", lambda: "ws")
    monkeypatch.setattr(digests, "_pinecone_index", lambda: _Index())
    monkeypatch.setattr(digests, "_list_namespace_ids", lambda idx, ns: ["v1", "v2"])
    monkeypatch.setattr(
        digests,
        "_fetch_vectors",
        lambda idx, ids, ns: {
            "v1": types.SimpleNamespace(
                metadata={
                    "type": "paper_digest",
                    "topic": "topic",
                    "file": "paper.pdf",
                    "signature": "sig123",
                    "digest": "摘要正文",
                    "meta": '{"title": "某论文"}',
                    "pages": "[1, 3]",
                    "chunk_count": "24",
                }
            ),
            "v2": types.SimpleNamespace(metadata={"type": "other"}),
        },
    )

    loaded = digests.load_digests_from_cloud()

    assert loaded == 1
    cached = fake_state["paper_digests"]["topic::paper.pdf"]
    assert cached["signature"] == "sig123"
    assert cached["digest"] == "摘要正文"
    assert cached["pages"] == [1, 3]
    assert cached["chunk_count"] == 24


def test_load_digests_does_not_override_fresher_session_result(fake_state, monkeypatch):
    fake_state["paper_digests"] = {
        "topic::paper.pdf": {"signature": "newer", "digest": "本会话新结果"}
    }
    monkeypatch.setattr(digests, "get_workspace_id", lambda: "ws")
    monkeypatch.setattr(digests, "_pinecone_index", lambda: _Index())
    monkeypatch.setattr(digests, "_list_namespace_ids", lambda idx, ns: ["v1"])
    monkeypatch.setattr(
        digests,
        "_fetch_vectors",
        lambda idx, ids, ns: {
            "v1": types.SimpleNamespace(
                metadata={
                    "type": "paper_digest",
                    "topic": "topic",
                    "file": "paper.pdf",
                    "signature": "older",
                }
            ),
        },
    )

    digests.load_digests_from_cloud()

    assert fake_state["paper_digests"]["topic::paper.pdf"]["signature"] == "newer"


def test_load_digests_keeps_same_filename_in_different_topics_separate(fake_state, monkeypatch):
    fake_state["paper_digests"] = {}
    monkeypatch.setattr(digests, "get_workspace_id", lambda: "ws")
    monkeypatch.setattr(digests, "_pinecone_index", lambda: _Index())
    monkeypatch.setattr(digests, "_list_namespace_ids", lambda idx, ns: ["v1", "v2"])
    monkeypatch.setattr(
        digests,
        "_fetch_vectors",
        lambda idx, ids, ns: {
            "v1": {
                "metadata": {"type": "paper_digest", "topic": "t1", "file": "p.pdf", "digest": "A"}
            },
            "v2": {
                "metadata": {"type": "paper_digest", "topic": "t2", "file": "p.pdf", "digest": "B"}
            },
        },
    )

    assert digests.load_digests_from_cloud() == 2
    assert fake_state["paper_digests"]["t1::p.pdf"]["digest"] == "A"
    assert fake_state["paper_digests"]["t2::p.pdf"]["digest"] == "B"


def test_delete_digests_for_topic_only_removes_that_topic(fake_state, monkeypatch):
    deleted = []

    class _DelIndex:
        def delete(self, ids, namespace):
            deleted.append((list(ids), namespace))

    vectors = {
        "d1": types.SimpleNamespace(metadata={"type": "paper_digest", "topic": "t1"}),
        "d2": types.SimpleNamespace(metadata={"type": "paper_digest", "topic": "t2"}),
    }
    monkeypatch.setattr(digests, "get_workspace_id", lambda: "ws")
    monkeypatch.setattr(digests, "_pinecone_index", lambda: _DelIndex())
    monkeypatch.setattr(digests, "_list_namespace_ids", lambda idx, ns: ["d1", "d2"])
    monkeypatch.setattr(digests, "_fetch_vectors", lambda idx, ids, ns: vectors)

    assert digests.delete_digests_for_topic("t1") is True
    ids, namespace = deleted[0]
    assert ids == ["d1"]
    assert namespace.startswith("digests-")


def test_save_digest_to_cloud_handles_failure(fake_state, monkeypatch):
    monkeypatch.setattr(digests, "get_workspace_id", lambda: "ws")
    monkeypatch.setattr(
        digests,
        "get_embeddings_model",
        lambda: types.SimpleNamespace(embed_query=lambda text: [0.1]),
    )

    def _boom():
        raise RuntimeError("offline")

    monkeypatch.setattr(digests, "_pinecone_index", _boom)
    assert digests.save_digest_to_cloud("topic", "paper.pdf", _result()) is False


def test_load_digests_skips_legacy_failed_fallback_entries(fake_state, monkeypatch):
    fake_state["paper_digests"] = {}
    monkeypatch.setattr(digests, "get_workspace_id", lambda: "ws")
    monkeypatch.setattr(digests, "_pinecone_index", lambda: _Index())
    monkeypatch.setattr(digests, "_list_namespace_ids", lambda idx, ns: ["bad"])
    monkeypatch.setattr(
        digests,
        "_fetch_vectors",
        lambda idx, ids, ns: {
            "bad": {
                "metadata": {
                    "type": "paper_digest",
                    "topic": "accept",
                    "file": "p.pdf",
                    "digest": "（摘要生成失败，以下为代表性原文摘录）\n[P1] ...",
                }
            }
        },
    )

    assert digests.load_digests_from_cloud() == 0
    assert fake_state["paper_digests"] == {}


def test_load_digests_from_cloud_handles_failure(fake_state, monkeypatch):
    fake_state["paper_digests"] = {}
    monkeypatch.setattr(digests, "get_workspace_id", lambda: "ws")

    def _boom():
        raise RuntimeError("offline")

    monkeypatch.setattr(digests, "_pinecone_index", _boom)
    assert digests.load_digests_from_cloud() == 0
    assert fake_state["paper_digests"] == {}
