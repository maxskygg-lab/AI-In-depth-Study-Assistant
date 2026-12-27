"""Tab 1：学术检索与文献图谱。"""

import html
import itertools
import math
import os
import re
import tempfile
import time
import uuid
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime

import arxiv
import numpy as np
import requests
import streamlit as st

from services.bibliography import bibtex, paper_record, ris
from services.project import arxiv_key, project_state
from services.search import build_query, rank_results
from ui.workspace import HOME, navigate, screening_controls
from services.embeddings import get_embeddings_model
from services.llm import get_one_line_contribution, get_paper_score
from services.log import get_logger
from services.pdf import add_arxiv_paper, download_arxiv_pdf_direct
from services.config import PINECONE_API_KEY
from services.topics import save_topics_to_cloud
from services.semantic_scholar import (
    fetch_graph_data,
    smart_fetch_citations,
)
from services.utils import convert_to_excel, get_pure_arxiv_id
from ui.graph import render_connected_graph
from ui.layout import section_header

logger = get_logger("ui.search")


def _esc(value):
    """转义后再拼进 unsafe_allow_html 的 HTML，防止外部文本注入标记。"""
    return html.escape(str(value if value is not None else ""))


def _prepare_batch(raw, params, ss_key):
    items = [{"obj": r, "citations": None} for r in raw]
    if not items or params["quick"]:
        return items
    if "引用量" not in params["mode"]:
        with st.spinner("正在计算本地语义相似度…"):
            try:
                model = get_embeddings_model()
                vec = np.array(model.embed_query(params["text"]))
                docs = np.array(model.embed_documents([r.summary for r in raw]))
                norms = np.linalg.norm(docs, axis=1) * np.linalg.norm(vec)
                for item, score, norm in zip(items, docs @ vec, norms):
                    if norm > 0:
                        item["sim_score"] = float(score / norm) * 100
            except Exception as exc:
                logger.warning("semantic_score_failed error=%s", type(exc).__name__)
                st.warning("暂时无法计算语义相似度，将使用 arXiv 原始顺序或引用与年份排序。")
    with st.spinner("正在查询引用量…"):
        counts = smart_fetch_citations(items, ss_key=ss_key)
        for item in items:
            item["citations"] = counts.get(item["obj"].entry_id)
    return items


