"""研读空间里的证据复核与综述工作区。"""

import hashlib
import re
import uuid
from datetime import datetime

import streamlit as st

from services import review
from services.llm import get_deepseek_llm, model_error
from services.access import cloud_allowed, personal_active
from services.personal import sync_personal
from ui.reader import open_source
from services.log import get_logger
from services.notes import save_note_to_cloud
from services.project import project_state
from ui.workspace import argue_current_matrix

logger = get_logger("ui.review")


def _signature(chunks, papers):
    digest = hashlib.sha256()
    for doc in chunks:
        md = doc.metadata
        if md.get("source_paper") in papers:
            key = (md["source_paper"], md.get("page"), md.get("chunk_index"), doc.page_content)
            digest.update(repr(key).encode())
    return digest.hexdigest()


def _extract(papers, chunks, fields, focus, api_key):
    llm = get_deepseek_llm(api_key, temperature=0)
    cells, coverage = [], []
    progress = st.progress(0)
    for i, paper in enumerate(papers):
        progress.progress(i / len(papers), text=f"正在核对第 {i + 1}/{len(papers)} 篇 · {paper}")
        try:
            row, count = review.extract_row(llm, paper, chunks, fields, focus, len(cells))
            coverage.append(f"{paper} · {count} 段")
        except Exception as exc:
            logger.warning("review_row_failed paper=%s error=%s", paper, type(exc).__name__)
            if getattr(exc, "status_code", None) in (401, 402, 404, 429):
                raise
            row = [review.Cell(paper, field, "抽取失败") for field in fields]
            coverage.append(f"{paper} · 抽取失败，请检查模型配置或重试")
        cells.extend(row)
    progress.empty()
    return {
        "id": uuid.uuid4().hex,
        "request": (papers, fields, focus),
        "signature": _signature(chunks, papers),
        "cells": cells,
        "coverage": coverage,
        "draft": "",
        "excluded": [],
        "dropped": 0,
    }


def _save(topic, report, content):
    papers, _, focus = report["request"]
    note = {
        "id": uuid.uuid4().hex[:8],
        "content": content,
        "question": focus or "文献对比 · " + "、".join(papers),
        "tags": ["结构化对比矩阵"] + (["溯源文献综述"] if report["draft"] else []),
        "topic": topic,
        "ts": datetime.now().strftime("%Y-%m-%d %H:%M"),
    }
    st.session_state.notes.append(note)
    report["saved"] = content
    if personal_active():
        if sync_personal():
            st.success("已将当前版本和引文保存至个人文库。")
        else:
            st.warning("笔记尚未同步。" + st.session_state["_personal_error"])
    elif not cloud_allowed():
        st.success("已保存到本次会话。刷新前请导出。")
    elif save_note_to_cloud(note):
        st.success("已将当前版本和引文保存至「我的笔记」。")
    else:
        st.warning("笔记暂存于当前页面，云端同步失败。可先下载 Markdown 备份。")


def _supplement(report, chunks, api_key):
    cells = report["cells"]
    gaps = [i for i, c in enumerate(cells) if c.status in (review.MISSING, review.REJECTED)]
    if not gaps:
        return
    st.markdown("#### 定向补查")
    st.caption(
        "跳过首轮看过的片段，只补查一篇的一个维度。最多再看 24 段，最多调用一次模型。成功后需重新生成综述。"
    )
    index = st.selectbox(
        "待补查的条目",
        gaps,
        format_func=lambda i: f"{cells[i].paper} · {cells[i].field} · {cells[i].status}",
        key="gap_" + report["id"],
    )
    keywords = st.text_input(
        "补充原文关键词（可选）",
        placeholder="例如 post-test、retention 或 without assistance",
        key=f"hint_{report['id']}_{index}",
        max_chars=160,
    )
    if st.button("补查这一项", disabled=not api_key):
        _, fields, focus = report["request"]
        with st.spinner("正在查找首轮未使用的原文…"):
            try:
                cell, count = review.supplement_cell(
                    get_deepseek_llm(api_key, temperature=0),
                    chunks,
                    cells,
                    index,
                    fields,
                    focus,
                    keywords.strip(),
                )
            except Exception as exc:
                logger.warning("supplement_failed error=%s", type(exc).__name__)
                st.error("补查失败，原矩阵没有改动。")
                return
        if not count:
            st.info("已无其他可定位片段，本次未调用模型。建议核对 PDF 表格或扫描页。")
        elif not cell.ref:
            st.warning(f"补查 {count} 个片段后仍无可核对引文，不能据此断言全文未报告。")
        else:
            cells[index] = cell
            report.update(draft="", dropped=0)
            report["coverage"].append(f"{cell.paper} · {cell.field} 补查 {count} 段")
            st.toast(f"已找到 [{cell.ref}]，请在上方核对新摘录。")
            st.rerun()


