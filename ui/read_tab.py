"""Tab 2：研读空间（单篇精读 / 多篇对比 / 自由问答）。"""

import uuid
from datetime import datetime

import streamlit as st

from services import qa
from services.context import (
    chat_history_for_llm,
    filter_chat_history,
    is_completeness_question,
)
from services.llm import model_error
from services.access import cloud_allowed, personal_active
from services.personal import sync_personal
from services.log import get_logger
from services.notes import answer_note_content, save_note_to_cloud
from services.pdf import reconstruct_manifest_from_chunks
from services.vectorstore import active_topic_data
from ui.layout import section_header
from ui.reader import SCOPE_ALL, open_source, render_reader, view_for
from ui.review_panel import render_review_panel

logger = get_logger("ui.read")


def _render_source_cards(cards, retrieval_queries=None, timings=None, turn_id=None):
    if retrieval_queries:
        st.caption("检索式：" + " ｜ ".join(f"`{q}`" for q in retrieval_queries))
    if timings and timings.get("total") is not None:
        st.caption(
            f"耗时：检索 {timings.get('retrieval', 0):.0f} ms · "
            f"摘要 {timings.get('digest', 0):.0f} ms · "
            f"生成 {timings.get('llm', 0):.0f} ms · "
            f"总计 {timings.get('total', 0) / 1000:.1f} s"
        )
    if not cards:
        st.caption("本次回答没有可核验的 [S#] 原文引用。")
        return
    if turn_id:
        options = {c["sid"]: c for c in cards}
        sid = st.selectbox(
            "查看本轮引用的入库原文",
            list(options),
            format_func=lambda key: options[key]["label"],
            key=f"source_{turn_id}",
        )
        card = options[sid]
        st.text(card.get("text") or card["snippet"])
        st.caption("显示模型本轮看到的页内文本，可能有截断。引用编号仅在本轮有效。")
    else:
        for card in cards:
            st.markdown(f"**{card['label']}**")
            st.caption(card["snippet"])


def _answer_actions(msg):
    """把引用、问题和保存操作绑定在同一轮，回看历史时也能存笔记。"""
    turn_id = msg.get("turn_id")
    if msg.get("warning"):
        st.warning(msg["warning"])
    cards = msg.get("sources", [])
    if msg.get("retired"):
        st.caption("原论文已移除或换版，保留旧回答供查看，已停用原页跳转。")
    elif turn_id and cards:
        st.caption("点击编号定位原页。高亮显示本轮证据的开头，结论需结合上下文核对。")
        for start in range(0, len(cards), 3):
            for i, (col, card) in enumerate(zip(st.columns(3), cards[start : start + 3]), start):
                col.button(
                    f"[{card['sid']}] P{card['page']}",
                    help=card["paper"],
                    key=f"cite_{turn_id}_{i}",
                    on_click=open_source,
                    args=(
                        msg["topic"],
                        card["paper"],
                        card["page"],
                        card["snippet"].removesuffix("…"),
                        card["sid"] + " · 证据开头",
                        msg["scope"],
                    ),
                    use_container_width=True,
                )
    if cards or msg.get("retrieval_queries"):
        with st.expander("📚 引用来源与检索依据", expanded=False):
            _render_source_cards(
                msg.get("sources", []), msg.get("retrieval_queries"), msg.get("timings"), turn_id
            )
    if not turn_id:
        return
    if any(n["id"] == turn_id for n in st.session_state.notes):
        st.caption("已加入「我的笔记」")
        return
    with st.popover("📌 存笔记"):
        raw = st.text_input(
            "标签（可选）", placeholder="核心算法，实验结果", key=f"note_tags_{turn_id}"
        )
        if st.button("保存回答与来源", key=f"save_answer_{turn_id}"):
            answer = msg["content"]
            if msg.get("warning"):
                answer += "\n\n> " + msg["warning"]
            note = {
                "id": turn_id,
                "content": answer_note_content(answer, msg["sources"], msg["retrieval_queries"]),
                "question": msg["question"],
                "tags": [tag.strip() for tag in raw.replace("，", ",").split(",") if tag.strip()],
                "topic": msg["topic"],
                "ts": datetime.now().strftime("%Y-%m-%d %H:%M"),
            }
            st.session_state.notes.append(note)
            if personal_active():
                if sync_personal():
                    st.toast("已保存至个人文库")
            elif not cloud_allowed():
                st.toast("已保存到当前会话，刷新前请导出。")
            elif save_note_to_cloud(note):
                st.toast("已保存并同步到云端", icon="📌")
            else:
                st.toast("笔记已暂存，云端同步失败，可先导出备份", icon="⚠️")
            st.rerun()


