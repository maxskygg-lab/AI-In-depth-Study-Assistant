import types

from services import pdf


class _Doc:
    def __init__(self, text):
        self.page_content = text
        self.metadata = {}


def test_has_extractable_text():
    assert not pdf.has_extractable_text([])
    assert not pdf.has_extractable_text([_Doc("   ")])
    assert pdf.has_extractable_text([_Doc("正文")])


def test_merge_fitz_fallback_replaces_short_pages():
    class _Page:
        def __init__(self, text, page):
            self.page_content = text
            self.metadata = {"page": page}

    pypdf_docs = [_Page("", 0), _Page("short", 1), _Page("full text " * 50, 2)]
    fitz_docs = [_Page("recovered page zero " * 20, 0), _Page("recovered page one " * 20, 1)]

    merged = pdf._merge_fitz_fallback(pypdf_docs, fitz_docs)

    assert "recovered page zero" in merged[0].page_content
    assert "recovered page one" in merged[1].page_content
    assert merged[2] is pypdf_docs[2]


def test_build_pdf_manifest_marks_empty_short_and_garbled_pages():
    docs = [_Doc("A" * 100), _Doc("   "), _Doc("bad\ufffd\ufffd" * 20), _Doc("short")]
    for page, doc in enumerate(docs):
        doc.metadata["page"] = page

    manifest = pdf.build_pdf_manifest("x.pdf", "x.pdf", docs, total_pages=5)

    assert manifest["total_pages"] == 5
    assert manifest["text_pages"] == [1, 3, 4]
    assert manifest["empty_pages"] == [2, 5]
    assert manifest["garbled_pages"] == [3]
    assert manifest["short_pages"] == [4]


def test_reconstruct_manifest_from_chunks():
    chunks = [_Doc("a"), _Doc("b")]
    chunks[0].metadata = {"page": 0, "source_paper": "paper"}
    chunks[1].metadata = {"page": 2, "source_paper": "paper"}

    manifest = pdf.reconstruct_manifest_from_chunks("paper", chunks)

    assert manifest["reconstructed"] is True
    assert manifest["text_pages"] == [1, 3]
    assert manifest["chunks"] == 2


def test_file_fingerprint_identical_for_same_content(tmp_path):
    first = tmp_path / "a.pdf"
    second = tmp_path / "renamed.pdf"
    first.write_bytes(b"%PDF-1.4 same bytes")
    second.write_bytes(b"%PDF-1.4 same bytes")

    assert pdf.file_fingerprint(str(first)) == pdf.file_fingerprint(str(second))
    assert len(pdf.file_fingerprint(str(first))) == 16


def test_find_existing_paper_matches_fingerprint_not_name():
    class _Chunk:
        def __init__(self, paper, file_hash):
            self.page_content = "text"
            self.metadata = {"source_paper": paper, "file_hash": file_hash}

    chunks = [_Chunk("old-name.pdf", "abc"), _Chunk("legacy.pdf", None)]

    assert pdf.find_existing_paper(chunks, "abc") == "old-name.pdf"
    assert pdf.find_existing_paper(chunks, "zzz") is None
    assert pdf.find_existing_paper(chunks, "") is None


