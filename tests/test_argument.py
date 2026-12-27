import json
from types import SimpleNamespace

import pytest
from langchain_core.documents import Document
from streamlit.testing.v1 import AppTest

from services import argument, review, project
from ui import argument_tab, workspace


def _sample():
    cells = [
        review.Cell(
            "a.pdf",
            "主要发现",
            "原文匹配",
            "即时测试",
            "30 students took an immediate test.",
            3,
            "E1",
        ),
        review.Cell(
            "b.pdf", "主要发现", "原文匹配", "延迟测试", "We conducted a delayed test.", 5, "E2"
        ),
        review.Cell(
            "a.pdf", "方法", "原文匹配", "问卷", "Excluded questionnaire statement.", 1, "E3"
        ),
        review.Cell("b.pdf", "方法"),
    ]
    docs = [
        Document(
            page_content=c.quote,
            metadata={"source_paper": c.paper, "topic": "t", "page": c.page - 1},
        )
        for c in cells
        if c.ref
    ]
    report = {
        "request": (["a.pdf", "b.pdf"], ["主要发现", "方法"], "学习效果"),
        "cells": cells,
        "excluded": ["E3"],
    }
    return docs, report


def _idea(**kwargs):
    return {
        "question": "效果能持续到延迟测试吗？",
        "refs": ["E1", "E2"],
        "basis": "一项测试涉及30人，另一项使用延迟测试。",
        "contribution": "区分即时表现与延迟表现。",
        "design": "同一批学生完成不同时间的测试。",
        "falsifier": "组间差异消失。",
        "risk": "后测流失。",
        "fallback": "先做小规模试测。",
        "query": "delayed assessment",
        "counter": "retention failure",
        "challenge": "如何区分重复测验效应？",
        **kwargs,
    }


class Model:
    def __init__(self, ideas=None):
        self.ideas = ideas if ideas is not None else [_idea()]
        self.requests = []

    def invoke(self, messages):
        payload = json.loads(messages[1]["content"])
        self.requests.append(payload)
        if "摘要" in payload:
            result = {"matches": self.matches}
        elif "学生回答" in payload:
            result = {
                "feedback": [
                    {
                        "weakness": "未控制练习效应。",
                        "revision": "增加平行试题。",
                        "follow_up": "两套题如何等值？",
                    }
                ]
            }
        else:
            result = {"ideas": self.ideas}
        return SimpleNamespace(content=json.dumps(result, ensure_ascii=False))


def _evidence():
    docs, report = _sample()
    return argument.sources("t", docs, report, [])["当前对比矩阵"]["evidence"]


def test_saved_matrix_rechecks_exact_page_topic_and_quote():
    docs, report = _sample()
    content = review.review_markdown(
        review.reviewed_cells(report["cells"], ["E3"]), "学习效果", "综述中不可信的内容"
    )
    note = dict(
        id="test", topic="t", question="测试", ts="today", tags=["结构化对比矩阵"], content=content
    )
    loaded = argument.sources("t", docs, None, [note])
    assert list(loaded.values())[0]["evidence"] == _evidence()
    assert not argument.sources("other", docs, None, [note])
    docs[0].metadata["page"] += 1
    docs[1].metadata["topic"] = "other"
    for src in argument.sources("t", docs, report, [note]).values():
        assert src["skipped"] == 2 and not src["evidence"]


@pytest.mark.parametrize(
    "invalid",
    [
        {"refs": ["E1", "E1"]},
        {"refs": ["E1", "E2", "E3"]},
        {"refs": [None]},
        {"basis": "达到30%的正确率。"},
        {"basis": "补充依据 [E99]"},
        {"query": "abc"},
        {"contribution": "全球首创。"},
        {"question": ""},
        {"falsifier": None},
    ],
)
def test_invalid_idea_is_not_published(invalid):
    assert argument.propose(Model([_idea(**invalid)]), _evidence(), "", "") == ([], 1)


def test_one_paper_does_not_trigger_request():
    model = Model()
    evidence = _evidence()
    evidence[1]["paper"] = evidence[0]["paper"]
    with pytest.raises(ValueError):
        argument.propose(model, evidence, "", "")
    assert not model.requests


