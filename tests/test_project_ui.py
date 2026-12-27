import json
from types import SimpleNamespace

from streamlit.testing.v1 import AppTest

from services import project
from ui import home, workspace


def _button(app, label):
    return next(b for b in app.button if b.label == label)


def test_choose_plan_then_transfer_to_search_and_review(monkeypatch):
    plans = [dict(project.EXAMPLE, question=f"方向{i}？") for i in range(3)]
    fake_llm = SimpleNamespace(
        invoke=lambda _: SimpleNamespace(content=json.dumps({"plans": plans}))
    )
    monkeypatch.setattr(home, "get_deepseek_llm", lambda _: fake_llm)
    monkeypatch.setattr(workspace, "PINECONE_API_KEY", "")
    script = """
import streamlit as st
from ui import home, workspace, read_tab
st.session_state.active_topic = "t"
st.session_state.topics = {"t":{"files":["excluded","selected"],"chunks":[],"db":True}}
st.session_state.setdefault("chat_history", [])
page=st.radio("nav", [workspace.HOME,workspace.SEARCH,workspace.READ],key="workspace_page")
if page==workspace.HOME:
    home.render_home("stub")
elif page==workspace.READ:
    read_tab.render_read_tab("stub","")
"""
    app = AppTest.from_string(script)
    record = dict(
        title="excluded",
        url="https://arxiv.org/abs/2412.11111",
        id="2412.11111",
        year="2024",
        authors=[],
        abstract="text",
        doi="",
    )
    app.session_state["notes"] = [project.screening_note("t", record, "排除", "无对照", "a")]
    app.run()
    assert not app.exception
    app.text_area[0].set_value("AI 教育")
    _button(app, "生成 3 个可比较的选题").click().run()
    assert not app.exception
    app.selectbox[0].select(1).run()
    _button(app, "保存为当前研究计划").click().run()
    assert not app.exception
    assert app.session_state["notes"][-1]["question"] == "方向1？"
    # 重建会话，只还原已存笔记，验证计划与筛选能继续使用。
    restored = AppTest.from_string(script)
    restored.session_state["notes"] = app.session_state["notes"]
    app = restored.run()
    _button(app, "检索 arXiv").click().run()
    assert app.session_state["launch_query"] == ("t", project.EXAMPLE["overview"])
    app.radio[0].set_value(workspace.HOME).run()
    _button(app, "用当前问题和维度对比已入库论文").click().run()
    assert not app.exception
    assert app.text_input(key="focus_t").value == "方向1？"
    assert app.multiselect(key="papers_t").value == ["selected"]
    assert app.text_input(key="dimensions_t_通用调研").value == project.EXAMPLE["fields"]
