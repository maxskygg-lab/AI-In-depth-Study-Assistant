import streamlit as st

from services import llm as llm_service


def test_get_deepseek_llm_sets_timeout_and_retries(fake_state, monkeypatch):
    captured = {}

    class _FakeChat:
        def __init__(self, **kwargs):
            captured.update(kwargs)

    monkeypatch.setattr(st, "error", lambda *a, **k: None)
    monkeypatch.setattr("langchain_openai.ChatOpenAI", _FakeChat)

    # get_deepseek_llm 在函数内 from langchain_openai import ChatOpenAI，替换模块属性即可捕获
    llm_service.get_deepseek_llm("sk-test", temperature=0.2)

    assert captured["timeout"] == 60
    assert captured["max_retries"] == 2
    assert captured["temperature"] == 0.2
    assert captured["default_headers"] == {"Accept-Encoding": "gzip"}
