"""Tab 2：研读空间（单篇精读 / 多篇对比 / 自由问答）。"""

import uuid
from datetime import datetime

import streamlit as st

from services import qa
from services.context import (
    chat_history_for_llm,
    cited_page_coverage,
    collect_cited_chunks,
    expand_to_pages,
    filter_chat_history,
    format_digests,
    get_paper_digests,
    is_completeness_question,
)
from services.llm import get_deepseek_llm
from services.log import get_logger
from services.notes import save_note_to_cloud
from services.pdf import reconstruct_manifest_from_chunks
from services.vectorstore import active_topic_data
from ui.layout import section_header

logger = get_logger("ui.read")
SCOPE_ALL = "🌐 全库综合 (对比/综述)"


def _render_source_cards(cards, retrieval_queries=None, timings=None):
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
    for card in cards:
        st.markdown(f"**{card['label']}**")
        st.caption(card["snippet"])


def _run_turn(prompt, mode, t, topic_name, selected_scope, user_api_key, ss_api_key):
    if not t["db"] and mode != "completeness":
        st.error("请先在左侧上传 PDF 或从检索页下载论文入库！")
        return

    history = chat_history_for_llm(st.session_state.chat_history, topic_name)
    st.session_state.chat_history.append({"role": "user", "content": prompt, "topic": topic_name})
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
            if mode != "completeness":
                with st.expander("📚 引用来源与检索依据", expanded=False):
                    _render_source_cards(cards, result.retrieval_queries, result.timings)
            st.session_state.chat_history.append(
                {
                    "role": "assistant",
                    "content": result.answer,
                    "topic": topic_name,
                    "sources": cards,
                    "retrieval_queries": result.retrieval_queries,
                    "timings": result.timings,
                }
            )
            st.session_state.pending_note = {"content": result.answer, "question": prompt}
        except Exception as e:
            status_box.update(label="研读失败", state="error")
            logger.exception("chat_failed topic=%s error=%s", topic_name, e)
            st.error(f"发生错误: {str(e)}")


