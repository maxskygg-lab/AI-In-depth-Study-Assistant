import types

from langchain_core.documents import Document

from eval.run_qa_eval import evaluate_qa
from services.qa import QAResult


def _doc(text, paper="a.pdf", page=0):
    return Document(
        page_content=text, metadata={"source_paper": paper, "page": page, "chunk_index": 0}
    )


def _ev(sid, paper, page_1based, text="原文"):
    return types.SimpleNamespace(
        sid=sid,
        paper=paper,
        page=page_1based,
        text=text,
        label=f"[{sid} | {paper} (P{page_1based})]",
    )


def test_evaluate_qa_detects_leaks_and_abstention_without_llm():
    docs = [_doc("alpha", page=0), _doc("beta", page=1)]
    dataset = [
        {
            "id": "ok",
            "question": "结论是什么",
            "expected": [{"paper": "a.pdf", "pages": [1]}],
        },
        {
            "id": "bad-leak",
            "question": "另一个结论",
            "expected": [{"paper": "a.pdf", "pages": [2]}],
        },
        {"id": "neg", "question": "CRISPR 效率多少", "expected": [], "negative": True},
    ]

    def fake_run(question, **kwargs):
        if question == "结论是什么":
            return QAResult(
                answer="结论见 [S1]",
                raw_answer="结论见 [S1, S99]",
                evidence=[_ev("S1", "a.pdf", 1)],
                cited_evidence=[_ev("S1", "a.pdf", 1)],
                valid_citations=["S1"],
                invalid_citations_removed=["S99"],
            )
        if question == "另一个结论":
            # 模拟内核若失守导致泄漏，答案级评测必须能抓出来
            return QAResult(
                answer="另一个结论见 [S77]",
                raw_answer="另一个结论见 [S77]",
                evidence=[_ev("S1", "a.pdf", 1)],
                valid_citations=[],
            )
        return QAResult(
            answer="本次提供的原文证据中未见 CRISPR 相关内容，证据不足。",
            raw_answer="本次提供的原文证据中未见 CRISPR 相关内容，证据不足。",
            evidence=[],
        )

    out = evaluate_qa(dataset, docs, run_fn=fake_run, k=5)
    summary = out["summary"]

    assert (
        summary["invalid_citation_leak_rate"] == round(1 / 3, 6)
        or abs(summary["invalid_citation_leak_rate"] - 1 / 3) < 1e-9
    )
    assert summary["answers_with_invalid_leak"] == 1
    assert out["rows"][1]["leaked_sids"] == ["S77"]
    assert summary["negative_unsupported_marker_rate"] == 1.0
    assert summary["recall@5"] == 0.5  # 仅第一题检索证据命中 P1