def _render_report(topic, report, api_key, chunks):
    papers, fields, focus = report["request"]
    cells = report["cells"]
    matched = {c.ref: c for c in cells if c.ref}
    st.markdown("#### 逐项核对原文")
    if focus:
        st.write(f"研究问题 · {focus}")
    st.caption("本次取样　" + "　｜　".join(report["coverage"]))
    if matched:
        st.caption("先对照原文检查简述、样本和指标口径。排除的条目将从综述和导出中移除。")
        st.dataframe(
            [
                {
                    "编号": ref,
                    "论文": c.paper,
                    "页": c.page,
                    "维度": c.field,
                    "简述": c.value,
                    "原文摘录": c.quote,
                }
                for ref, c in matched.items()
            ],
            hide_index=True,
            use_container_width=True,
        )
        ref = st.selectbox(
            "展开核对",
            list(matched),
            format_func=lambda r: f"{r} · {matched[r].paper} · P{matched[r].page} · {matched[r].field}",
            key="check_" + report["id"],
        )
        st.write(matched[ref].value)
        st.text(matched[ref].quote)
        cell = matched[ref]
        st.button(
            f"在原文中查看 [{ref}] · P{cell.page}",
            key="locate_" + report["id"],
            on_click=open_source,
            args=(topic, cell.paper, cell.page, cell.quote, ref + " · " + cell.field),
        )
        excluded = st.multiselect(
            "排除不适用的证据",
            list(matched),
            default=report["excluded"],
            key="exclude_" + report["id"],
            placeholder="选择需要排除的编号",
        )
        if excluded != report["excluded"]:
            report.update(excluded=excluded, draft="", dropped=0)
    selected = review.reviewed_cells(cells, report["excluded"])
    kept = [c for c in selected if c.ref]
    n_papers = len({c.paper for c in kept})
    st.markdown(
        f"#### 对比矩阵 · 保留 {len(kept)}/{len(cells)} 项，涉及 {n_papers}/{len(papers)} 篇"
    )
    values = {(c.paper, c.field): c.display for c in selected}
    st.dataframe(
        [{"论文": p, **{f: values[p, f] for f in fields}} for p in papers],
        hide_index=True,
        use_container_width=True,
    )
    st.caption("原文匹配仅核对文字与数值，仍需判断语义。未覆盖表示本次片段证据不足。")
    if n_papers < 2:
        st.info("保留至少两篇论文的证据后可生成跨篇综述。可先导出矩阵，或调整维度重新抽取。")
    if st.button("根据保留的证据生成综述并存笔记", disabled=n_papers < 2 or not api_key):
        with st.spinner("正在对照各篇的发现与研究条件…"):
            try:
                draft, dropped = review.synthesize(get_deepseek_llm(api_key), selected, focus)
                if draft:
                    report.update(draft=draft, dropped=dropped)
                    content = review.review_markdown(selected, focus, draft)
                    if report.get("saved") != content:
                        _save(topic, report, content)
                else:
                    st.warning("通过核对的句子未能引用至少两篇论文，本次未保存。")
            except Exception as exc:
                logger.warning("review_synthesis_failed error=%s", type(exc).__name__)
                st.error("综述生成失败，已保留之前的结果和证据，可重试。")
    if report["draft"]:
        st.markdown("#### 综述初稿")
        st.markdown(report["draft"])
        if report["dropped"]:
            st.warning(f"有 {report['dropped']} 条输出未通过检查，已从本版初稿中移除。")
    content = review.review_markdown(selected, focus, report["draft"])
    csv_col, md_col, save_col = st.columns(3)
    csv_col.download_button(
        "下载证据表 CSV",
        review.review_csv(selected, focus),
        "evidence.csv",
        "text/csv",
        use_container_width=True,
    )
    md_col.download_button(
        "下载 Markdown", content, "review.md", "text/markdown", use_container_width=True
    )
    if save_col.button(
        "保存当前版本",
        disabled=not kept or report.get("saved") == content,
        use_container_width=True,
    ):
        _save(topic, report, content)
    if n_papers >= 2:
        st.button("用保留的证据论证选题", on_click=argue_current_matrix, use_container_width=True)
    _supplement(report, chunks, api_key)


