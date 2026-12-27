import json
from types import SimpleNamespace

from streamlit.testing.v1 import AppTest

from ui import review_panel


class _Model:
    def invoke(self, messages):
        data = json.loads(messages[1]["content"])
        if "片段" in data:
            response = {
                "cells": [
                    {
                        "field": "核心方法",
                        "sid": "S1",
                        "value": "访谈",
                        "quote": "We conducted interviews.",
                    },
                    {
                        "field": "主要发现",
                        "sid": "S1",
                        "value": "有差异",
                        "quote": "The results differed.",
                    },
                ]
            }
        else:
            response = {"sentences": [{"text": "均采用访谈。", "refs": ["E2", "E6"]}]}
        return SimpleNamespace(content=json.dumps(response))


def test_review_workflow_preserves_exclusions_and_clears_stale_outputs(monkeypatch):
    monkeypatch.setattr(review_panel, "get_deepseek_llm", lambda *a, **kw: _Model())
    monkeypatch.setattr(review_panel, "save_note_to_cloud", lambda note: True)
    app = AppTest.from_string(
        """
import streamlit as st
from langchain_core.documents import Document
from ui.review_panel import render_review_panel
st.session_state.setdefault("notes", [])
papers = ["a.pdf", "b.pdf"]
chunks = [
    Document(
        page_content="We conducted interviews. The results differed." + st.session_state.get("change", ""),
        metadata={"source_paper": p, "page": 1},
    )
    for p in papers
]
render_review_panel("t", {"files": papers, "chunks": chunks}, "stub")
"""
    ).run()
    assert not app.exception
    app.button[0].click().run()
    assert not app.exception and len(app.dataframe) == 2
    assert len(app.get("download_button")) == 2
    app.multiselect[1].select("E3").run()
    next(b for b in app.button if b.label == "根据保留的证据生成综述并存笔记").click().run()
    assert not app.exception
    note = app.session_state["notes"][0]["content"]
    assert "均采用访谈。" in note and "[E3]" not in note
    assert "人工排除" in note and "P2" in note
    app.multiselect[1].select("E6").run()
    assert not app.session_state["review_reports"]["t"]["draft"]
    app.text_input[0].set_value("换一个问题").run()
    assert not app.dataframe
    app.button[1].click().run()
    assert not app.exception and len(app.dataframe) == 2
    assert app.multiselect[1].value == ["E3", "E6"]
    app.session_state["change"] = "replacement"
    app.run()
    assert not app.exception and not app.session_state["review_reports"]


def test_save_earlier_turn_after_switching_scopes(monkeypatch):
    from services.evidence import EvidenceItem
    from services.qa import QAResult
    from ui import read_tab

    def fake_stream(question, **kwargs):
        source = EvidenceItem("S1", kwargs["paper"] or "all.pdf", 7, f"quote for {question}")
        result = QAResult(
            answer=f"{question} [S1]",
            raw_answer="",
            cited_evidence=[source],
            retrieval_queries=[question],
        )
        yield {"type": "done", "result": result}

    monkeypatch.setattr(read_tab.qa, "stream_qa", fake_stream)
    monkeypatch.setattr(read_tab, "save_note_to_cloud", lambda note: True)
    app = AppTest.from_string(
        """
import streamlit as st
from ui.read_tab import render_read_tab
st.session_state.setdefault("notes", [])
st.session_state.setdefault("chat_history", [])
st.session_state["active_topic"] = "t"
st.session_state["topics"] = {"t": {"files":["a.pdf","b.pdf"],"chunks":[],"db":True}}
render_read_tab("test", "")
"""
    ).run()
    assert not app.exception
    app.selectbox[0].select("a.pdf").run()
    app.chat_input[0].set_value("first").run()
    app.chat_input[0].set_value("second").run()
    assert not app.exception and not app.error
    app.selectbox[0].select("b.pdf").run()
    assert not any(b.label == "保存回答与来源" for b in app.button)
    app.selectbox[0].select("a.pdf").run()
    save = next(b for b in app.button if b.label == "保存回答与来源")
    save.click().run()
    assert not app.exception
    note = app.session_state["notes"][0]
    assert note["question"] == "first"
    assert "quote for first" in note["content"] and "a.pdf · P7" in note["content"]
