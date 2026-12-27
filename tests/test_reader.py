from types import SimpleNamespace

import pymupdf as fitz
import pytest
from langchain_core.documents import Document
from streamlit.testing.v1 import AppTest

from services import reader, pdf, qa


QUOTE = "Two weeks later, students completed a transfer test without assistance."


def example_pdf(rotated=False):
    with fitz.open() as doc:
        doc.new_page().insert_text((25, 60), "First page contains different information.")
        page = doc.new_page()
        page.insert_text(
            (25, 80),
            "Preparation. Two weeks\nlater, students completed a transfer test without assistance.",
        )
        if rotated:
            page.set_rotation(90)
        return doc.tobytes()


def sample_docs():
    return [
        Document(page_content=QUOTE, metadata={"topic": "test", "source_paper": "A", "page": 1})
    ]


@pytest.mark.parametrize("rotated", [False, True])
def test_page_coordinates_and_missing_match(rotated):
    raw = example_pdf(rotated)
    result = reader.render_page(raw, 2, QUOTE)
    assert result["image"] and len(result["marks"]) == 2 and result["hits"] == 1
    assert all(0 <= v <= 1 for box in result["marks"] for v in box)
    assert bool(result["lines"]) != rotated
    assert not reader.render_page(raw, 1, QUOTE)["marks"]
    assert not reader.render_page(raw, 2, "Two years later")["marks"]
    with pytest.raises(ValueError):
        reader.render_page(raw, 3)


def test_repeated_phrase_not_marked():
    with fitz.open() as doc:
        doc.new_page().insert_text((25, 60), "Multiple matches. Multiple matches.")
        result = reader.render_page(doc.tobytes(), 1, "Multiple matches.")
    assert result["hits"] == 2 and not result["marks"]


def test_selection_restores_pdf_word_boundary_and_rejects_unsupported_text():
    page = reader.render_page(example_pdf(), 2)["text"]
    recovered = reader.selected_text(QUOTE.replace("weeks later", "weekslater"), page)
    assert " ".join(recovered.split()) == QUOTE
    assert not reader.selected_text("A claim from another page", page)
    assert not reader.selected_text("z" * 1601, "z" * 1601)
    assert not reader.selected_text(123, page)


def test_fingerprint_and_legacy_same_page_checks():
    raw = example_pdf()
    docs = sample_docs()
    assert not reader.paper_pages(docs, "other", "A")
    assert not reader.paper_pages(docs, "test", "B")
    pages = reader.paper_pages(docs, "test", "A")
    assert reader.verify_original(raw, pages) is False
    with pytest.raises(ValueError):
        reader.verify_original(raw, {1: docs})
    docs[0].metadata["file_hash"] = reader.fingerprint(raw)
    assert reader.verify_original(raw, pages) is True
    with pytest.raises(ValueError):
        reader.verify_original(example_pdf(True), pages)
    with pytest.raises(ValueError):
        reader.page_count(b"invalid")


def test_bounded_session_files_and_cleanup(fake_state, monkeypatch):
    from services.context import drop_topic_chat_history

    monkeypatch.setattr(pdf, "MAX_ORIGINAL_BYTES", 4)
    pdf.retain_original("one", "A", b"123")
    assert pdf.retain_original("two", "A", b"456")
    assert list(fake_state.reader_originals) == [("two", "A")]
    assert not pdf.retain_original("one", "B", b"12345")
    fake_state.chat_history = []
    fake_state.reader_views = {"two": {}}
    fake_state.reader_selections = {("two", "A"): {}}
    drop_topic_chat_history("two")
    assert (
        not fake_state.reader_originals
        and not fake_state.reader_views
        and not fake_state.reader_selections
    )


def test_guest_upload_retains_pdf_and_never_opens_cloud(fake_state, monkeypatch, tmp_path):
    monkeypatch.setattr(pdf.st, "user", SimpleNamespace(is_logged_in=False))
    monkeypatch.setattr(pdf, "PINECONE_API_KEY", "unused")
    monkeypatch.setattr(pdf, "get_vectorstore", lambda *_: pytest.fail("cloud"))
    monkeypatch.setattr(pdf, "save_manifest_to_cloud", lambda *_: pytest.fail("upload"))
    monkeypatch.setattr(pdf, "load_pdf_documents", lambda *_: sample_docs())
    monkeypatch.setattr(pdf, "split_documents_with_stats", lambda docs: (docs, 0))
    fake_state.topics = {"test": {"files": [], "chunks": [], "db": None}}
    fake_state.chat_history = []
    path = tmp_path / "A.pdf"
    path.write_bytes(example_pdf())
    assert pdf.process_and_add_to_topic(str(path), "A", "", "test")
    assert fake_state.reader_originals["test", "A"] == path.read_bytes()
    assert fake_state.topics["test"]["db"] is None
    assert qa._default_retrieve("students", fake_state.topics["test"]["chunks"], None, {}, "t")
    assert pdf.remove_paper_from_topic("test", "A")
    assert not fake_state.reader_originals


def test_chat_jump_page_selection_to_note(monkeypatch):
    from ui import reader as viewer

    prompts = []

    class FakeLLM:
        def invoke(self, messages):
            prompts.append(messages[-1]["content"])
            return SimpleNamespace(content="译文测试")

    monkeypatch.setattr(viewer, "get_deepseek_llm", lambda key: FakeLLM())
    app = AppTest.from_string(
        """
import streamlit as st
from ui.read_tab import render_read_tab
st.session_state.active_topic="test"
st.session_state.setdefault("notes",[])
render_read_tab("test","")
"""
    )
    app.session_state["topics"] = {"test": {"files": ["A"], "chunks": sample_docs(), "db": None}}
    app.session_state["reader_originals"] = {("test", "A"): example_pdf()}
    app.session_state["read_scope_test"] = "A"
    app.session_state["chat_history"] = [
        dict(
            topic="test",
            scope="A",
            role="assistant",
            content="Answer [S1]",
            turn_id="abc",
            question="?",
            retrieval_queries=[],
            sources=[dict(paper="A", page=2, sid="S1", label="S1", snippet=QUOTE)],
        )
    ]
    app.run()

    def click(label):
        next(b for b in app.button if b.label == label).click().run()
        assert not app.exception and not app.error

    click("[S1] P2")
    assert (
        app.number_input[0].value == 2
        and app.session_state["reader_views"]["test"]["render"]["hits"] == 1
    )
    click("‹")
    assert app.number_input[0].value == 1
    click("回到引文页")
    app.text_area[0].set_value(QUOTE).run()
    click("翻译")
    assert [" ".join(t.split()) for t in prompts] == [QUOTE]
    click("存笔记")
    text = app.session_state["notes"][0]["content"]
    assert (
        "P2" in text and "译文测试" in text and QUOTE in " ".join(text.replace("\n> ", " ").split())
    )
