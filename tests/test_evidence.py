import ast
from pathlib import Path

from langchain_core.documents import Document

from services.evidence import EvidenceLedger, build_evidence_pool


def _doc(text, paper="a.pdf", page=0, chunk_index=0, origin=None):
    md = {"source_paper": paper, "page": page, "chunk_index": chunk_index}
    if origin:
        md["evidence_origin"] = origin
    return Document(page_content=text, metadata=md)


def test_qa_and_evidence_modules_never_import_streamlit():
    root = Path(__file__).resolve().parents[1] / "services"
    for name in ("qa.py", "evidence.py"):
        tree = ast.parse((root / name).read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                assert all(not alias.name.startswith("streamlit") for alias in node.names)
            elif isinstance(node, ast.ImportFrom):
                assert not (node.module or "").startswith("streamlit")


def test_evidence_pool_shared_with_context_wrapper():
    from services import context

    chunks = [_doc("p1 text", page=0), _doc("p2 text", page=1)]
    via_context = context.build_evidence_pool([_doc("hit", page=1)], [], chunks, max_pages=4)
    direct = build_evidence_pool([_doc("hit", page=1)], [], chunks, max_pages=4)
    assert [d.page_content for d in via_context] == [d.page_content for d in direct]


def test_ledger_assigns_stable_sids_and_formats_prompt():
    pages = [_doc("alpha", page=2), _doc("beta", page=9, origin="cited")]
    ledger = EvidenceLedger.from_pages(pages)

    prompt = ledger.format_for_prompt()

    assert len(ledger) == 2
    assert ledger.items[0].sid == "S1"
    assert ledger.items[1].page == 10  # 0 基 page=9 对应 1 基 P10
    assert "[S1 | a.pdf (P3)]" in prompt
    assert "beta" in prompt


def test_validate_citations_strips_unknown_sids_keeps_valid_and_plain_p_pages():
    ledger = EvidenceLedger.from_pages([_doc("alpha", page=0), _doc("beta", page=1)])
    raw = (
        "结论一见 [S1]，混合引用 [S1, S99] 与 [S2]，编造引用 [S88]。\n"
        "纯页码 [P5] 不属于 S 编号账本，保留原文。\n"
        "空括号残留（[S77]）应清理多余空格。"
    )

    out = ledger.validate_citations(raw)

    assert out["invalid_citations_removed"] == ["S99", "S88", "S77"]
    assert set(out["valid_citations"]) == {"S1", "S2"}
    assert "[S99]" not in out["text"] and "S99" not in out["text"]
    assert "S88" not in out["text"] and "S77" not in out["text"]
    assert "[S1, S2]" in out["text"] or ("[S1]" in out["text"] and "[S2]" in out["text"])
    assert "[P5]" in out["text"]
    assert "（）" not in out["text"]
    assert [item.sid for item in out["cited_items"]] == ["S1", "S2"]


def test_source_cards_come_from_ledger_objects_only():
    ledger = EvidenceLedger.from_pages([_doc("word " * 200, paper="paper.pdf", page=4)])
    cards = ledger.source_cards()

    assert cards[0]["label"] == "[S1 | paper.pdf (P5)]"
    assert len(cards[0]["snippet"]) <= 221
    assert cards[0]["page"] == 5
