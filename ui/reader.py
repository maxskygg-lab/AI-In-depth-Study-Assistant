"""研读空间里的原页、引文定位和选段工具。"""

import hashlib
import html
import uuid
from pathlib import Path

import streamlit as st
import streamlit.components.v1 as components

from services import project, reader
from services.llm import get_deepseek_llm, model_error
from services.pdf import retain_original, MAX_ORIGINAL_BYTES
from ui.workspace import ARGUE, READ, navigate, save_project_note

SCOPE_ALL = "🌐 全库综合 (对比/综述)"


def _key(*parts):
    return hashlib.sha256(repr(parts).encode()).hexdigest()[:20]


def open_source(topic, paper, page, quote, label, scope=SCOPE_ALL, back=False):
    """在渲染控件前跳页，同时保留发起问答时的范围。"""
    if topic != st.session_state.active_topic:
        return
    data = st.session_state.topics[topic]
    if paper not in data["files"]:
        return
    if back:
        navigate(READ)
    st.session_state[f"read_scope_{topic}"] = scope
    st.session_state.setdefault("reader_views", {})[topic] = dict(
        scope=scope,
        paper=paper,
        page=page,
        quote=quote,
        ref=label,
        source_page=page,
        back=back,
        visible=True,
        id=uuid.uuid4().hex,
    )


def view_for(topic, scope, papers):
    views = st.session_state.setdefault("reader_views", {})
    view = views.get(topic)
    if not view or view["scope"] != scope or view["paper"] not in papers:
        view = dict(
            scope=scope,
            paper=scope if scope != SCOPE_ALL else papers[0],
            page=1,
            visible=scope != SCOPE_ALL,
            id=uuid.uuid4().hex,
        )
        views[topic] = view
    return view


def _step(topic, number, key):
    st.session_state[key] = number
    st.session_state.reader_views[topic]["page"] = number


def _attach(topic, paper, pages, key):
    with st.expander("关联原版 PDF · 仅本次会话"):
        st.caption("此处仅关联预览，不会重新入库或替换云端资料。")
        file = st.file_uploader("选择入库时的原件", type="pdf", key="attach_" + key)
        if file and st.button("核对并打开", key="link_" + key):
            if file.size > MAX_ORIGINAL_BYTES:
                st.error("预览原件不能超过 64 MB，可继续查看入库文字。")
                return
            try:
                raw = file.getvalue()
                reader.verify_original(raw, pages)
                retain_original(topic, paper, raw)
                st.rerun()
            except ValueError as exc:
                st.error(str(exc))


def _text_page(text, quote):
    with st.container(height=500):
        if not text:
            st.info("此页没有可显示的文字。扫描页请查看原件。")
            return
        body = html.escape(text)
        if quote:
            compact = " ".join(text.split())
            needle = " ".join(quote.split())
            if needle and compact.count(needle) == 1:
                before, _, after = compact.partition(needle)
                body = (
                    html.escape(before)
                    + "<mark>"
                    + html.escape(needle)
                    + "</mark>"
                    + html.escape(after)
                )
            else:
                st.caption("未能唯一匹配这段文字，请对照页序和上下文。")
        st.markdown(f'<div class="reading-text">{body}</div>', unsafe_allow_html=True)


def _selection(topic, paper, page, key, text, value, api_key):
    saved = st.session_state.setdefault("reader_selections", {})
    state = saved.setdefault((topic, paper), {})
    area = "passage_" + key
    if value and value != state.get("last"):
        state["last"] = value
        restored = reader.selected_text(value, text)
        if restored:
            st.session_state[area] = restored
        else:
            st.warning("此选段跨越了不连续的文字，请改用文字模式复制一段。")
    if area not in st.session_state and state.get("page") == page:
        st.session_state[area] = state.get("draft", "")
    selection = st.text_area(
        "选段解读",
        key=area,
        placeholder="划选后摘取，或粘贴本页原文。可选一句话或一段公式。",
        height=92,
        max_chars=1600,
    )
    state.update(draft=selection, page=page)
    passage = reader.selected_text(selection, text)
    if passage and passage != selection.strip():
        st.caption("将采用以下核对过的原文")
        st.text(passage)
    if not passage:
        if selection.strip():
            st.caption("请核对选段。只有本页连续出现的原文可以解读或摘录。")
        return
    st.caption("翻译或解释各调用一次 DeepSeek，仅发送本段。公式请先核对上下标。")
    translate, explain, save = st.columns([1, 1, 1.4])
    for col, action in ((translate, "翻译"), (explain, "解释")):
        if col.button(action, key=key + action, disabled=not api_key, use_container_width=True):
            try:
                with st.spinner("正在解读选段…"):
                    content = reader.explain(get_deepseek_llm(api_key), passage, action)
                state.update(answer=content, action=action, answered=(page, passage))
            except Exception as exc:
                st.error(model_error(exc, "解读失败，已保留选段。"))
    answer = ""
    if state.get("answered") == (page, passage):
        answer = f"**AI {state['action']} · 待核对**\n\n" + state["answer"]
        st.markdown(answer)
    md = (
        f"**{paper} · P{page}**\n\n> "
        + passage.replace("\n", "\n> ")
        + ("\n\n" + answer if answer else "")
    )
    exists = any(n.get("topic") == topic and n["content"] == md for n in st.session_state.notes)
    if save.button(
        "已摘录" if exists else "存笔记",
        disabled=exists,
        key="excerpt_" + key,
        use_container_width=True,
    ):
        save_project_note(
            dict(
                id=uuid.uuid4().hex,
                topic=topic,
                question=f"{paper} · P{page}",
                ts=project.timestamp(),
                tags=["原文摘录"],
                content=md,
            )
        )


