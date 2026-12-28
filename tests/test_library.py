import io
import json
import secrets
import zipfile
from types import SimpleNamespace

import pytest
import streamlit as st
from cryptography.fernet import InvalidToken
from langchain_core.documents import Document
from streamlit.testing.v1 import AppTest

from services import access, library, personal, project
from services.archive import build_archive
from ui import sidebar


class MemoryIndex:
    def __init__(self):
        self.data = {}
        self.writes = []
        self.fail = False

    def fetch(self, ids, namespace):
        assert namespace == "personal-libraries-v1"
        return SimpleNamespace(
            vectors={k: SimpleNamespace(metadata=self.data[k]) for k in ids if k in self.data}
        )

    def upsert(self, namespace, vectors):
        assert namespace == "personal-libraries-v1"
        if self.fail:
            raise OSError("private backend message")
        self.writes.append(len(vectors))
        for vector in vectors:
            assert len(vector["values"]) == 5
            assert len(json.dumps(vector["metadata"]).encode()) < 40_000
            self.data[vector["id"]] = vector["metadata"]

    def delete(self, ids, namespace):
        assert namespace == "personal-libraries-v1"
        for key in ids:
            self.data.pop(key, None)


@pytest.fixture
def index(monkeypatch):
    db = MemoryIndex()
    monkeypatch.setattr(library, "_backend", lambda: (db, 5))
    return db


def _state():
    name, paper = "../研究/主题", "../../课堂:试验.pdf"
    record = dict(
        title="Study",
        url="https://arxiv.org/abs/2412.12345",
        id="2412.12345",
        abstract="abstract",
        authors=["Sample"],
        year="2024",
        doi="",
    )
    chunk = Document(
        page_content="可核验的原文",
        metadata={"source_paper": paper, "topic": name, "source": "do-not-export", "page": 1},
    )
    return {
        "active_topic": name,
        "topics": {
            name: {"files": [paper], "chunks": [chunk], "db": object()},
            "其他": {"files": [], "chunks": [], "db": None},
        },
        "chat_history": [
            {"topic": name, "role": "user", "content": "研究设计？"},
            {
                "topic": name,
                "role": "assistant",
                "content": "研究结果 [S1]",
                "sources": [{"paper": paper, "page": 2, "sid": "S1", "snippet": "引文"}],
            },
        ],
        "notes": [
            project.plan_note(name, project.EXAMPLE),
            project.screening_note(name, record, "纳入", "=SUM(1)", "query"),
            project.screening_note("已删除", record, "待精读", "独有备注", "query"),
        ],
        "reader_originals": {
            (name, paper): b"%PDF-original",
            ("其他", "removed"): b"do-not-export",
        },
        "_issued_code": "do-not-export",
        "_credentials": "do-not-export",
        "paper_manifests": {f"{name}::{paper}": {"total_pages": 2}},
    }


def test_personal_login_cross_device_isolation_and_concurrent_edit(index):
    first, second = library.generate_code(), library.generate_code()
    a = library.create_library(first)
    b = library.create_library(second)
    assert a.workspace != b.workspace
    assert first not in json.dumps(index.data)
    with pytest.raises(library.LibraryError):
        library.open_library("github|123456")
    with pytest.raises(library.LibraryError):
        library.open_library(library.generate_code())
    data = personal.dataset(_state())
    a.save(data)
    writes = list(index.writes)
    a.save(data)
    assert writes == index.writes
    assert library.open_library(second)[1] is None
    restored, payload = library.open_library("  " + first.lower().replace("-", " ") + "\n")
    assert tuple(payload) == data
    assert personal.dataset(personal._unpack(payload)) == data
    assert "do-not-export" not in json.dumps(data)
    assert "PDF-original" not in json.dumps(data)
    data[0]["notes"].clear()
    restored.save(data)
    assert index.writes[len(writes) :] == [1, 1]
    with pytest.raises(library.Conflict):
        a.save(({"other": True}, {}))
    assert not library.open_library(first)[1][0]["notes"]
    assert library.open_library(second)[1] is None


def test_large_multipart_library_rejects_partial_read_and_oversize(index, monkeypatch):
    code = library.generate_code()
    session = library.create_library(code)
    data = ({"v": secrets.token_hex(100000)}, {"text": "原文"})
    session.save(data)
    assert tuple(library.open_library(code)[1]) == data
    assert len(index.data) > 5
    monkeypatch.setattr(library, "MAX_BYTES", 40)
    with pytest.raises(library.LibraryError):
        session.save(data)
    monkeypatch.setattr(library, "MAX_BYTES", 1000000)
    del index.data[next(k for k in index.data if "-" in k)]
    with pytest.raises(library.LibraryError):
        library.open_library(code)


