import numpy as np

from services import retrieval


def test_rrf_prefers_document_hit_by_both_rankers():
    fused = retrieval.rrf_fuse(["a", "b"], ["b", "c"])

    assert fused[0] == "b"
    assert set(fused) == {"a", "b", "c"}


def test_rrf_respects_limit():
    bm25 = [f"b{i}" for i in range(20)]
    dense = [f"d{i}" for i in range(20)]

    assert len(retrieval.rrf_fuse(bm25, dense, limit=5)) == 5


class _Doc:
    def __init__(self, text, paper, page=0, chunk_index=0):
        self.page_content = text
        self.metadata = {
            "source_paper": paper,
            "page": page,
            "chunk_index": chunk_index,
        }


def test_hybrid_retrieve_covers_multiple_papers(monkeypatch):
    docs = [_Doc(f"d{i}", f"paper{i // 2}") for i in range(6)]

    class _BM25:
        def get_scores(self, tokens):
            return np.array([6.0, 5.0, 4.0, 3.0, 2.0, 1.0])

    class _DB:
        def similarity_search(self, query, **kwargs):
            return docs

    class _CrossEncoder:
        def predict(self, pairs):
            return np.array([5.0, 4.0, 3.0, 2.0, 1.0, 0.0])

    monkeypatch.setattr(retrieval, "get_bm25", lambda *a, **k: _BM25())
    monkeypatch.setattr(retrieval, "get_cross_encoder", lambda: _CrossEncoder())

    result = retrieval.hybrid_retrieve("query", docs, _DB(), {"k": 15}, "cache", cross_paper=True)

    sources = {d.metadata["source_paper"] for d in result}
    assert len(result) == 6
    assert sources == {"paper0", "paper1", "paper2"}


def test_tokenize_splits_english_words_and_chinese_bigrams():
    tokens = retrieval.tokenize("The Transformer uses self-attention 自注意力机制。")

    assert "transformer" in tokens
    assert "attention" in tokens
    assert "the" not in tokens
    assert "自注" in tokens
    assert "注意" in tokens
    assert retrieval.tokenize("   ") == []


def test_get_bm25_indexes_word_tokens_not_characters(fake_state):
    docs = [
        _Doc("robot learning for classroom teaching", "a"),
        _Doc("telescope optics mirror", "a"),
        _Doc("galaxy nebula spectrum", "a"),
        _Doc("microscope cell biology", "a"),
        _Doc("geology mineral rock", "a"),
    ]

    bm25 = retrieval.get_bm25(docs, "cache")

    # 真实 rank_bm25：英文词命中应给含关键词的切片正分，无关切片得 0
    scores = bm25.get_scores(retrieval.tokenize("classroom robot"))
    assert scores[0] > 0
    assert scores[1] == 0
    assert fake_state["_bm25_cache"]["cache"][1] is retrieval.get_bm25(docs, "cache")


def test_hybrid_retrieve_round_robin_ignores_filename_order_and_respects_k(monkeypatch):
    # 故意让 a_ 论文拿最高 Cross-Encoder 分，z_ 论文分最低且文件名排在最后
    papers = ["z_last.pdf", "m_mid.pdf", "a_first.pdf"]
    docs = [_Doc(f"{p} chunk {j}", p, page=j, chunk_index=j) for p in papers for j in range(4)]
    score_map = {
        "z_last.pdf chunk 0": 9.0,
        "m_mid.pdf chunk 0": 8.0,
        "a_first.pdf chunk 0": 7.0,
    }

    class _BM25:
        def get_scores(self, tokens):
            return np.zeros(len(docs))

    class _DB:
        def similarity_search(self, query, **kwargs):
            assert kwargs["k"] >= 50
            return docs

    class _CrossEncoder:
        def predict(self, pairs):
            scores = []
            for _q, text in pairs:
                src = text.rsplit(" chunk ", 1)[0]
                idx = int(text.rsplit(" ", 1)[1])
                scores.append(score_map.get(text, 6.0 - idx * 0.5 - papers.index(src) * 0.01))
            return np.array(scores)

    monkeypatch.setattr(retrieval, "get_bm25", lambda *a, **k: _BM25())
    monkeypatch.setattr(retrieval, "get_cross_encoder", lambda: _CrossEncoder())

    result = retrieval.hybrid_retrieve(
        "query", docs, _DB(), {"k": 3, "fetch_k": 50}, "rr", cross_paper=True
    )

    assert len(result) == 3
    assert [d.metadata["source_paper"] for d in result] == [
        "z_last.pdf",
        "m_mid.pdf",
        "a_first.pdf",
    ]


def test_hybrid_retrieve_single_paper_respects_requested_k(monkeypatch):
    docs = [_Doc(f"d{i}", "p.pdf", page=i, chunk_index=i) for i in range(20)]

    class _BM25:
        def get_scores(self, tokens):
            return np.arange(len(docs), dtype=float)

    class _DB:
        def similarity_search(self, query, **kwargs):
            return docs

    class _CrossEncoder:
        def predict(self, pairs):
            return np.arange(len(pairs), dtype=float)

    monkeypatch.setattr(retrieval, "get_bm25", lambda *a, **k: _BM25())
    monkeypatch.setattr(retrieval, "get_cross_encoder", lambda: _CrossEncoder())

    result = retrieval.hybrid_retrieve("q", docs, _DB(), {"k": 7}, "single", cross_paper=False)

    assert len(result) == 7


def test_select_representative_chunks_spreads_pages_and_skips_references():
    docs = [
        _Doc(
            f"page {i} introduces method and reports results and conclusion",
            "paper",
            page=i,
            chunk_index=i,
        )
        for i in range(30)
    ]
    docs[29] = _Doc(
        "References\n[1] A. Author. 2020.\n[2] B. Author. 2021.\n[3] C. Author. 2022.",
        "paper",
        page=29,
        chunk_index=29,
    )

    selected = retrieval.select_representative_chunks(docs, max_chunks=8)
    pages = [d.metadata["page"] for d in selected]

    assert len(selected) == 8
    assert 0 in pages
    assert 29 not in pages
    assert max(pages) >= 20
    assert len(set(pages)) >= 5


def test_select_representative_chunks_returns_all_when_small():
    docs = [_Doc(f"text {i}", "paper", page=i, chunk_index=i) for i in range(3)]

    assert len(retrieval.select_representative_chunks(docs, max_chunks=8)) == 3