def render_search_tab(user_api_key, ss_api_key):
    topic = st.session_state.active_topic
    plan, screens, _ = project_state(st.session_state.notes, topic)
    launch = st.session_state.pop("launch_query", None)
    launched = bool(launch and launch[0] == topic)
    if launched:
        st.session_state.search_box = launch[1]
    section_header("学术检索", badge=f"本主题已筛选 {len(screens)} 篇")
    if plan:
        st.caption("研究问题　" + plan["question"])

    if "search_box" not in st.session_state:
        st.session_state.search_box = st.session_state.suggested_query
    with st.container(border=True):
        sq1, sq2 = st.columns([4, 2])
        with sq1:
            search_query = st.text_input(
                "关键词",
                key="search_box",
                placeholder="输入关键词，例如: education robot",
                label_visibility="collapsed",
            )
        with sq2:
            sort_mode = st.selectbox(
                "排序",
                [
                    "快速浏览",
                    "🔥 相关性",
                    "🌟 综合(相关+影响力)",
                    "💎 影响力优先",
                    "📅 最新",
                    "📈 引用量",
                ],
                label_visibility="collapsed",
            )

        rel_w = 1.0
        if sort_mode == "快速浏览":
            st.caption("按 arXiv 相关性先取 20 篇，跳过本地模型和引用查询。可切换排序后重新检索。")
        if sort_mode in ["🌟 综合(相关+影响力)", "💎 影响力优先"]:
            # 根据选择的模式，给予不同的初始滑块位置（综合默认60%，影响力优先默认20%）
            default_rel = 60 if "综合" in sort_mode else 20
            rel_weight_pct = st.slider(
                "⚖️ 自定义权重配比 (任意调节，左拉看重影响力，右拉看重相关性)",
                min_value=0,
                max_value=100,
                value=default_rel,
                step=1,
                format="相关性 %d%%",
            )
            rel_w = rel_weight_pct / 100.0
            st.caption(
                f"语义相似度 {rel_w:.0%} · 引用量与发表年份 {1-rel_w:.0%}。排序分数不代表研究质量。"
            )

        with st.expander("⚙️ 高级筛选 (学科/期刊)"):
            adv1, adv2 = st.columns(2)
            with adv1:
                category_options = {
                    "所有学科": "",
                    "计算机科学 (Computer Science)": "cs.*",
                    "物理学 (Physics)": "(physics.* OR astro-ph.* OR cond-mat.* OR gr-qc.* OR hep-ex.* OR hep-lat.* OR hep-ph.* OR hep-th.* OR nucl-ex.* OR nucl-th.* OR quant-ph.*)",
                    "数学 (Mathematics)": "math.*",
                    "统计学 (Statistics)": "stat.*",
                    "电气工程与系统科学 (EESS)": "eess.*",
                    "定量生物学 (Quantitative Biology)": "q-bio.*",
                    "定量金融 (Quantitative Finance)": "q-fin.*",
                    "经济学 (Economics)": "econ.*",
                }
                selected_category = st.selectbox("学科分类过滤", list(category_options.keys()))
            with adv2:
                journal_query = st.text_input(
                    "期刊/杂志/会议名称 (选填)", placeholder="例如: Nature, IEEE,ACM,CVPR,NIPS"
                )

        search_clicked = st.button("🚀 检索", use_container_width=True, type="primary")

    if (search_clicked or launched) and search_query.strip():
        with st.spinner("正在向 ArXiv 请求数据..."):
            try:
                asort = arxiv.SortCriterion.Relevance
                if "最新" in sort_mode:
                    asort = arxiv.SortCriterion.SubmittedDate

                refined = build_query(
                    search_query, category_options[selected_category], journal_query
                )
                params = {
                    "query": refined,
                    "text": search_query,
                    "mode": sort_mode,
                    "weight": rel_w,
                    "quick": sort_mode == "快速浏览",
                }
                limit = 20 if params["quick"] else 100

                # --- 429 防崩溃重试机制 ---
                max_retries = 3
                raw = []
                for attempt in range(max_retries):
                    try:
                        raw_gen = arxiv.Client().results(
                            arxiv.Search(query=refined, max_results=2000, sort_by=asort)
                        )
                        raw = list(itertools.islice(raw_gen, limit))
                        break
                    except Exception as e:
                        if "429" in str(e) and attempt < max_retries - 1:
                            time.sleep(3)
                            continue
                        else:
                            raise e

                # --- 新增辅助提示：针对零结果给出清晰引导 ---
                if not raw:
                    st.warning(
                        "⚠️ 未找到匹配论文。建议：1. 缩减关键词 2. 清空‘期刊名称’筛选框 3. 检查学科分类是否选错。"
                    )

                results = _prepare_batch(raw, params, ss_api_key)
                rank_results(results, sort_mode, rel_w)
                st.session_state.update(
                    search_results=results,
                    search_generator=raw_gen if len(raw) == limit else None,
                    last_search=params,
                    suggested_query=search_query,
                    focus_paper_id=None,
                    contributions_cache={},
                    search_page=1,
                    ready_zip_path=None,
                )
            except Exception as exc:
                logger.warning("arxiv_search_failed error=%s", type(exc).__name__)
                st.error("本次检索失败，请稍后重试。如有下方结果，来自上一次成功检索。")

    params = st.session_state.get("last_search") or {}
    if params:
        st.caption(f"当前结果 · {params['mode']}　｜　{params['query']}")
    if plan and plan["project"]["plan"].get("criteria"):
        st.info("筛选标准　" + plan["project"]["plan"]["criteria"])

    # ── 图谱区：聚焦论文在列表中时就地渲染（贴在论文卡片下方），否则回退到列表上方 ──
    def render_graph_section():
        section_header("📊 文献关联图谱")
        min_cf = st.slider("最低引用数过滤", 0, 200, 5, step=1, key="graph_cite_filter")
        graph_err = None
        graph_status = None
        with st.spinner("加载图谱…"):
            try:
                g_data = fetch_graph_data(st.session_state.focus_paper_id, ss_key=ss_api_key)
            except requests.RequestException as e:
                g_data = None
                graph_err = str(e)
                graph_status = getattr(getattr(e, "response", None), "status_code", None)

        if not g_data:
            st.warning(f"⚠️ 暂时无法获取图谱：{graph_err or '无数据'}")
            if graph_status == 403:
                st.info("403 表示 SS_API_KEY 已失效，请重新申请后填入 Secrets。")
        else:
            gc_graph, gc_info = st.columns([1.6, 1])
            with gc_graph:
                clicked_id, all_details = render_connected_graph(g_data, min_cite_filter=min_cf)
                sid = g_data.get("paperId", "root")
                if sid in all_details:
                    all_details[sid]["arxiv_id"] = get_pure_arxiv_id(
                        st.session_state.focus_paper_id
                    )
                if not (clicked_id and clicked_id in all_details):
                    st.caption("👆 点击节点 → 右侧看完整详情 | 🔴 当前  🟢 引用本文  🔵 本文引用")

            with gc_info:
                if clicked_id and clicked_id in all_details:
                    info = all_details[clicked_id]
                    st.markdown(
                        f"""
                        <div class="wb-panel">
                            <div class="wb-panel__title">📑 {_esc(info['title'])}</div>
                            <div class="wb-panel__meta">
                                <span class="wb-chip">📅 {_esc(info['year'] or '年份未知')}</span>
                                <span class="wb-chip">🔥 {_esc(info['cites'])} 引用</span>
                            </div>
                            <div class="wb-panel__abstract">{_esc(info['abstract'])}</div>
                        </div>
                        """,
                        unsafe_allow_html=True,
                    )
                    st.markdown("")
                    target_topic = st.selectbox(
                        "加入主题",
                        list(st.session_state.topics.keys()),
                        index=list(st.session_state.topics.keys()).index(
                            st.session_state.active_topic
                        ),
                        key="graph_topic_sel",
                        label_visibility="collapsed",
                    )
                    arxiv_id = info.get("arxiv_id")
                    ga, gb, gc = st.columns(3)
                    with ga:
                        if arxiv_id and st.button(
                            "⬇️ 入库",
                            type="primary",
                            use_container_width=True,
                            key="ginfo_dl",
                            disabled=not PINECONE_API_KEY,
                        ):
                            with st.spinner("下载中..."):
                                try:
                                    if add_arxiv_paper(
                                        arxiv_id,
                                        info["title"],
                                        user_api_key,
                                        topic_name=target_topic,
                                    ):
                                        save_topics_to_cloud()
                                        st.success("✅ 入库成功！")
                                        st.balloons()
                                except Exception as e:
                                    st.error(str(e))
                        elif not arxiv_id:
                            st.caption("暂无全文")
                    with gb:
                        st.link_button("🌐 SS", info["url"], use_container_width=True)
                    with gc:
                        if info.get("arxiv_id") and st.button(
                            "🕸️ 展开", use_container_width=True, key="ginfo_expand"
                        ):
                            st.session_state.focus_paper_id = info["arxiv_id"]
                            st.rerun()
                else:
                    st.markdown(
                        """<div class="wb-empty">
                            <div class="wb-empty__icon">🕸️</div>
                            <div>点击左侧图谱中的节点<br>在这里查看论文完整详情</div>
                        </div>""",
                        unsafe_allow_html=True,
                    )

    # 聚焦的论文不在当前检索列表里（例如点了图谱中的引用节点）时，图谱仍显示在列表上方
    _focus_id = st.session_state.focus_paper_id
    if _focus_id and not any(
        item["obj"].entry_id == _focus_id for item in st.session_state.search_results
    ):
        render_graph_section()

    # ── 检索结果列表 ──
    if st.session_state.search_results:
        section_header(
            f"📋 检索结果（已加载 {len(st.session_state.search_results)} 篇）",
            badge=f"⚡ 缓存 {len(st.session_state.citations_global_cache)} 篇",
        )

        with st.expander("引用导出 · BibTeX / RIS"):
            results = {item["obj"].entry_id: item for item in st.session_state.search_results}
            chosen = st.multiselect(
                "选择需要引用的论文",
                list(results),
                format_func=lambda uid: results[uid]["obj"].title,
                placeholder="留空导出全部已加载的论文",
            )
            selected = [results[uid] for uid in chosen] if chosen else list(results.values())
            st.caption(f"共 {len(selected)} 条 arXiv 预印本记录。投稿前请核对正式发表版本与 DOI。")
            bib, zotero = st.columns(2)
            bib.download_button(
                "下载 BibTeX · LaTeX",
                bibtex(selected),
                "references.bib",
                "application/x-bibtex",
                use_container_width=True,
            )
            zotero.download_button(
                "下载 RIS · Zotero / EndNote",
                ris(selected),
                "references.ris",
                "application/x-research-info-systems",
                use_container_width=True,
            )

        with st.expander("批量操作 · Excel、AI 评分与 PDF 打包"):
            col_excel, col_score, col_pdf = st.columns(3)

            with col_excel:
                with st.container(border=True):
                    st.write("📊 **导出数据**")
                    st.download_button(
                        label="📥 下载 Excel 表格",
                        data=convert_to_excel(st.session_state.search_results),
                        file_name=f"ArXiv_Search_{datetime.now().strftime('%m%d_%H%M')}.xlsx",
                        mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                        use_container_width=True,
                    )

            with col_score:
                with st.container(border=True):
                    score_num = st.number_input(
                        "⭐ **打分数量 (篇)**",
                        min_value=1,
                        max_value=max(1, len(st.session_state.search_results)),
                        value=min(20, len(st.session_state.search_results)),
                        step=1,
                        key="batch_score_n",
                    )
                    if st.button(f"🚀 开始打分 (前 {score_num} 篇)", use_container_width=True):
                        with st.spinner(
                            f"🚀 正在后台并行请求 DeepSeek 给前 {score_num} 篇打分，请耐心等待..."
                        ):
                            to_process = st.session_state.search_results[:score_num]
                            pending = [
                                p
                                for p in to_process
                                if p["obj"].title[:60] not in st.session_state.score_cache
                            ]
                            if pending:
                                with ThreadPoolExecutor(max_workers=5) as pool:
                                    futures = {
                                        pool.submit(
                                            get_paper_score,
                                            p["obj"].entry_id,
                                            p["obj"].title,
                                            p["obj"].summary,
                                            user_api_key,
                                            ss_api_key,
                                        ): p["obj"].title[:60]
                                        for p in pending
                                    }
                                    for future in as_completed(futures):
                                        key = futures[future]
                                        try:
                                            st.session_state.score_cache[key] = future.result()
                                        except Exception as e:
                                            logger.debug(
                                                "paper_score_task_failed title=%s error=%s", key, e
                                            )
                                            st.session_state.score_cache[key] = "（打分失败）"
                        st.success(f"✅ 前 {score_num} 篇论文已打分完毕！")
                        time.sleep(2)
                        st.rerun()

            with col_pdf:
                with st.container(border=True):
                    st.write("📦 **下载原文范围 (篇)**")
                    c_dl_1, c_dl_2 = st.columns(2)
                    with c_dl_1:
                        dl_start = st.number_input(
                            "从第",
                            min_value=1,
                            max_value=max(1, len(st.session_state.search_results)),
                            value=1,
                            step=1,
                            key="batch_dl_start",
                        )
                    with c_dl_2:
                        dl_end = st.number_input(
                            "到第",
                            min_value=dl_start,
                            max_value=max(dl_start, len(st.session_state.search_results)),
                            value=max(
                                dl_start, min(dl_start + 9, len(st.session_state.search_results))
                            ),
                            step=1,
                            key="batch_dl_end",
                        )

                    if st.button(f"🔄 打包 ZIP ({dl_start}-{dl_end} 篇)", use_container_width=True):
                        # ==========================
                        # ==========================
                        import zipfile

                        # 使用硬盘临时文件替代内存缓冲
                        temp_zip_path = os.path.join(
                            tempfile.gettempdir(), f"arxiv_batch_{uuid.uuid4().hex[:8]}.zip"
                        )
                        to_dl = st.session_state.search_results[dl_start - 1 : dl_end]
                        dl_total = len(to_dl)

                        # 使用状态文本与进度条，保证网页实时与后台通讯
                        status_text = st.empty()
                        progress_bar = st.progress(0)

                        with zipfile.ZipFile(temp_zip_path, "w", zipfile.ZIP_DEFLATED) as zf:
                            for idx, item in enumerate(to_dl):
                                res = item["obj"]
                                status_text.text(
                                    f"📥 正在提取并压缩 ({idx+1}/{dl_total}): {res.title[:25]}..."
                                )
                                try:
                                    # 增加 1.5 秒安全休眠，防高并发触发 ArXiv 的防 DDoS 封锁
                                    time.sleep(1.5)
                                    p_path = download_arxiv_pdf_direct(res.entry_id)
                                    safe_title = re.sub(r'[\\/*?:"<>|]', "", res.title)[:50]
                                    # 文件名加上原始排名序号，方便对应
                                    filename = f"{dl_start + idx}_{safe_title}.pdf"
                                    zf.write(p_path, arcname=filename)
                                    os.remove(p_path)
                                except Exception as e:
                                    logger.debug(
                                        "pdf_pack_skip title=%s error=%s", res.title[:60], e
                                    )
                                # 每次循环更新进度，维持前端存活
                                progress_bar.progress((idx + 1) / dl_total)

                        status_text.text("✅ 打包完成！正在生成最终下载链接...")

                        # 保留文件路径，而不是将几百兆数据塞进内存变量
                        st.session_state.ready_zip_path = temp_zip_path
                        st.session_state.ready_zip_name = f"ArXiv_PDFs_{dl_start}to{dl_end}_{datetime.now().strftime('%m%d_%H%M')}.zip"
                        # ==========================
                        # ==========================

                    # 如果缓存里有打包好的文件路径，打开文件流供按钮下载，零内存占用！
                    if st.session_state.get("ready_zip_path") and os.path.exists(
                        st.session_state.get("ready_zip_path")
                    ):
                        with open(st.session_state.ready_zip_path, "rb") as f:
                            st.download_button(
                                label="✅ 点击下载压缩包",
                                data=f,
                                file_name=st.session_state.ready_zip_name,
                                mime="application/zip",
                                use_container_width=True,
                                type="primary",
                            )

        results = st.session_state.search_results
        pages = math.ceil(len(results) / 10)
        nav, home = st.columns([2, 1])
        page = nav.selectbox(
            "结果页",
            list(range(1, pages + 1)),
            format_func=lambda p: f"第 {p} / {pages} 页　·　每页 10 篇",
            key="search_page",
            label_visibility="collapsed",
        )
        home.button("回工作台查看清单", on_click=navigate, args=(HOME,), use_container_width=True)
        start = (page - 1) * 10
        for i, item in enumerate(results[start : start + 10], start):
            res = item["obj"]
            cites = item["citations"]
            cite_html = (
                f"<span class='cite-badge'>{cites}</span>"
                if cites is not None
                else "<span class='cite-loading'>未获取</span>"
            )
            is_focused = st.session_state.focus_paper_id == res.entry_id
            prior = screens.get(arxiv_key(res.entry_id))
            flag = f"【{prior['project']['decision']}】" if prior else ""
            with st.expander(
                f"#{i+1} {flag}{res.title} ({res.published.year})", expanded=is_focused
            ):
                sim_display = (
                    f" | 语义相似度 {item['sim_score']:.1f}" if "sim_score" in item else ""
                )
                st.markdown(
                    f"**{_esc(', '.join([a.name for a in res.authors]))}** | "
                    f"{res.published.strftime('%Y-%m-%d')} | 引用：{cite_html}{sim_display}",
                    unsafe_allow_html=True,
                )
                ck = res.title[:60]
                cc, cg, cs = st.columns([4, 1, 1])
                with cc:
                    box_content = ""
                    if ck in st.session_state.contributions_cache:
                        box_content += (
                            f"💡 <b>贡献:</b> {_esc(st.session_state.contributions_cache[ck])}<br>"
                        )
                    else:
                        box_content += (
                            "💡 <span style='color:#aaa;'>点击右侧 ✨ 生成核心贡献摘要</span><br>"
                        )
                    if ck in st.session_state.score_cache:
                        box_content += f"⭐ <b>评分:</b> {_esc(st.session_state.score_cache[ck])}"
                    else:
                        box_content += (
                            "⭐ <span style='color:#aaa;'>点击右侧 ⭐ 获取SS综合打分</span>"
                        )
                    st.markdown(
                        f'<div class="contribution-box">{box_content}</div>', unsafe_allow_html=True
                    )
                with cg:
                    if st.button("✨ 摘要", key=f"contrib_{i}", disabled=not user_api_key):
                        with st.spinner("分析..."):
                            get_one_line_contribution(res.summary, res.title, user_api_key)
                        st.rerun()
                with cs:
                    if st.button("⭐ 打分", key=f"score_{i}", disabled=not user_api_key):
                        with st.spinner("获取SS数据并打分..."):
                            score = get_paper_score(
                                res.entry_id, res.title, res.summary, user_api_key, ss_api_key
                            )
                            st.session_state.score_cache[ck] = score
                        st.rerun()
                st.markdown(
                    f'<div class="abstract-box"><b>摘要：</b>{_esc(res.summary.replace(chr(10), " "))}</div>',
                    unsafe_allow_html=True,
                )
                with st.popover("调整筛选" if prior else "记录筛选决定"):
                    screening_controls(
                        paper_record(res),
                        prior,
                        params.get("query", ""),
                        f"result_{topic}_{i}_{res.entry_id}",
                    )
                b1, b2, b3 = st.columns(3)
                with b1:
                    st.markdown(f"[🔗 ArXiv]({res.entry_id})")
                with b2:
                    if st.button("⬇️ 下载入库", key=f"dl_{i}", disabled=not PINECONE_API_KEY):
                        with st.spinner("下载解析..."):
                            try:
                                if add_arxiv_paper(res.entry_id, res.title, user_api_key):
                                    save_topics_to_cloud()
                                    st.success("入库成功！")
                            except Exception as e:
                                st.error(str(e))
                with b3:
                    lbl = (
                        "🕸️ 图谱 ⚡"
                        if res.entry_id in st.session_state.preload_done_ids
                        else "🕸️ 图谱"
                    )
                    if st.button(lbl, key=f"graph_{i}"):
                        st.session_state.focus_paper_id = res.entry_id
                        st.rerun()

                # 图谱直接渲染在这篇论文的卡片里，避免“论文在下面、图在上面”
                if is_focused:
                    render_graph_section()

    if st.session_state.search_generator and params:
        limit = 20 if params["quick"] else 100
        if st.button(f"继续加载 {limit} 篇", use_container_width=True):
            with st.spinner("正在加载同一检索式的后续结果…"):
                try:
                    raw = list(itertools.islice(st.session_state.search_generator, limit))
                    batch = _prepare_batch(raw, params, ss_api_key)
                    st.session_state.search_results.extend(batch)
                    rank_results(st.session_state.search_results, params["mode"], params["weight"])
                    if len(raw) < limit:
                        st.session_state.search_generator = None
                    st.rerun()
                except Exception as exc:
                    logger.warning("load_more_failed error=%s", type(exc).__name__)
                    st.warning("加载失败，已保留当前结果。")