def test_remove_paper_deletes_cloud_before_local(fake_state, monkeypatch):
    order = []

    class _DB:
        def delete(self, filter=None, **kwargs):
            order.append(("cloud", filter))
            raise RuntimeError("offline")

    t = {
        "files": ["p.pdf", "q.pdf"],
        "chunks": [types.SimpleNamespace(metadata={"source_paper": "p.pdf"})],
        "db": _DB(),
    }
    fake_state["topics"] = {"topic": t}
    monkeypatch.setattr(pdf, "st", types.SimpleNamespace(session_state=fake_state))

    assert pdf.remove_paper_from_topic("topic", "p.pdf") is False
    assert t["files"] == ["p.pdf", "q.pdf"]
    assert len(t["chunks"]) == 1

    t["db"] = types.SimpleNamespace(
        delete=lambda filter=None, **kwargs: order.append(("cloud", filter))
    )
    fake_state["paper_manifests"] = {
        "topic::p.pdf": {"total_pages": 3},
        "topic::q.pdf": {"total_pages": 2},
    }
    fake_state["paper_digests"] = {
        "topic::p.pdf": {"digest": "old"},
        "other::p.pdf": {"digest": "keep"},
    }
    cloud_deleted = []
    monkeypatch.setattr(
        pdf, "delete_manifest_for_paper", lambda topic, f: cloud_deleted.append(("m", topic, f))
    )
    monkeypatch.setattr(
        pdf, "delete_digest_for_paper", lambda topic, f: cloud_deleted.append(("d", topic, f))
    )

    assert pdf.remove_paper_from_topic("topic", "p.pdf") is True
    assert t["files"] == ["q.pdf"]
    assert t["chunks"] == []
    assert set(fake_state["paper_manifests"]) == {"topic::q.pdf"}
    assert set(fake_state["paper_digests"]) == {"other::p.pdf"}
    assert ("m", "topic", "p.pdf") in cloud_deleted
    assert ("d", "topic", "p.pdf") in cloud_deleted


def test_process_skips_pdf_already_ingested_under_another_name(fake_state, monkeypatch, tmp_path):
    fake_state["active_topic"] = "topic"
    t = {"files": ["original.pdf"], "chunks": [], "db": None}
    t["chunks"] = [
        types.SimpleNamespace(metadata={"source_paper": "original.pdf", "file_hash": "abc"})
    ]
    fake_state["topics"] = {"topic": t}
    infos = []
    fake_st = types.SimpleNamespace(session_state=fake_state, info=infos.append)
    monkeypatch.setattr(pdf, "st", fake_st)
    monkeypatch.setattr(pdf, "file_fingerprint", lambda path: "abc")
    monkeypatch.setattr(pdf, "load_pdf_documents", lambda *a, **k: [])

    path = tmp_path / "renamed.pdf"
    path.write_bytes(b"%PDF-1.4")

    assert pdf.process_and_add_to_topic(str(path), "renamed.pdf", "key") is True
    assert "内容相同" in infos[0]
    assert t["files"] == ["original.pdf"]
    assert len(t["chunks"]) == 1


def test_process_rejects_pdf_without_text(fake_state, monkeypatch, tmp_path):
    fake_state["active_topic"] = "topic"
    fake_state["topics"] = {"topic": {"files": [], "chunks": [], "db": None}}
    errors = []
    fake_st = types.SimpleNamespace(
        session_state=fake_state,
        error=lambda msg: errors.append(msg),
        warning=lambda msg: None,
        success=lambda msg: None,
        info=lambda msg: None,
    )
    monkeypatch.setattr(pdf, "st", fake_st)
    monkeypatch.setattr(pdf, "PINECONE_API_KEY", "key")
    monkeypatch.setattr(pdf, "load_pdf_documents", lambda *a, **k: [])
    monkeypatch.setattr(pdf, "split_documents_with_stats", lambda docs: ([], 0))
    monkeypatch.setattr(
        pdf,
        "build_pdf_manifest",
        lambda *a, **k: {
            "total_pages": 0,
            "text_pages": [],
            "empty_pages": [],
            "short_pages": [],
            "garbled_pages": [],
            "chunks": 0,
            "dropped_chunks": 0,
            "chars": 0,
        },
    )
    empty_pdf = tmp_path / "empty.pdf"
    empty_pdf.write_bytes(b"%PDF-1.4")

    assert (
        pdf.process_and_add_to_topic(str(empty_pdf), "empty.pdf", "key", topic_name="topic")
        is False
    )
    assert len(errors) == 1
    assert "未能提取到任何文字" in errors[0]
    assert fake_state["topics"]["topic"]["files"] == []