def _restore_inputs(topic, report):
    papers, fields, focus = report["request"]
    template = report["template"]
    st.session_state[f"papers_{topic}"] = papers
    st.session_state[f"focus_{topic}"] = focus
    st.session_state[f"template_{topic}"] = template
    st.session_state[f"dimensions_{topic}_{template}"] = "，".join(fields)


def render_review_panel(topic, data, api_key, plan=None):
    if plan:
        template = "通用调研"
        st.session_state[f"focus_{topic}"] = plan["question"]
        st.session_state[f"template_{topic}"] = template
        st.session_state[f"dimensions_{topic}_{template}"] = plan.get("fields") or "，".join(
            review.TEMPLATES[template]
        )
    _, screens, _ = project_state(st.session_state.get("notes", []), topic)
    decisions = {n["question"]: n["project"]["decision"] for n in screens.values()}
    eligible = [name for name in data["files"] if decisions.get(name) != "排除"]
    eligible.sort(key=lambda name: decisions.get(name) != "纳入")
    with st.expander("📊 文献对比与综述 · 核对原文后生成初稿", expanded=bool(plan)):
        if len(eligible) != len(data["files"]):
            st.caption("初始选择已略过清单中标为排除的同名论文。可手动调整。")
        papers = st.multiselect(
            "对比论文", data["files"], default=eligible[:3], key=f"papers_{topic}"
        )
        focus = st.text_input(
            "研究问题（可选）",
            placeholder="例如，不同反馈策略如何影响学生的独立编程能力？",
            max_chars=300,
            key=f"focus_{topic}",
        ).strip()
        left, right = st.columns([1, 3])
        template = left.selectbox("对比模板", list(review.TEMPLATES), key=f"template_{topic}")
        raw = right.text_input(
            "对比维度（可修改，用逗号分隔）",
            value="，".join(review.TEMPLATES[template]),
            key=f"dimensions_{topic}_{template}",
        )
        fields = list(dict.fromkeys(s.strip() for s in re.split("[,，、]", raw) if s.strip()))
        valid = papers and fields and all(len(f) <= 40 and f != "论文" for f in fields)
        if not valid:
            st.info("请选择论文并填写维度。每个维度不超过 40 字，首列「论文」已自动添加。")
        st.caption(
            f"每篇最多选取 24 个原文片段。抽取预计调用模型 {len(papers)} 次，生成综述另需 1 次。"
        )
        reports = st.session_state.setdefault("review_reports", {})
        if not api_key:
            st.info("请先配置 DeepSeek API Key，再抽取文献证据。")
        if st.button("抽取并核对证据", type="primary", disabled=not valid or not api_key):
            try:
                new_report = _extract(papers, data["chunks"], fields, focus, api_key)
                if topic in reports and not any(c.ref for c in new_report["cells"]):
                    st.warning("本次未获得可核对的证据，已保留上次结果。请检查资料和模型配置。")
                else:
                    reports[topic] = dict(new_report, template=template)
            except Exception as exc:
                logger.warning("review_failed error=%s", type(exc).__name__)
                st.error(model_error(exc, "无法开始抽取，请检查模型配置后重试。"))
        report = reports.get(topic)
        if report:
            original = report["request"][0]
            if (
                not set(original).issubset(data["files"])
                or _signature(data["chunks"], original) != report["signature"]
            ):
                reports.pop(topic)
                st.info("对比论文已变更，请重新抽取证据。")
            elif report["request"] != (papers, fields, focus):
                st.info("范围、问题或维度已修改。请重新抽取，或恢复上次设置查看旧结果。")
                st.button("恢复上次对比设置", on_click=_restore_inputs, args=(topic, report))
            else:
                _render_report(topic, report, api_key, data["chunks"])
