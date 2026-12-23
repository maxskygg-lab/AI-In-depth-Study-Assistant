import types

from eval import metrics


def _doc(paper, page):
    return types.SimpleNamespace(
        page_content="text", metadata={"source_paper": paper, "page": page}
    )


def test_doc_key_converts_zero_based_page():
    assert metrics.doc_key(_doc("p.pdf", 0)) == ("p.pdf", 1)
    assert metrics.doc_key(_doc("p.pdf", 4)) == ("p.pdf", 5)


def test_page_recall_counts_expected_pages():
    expected = metrics.expected_keys([{"paper": "p.pdf", "pages": [1, 3]}])
    docs = [_doc("p.pdf", 0), _doc("p.pdf", 1), _doc("p.pdf", 2)]

    assert metrics.page_recall(docs, expected) == 1.0
    assert metrics.page_recall(docs[:1], expected) == 0.5
    assert metrics.page_recall(docs, set()) is None


def test_mrr_uses_first_hit_rank():
    docs = [_doc("p.pdf", 9), _doc("p.pdf", 1)]
    expected = {("p.pdf", 2)}

    assert metrics.mrr(docs, expected) == 0.5
    assert metrics.mrr([_doc("q.pdf", 1)], expected) == 0.0


def test_citation_hit_requires_matching_paper_and_page():
    expected = {("p.pdf", 3)}

    assert metrics.citation_hit([_doc("p.pdf", 2)], expected) is True
    assert metrics.citation_hit([_doc("q.pdf", 2)], expected) is False


def test_evaluate_retrieved_strict_k_and_any_vs_full_hit():
    expected = metrics.expected_keys([{"paper": "p.pdf", "pages": [1, 8]}])
    retrieved = [_doc("p.pdf", i - 1) for i in range(1, 8)] + [_doc("p.pdf", 0), _doc("p.pdf", 7)]

    row = metrics.evaluate_retrieved(retrieved, retrieved, expected, k=5)

    # 前 5 条只命中第 1 页，第 8 页在第 9 条才出现，严格 Recall@5 只能算一半
    assert row["recall_at_k"] == 0.5
    assert row["any_page_hit"] is True
    assert row["full_page_hit"] is True
    assert row["citation_hit"] is row["any_page_hit"]

    pool_only = [_doc("p.pdf", 0), _doc("p.pdf", 9)]
    row2 = metrics.evaluate_retrieved([], pool_only, expected, k=5)
    assert row2["recall_at_k"] == 0.0
    assert row2["any_page_hit"] is True
    assert row2["full_page_hit"] is False

    neg = metrics.evaluate_retrieved(retrieved, pool_only, set(), negative=True)
    assert neg["negative"] is True
    assert neg["recall_at_k"] is None


def test_summarize_rows_separates_cross_single_and_negative():
    rows = [
        {
            "negative": False,
            "recall_at_k": 1.0,
            "mrr": 1.0,
            "page_recall": 1.0,
            "any_page_hit": True,
            "full_page_hit": True,
            "citation_hit": True,
            "paper_coverage": 1.0,
            "expected_papers": 1,
        },
        {
            "negative": False,
            "recall_at_k": 0.5,
            "mrr": 0.5,
            "page_recall": 0.5,
            "any_page_hit": True,
            "full_page_hit": False,
            "citation_hit": True,
            "paper_coverage": 0.5,
            "expected_papers": 2,
        },
        {
            "negative": True,
            "recall_at_k": None,
            "mrr": None,
            "page_recall": None,
            "any_page_hit": None,
            "full_page_hit": None,
            "citation_hit": None,
            "paper_coverage": None,
            "expected_papers": 0,
        },
    ]

    summary = metrics.summarize_rows(rows, k=5)

    assert summary["questions"] == 2
    assert summary["negative_questions"] == 1
    assert summary["recall@5"] == 0.75
    assert summary["cross_questions"] == 1
    assert summary["cross_recall_at_k"] == 0.5
    assert summary["cross_paper_coverage_at_k"] == 0.5
    assert summary["single_recall_at_k"] == 1.0
    assert summary["full_page_hit"] == 0.5