def test_markdown_links_evidence_and_distinguishes_user_reply():
    model = Model()
    ideas, dropped = argument.propose(model, _evidence(), "焦点", "限时")
    assert dropped == 0
    assert "Excluded" not in str(model.requests)
    feedback = argument.critique(model, ideas[0], "限时", "学生自己的回答")
    assert model.requests[-1]["学生回答"] == "学生自己的回答"
    text = argument.markdown(ideas[0], "焦点", "限时", "学生自己的回答", feedback, "有相似工作")
    for fragment in [
        "[E1, E2]",
        "P3",
        "P5",
        "delayed test",
        "学生自己的回答",
        "有相似工作",
        "两套题如何等值",
        "待验证",
    ]:
        assert fragment in text
    assert "Excluded" not in text


RECORD = dict(
    title="Delayed tests",
    url="https://arxiv.org/abs/1234.56789v1",
    year="2025",
    id="1234.56789v1",
    abstract="Students completed delayed tests.",
)
MATCH = dict(
    id="A1", quote=RECORD["abstract"], overlap="都使用延迟测试。", check="是否有即时测量？"
)


def test_abstract_requires_exact_quote_supported_number_and_record():
    model = Model()
    model.matches = [
        {**MATCH, "id": "A3"},
        {**MATCH, "quote": "Tests were delayed."},
        {**MATCH, "id": "A2"},
        {**MATCH, "overlap": "样本为50人"},
        MATCH,
        MATCH,
    ]
    records = [RECORD, {**RECORD, "abstract": "Different paper."}]
    matches = argument.compare_related(model, _idea(), records)
    assert len(matches) == 1 and matches[0]["title"] == RECORD["title"]
    assert set(model.requests[0]) == {"摘要", "问题", "设计"}
    assert argument.compare_related(model, _idea(), [{}]) == []
    with pytest.raises(ValueError):
        argument.compare_related(model, _idea(), [RECORD] * 6)
    assert len(model.requests) == 1


def _click(app, label):
    next(b for b in app.button if b.label == label).click().run()
    assert not app.exception and not app.error


def test_argument_review_search_and_answer_lifecycle(monkeypatch):
    model = Model()
    monkeypatch.setattr(argument_tab, "get_deepseek_llm", lambda *args, **kwargs: model)
    monkeypatch.setattr(workspace, "PINECONE_API_KEY", "")
    app = AppTest.from_string(
        """
import streamlit as st
from ui import argument_tab, workspace
st.session_state.active_topic="t"
st.session_state.setdefault("notes",[])
page=st.radio("nav",[workspace.ARGUE,workspace.SEARCH,workspace.HOME],key="workspace_page")
if page==workspace.ARGUE:
    argument_tab.render_argument_tab("test")
"""
    )
    docs, report = _sample()
    app.session_state["topics"] = {"t": {"chunks": docs}}
    app.session_state["review_reports"] = {"t": report}
    app.run()
    assert not app.exception
    _click(app, "分析可能的研究空白与可行性")
    assert len(app.get("download_button")) == 1
    app.text_area[1].set_value("我会用同一套题。").run()
    _click(app, "请导师点评这次回答")
    assert any("增加平行试题" in m.value for m in app.markdown)
    _click(app, "查反例")
    assert app.session_state["launch_query"] == ("t", "retention failure")
    app.session_state["notes"] = [project.screening_note("t", RECORD, "待精读", "复核设计", "test")]
    app.radio[0].set_value(workspace.ARGUE).run()
    assert app.text_area[1].value == "我会用同一套题。"
    assert len(model.requests) == 2
    model.matches = [MATCH]
    app.multiselect[1].set_value(["1234.56789"]).run()
    _click(app, "对照摘要，找出可能重合的地方")
    assert any(MATCH["overlap"] in m.value for m in app.markdown)
    _click(app, "保存到笔记")
    assert MATCH["quote"] in app.session_state["notes"][-1]["content"]
    app.multiselect[1].set_value([]).run()
    assert not any(MATCH["overlap"] in m.value for m in app.markdown)
    app.text_area[1].set_value("改成两套题").run()
    assert not any("增加平行试题" in m.value for m in app.markdown)
    app.text_input[1].set_value("条件发生变化").run()
    assert not app.get("download_button")
    app.text_input[1].set_value("").run()
    _click(app, "转为开题草稿")
    assert app.session_state["plan_drafts"]["t"][1][0]["question"] == _idea()["question"]
    assert len(app.session_state["notes"]) == 2
