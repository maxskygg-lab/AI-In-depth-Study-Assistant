import json
from datetime import datetime
from types import SimpleNamespace

import pytest

from services import notes, pdf, project, search
from services.bibliography import bibtex, paper_record


def model_response(plans):
    return SimpleNamespace(invoke=lambda _: SimpleNamespace(content=json.dumps({"plans": plans})))


def _record(version=1):
    return paper_record(
        SimpleNamespace(
            entry_id=f"https://arxiv.org/abs/cond-mat/0001234v{version}",
            authors=[SimpleNamespace(name="First Author")],
            title="Example study",
            published=datetime(2000, 1, 1),
            summary="Study abstract",
        )
    )


def test_project_plan_validation_and_roundtrip():
    plans = [dict(project.EXAMPLE, question=f"问题{i}") for i in range(3)]
    result = project.propose_plans(model_response(plans), "想法", "三个月")
    assert result == plans
    note = project.plan_note("t", result[1])
    recovered = notes._metadata_to_note(notes._note_to_metadata(note))
    assert recovered == note
    assert "programming hints learning" in recovered["content"]
    for invalid in ([], [plans[1]] * 3, plans[:2] + [{}], plans[:2] + [dict(plans[2], risk=None)]):
        with pytest.raises(ValueError):
            project.propose_plans(model_response(invalid), "a", "b")


def test_screening_versions_reasons_isolation_and_exports():
    record = _record()
    first = project.screening_note("topic", record, "待精读", "", "all:survey")
    revised = project.screening_note(
        "topic", _record(2), "纳入", "=formula", "all:programming", first
    )
    assert first["id"] == revised["id"]
    assert first["project"]["first_seen"] == revised["project"]["first_seen"]
    with pytest.raises(ValueError):
        project.screening_note("topic", record, "排除", " ", "all:survey")
    with pytest.raises(ValueError):
        project.screening_note("other", record, "待精读", "", "all:survey", first)
    recovered = notes._metadata_to_note(notes._note_to_metadata(revised))
    foreign = project.plan_note("other", dict(project.EXAMPLE, question="private"))
    plan, screens, findings = project.project_state([foreign, first, recovered], "topic")
    assert not plan and not findings
    assert list(screens) == ["cond-mat/0001234"]
    assert "0001234v2" in bibtex([recovered["project"]])
    assert "'=formula" in project.screening_csv(screens).decode("utf-8-sig")
    brief = project.meeting_brief("topic", plan, screens, [{"content": "[S1] P8"}], "如何选样？")
    assert "private" not in brief and "如何选样？" in brief and "[S1] P8" in brief


def test_pending_decision_beats_stale_cloud_copy(fake_state, monkeypatch):
    old = project.screening_note("topic", _record(), "待精读", "", "a")
    new = project.screening_note("topic", _record(), "排除", "无对照", "a", old)
    fake_state.update(notes=[new], notes_unsynced=[old])
    monkeypatch.setattr(notes, "get_embeddings_model", lambda: None)
    assert not notes.save_note_to_cloud(new)
    assert fake_state.notes_unsynced == [new]
    monkeypatch.setattr(notes, "load_notes_from_cloud", lambda: [old])
    notes.sync_notes_from_cloud()
    assert fake_state.notes == [new]


def test_search_preserves_boolean_clauses_and_qualifies_all_categories():
    assert search.build_query("code hints") == "all:code AND all:hints"
    query = search.build_query("ti:feedback OR abs:hint", "(physics.* OR hep-th)", "CHI，ICML")
    assert query.startswith("(ti:feedback OR abs:hint) AND (cat:physics.* OR cat:hep-th)")
    assert 'jr:"CHI" OR co:"CHI" OR jr:"ICML"' in query
    items = [{"citations": 5}, {"citations": 10}]
    search.rank_results(items, "引用量", 1)
    assert items[0]["citations"] == 10


def test_pdf_download_preserves_full_version_and_cleans_tempfile(monkeypatch):
    from pathlib import Path

    urls, paths = [], []

    def fetch(url, **kwargs):
        urls.append(url)
        return SimpleNamespace(
            headers={"Content-Type": "application/pdf"},
            content=b"pdf",
            raise_for_status=lambda: None,
        )

    monkeypatch.setattr(pdf.requests, "get", fetch)
    monkeypatch.setattr(
        pdf, "process_and_add_to_topic", lambda path, *a, **k: paths.append(Path(path))
    )
    pdf.add_arxiv_paper(_record()["url"], "test", "")
    assert urls == ["https://arxiv.org/pdf/cond-mat/0001234v1.pdf"]
    assert len(paths) == 1 and not paths[0].exists()