def test_storage_uses_distinct_encryption_for_equal_content(index):
    codes = [library.generate_code() for _ in range(2)]
    sessions = [library.create_library(code) for code in codes]
    for session in sessions:
        session.save(({"note": "同一份笔记"}, {}))
    entries = [session.workspace + "-" + json.loads(session.catalog)[1][0] for session in sessions]
    a, b = entries
    assert index.data[a]["data"] != index.data[b]["data"]
    index.data[a] = index.data[b]
    with pytest.raises(InvalidToken):
        library.open_library(codes[0])
    assert library.open_library(codes[1])[1][0]["note"] == "同一份笔记"


def test_guest_can_create_without_entering_original_namespace(fake_state, monkeypatch, index):
    monkeypatch.setattr(st, "user", None)
    monkeypatch.setattr(st, "experimental_user", None, raising=False)
    monkeypatch.setattr(st, "rerun", lambda: None)
    access.bind_workspace()
    fake_state.update(_state())
    code = library.generate_code()
    session = library.create_library(code)
    personal.enter(session, keep_guest=True)
    assert "_issued_code" not in fake_state
    assert access.personal_active() and not access.cloud_allowed() and not access.legacy_owner()
    assert personal.sync_personal()
    fake_state.notes = []
    index.fail = True
    assert not personal.sync_personal()
    assert "private" not in fake_state["_personal_error"]
    assert len(library.open_library(code)[1][0]["notes"]) == 3
    index.fail = False
    assert personal.sync_personal() and "_personal_error" not in fake_state
    assert library.open_library(code)[1][0]["notes"] == []
    monkeypatch.setattr(
        st,
        "user",
        SimpleNamespace(is_logged_in=True, email_verified=True, email="user@example.org"),
    )
    access.bind_workspace()
    assert not access.personal_active() and "topics" not in fake_state


def test_export_contains_only_selected_research_and_explicit_originals():
    state = _state()
    data, report = build_archive(state, state["active_topic"])
    assert report == dict(topics=1, papers=1, notes=2, answers=1, pdfs=0)
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        assert not z.testzip()
        assert all(".." not in name.split("/") and "\\" not in name for name in z.namelist())
        assert not any(name.endswith(".pdf") for name in z.namelist())
        files = {name.split("/")[-1]: z.read(name).decode() for name in z.namelist()}
        text = "".join(files.values())
        assert "独有备注" not in text and "do-not-export" not in text
        assert "第 2 页" in text and "引文" in files["研读问答.md"]
        assert "'=SUM(1)" in files["筛选清单.csv"]
        assert "2412.12345" in files["参考文献.bib"] and "Study" in files["参考文献.ris"]
        assert json.loads(files["data.json"])["notes"] == state["notes"][:2]
    all_data, report = build_archive(state, originals=True)
    assert report["topics"] == 3 and report["pdfs"] == 1
    with zipfile.ZipFile(io.BytesIO(all_data)) as z:
        assert "独有备注" in z.read("data.json").decode()
        assert [z.read(n) for n in z.namelist() if n.endswith(".pdf")] == [b"%PDF-original"]


def test_login_logout_and_backup_in_app(index, monkeypatch):
    monkeypatch.setattr(sidebar, "PINECONE_API_KEY", "stub")
    monkeypatch.setattr(sidebar, "get_secret", {}.get)
    monkeypatch.setattr(st, "user", SimpleNamespace(is_logged_in=False))
    app = AppTest.from_file("../app.py", default_timeout=10).run()

    def click(label):
        next(b for b in app.button if b.label == label).click().run()
        assert not app.exception and not app.error

    assert not app.exception and not index.writes
    click("创建个人文库")
    key = app.code[0].value
    click("已保存登录码，创建并进入")
    assert not app.code and index.writes
    next(t for t in app.text_input if t.label == "新建主题").set_value("我的研究")
    click("➕")
    assert "我的研究" in app.session_state["topics"]
    sample = _state()
    app.session_state["topics"].update(sample["topics"])
    app.session_state["notes"] = sample["notes"]
    app.session_state["chat_history"] = sample["chat_history"]
    app.session_state["reader_originals"] = sample["reader_originals"]
    click("生成资料包")
    assert any(b.label == "下载 ZIP 资料包" for b in app.get("download_button"))
    click("退出登录")
    assert "我的研究" not in app.session_state["topics"]
    assert not app.session_state["notes"] and not app.session_state["chat_history"]
    assert not app.get("download_button")
    next(t for t in app.text_input if t.label == "个人登录码").set_value(key)
    click("登录")
    assert "我的研究" in app.session_state["topics"]
    assert app.session_state["active_topic"] == "我的研究"
    assert app.session_state["notes"] == sample["notes"]
    assert app.session_state["chat_history"] == sample["chat_history"]
    assert not app.session_state.get("reader_originals")
    restored = app.session_state["topics"][sample["active_topic"]]
    assert restored["chunks"][0].page_content == "可核验的原文"
    assert key not in str(app.session_state)
    click("退出登录")
    assert "我的研究" not in app.session_state["topics"]
