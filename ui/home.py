"""按研究主题连接选题、检索、证据对比和组会材料。"""

import html
import uuid

import streamlit as st

from services import project
from services.config import PINECONE_API_KEY
from services.bibliography import bibtex, ris
from services.llm import get_deepseek_llm
from services.log import get_logger
from services.pdf import add_arxiv_paper
from services.topics import save_topics_to_cloud
from ui.workspace import NOTES, READ, SEARCH, navigate, save_project_note, screening_controls

logger = get_logger("ui.home")


def _draft(topic, plans):
    st.session_state.setdefault("plan_drafts", {})[topic] = (uuid.uuid4().hex, plans)


def _planner(topic, api_key, current):
    with st.container(border=True):
        st.markdown("### 你想研究什么？")
        idea = st.text_area(
            "研究方向或困惑",
            height=88,
            max_chars=1500,
            key=f"idea_{topic}",
            placeholder="例如，我想研究 AI 编程助手。学生用它做题更快，但离开工具还能独立写代码吗？",
            label_visibility="collapsed",
        )
        constraints = st.text_input(
            "时间、数据和资源限制（可选）",
            max_chars=500,
            key=f"constraints_{topic}",
            placeholder="例如，三个月后答辩，只能用公开数据，无法招募学生",
        )
        a, b, c = st.columns([2, 1, 1])
        propose = a.button(
            "生成 3 个可比较的选题", type="primary", disabled=not api_key, use_container_width=True
        )
        b.button(
            "看一个示例", on_click=_draft, args=(topic, [project.EXAMPLE]), use_container_width=True
        )
        if c.button("自己填计划", use_container_width=True):
            _draft(
                topic, [{"question": idea[:300], "fields": "研究问题，核心方法，主要发现，局限性"}]
            )
        if not api_key:
            st.caption("未配置 DeepSeek，可先体验示例或手动制定计划。")
        else:
            st.caption("生成时仅发送上面的想法和限制，调用一次 DeepSeek。选定方案后再检索文献。")
        if propose:
            if not idea.strip():
                st.warning("先写下感兴趣的方向，哪怕只有一句话。")
            else:
                with st.spinner("正在比较研究对象、数据需求和可行性…"):
                    try:
                        _draft(
                            topic,
                            project.propose_plans(get_deepseek_llm(api_key), idea, constraints),
                        )
                    except Exception as exc:
                        logger.warning("plan_generation_failed error=%s", type(exc).__name__)
                        st.error("未取得三份完整方案。可以重试，或先手动填写计划。")
    if current and st.button("编辑现有计划", key="edit_" + current["id"]):
        _draft(topic, [current["project"]["plan"]])
    draft = st.session_state.get("plan_drafts", {}).get(topic)
    if draft:
        _editor(topic, *draft)


def _editor(topic, token, plans):
    index = 0
    if len(plans) > 1:
        st.markdown("#### 比较研究路径")
        for i, col in enumerate(st.columns(len(plans))):
            with col.container(border=True):
                st.caption(f"方向 {i+1:02d}")
                st.write(plans[i]["question"])
                st.markdown("**数据与方法**")
                st.write(plans[i]["method"])
                st.markdown("**风险与退路**")
                st.write(plans[i]["risk"])
        index = st.selectbox(
            "进一步完善哪条路径？",
            list(range(len(plans))),
            format_func=lambda i: f"方向 {i+1} · {plans[i]['question']}",
            key=token,
        )
    st.markdown("#### 确定研究计划")
    st.caption("计划有待文献验证。保存为当前主题的新版本，之前的版本保留在笔记中。")
    with st.form(f"plan_{token}_{index}"):
        plan = {}
        for key in ("question", "method", "risk", "criteria", "fields", "next"):
            label = project.PLAN_FIELDS[key] + ("（用逗号分隔）" if key == "fields" else "")
            widget = st.text_area if key in ("method", "risk", "criteria") else st.text_input
            value = plans[index].get(key, "")
            plan[key] = widget(label, value=value, max_chars=max(300, len(value))).strip()
        st.caption("三组英文检索词，建议每组填 2 至 5 个关键词")
        for col, key in zip(st.columns(3), project.SEARCHES):
            plan[key] = col.text_input(
                project.PLAN_FIELDS[key], value=plans[index].get(key, ""), max_chars=300
            ).strip()
        save = st.form_submit_button("保存为当前研究计划", type="primary", use_container_width=True)
    if save:
        if not plan["question"]:
            st.warning("研究问题不能为空。")
        else:
            st.session_state.plan_drafts.pop(topic, None)
            save_project_note(project.plan_note(topic, plan))
    if st.button("收起并放弃本次草稿"):
        st.session_state.plan_drafts.pop(topic, None)
        st.rerun()


def _current(note, files, screens):
    plan = note["project"]["plan"]
    with st.container(border=True):
        st.caption(f"当前研究问题　·　{note['ts'][:10]}")
        st.subheader(plan["question"])
        if plan.get("next"):
            st.info("下一步　" + plan["next"])
        if plan.get("criteria"):
            st.write("**筛选标准**　" + plan["criteria"])
        with st.expander("方法、风险与对比维度 · 下载计划"):
            st.download_button("下载开题计划", note["content"], "research-plan.md", "text/markdown")
            for key in ("method", "risk", "fields"):
                st.write(f"**{project.PLAN_FIELDS[key]}**　{plan.get(key) or '待补充'}")
        queries = [k for k in project.SEARCHES if plan.get(k)]
        if queries:
            left, right = st.columns([3, 1])
            key = left.selectbox(
                "选择检索路径",
                queries,
                format_func=lambda k: project.PLAN_FIELDS[k] + "　·　" + plan[k],
                key=f"path_{note['id']}",
                label_visibility="collapsed",
            )
            right.button(
                "检索 arXiv",
                type="primary",
                on_click=navigate,
                args=(SEARCH, plan[key]),
                use_container_width=True,
            )
        else:
            st.button("进入学术检索", on_click=navigate, args=(SEARCH,))
        if files:
            st.button(
                "用当前问题和维度对比已入库论文",
                on_click=navigate,
                args=(READ, None, plan),
                use_container_width=True,
            )
        elif screens and PINECONE_API_KEY:
            st.caption("可在下方清单选择待精读的论文下载入库，也可以从侧栏上传 PDF。")


