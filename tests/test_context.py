import types

from services import context


class _Chunk:
    def __init__(self, text, page=0, chunk_index=None, paper="paper"):
        self.page_content = text
        self.metadata = {"page": page, "source_paper": paper}
        if chunk_index is not None:
            self.metadata["chunk_index"] = chunk_index


def test_filter_chat_history_keeps_only_current_topic():
    messages = [
        {"role": "user", "content": "旧消息（没有 topic 字段）"},
        {"role": "user", "content": "a1", "topic": "a"},
        {"role": "assistant", "content": "a2", "topic": "a"},
        {"role": "user", "content": "b1", "topic": "b"},
    ]

    assert context.filter_chat_history(messages, "b") == [messages[3]]
    assert context.filter_chat_history(messages, "a") == messages[:3]


def test_chat_history_for_llm_limits_roles_and_turns():
    messages = [
        {"role": "system_notice", "content": "已入库", "topic": "t"},
        {"role": "user", "content": "u1", "topic": "t"},
        {"role": "assistant", "content": "a1", "topic": "t"},
        {"role": "user", "content": "b1", "topic": "other"},
    ]
    history = context.chat_history_for_llm(messages * 7, "t")

    assert {m["role"] for m in history} == {"user", "assistant"}
    assert len(history) == context.CHAT_HISTORY_MESSAGES
    assert history[-1]["content"] == "a1"


def test_drop_topic_chat_history(fake_state):
    fake_state["chat_history"] = [
        {"role": "user", "content": "a1", "topic": "a"},
        {"role": "user", "content": "b1", "topic": "b"},
    ]

    context.drop_topic_chat_history("b")

    assert [m["content"] for m in fake_state["chat_history"]] == ["a1"]


def test_strip_overlap_removes_duplicate_boundary():
    previous = "A" * 200
    current = "A" * 120 + "B" * 80

    assert context.strip_overlap(previous, current) == "B" * 80


def test_build_digest_prompt_contains_meta_and_pages():
    chunks = [
        _Chunk("first part " * 10, page=0, chunk_index=0),
        _Chunk("second part " * 10, page=1, chunk_index=1),
    ]
    meta = {"title": "Test Paper", "authors": "Alice, Bob", "year": "2024", "venue": "ICML"}

    prompt = context.build_digest_prompt("test.pdf", chunks, meta)

    assert "Test Paper" in prompt
    assert "Alice, Bob" in prompt
    assert "[P1 | 片段1]" in prompt
    assert "[P2 | 片段2]" in prompt
    assert "资料未覆盖" in prompt


def test_extract_cited_pages_prefers_key_evidence():
    digest = (
        "## 主要结果\n核心指标见 P30 和 P65。\n"
        "## 关键证据（3-5 条）\n"
        "- [P12] 结果一\n"
        "- [P43] 结果二\n"
    )

    pages = context.extract_cited_pages(digest, limit=4)

    assert pages[:2] == [12, 43]
    assert 30 in pages


def test_collect_cited_chunks_returns_cited_pages():
    chunks = [
        _Chunk("page one", page=0, chunk_index=0),
        _Chunk("page two a", page=1, chunk_index=0),
        _Chunk("page two b", page=1, chunk_index=1),
        _Chunk("page three", page=2, chunk_index=0),
    ]
    digest = "## 关键证据\n[P2] 证据一\n[P3] 证据二"

    cited = context.collect_cited_chunks("paper", chunks, digest, max_chunks=2)

    assert [c.metadata["page"] for c in cited] == [1, 2]
    assert len(cited) == 2


def test_collect_cited_chunks_prefers_lexical_match():
    chunks = [
        _Chunk("无关内容，只讨论背景", page=0, chunk_index=0),
        _Chunk("GPT-4 在 GSM-8K 上达到 87.1%", page=0, chunk_index=1),
    ]
    digest = "## 关键证据\n[P1] GSM-8K 达到 87.1%"

    cited = context.collect_cited_chunks("paper", chunks, digest, max_chunks=1)

    assert "GSM-8K" in cited[0].page_content


def test_cited_page_coverage_reports_missing_pages():
    chunks = [_Chunk("page one", page=0), _Chunk("page two", page=1)]
    digest = "## 关键证据\n[P1] 证据一\n[P9] 证据二"

    total, matched, missing = context.cited_page_coverage(chunks, digest)

    assert total == 2
    assert matched == 1
    assert missing == [9]


def test_is_completeness_question():
    assert context.is_completeness_question("资料完整吗")
    assert context.is_completeness_question("这些论文的资料齐全吗")
    assert not context.is_completeness_question("GPT-4 在 GSM-8K 上的成绩是多少")