def render_read_tab(user_api_key, ss_api_key):
    t = active_topic_data()
    topic_name = st.session_state.active_topic

    section_header("📖 研读空间")

    with st.container(border=True):
        c_ctrl, c_info = st.columns([2, 3])
        with c_ctrl:
            scope_options = [SCOPE_ALL] + t["files"]
            selected_scope = st.selectbox(
                "📚 阅读范围 (Scope)",
                scope_options,
                index=0,
                help="选择“全库”进行跨论文对比；选择“单篇”将只检索该论文内容，更省 Token 且更精准。",
            )
        with c_info:
            if selected_scope == SCOPE_ALL:
                st.caption(f"🚀 当前模式：检索所有 {len(t['files'])} 篇论文")
            else:
                st.caption("🎯 当前模式：**专注研读** (已屏蔽其他论文干扰)")

    st.divider()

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

    if selected_scope == SCOPE_ALL and t["files"]:
        with st.expander("📊 多文献结构化对比与综述生成 (Hybrid RAG 赋能)", expanded=False):
            st.markdown(
                "支持勾选多篇论文，系统将自动提取各项特征并渲染结构化矩阵，同时生成**带真实原文引证与段落脚标**的文献综述。"
            )
            matrix_papers = st.multiselect(
                "📌 勾选需对比的文献（建议 2-5 篇，避免超量）",
                t["files"],
                default=t["files"][:3] if len(t["files"]) >= 2 else t["files"],
            )

            if st.button("🚀 抽取文献生成矩阵与综述", use_container_width=True) and matrix_papers:
                with st.spinner(
                    "🧠 正在提取文献片段，构建对比矩阵及追溯综述初稿（这可能需要一些时间，请耐心等待）..."
                ):
                    try:
                        digests = get_paper_digests(
                            matrix_papers,
                            t["chunks"],
                            user_api_key,
                            ss_api_key,
                            with_meta=True,
                        )
                        coverage = []
                        for p in matrix_papers:
                            info = digests[p]
                            pages = info.get("pages") or []
                            if pages:
                                coverage.append(
                                    f"{p}：{info.get('chunk_count', 0)} 段（P{pages[0]}–P{pages[-1]}）"
                                )
                                if info.get("chunk_count", 0) < 5:
                                    st.warning(
                                        f"《{p}》仅提取到 {info.get('chunk_count', 0)} 个片段"
                                        f"（P{pages[0]}–P{pages[-1]}），矩阵可能不完整；"
                                        "建议重新上传文本版 PDF 或先做 OCR。"
                                    )
                            else:
                                coverage.append(f"{p}：0 段")
                                st.warning(f"《{p}》没有可用片段，无法生成完整矩阵；请确认已入库。")
                        st.caption("📎 本次抽取覆盖：" + "；".join(coverage))
                        digest_text = format_digests(digests)

                        cited_lines = []
                        for p in matrix_papers:
                            digest = digests[p].get("digest", "")
                            cited = collect_cited_chunks(
                                p,
                                t["chunks"],
                                digest,
                                max_chunks=10 if len(matrix_papers) <= 3 else 6,
                            )
                            cited = expand_to_pages(
                                cited,
                                t["chunks"],
                                max_pages=8,
                                max_chars_per_page=3500,
                                max_total_chars=18000,
                            )
                            if cited:
                                cited_lines.append(f"【{p}】")
                                for d in cited:
                                    page = int(d.metadata.get("page", 0) or 0) + 1
                                    text = d.page_content.replace("\n", " ").strip()
                                    cited_lines.append(f"[P{page}] {text}")
                            _, _, missing = cited_page_coverage(
                                [c for c in t["chunks"] if c.metadata.get("source_paper") == p],
                                digest,
                            )
                            if missing:
                                st.warning(
                                    f"《{p}》摘要引用了 P{'、P'.join(map(str, missing))}，"
                                    "但原文索引中没有这些页，无法提供原文核对。"
                                )
                        cited_text = "\n".join(cited_lines)

                        llm = get_deepseek_llm(user_api_key, temperature=0.1)
                        matrix_prompt = (
                            "你是一位资深的AI顶会审稿人与学术研究员。请仔细阅读以下每篇论文的结构化摘要"
                            "（由全文代表性片段抽取，含页码证据），完成以下两项任务：\n\n"
                            "### 任务一：结构化对比矩阵 (Markdown Table)\n"
                            "请严格提取各论文的核心特征，输出一个对比表格，**表头必须且只能包含以下五列："
                            "论文名称、创新点、基准数据集、SOTA 指标、局限性**。\n"
                            "优先使用结构化摘要中的字段；若摘要明确写“论文未报告”，矩阵填“论文未报告”；"
                            "只有摘要和引用页证据都缺失时才填“资料未覆盖”。\n\n"
                            "### 任务二：带溯源的学术综述初稿\n"
                            "基于上述摘要与关键证据，撰写一段连贯的学术综述（约400-500字），"
                            "梳理这些文献的研究方法演进与优劣势。"
                            "综述中的每一条结论，必须使用摘要中真实出现的页码进行引用溯源，"
                            "格式例如：`（《某文献名》[P页码]）`。禁止编造未在资料中出现的指标或事实。\n\n"
                            f"### 论文结构化摘要（仅以此为准）：\n{digest_text}\n\n"
                            f"### 摘要引用页原文（用于核对页码与指标）：\n{cited_text or '（无）'}"
                        )

                        res_matrix = llm.invoke(matrix_prompt)
                        st.markdown(res_matrix.content)
                        new_note = {
                            "id": str(uuid.uuid4())[:8],
                            "content": res_matrix.content,
                            "question": f"多文献结构化对比与综述生成：{', '.join(matrix_papers)}",
                            "tags": ["结构化对比矩阵", "溯源文献综述", "混合检索"],
                            "topic": topic_name,
                            "ts": datetime.now().strftime("%Y-%m-%d %H:%M"),
                        }
                        st.session_state.notes.append(new_note)
                        if save_note_to_cloud(new_note):
                            st.success("✅ 矩阵与综述生成完毕！已自动保存至「📌 我的笔记」。")
                        else:
                            st.warning("⚠️ 内容已保存在当前页面，但云端同步失败，稍后将自动重试。")
                    except Exception as e:
                        logger.exception(
                            "matrix_generation_failed topic=%s error=%s", topic_name, e
                        )
                        st.error(f"生成失败，请检查网络或日志：{e}")
        st.divider()

    b1, b2, _ = st.columns([1.2, 1.4, 3])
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

    topic_history = filter_chat_history(st.session_state.chat_history, topic_name)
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
            if msg.get("role") == "assistant" and msg.get("sources"):
                with st.expander("📚 引用来源与检索依据", expanded=False):
                    _render_source_cards(
                        msg["sources"], msg.get("retrieval_queries"), msg.get("timings")
                    )

    chat_prompt = st.chat_input("输入问题...")
    if chat_prompt:
        mode = "completeness" if is_completeness_question(chat_prompt) else "chat"
        pending_action = (chat_prompt, mode)

    if pending_action:
        prompt, mode = pending_action
        _run_turn(prompt, mode, t, topic_name, selected_scope, user_api_key, ss_api_key)

    if st.session_state.pending_note:
        st.markdown("---")
        c_note_1, c_note_2 = st.columns([5, 1])
        with c_note_1:
            note_tags = st.text_input(
                "给刚才的回答加个标签？(可选)",
                placeholder="例如: 核心算法, 实验结果",
                key="quick_note_tag",
            )
        with c_note_2:
            st.write("")
            if st.button("📌 存笔记"):
                tags = [t.strip() for t in note_tags.split(",")] if note_tags else []
                new_note = {
                    "id": str(uuid.uuid4())[:8],
                    "content": st.session_state.pending_note["content"],
                    "question": st.session_state.pending_note["question"],
                    "tags": tags,
                    "topic": st.session_state.active_topic,
                    "ts": datetime.now().strftime("%Y-%m-%d %H:%M"),
                }
                st.session_state.notes.append(new_note)
                st.session_state.pending_note = None
                if save_note_to_cloud(new_note):
                    st.toast("笔记已保存并同步到云端！", icon="🎉")
                else:
                    st.toast("笔记已保存到本页，云端同步失败，稍后自动重试", icon="⚠️")
                st.rerun()
