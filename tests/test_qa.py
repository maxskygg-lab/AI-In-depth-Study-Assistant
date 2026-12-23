import json
import types

from langchain_core.documents import Document

from services import qa


def _chunks(n=12, papers=("p1.pdf", "p2.pdf", "p3.pdf")):
    docs = []
    for p in papers:
        for i in range(n):
            docs.append(
                Document(
                    page_content=f"{p} section {i} method results limitations evidence text",
                    metadata={"source_paper": p, "page": i, "chunk_index": i},
                )
            )
    return docs


class _FakeLLM:
    def __init__(self, text, recorder, tag):
        self._text = text
        self._recorder = recorder
        self._tag = tag

    def invoke(self, messages):
        self._recorder.append((self._tag, "invoke", messages))
        return types.SimpleNamespace(content=self._text)

    def stream(self, messages):
        self._recorder.append((self._tag, "stream", messages))
        for part in (self._text[: len(self._text) // 2], self._text[len(self._text) // 2 :]):
            yield types.SimpleNamespace(content=part)


def _make_llm_factory(main_text, rewrite_text=None, recorder=None, temps=None):
    recorder = recorder if recorder is not None else []

    def factory(api_key, temperature=0.3):
        if temps is not None:
            temps.append(temperature)
        is_rewrite = temperature == 0.0 and rewrite_text is not None
        text = rewrite_text if is_rewrite else main_text
        tag = "rewrite" if is_rewrite else "main"
        return _FakeLLM(text, recorder, tag)

    return factory, recorder


def _fake_retrieve(docs):
    calls = []

    def retrieve(query, target, db, kwargs, cache_key, cross_paper=False):
        calls.append((query, cross_paper))
        if kwargs.get("filter"):
            paper = kwargs["filter"]["source_paper"]
            pool = [c for c in target if c.metadata["source_paper"] == paper]
        else:
            pool = target
        if not cross_paper:
            return pool[: kwargs.get("k", 5)]
        # 模拟轮转交错后的跨论文结果
        return pool[:10]

    retrieve.calls = calls
    return retrieve


def test_first_turn_skips_rewrite_and_cleans_invalid_citations():
    docs = _chunks()
    retrieve = _fake_retrieve(docs)
    factory, calls = _make_llm_factory("核心方法见 [S1, S2] 与 [S999]。")

    result = qa.run_qa(
        "核心方法是什么",
        paper="p1.pdf",
        papers=["p1.pdf"],
        chunks=docs,
        topic_name="t",
        api_key="k",
        retrieve_fn=retrieve,
        llm_factory=factory,
        digest_fn=lambda *a, **k: {},
        ss_fetch_fn=lambda *a, **k: None,
    )

    assert result.rewritten_query == ""
    assert result.retrieval_queries == ["核心方法是什么"]
    assert "S999" not in result.answer
    assert result.invalid_citations_removed == ["S999"]
    assert "S999" in result.raw_answer
    assert result.source_cards[0]["sid"] in {"S1", "S2"}
    assert all(card["label"].startswith("[") for card in result.source_cards)
    assert not [call for call in calls if call[0] == "rewrite"]
    assert "当前日期" in calls[-1][2][0]["content"]
    assert "本次提供的原文证据中未见" in calls[-1][2][0]["content"]


def test_follow_up_rewrites_and_runs_dual_query_retrieval():
    docs = _chunks()
    retrieve = _fake_retrieve(docs)
    temps = []
    factory, calls = _make_llm_factory(
        "它的结论见 [S1]。",
        rewrite_text="第一篇论文的核心实验结论是什么？",
        temps=temps,
    )
    history = [
        {"role": "user", "content": "第一篇论文讲什么"},
        {"role": "assistant", "content": "讲方法"},
    ]

    result = qa.run_qa(
        "那它的结果呢？",
        paper="p1.pdf",
        papers=["p1.pdf"],
        chunks=docs,
        topic_name="t",
        api_key="k",
        history=history,
        retrieve_fn=retrieve,
        llm_factory=factory,
        digest_fn=lambda *a, **k: {},
        ss_fetch_fn=lambda *a, **k: None,
    )

    assert result.rewritten_query == "第一篇论文的核心实验结论是什么？"
    assert result.retrieval_queries == ["那它的结果呢？", "第一篇论文的核心实验结论是什么？"]
    assert 0.0 in temps  # 改写用低温模型
    assert retrieve.calls[:2] == [
        ("那它的结果呢？", False),
        ("第一篇论文的核心实验结论是什么？", False),
    ]


def test_completeness_mode_uses_manifest_report_without_retrieval():
    docs = _chunks(n=2, papers=("p1.pdf",))
    retrieve = _fake_retrieve(docs)
    factory, calls = _make_llm_factory("总页数 12，空页 P4 [S1]。")

    def manifest_fn(papers, chunks, digests, manifests, topic_name):
        return "《p1.pdf》\n- 页级索引：总页数 12，空页 1 页"

    result = qa.run_qa(
        "随便问个不含关键词的问题",
        mode="completeness",
        papers=["p1.pdf"],
        chunks=docs,
        api_key="k",
        retrieve_fn=retrieve,
        llm_factory=factory,
        manifest_report_fn=manifest_fn,
    )

    assert retrieve.calls == []
    assert calls == []  # 体检报告纯代码直出，不调用 LLM
    assert result.evidence == []
    assert "[S1]" not in result.answer
    assert "总页数 12" in result.answer
    assert "总页数 12" in result.manifest_report


def test_deep_dive_requires_paper_and_recalls_sections_with_7_part_prompt():
    docs = _chunks()
    retrieve = _fake_retrieve(docs)
    factory, calls = _make_llm_factory("## 1. 基础信息分析\n内容 [S1]")

    try:
        qa.run_qa("解读", mode="deep_dive", paper="", retrieve_fn=retrieve, llm_factory=factory)
        raise AssertionError("expected ValueError")
    except ValueError:
        pass

    result = qa.run_qa(
        "深度解读",
        mode="deep_dive",
        paper="p1.pdf",
        papers=["p1.pdf"],
        chunks=docs,
        api_key="k",
        retrieve_fn=retrieve,
        llm_factory=factory,
        digest_fn=lambda *a, **k: {},
        ss_fetch_fn=lambda *a, **k: None,
    )

    sys_prompt = calls[-1][2][0]["content"]
    assert "## 7. 局限与展望" in sys_prompt
    assert "一个通俗例子解释研究方法" in sys_prompt
    assert len(result.retrieval_queries) == 3  # 用户问题 + 2 组章节定向检索
    assert len(retrieve.calls) >= 3


def test_deep_dive_prompt_is_not_rewritten_by_prior_chat_history():
    docs = _chunks()
    retrieve = _fake_retrieve(docs)
    factory, calls = _make_llm_factory(
        "## 1. 基础信息分析\n内容 [S1]", rewrite_text="被闲聊带偏的改写问题"
    )
    history = [
        {"role": "user", "content": "先聊聊第一篇"},
        {"role": "assistant", "content": "好的"},
    ]

    result = qa.run_qa(
        "请对本篇论文做结构化深度解读。",
        mode="deep_dive",
        paper="p1.pdf",
        papers=["p1.pdf"],
        chunks=docs,
        api_key="k",
        history=history,
        retrieve_fn=retrieve,
        llm_factory=factory,
        digest_fn=lambda *a, **k: {},
        ss_fetch_fn=lambda *a, **k: None,
    )

    assert result.rewritten_query == ""
    assert result.retrieval_queries[0] == "请对本篇论文做结构化深度解读。"
    assert not [call for call in calls if call[0] == "rewrite"]


def test_all_scope_digest_limited_to_top3_papers_unless_survey():
    docs = _chunks(n=2, papers=("p1.pdf", "p2.pdf", "p3.pdf", "p4.pdf"))

    def retrieve_all(query, target, db, kwargs, cache_key, cross_paper=False):
        # 前 4 条都来自 p1..p4 轮转；改为只命中 p1, p2, p3, p4 中的前三篇检查 top3
        return [
            Document(
                page_content=f"hit {p} {i}",
                metadata={"source_paper": p, "page": i, "chunk_index": i},
            )
            for p in ("p1.pdf", "p2.pdf", "p3.pdf", "p4.pdf")
            for i in range(2)
        ]

    seen = []

    def digest_fn(papers_arg, *a, **k):
        seen.append(list(papers_arg))
        return {}

    factory, _ = _make_llm_factory("答案")
    qa.run_qa(
        "对比",
        paper="",
        papers=["p1.pdf", "p2.pdf", "p3.pdf", "p4.pdf"],
        chunks=docs,
        api_key="k",
        retrieve_fn=retrieve_all,
        llm_factory=factory,
        digest_fn=digest_fn,
        ss_fetch_fn=lambda *a, **k: None,
    )
    assert seen[-1] == ["p1.pdf", "p2.pdf", "p3.pdf"]

    qa.run_qa(
        "综述",
        intent="survey",
        paper="",
        papers=["p1.pdf", "p2.pdf", "p3.pdf", "p4.pdf"],
        chunks=docs,
        api_key="k",
        retrieve_fn=retrieve_all,
        llm_factory=factory,
        digest_fn=digest_fn,
        ss_fetch_fn=lambda *a, **k: None,
    )
    assert len(seen[-1]) == 4


def test_cross_paper_comparative_uses_subqueries_and_rrf_groups():
    docs = _chunks(n=6, papers=("p1.pdf", "p2.pdf"))

    def retrieve(query, target, db, kwargs, cache_key, cross_paper=False):
        retrieve.calls.append((query, cross_paper, kwargs.get("filter")))
        if query == "global question":
            # 原全局检索只命中 p1 的页，RRF 后仍需与子查询融合且保持每篇轮转
            return [d for d in target if d.metadata["source_paper"] == "p1.pdf"][:5]
        if query == "p1 sub":
            return [d for d in docs if d.metadata["source_paper"] == "p1.pdf"][::-1][:5]
        if query == "p2 sub":
            return [d for d in docs if d.metadata["source_paper"] == "p2.pdf"][2:7]
        return []

    retrieve.calls = []

    def factory(api_key, temperature=0.3):
        class _L:
            def invoke(self, messages):
                content = messages[-1]["content"] if isinstance(messages, list) else messages
                assert "comparative" in content
                return types.SimpleNamespace(
                    content=json.dumps(
                        {
                            "comparative": True,
                            "items": [
                                {"paper": "p1.pdf", "query": "p1 sub"},
                                {"paper": "p2.pdf", "query": "p2 sub"},
                            ],
                        },
                        ensure_ascii=False,
                    )
                )

            def stream(self, messages):
                yield types.SimpleNamespace(content="对比结论 [S1]")

        return _L()

    result = qa.run_qa(
        "global question",
        paper="",
        papers=["p1.pdf", "p2.pdf"],
        chunks=docs,
        api_key="k",
        retrieve_fn=retrieve,
        llm_factory=factory,
        digest_fn=lambda *a, **k: {},
        ss_fetch_fn=lambda *a, **k: None,
    )

    assert result.retrieval_queries == ["global question", "p1 sub", "p2 sub"]
    subq_calls = [c for c in retrieve.calls if c[0] in ("p1 sub", "p2 sub")]
    assert subq_calls == [
        ("p1 sub", False, {"source_paper": "p1.pdf"}),
        ("p2 sub", False, {"source_paper": "p2.pdf"}),
    ]
    front = {(ev.paper, ev.page) for ev in result.evidence[:4]}
    assert {p for p, _ in front} == {"p1.pdf", "p2.pdf"}


def test_cross_paper_subqueries_bind_to_paper_not_mention_order():
    """问题先提第二篇再提第一篇时，子查询必须按 paper 字段归组，不能按列表位置错配。"""
    docs = _chunks(n=6, papers=("p1.pdf", "p2.pdf"))

    def retrieve(query, target, db, kwargs, cache_key, cross_paper=False):
        paper = (kwargs.get("filter") or {}).get("source_paper")
        pool = [c for c in docs if not paper or c.metadata["source_paper"] == paper]
        # 让 p2 的子查询结果排在对应组最前，验证组归属
        return pool[::-1][:5] if query == "p2 pretest sub" else pool[:5]

    def factory(api_key, temperature=0.3):
        class _L:
            def invoke(self, messages):
                return types.SimpleNamespace(
                    content=json.dumps(
                        {
                            "comparative": True,
                            "items": [
                                {"paper": "p2.pdf", "query": "p2 pretest sub"},
                                {"paper": "p1.pdf", "query": "p1 exam sub"},
                            ],
                        }
                    )
                )

            def stream(self, messages):
                yield types.SimpleNamespace(content="答案 [S1]")

        return _L()

    pairs = qa._plan_cross_subqueries(
        "第二篇的前测做什么？另外第一篇考试争论什么？",
        ["p1.pdf", "p2.pdf"],
        "k",
        factory,
    )
    assert pairs == [("p2.pdf", "p2 pretest sub"), ("p1.pdf", "p1 exam sub")]

    result = qa.run_qa(
        "第二篇的前测做什么？另外第一篇考试争论什么？",
        paper="",
        papers=["p1.pdf", "p2.pdf"],
        chunks=docs,
        api_key="k",
        retrieve_fn=retrieve,
        llm_factory=factory,
        digest_fn=lambda *a, **k: {},
        ss_fetch_fn=lambda *a, **k: None,
    )
    assert "p2 pretest sub" in result.retrieval_queries
    assert "p1 exam sub" in result.retrieval_queries
    # p2 组内部首条来自 p2 pretest sub 逆序结果（page=5），且轮转位置在组首
    assert result.evidence[0].paper == "p2.pdf" or result.evidence[1].paper == "p2.pdf"


def test_match_subquery_paper_fuzzy_and_rejects_unknown():
    pool = ["1_The Robots are Here.pdf", "2_Robotic Telescopes in Education.pdf"]
    assert qa._match_subquery_paper("2_Robotic Telescopes in Education.pdf", pool) == pool[1]
    assert qa._match_subquery_paper("2_robotic telescopes", pool) == pool[1]
    assert qa._match_subquery_paper("2", pool) == pool[1]
    assert qa._match_subquery_paper("unknown paper.pdf", pool) is None


def test_cross_paper_non_comparative_or_bad_json_falls_back_to_global_only():
    docs = _chunks(n=4, papers=("p1.pdf", "p2.pdf"))
    retrieve = _fake_retrieve(docs)

    for planner_reply in (
        json.dumps({"comparative": False, "subqueries": []}),
        "not json at all",
    ):
        retrieve.calls.clear()

        def factory(api_key, temperature=0.3, reply=planner_reply):
            class _L:
                def invoke(self, messages):
                    return types.SimpleNamespace(content=reply)

                def stream(self, messages):
                    yield types.SimpleNamespace(content="答案 [S1]")

            return _L()

        result = qa.run_qa(
            "库内某具体数值是多少",
            paper="",
            papers=["p1.pdf", "p2.pdf"],
            chunks=docs,
            api_key="k",
            retrieve_fn=retrieve,
            llm_factory=factory,
            digest_fn=lambda *a, **k: {},
            ss_fetch_fn=lambda *a, **k: None,
        )
        assert result.retrieval_queries == ["库内某具体数值是多少"]
        assert retrieve.calls == [("库内某具体数值是多少", True)]
