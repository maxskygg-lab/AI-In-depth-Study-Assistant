from datetime import datetime
from types import SimpleNamespace

from services import bibliography, context, notes
from services.evidence import EvidenceItem, EvidenceLedger


def test_reference_export_preserves_arxiv_categories_versions_and_author_boundaries():
    paper = SimpleNamespace(
        entry_id="https://arxiv.org/abs/cond-mat/0001234v2",
        title="AI & ML\n100%_Test",
        authors=[SimpleNamespace(name="A. First"), SimpleNamespace(name="王明")],
        published=datetime(2001, 1, 1),
        summary="First line\nAU  - should not become an author",
        doi="https://doi.org/10.1234/xyz",
    )
    items = [{"obj": paper}, {"obj": paper}]
    bib = bibliography.bibtex(items)
    assert bib.count("@misc") == 1
    assert r"AI \& ML 100\%\_Test" in bib and "A. First and 王明" in bib
    assert "eprint = {cond-mat/0001234v2}" in bib
    assert "doi = {10.1234/xyz}" in bib
    ris = bibliography.ris(items)
    assert ris.count("\r\nAU  - ") == 2 and "PY  - 2001" in ris
    assert ris.count("ER  - ") == 1
    paper.doi = None
    assert "DO  -" not in bibliography.ris(items)
    assert "doi =" not in bibliography.bibtex(items)


def test_question_answer_note_keeps_lookup_after_cloud_round_trip():
    ledger = EvidenceLedger([EvidenceItem("S1", "A.pdf", 15, "First sentence.")])
    note = {
        "id": "n1",
        "content": notes.answer_note_content("回答 [S1]", ledger.source_cards(), ["search terms"]),
        "topic": "t",
        "ts": "2026-01-01",
        "question": "问题",
        "tags": ["方法"],
    }
    reloaded = notes._metadata_to_note(notes._note_to_metadata(note))
    text = notes.notes_markdown([reloaded])
    for term in ("A.pdf", "P15", "回答 [S1]", "search terms", "First sentence.", "问题", "#方法"):
        assert term in text


def test_citation_ledger_ignores_unbracketed_source_and_model_names():
    ledger = EvidenceLedger([EvidenceItem("S1", "A.pdf", 15, "First sentence.")])
    result = ledger.validate_citations("S1 为实验条件，[MS1] 为模型名称。")
    assert result["cited_items"] == [] and "[MS1]" in result["text"]


def test_scope_history_isolation_and_topic_cleanup(fake_state):
    messages = [
        {"role": "assistant", "content": "A [S1, S2]", "scope": "a.pdf", "topic": "t"},
        {"role": "user", "content": "B", "scope": "b.pdf", "topic": "t"},
    ]
    assert context.chat_history_for_llm(messages, "t", "a.pdf") == [
        {"role": "assistant", "content": "A "}
    ]
    assert "S1" in messages[0]["content"]
    fake_state.update(chat_history=messages, review_reports={"t": {}})
    context.drop_topic_chat_history("t")
    assert not fake_state.review_reports and not fake_state.chat_history


def test_deleted_unsynced_notes_do_not_get_uploaded_again(fake_state, monkeypatch):
    fake_state.notes_unsynced = [{"id": "1"}, {"id": "2"}]
    monkeypatch.setattr(notes, "_notes_namespace", lambda: "test")
    monkeypatch.setattr(
        notes, "_pinecone_index", lambda: SimpleNamespace(delete=lambda **kwargs: None)
    )
    monkeypatch.setattr(notes, "_list_namespace_ids", lambda *args: [])
    assert notes.delete_notes_in_cloud(["2"])
    assert fake_state.notes_unsynced == [{"id": "1"}]
    assert notes.clear_notes_in_cloud()
    assert not fake_state.notes_unsynced