def _run_turn(prompt, mode, t, topic_name, selected_scope, user_api_key, ss_api_key):
    if not t["chunks"] and not t["db"] and mode != "completeness":
        st.error("请先在左侧上传 PDF 或从检索页下载论文入库！")
        return

    if mode != "completeness" and not user_api_key:
        st.info("请先配置 DeepSeek API Key，再使用问答。")
        return
    history = chat_history_for_llm(st.session_state.chat_history, topic_name, selected_scope)
    turn_id = uuid.uuid4().hex
    st.session_state.chat_history.append(
        {"role": "user", "content": prompt, "topic": topic_name, "scope": selected_scope}
    )
    with st.chat_message("user"):
        st.markdown(prompt)

    with st.chat_message("assistant"):
        status_box = st.status("正在准备研读流程…", expanded=False)
        placeholder = st.empty()
        streamed = ""
        result = None
        try:
            events = qa.stream_qa(
                prompt,
                mode=mode,
                paper="" if selected_scope == SCOPE_ALL else selected_scope,
                papers=t["files"],
                chunks=t["chunks"],
                db=t["db"],
                manifests=st.session_state.get("paper_manifests", {}),
                topic_name=topic_name,
                api_key=user_api_key,
                ss_key=ss_api_key,
                history=history,
            )
            for event in events:
                if event["type"] == "stage":
                    status_box.update(label=event["label"], state="running")
                elif event["type"] == "delta":
                    streamed += event["text"]
                    placeholder.markdown(streamed)
                elif event["type"] == "done":
                    result = event["result"]

            if result is None:
                raise RuntimeError("问答内核未返回最终结果")
            placeholder.markdown(result.answer)
            for p, pages in result.missing_digest_pages.items():
                st.warning(
                    f"《{p}》摘要引用了 P{'、P'.join(map(str, pages))}，"
                    "但原文索引中没有这些页，无法提供原文核对。"
                )
            status_box.update(
                label=f"研读完成（共 {result.timings.get('total', 0) / 1000:.1f} 秒）",
                state="complete",
            )
            cards = result.source_cards if mode != "completeness" else []
            for card, source in zip(cards, result.cited_evidence):
                card["text"] = source.text
            warning = ""
            if result.invalid_citations_removed:
                warning = f"已移除 {len(result.invalid_citations_removed)} 个无效引用编号。请核对相关结论后再使用。"
            elif not cards and mode != "completeness":
                warning = "本轮没有可定位的原文引用，请勿直接作为论文证据。"
            message = {
                "role": "assistant",
                "content": result.answer,
                "question": prompt,
                "topic": topic_name,
                "scope": selected_scope,
                "turn_id": turn_id,
                "sources": cards,
                "retrieval_queries": result.retrieval_queries,
                "timings": result.timings,
                "warning": warning,
            }
            st.session_state.chat_history.append(message)
            if personal_active() and not sync_personal():
                st.warning("本轮问答暂未同步。" + st.session_state["_personal_error"])
            _answer_actions(message)
        except Exception as e:
            status_box.update(label="研读失败", state="error")
            logger.warning("chat_failed error=%s", type(e).__name__)
            st.error(model_error(e, "本轮研读失败，请检查资料和模型配置。"))