def render_reader(topic, data, view, api_key):
    paper = view["paper"]
    pages = reader.paper_pages(data["chunks"], topic, paper)
    original = st.session_state.get("reader_originals", {}).get((topic, paper))
    manifest = st.session_state.get("paper_manifests", {}).get(f"{topic}::{paper}", {})
    total = max(1, max(pages, default=0), int(manifest.get("total_pages") or 0))
    if original:
        try:
            total = reader.page_count(original)
        except ValueError as exc:
            st.warning(str(exc))
            original = None
    st.markdown("#### 原文精读")
    st.text(paper)
    key = view["id"]
    if view.get("back"):
        st.button("返回选题论证", on_click=navigate, args=(ARGUE,))
    page_key = "page_" + key
    number = view["page"]
    if not 1 <= number <= total:
        st.warning("引用页超出当前论文范围，请核对版本。")
        number = 1
    if page_key not in st.session_state or not 1 <= st.session_state[page_key] <= total:
        st.session_state[page_key] = number
    number = st.session_state[page_key]
    left, middle, right, mode = st.columns([1, 2, 1, 2])
    left.button(
        "‹",
        help="上一页",
        key="prev_" + key,
        disabled=number <= 1,
        on_click=_step,
        args=(topic, number - 1, page_key),
        use_container_width=True,
    )
    number = middle.number_input(
        "PDF 页序", min_value=1, max_value=total, key=page_key, label_visibility="collapsed"
    )
    view["page"] = number
    right.button(
        "›",
        help="下一页",
        key="next_" + key,
        disabled=number >= total,
        on_click=_step,
        args=(topic, number + 1, page_key),
        use_container_width=True,
    )
    show_text = mode.toggle(
        "文字", key="text_" + key + str(bool(original)), value=not original, disabled=not original
    )
    quote = view.get("quote", "") if number == view.get("source_page") else ""
    title = f"第 {number} / {total} 页"
    if view.get("ref"):
        title += f"　·　{view['ref']}"
        if not quote and 1 <= view["source_page"] <= total:
            st.button("回到引文页", on_click=_step, args=(topic, view["source_page"], page_key))
    st.caption(title)
    if quote:
        st.info(quote)
    text = reader.page_text(pages.get(number, []))
    chosen = ""
    if not original:
        st.caption("显示入库文字，可能有缺段。关联原件（不超过 64 MB）可查看原版排版和图表。")
        _attach(topic, paper, pages, key)
    else:
        if not any(c.metadata.get("file_hash") for group in pages.values() for c in group):
            st.caption("旧资料未保存指纹，已抽样比对同页文字，版本请人工确认。")
        try:
            token = _key(topic, paper, reader.fingerprint(original), number, quote)
            if view.get("render_key") != token:
                view["render"] = reader.render_page(original, number, quote)
                view["render_key"] = token
            result = view["render"]
            text = result["text"] or text
            if not show_text:
                if quote and not result["marks"]:
                    st.warning(
                        "本页有多处匹配，请人工核对。"
                        if result["hits"] > 1
                        else "仅定位到页，未匹配到连续原文。请查看文字模式。"
                    )
                viewer = components.declare_component(
                    "paper_page", path=str(Path(__file__).with_name("pdf_page"))
                )
                event = viewer(
                    token=token,
                    image=result["image"],
                    marks=result["marks"],
                    lines=result["lines"],
                    key="viewer_" + key,
                    default=None,
                )
                if isinstance(event, dict) and event.get("token") == token:
                    chosen = event.get("text", "")
        except Exception:
            st.warning("无法显示原页，已切换至文字模式。")
            show_text = True
    if show_text or not original:
        _text_page(text, quote)
    if text:
        _selection(topic, paper, number, _key(topic, paper, number, key), text, chosen, api_key)