def test_expand_to_pages_merges_same_page_and_dedupes():
    chunks = [
        _Chunk("page one part a", page=0, chunk_index=0),
        _Chunk("page one part b", page=0, chunk_index=1),
        _Chunk("page two", page=1, chunk_index=0),
    ]
    docs = [
        _Chunk("hit page one", page=0),
        _Chunk("hit page two", page=1),
        _Chunk("hit page one again", page=0),
    ]

    pages = context.expand_to_pages(docs, chunks, max_pages=5)

    assert len(pages) == 2
    assert pages[0].metadata["page"] == 0
    assert pages[0].metadata["parent"] is True
    assert "page one part a" in pages[0].page_content
    assert "page one part b" in pages[0].page_content
    assert pages[1].page_content == "page two"


def test_expand_to_pages_falls_back_to_fragment():
    pages = context.expand_to_pages([_Chunk("only fragment", page=3)], [], max_pages=1)

    assert len(pages) == 1
    assert pages[0].page_content == "only fragment"


def test_format_manifest_report_includes_empty_pages_and_citations():
    chunks = [_Chunk("text", page=0, paper="p")]
    manifests = {
        "t::p": {
            "total_pages": 2,
            "text_pages": [1],
            "empty_pages": [2],
            "short_pages": [],
            "garbled_pages": [],
            "chunks": 1,
        }
    }
    digests = {"p": {"digest": "## 关键证据\n[P1] 结果\n- 数据集：论文未报告"}}

    text = context.format_manifest_report(["p"], chunks, digests, manifests, "t")

    assert "总页数 2" in text
    assert "空页：P2" in text
    assert "摘要引用页：1/1" in text
    assert "论文未报告" in text


def test_format_digests_uses_meta_title():
    text = context.format_digests(
        {"paper.pdf": {"meta": {"title": "Readable Title"}, "digest": "Digest body"}}
    )

    assert "Readable Title" in text
    assert "Digest body" in text


def test_get_paper_digest_caches_result(fake_state, monkeypatch):
    class _FakeLLM:
        def __init__(self):
            self.calls = 0

        def invoke(self, prompt):
            self.calls += 1
            return types.SimpleNamespace(content="digest")

    fake_llm = _FakeLLM()
    monkeypatch.setattr(context, "get_deepseek_llm", lambda *a, **k: fake_llm)
    # 摘要上云走真实模型/网络，单元测试里 mock 掉，保持离线快速
    monkeypatch.setattr("services.digests.save_digest_to_cloud", lambda *a, **k: True)

    chunk = _Chunk("some paper text", page=0)
    first = context.get_paper_digest("paper.pdf", [chunk], "key", with_meta=False)
    second = context.get_paper_digest("paper.pdf", [chunk], "key", with_meta=False)

    assert first["digest"] == "digest"
    assert second["digest"] == "digest"
    assert fake_llm.calls == 1


def test_get_paper_digest_signature_covers_middle_content_and_isolates_topics(
    fake_state, monkeypatch
):
    class _FakeLLM:
        def __init__(self):
            self.calls = 0

        def invoke(self, prompt):
            self.calls += 1
            return types.SimpleNamespace(content=f"digest-{self.calls}")

    fake_llm = _FakeLLM()
    monkeypatch.setattr(context, "get_deepseek_llm", lambda *a, **k: fake_llm)
    monkeypatch.setattr("services.digests.save_digest_to_cloud", lambda *a, **k: True)

    # 25 段使 representative 抽样跳过部分中间段；取所有片段必被哈希覆盖的子集验证强签名
    base = [_Chunk(f"paper text chunk {i}", page=i, chunk_index=i) for i in range(5)]
    context.get_paper_digest("paper.pdf", base, "key", with_meta=False, topic_name="t1")
    # 改动中间片段（保持首 80 字与末 80 字所在的片段不变）
    changed = list(base)
    changed[2] = _Chunk("CHANGED middle content", page=2, chunk_index=2)
    context.get_paper_digest("paper.pdf", changed, "key", with_meta=False, topic_name="t1")
    assert fake_llm.calls == 2

    # 两个主题同名 paper.pdf 交替调用：各自命中缓存，切换新增 LLM 调用为 0
    context.get_paper_digest("paper.pdf", base, "key", with_meta=False, topic_name="t2")
    calls_after_t2 = fake_llm.calls
    context.get_paper_digest("paper.pdf", changed, "key", with_meta=False, topic_name="t1")
    context.get_paper_digest("paper.pdf", base, "key", with_meta=False, topic_name="t2")
    assert fake_llm.calls == calls_after_t2
    assert "t1::paper.pdf" in fake_state["paper_digests"]
    assert "t2::paper.pdf" in fake_state["paper_digests"]