def render_read_tab(user_api_key, ss_api_key):
    t = active_topic_data()
    topic_name = st.session_state.active_topic

    launch = st.session_state.pop("launch_review", None)
    review_plan = launch[1] if launch and launch[0] == topic_name else None
    single = st.session_state.pop("launch_paper", None)
    if single and single[0] == topic_name and single[1] in t["files"]:
        st.session_state[f"read_scope_{topic_name}"] = single[1]
    if review_plan:
        st.session_state[f"read_scope_{topic_name}"] = SCOPE_ALL
    if review_plan:
        st.session_state.get("reader_views", {}).pop(topic_name, None)
    section_header("📖 研读空间")

    with st.container(border=True):
        c_ctrl, c_info = st.columns([2, 3])
        with c_ctrl:
            scope_options = [SCOPE_ALL] + t["files"]
            selected_scope = st.selectbox(
                "📚 阅读范围 (Scope)",
                scope_options,
                key=f"read_scope_{topic_name}",
                index=0,
                help="选择“全库”进行跨论文对比；选择“单篇”将只检索该论文内容，更省 Token 且更精准。",
            )
        with c_info:
            if selected_scope == SCOPE_ALL:
                st.caption(f"全库对比 · {len(t['files'])} 篇论文。切换阅读范围可查看各自的对话。")
            else:
                st.caption("单篇精读 · 只检索本篇并使用本篇的对话历史。")

    if t["files"]:
        with st.expander("🩺 资料体检（页级完整性）", expanded=False):
            manifests = st.session_state.get("paper_manifests", {})
            for paper in t["files"]:
                manifest = manifests.get(f"{topic_name}::{paper}")
                if not manifest:
                    manifest = reconstruct_manifest_from_chunks(paper, t["chunks"])
                if manifest.get("reconstructed"):
                    pages = manifest.get("text_pages") or []
                    span = f"P{pages[0]}–P{pages[-1]}" if pages else "无"
                    page_set = set(pages)
                    gaps = (
                        [p for p in range(pages[0], pages[-1] + 1) if p not in page_set]
                        if pages
                        else []
                    )
                    gap_text = (
                        "未发现中间缺页"
                        if not gaps
                        else "中间缺页 " + "、".join(f"P{p}" for p in gaps)
                    )
                    st.caption(
                        f"《{paper}》：按已入库 chunk 推断覆盖 {span}，{gap_text}；"
                        f"{manifest.get('chunks', 0)} 个 chunk。总页数需重新上传确认。"
                    )
                else:
                    low_quality = len(manifest.get("short_pages") or []) + len(
                        manifest.get("garbled_pages") or []
                    )
                    st.caption(
                        f"《{paper}》：总页数 {manifest.get('total_pages', 0)}，"
                        f"有文本 {len(manifest.get('text_pages') or [])} 页，"
                        f"空页 {len(manifest.get('empty_pages') or [])}，"
                        f"低质量 {low_quality}，{manifest.get('chunks', 0)} 个 chunk"
                    )

    view = view_for(topic_name, selected_scope, t["files"]) if t["files"] else None
    dual = False
    if view:
        toggle, picker = st.columns([1, 3])
        dual = toggle.toggle("双栏精读", value=view["visible"], key="dual_" + view["id"])
        if dual and selected_scope == SCOPE_ALL:
            paper = picker.selectbox(
                "左栏原文",
                t["files"],
                index=t["files"].index(view["paper"]),
                key="left_" + view["id"],
                label_visibility="collapsed",
            )
            if paper != view["paper"]:
                view.update(
                    paper=paper,
                    page=1,
                    ref="",
                    quote="",
                    back=False,
                    visible=True,
                    id=uuid.uuid4().hex,
                )
                st.rerun()
    if selected_scope == SCOPE_ALL and t["files"] and not dual:
        render_review_panel(topic_name, t, user_api_key, review_plan)
    if dual:
        left, right = st.columns([1.1, 1], gap="medium")
        with left.container(border=True):
            render_reader(topic_name, t, view, user_api_key)
        with right.container(border=True):
            st.markdown("#### 研读问答")
            st.caption(
                "当前向全库提问，左栏切换不影响检索范围。"
                if selected_scope == SCOPE_ALL
                else "仅使用当前论文回答，点击来源可回到对应页。"
            )
            _chat(t, topic_name, selected_scope, user_api_key, ss_api_key, True)
        if selected_scope == SCOPE_ALL:
            render_review_panel(topic_name, t, user_api_key)
    else:
        _chat(t, topic_name, selected_scope, user_api_key, ss_api_key, False)


def _chat(t, topic_name, selected_scope, user_api_key, ss_api_key, dual):
    b1, b2, _ = st.columns([1.2, 1.4, 0.1 if dual else 3])
    completeness_clicked = b1.button("🩺 资料体检报告", disabled=not t["files"])
    deep_dive_clicked = b2.button(
        "🔬 深度解读本篇",
        disabled=(selected_scope == SCOPE_ALL or not t["files"]),
        help=(
            "请先选择单篇论文范围"
            if selected_scope == SCOPE_ALL
            else "定向召回方法、实验、局限与结论章节"
        ),
    )
    if selected_scope == SCOPE_ALL:
        b2.caption("选择单篇后可深度解读")

    pending_action = None
    if completeness_clicked:
        pending_action = ("请生成当前范围的资料完整性体检报告。", "completeness")
    elif deep_dive_clicked:
        pending_action = ("请对本篇论文做结构化深度解读。", "deep_dive")

    topic_history = filter_chat_history(
        st.session_state.chat_history, topic_name, roles=("user", "assistant")
    )
    topic_history = [m for m in topic_history if m.get("scope", selected_scope) == selected_scope]
    transcript = st.container(height=520) if dual else st.container()
    with transcript:
        if not topic_history:
            with st.chat_message("assistant"):
                st.markdown(
                    f"👋 我是你的 DeepSeek 研读助手。当前主题库中有 **{len(t['files'])}** 篇论文。"
                )
                if t["files"]:
                    st.markdown(
                        "你可以问我：\n- *这篇论文的核心方法是什么？* (建议选择单篇范围)\n"
                        "- *对比不同论文的方法与实验结果差异* (建议选择全库范围)"
                    )

        for msg in topic_history:
            with st.chat_message(msg["role"]):
                st.markdown(msg["content"])
                if msg.get("role") == "assistant":
                    _answer_actions(msg)

    chat_prompt = st.chat_input("输入问题...")
    if chat_prompt:
        mode = "completeness" if is_completeness_question(chat_prompt) else "chat"
        pending_action = (chat_prompt, mode)

    if pending_action:
        prompt, mode = pending_action
        with transcript:
            _run_turn(prompt, mode, t, topic_name, selected_scope, user_api_key, ss_api_key)