def _screening(topic, screens, api_key, files):
    st.markdown("#### 文献筛选清单")
    counts = {
        d: sum(n["project"]["decision"] == d for n in screens.values()) for d in project.DECISIONS
    }
    st.caption(
        "　·　".join(f"{d} {n} 篇" for d, n in counts.items()) + "　｜　仅统计手动记录的论文"
    )
    status, paper = st.columns([1, 3])
    choice = status.selectbox("查看", ["全部", *project.DECISIONS], key=f"decision_filter_{topic}")
    filtered = {
        k: n for k, n in screens.items() if choice == "全部" or n["project"]["decision"] == choice
    }
    if not filtered:
        st.caption("该状态下还没有论文。")
        return
    key = paper.selectbox(
        "选择论文",
        list(reversed(filtered)),
        format_func=lambda k: f"{filtered[k]['project']['decision']} · {filtered[k]['question']}",
        key=f"screen_choice_{topic}",
    )
    note = filtered[key]
    data = note["project"]
    record = data["record"]
    with st.container(border=True):
        st.write(f"**{record['title']}**")
        st.caption(f"{record['year']}　·　{', '.join(record['authors'][:5])}　·　{record['id']}")
        left, right = st.columns([2, 1])
        with left:
            st.caption("检索式　" + (data["query"] or "未记录"))
            with st.expander("读摘要"):
                st.write(record["abstract"])
            a, b = st.columns(2)
            a.link_button("访问 arXiv", record["url"], use_container_width=True)
            if record["title"] in files:
                b.button(
                    "去研读",
                    on_click=navigate,
                    args=(READ,),
                    kwargs={"paper": record["title"]},
                    use_container_width=True,
                )
            elif PINECONE_API_KEY and b.button(
                "下载入库", key=f"download_{note['id']}", use_container_width=True
            ):
                with st.spinner("正在下载并解析 PDF…"):
                    try:
                        if add_arxiv_paper(record["url"], record["title"], api_key):
                            save_topics_to_cloud()
                            st.rerun()
                    except Exception as exc:
                        logger.warning("screen_download_failed error=%s", type(exc).__name__)
                        st.error("下载失败，可从原文页面下载并通过侧栏上传。")
        with right:
            screening_controls(record, note, data["query"], "home_" + note["id"])
    with st.expander(f"导出当前筛选范围 · {len(filtered)} 篇"):
        items = [{"record": n["project"]["record"]} for n in filtered.values()]
        a, b, c = st.columns(3)
        a.download_button(
            "决定与理由 CSV",
            project.screening_csv(filtered),
            "screening.csv",
            "text/csv",
            use_container_width=True,
        )
        b.download_button(
            "BibTeX",
            bibtex(items),
            "references.bib",
            "application/x-bibtex",
            use_container_width=True,
        )
        c.download_button(
            "RIS",
            ris(items),
            "references.ris",
            "application/x-research-info-systems",
            use_container_width=True,
        )


def _meeting(topic, plan, screens, findings):
    with st.expander("准备组会 · 整理计划、筛选记录与研读证据"):
        st.caption("仅使用本主题保存的资料。保留笔记原文和各自的引用编号，不调用模型。")
        selected = []
        if findings:
            by_id = {note["id"]: note for note in findings}
            ids = st.multiselect(
                "附上研读笔记",
                list(by_id),
                default=list(by_id)[:2],
                format_func=lambda n: by_id[n].get("question") or by_id[n]["ts"],
                key=f"brief_notes_{topic}",
            )
            selected = [by_id[n] for n in ids]
        discussion = st.text_area(
            "想请导师帮忙决定什么？",
            placeholder="例如，样本量有限，是否先缩小到一个年级？",
            key=f"meeting_{topic}",
        )
        brief = project.meeting_brief(topic, plan, screens, selected, discussion)
        st.download_button(
            "下载组会讨论稿 · Markdown",
            brief,
            "meeting-brief.md",
            "text/markdown",
            use_container_width=True,
        )


def render_home(api_key):
    topic = st.session_state.active_topic
    files = st.session_state.topics[topic]["files"]
    plan, screens, findings = project.project_state(st.session_state.notes, topic)
    label = html.escape("默认主题" if topic == "default_topic" else topic)
    st.markdown(
        f'<div class="project-line"><strong>{label}</strong><span>筛选记录 {len(screens)}　 /　已入库 {len(files)}　 /　研读笔记 {len(findings)}</span></div>',
        unsafe_allow_html=True,
    )
    if plan:
        _current(plan, files, screens)
        with st.expander(
            "调整计划或探索新方向", expanded=topic in st.session_state.get("plan_drafts", {})
        ):
            _planner(topic, api_key, plan)
    else:
        _planner(topic, api_key, None)
    if screens:
        _screening(topic, screens, api_key, files)
    if findings:
        st.caption("上次研读　·　" + findings[0]["ts"])
        st.write(findings[0].get("question") or "研读笔记")
        st.button("查看研究笔记", on_click=navigate, args=(NOTES,))
    if plan or screens or findings:
        _meeting(topic, plan, screens, findings)