def test_get_paper_digest_failure_is_not_cached_or_uploaded(fake_state, monkeypatch):
    class _FlakyLLM:
        def __init__(self):
            self.calls = 0

        def invoke(self, prompt):
            self.calls += 1
            if self.calls == 1:
                raise RuntimeError("401 unauthorized")
            return types.SimpleNamespace(content="recovered digest")

    fake_llm = _FlakyLLM()
    saved = []
    monkeypatch.setattr(context, "get_deepseek_llm", lambda *a, **k: fake_llm)
    monkeypatch.setattr(
        "services.digests.save_digest_to_cloud",
        lambda topic, paper, result: saved.append((topic, paper, result)) or True,
    )

    chunks = [_Chunk(f"paper body chunk {i}", page=i) for i in range(3)]
    failed = context.get_paper_digest("paper.pdf", chunks, "bad-key", topic_name="t")

    assert "摘要生成失败" in failed["digest"]
    assert fake_state["paper_digests"] == {}
    assert saved == []

    recovered = context.get_paper_digest("paper.pdf", chunks, "good-key", topic_name="t")
    assert recovered["digest"] == "recovered digest"
    assert fake_llm.calls == 2
    assert len(saved) == 1


def test_build_evidence_pool_retrieved_pages_not_crowded_out_by_digest():
    # 摘要引用 P1-P12（页码升序后集中在开头），本次检索命中 P19/P20
    chunks = [
        _Chunk(
            f"paper content page {p} part {k}",
            page=p - 1,
            chunk_index=(p - 1) * 2 + k,
            paper="a.pdf",
        )
        for p in range(1, 21)
        for k in range(2)
    ]
    digest = "## 关键证据\n" + "\n".join(f"- 结论 [P{p}]" for p in range(1, 13))
    cited = context.collect_cited_chunks("a.pdf", chunks, digest, max_chunks=12)
    retrieved = [chunks[18 * 2], chunks[19 * 2 + 1], chunks[18 * 2 + 1]]

    evidence = context.build_evidence_pool(
        retrieved, cited, chunks, max_pages=8, max_chars_per_page=4000, max_total_chars=30000
    )

    pages = [d.metadata["page"] + 1 for d in evidence]
    origins = [d.metadata["evidence_origin"] for d in evidence]
    # 检索只命中 P19/P20 两个不同页，必须全部进池，不再被摘要前 8 页挤掉
    assert {19, 20} <= set(pages)
    assert origins.count("retrieved") == 2
    assert len(pages) == len(set(pages)) <= 8
    # 检索页排在证据池前部
    assert origins[: origins.count("retrieved")] == ["retrieved"] * origins.count("retrieved")


def test_build_evidence_pool_gives_unused_cited_slots_back_to_retrieved():
    chunks = [
        _Chunk(f"page {p} text", page=p - 1, chunk_index=0, paper="a.pdf") for p in range(1, 11)
    ]
    retrieved = [
        _Chunk("p9", page=8, paper="a.pdf"),
        _Chunk("p8", page=7, paper="a.pdf"),
        _Chunk("p7", page=6, paper="a.pdf"),
        _Chunk("p6", page=5, paper="a.pdf"),
    ]
    cited = [_Chunk("p1", page=0, paper="a.pdf"), _Chunk("p2", page=1, paper="a.pdf")]

    evidence = context.build_evidence_pool(retrieved, cited, chunks, max_pages=6)

    pages = [d.metadata["page"] + 1 for d in evidence]
    assert pages == [9, 8, 7, 6, 1, 2]
    assert [d.metadata["evidence_origin"] for d in evidence] == [
        "retrieved",
        "retrieved",
        "retrieved",
        "retrieved",
        "cited",
        "cited",
    ]


def test_build_evidence_pool_handles_empty_retrieved_and_budget():
    chunks = [_Chunk("x" * 100, page=0, paper="a.pdf"), _Chunk("y" * 100, page=1, paper="a.pdf")]

    only_cited = context.build_evidence_pool(
        [], [_Chunk("p1", page=0, paper="a.pdf")], chunks, max_pages=4
    )
    assert len(only_cited) == 1
    assert only_cited[0].metadata["evidence_origin"] == "cited"

    tight_budget = context.build_evidence_pool(
        [_Chunk("p1", page=0, paper="a.pdf")],
        [_Chunk("p2", page=1, paper="a.pdf")],
        chunks,
        max_pages=4,
        max_total_chars=150,
    )
    assert len(tight_budget) == 1
    assert tight_budget[0].metadata["evidence_origin"] == "retrieved"
    assert (
        context.build_evidence_pool([_Chunk("p1", page=0, paper="a.pdf")], [], chunks, max_pages=0)
        == []
    )
