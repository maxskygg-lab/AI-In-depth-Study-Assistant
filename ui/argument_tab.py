"""从对比矩阵进入选题论证，保留证据、反例检索与模拟答辩记录。"""

import uuid

import streamlit as st

from services import argument, project
from services.llm import get_deepseek_llm, model_error
from services.log import get_logger
from ui.layout import section_header
from ui.reader import open_source
from ui.workspace import HOME, READ, SEARCH, navigate, save_project_note

logger = get_logger("ui.argument")


def _make_draft(topic, idea):
    plan = {
        "question": idea["question"],
        "method": idea["design"] + "\n否定条件　" + idea["falsifier"],
        "risk": idea["risk"] + "\n备选方案　" + idea["fallback"],
        "fields": "研究设计，样本与场景，对照方法，主要发现，局限性",
        "target": idea["query"],
        "challenge": idea["counter"],
        "next": "检索最接近的研究，逐篇核对研究对象、测量方法与结论。",
    }
    st.session_state.setdefault("plan_drafts", {})[topic] = (uuid.uuid4().hex, [plan])
    navigate(HOME)


def _seed(key, value):
    """只在控件重建时恢复值，避免动态 default 令 Streamlit 重置刚输入的内容。"""
    if key not in st.session_state:
        st.session_state[key] = value
    return key


def _record_text(label, state, field, key, placeholder):
    # Streamlit 在切换页面时释放控件。单独存一份，查文献回来可以继续写。
    value = st.text_area(
        label,
        max_chars=1600,
        placeholder=placeholder,
        key=_seed(f"{key}_{field}", state.get(field, "")),
    )
    state[field] = value
    return value.strip()


def _check_abstracts(idea, state, key, records, api_key):
    if not records:
        return []
    if len(records) > 5:
        st.info("每次最多自动对照五篇，请先选出最接近的研究。")
        return []
    version = argument.fingerprint(records)
    st.caption(
        "可选，将问题、设计和所选摘要各前 4000 字符发送给 DeepSeek，调用一次。摘要没有提到的细节仍需查全文。"
    )
    if st.button("对照摘要，找出可能重合的地方", key="match_" + key, disabled=not api_key):
        with st.spinner("正在逐篇核对摘要原文…"):
            try:
                matches = argument.compare_related(get_deepseek_llm(api_key), idea, records)
                state.update(matched=version, matches=matches)
            except Exception as exc:
                logger.warning("abstract_comparison_failed error=%s", type(exc).__name__)
                st.error(model_error(exc, "本次对照失败，请检查模型配置后重试。"))
    if state.get("matched") != version:
        return []
    matches = state["matches"]
    for match in matches:
        st.markdown(f"**[{match['title']}]({match['url']})**")
        st.text(match["quote"])
        st.write("**可能重合**　" + match["overlap"])
        st.write("**待查全文**　" + match["check"])
    if len(matches) < len(records):
        st.caption(f"{len(records)-len(matches)} 篇未取得可核对的共同点，仍可能存在相似工作。")
    return matches


def _comparison(idea, state, key, screens, api_key):
    st.markdown("#### 先查有没有相近工作")
    st.caption(
        "点击后仅把对应检索词发送给 arXiv。记录筛选决定后回到本页，选择最接近的论文。单库零命中不能证明创新。"
    )
    for label, field in (("查同类研究", "query"), ("查反例", "counter")):
        a, b = st.columns([3, 1])
        a.code(idea[field], language=None)
        b.button(
            label,
            on_click=navigate,
            args=(SEARCH, idea[field]),
            key=f"{key}_{field}",
            use_container_width=True,
        )
    citations, records = [], []
    if screens:
        selected = st.multiselect(
            "选择相近文献（本主题筛选清单）",
            list(screens),
            format_func=lambda k: screens[k]["question"],
            key=_seed("related_" + key, [k for k in state.get("related", []) if k in screens]),
        )
        state["related"] = selected
        for k in selected:
            data = screens[k]["project"]
            r = data["record"]
            records.append(r)
            citations.append(
                f"- [{r['title']}]({r['url']}) · {data['decision']} · {data['reason'] or '未写理由'}"
            )
        if citations:
            st.markdown("\n".join(citations))
    matches = _check_abstracts(idea, state, key, records, api_key)
    text = _record_text(
        "我的核查结论",
        state,
        "comparison",
        key,
        "哪些研究已经做过类似工作？我的设计还剩下什么可验证的差异？",
    )
    return "\n\n".join(part for part in (text, "\n".join(citations)) if part), matches


def _mentor(idea, state, key, api_key, constraints):
    st.markdown("#### 模拟导师追问")
    st.info(idea["challenge"])
    answer = _record_text(
        "尝试作答", state, "answer", key, "用自己的话说明选择这个设计的依据、潜在偏差和补救办法。"
    )
    st.caption("点评时会将本方案、引用的摘录、资源限制和本次回答发送给 DeepSeek。")
    if st.button("请导师点评这次回答", key="critique_" + key, disabled=not answer or not api_key):
        with st.spinner("正在检查回答中的假设和遗漏…"):
            try:
                feedback = argument.critique(get_deepseek_llm(api_key), idea, constraints, answer)
                state.update(feedback=feedback, answered=answer)
            except Exception as exc:
                logger.warning("argument_critique_failed error=%s", type(exc).__name__)
                st.error(model_error(exc, "未取得完整反馈，请检查模型配置或重新提交。"))
    if answer and state.get("answered") == answer:
        feedback = state["feedback"]
        st.write("**还缺什么**　" + feedback["weakness"])
        st.write("**如何修改**　" + feedback["revision"])
        st.write("**进一步追问**　" + feedback["follow_up"])
        return answer, feedback
    return answer, None


def _render_idea(topic, result, screens, api_key):
    choices = result["ideas"]
    if not choices:
        st.info("当前摘录没有形成通过核对的跨篇问题。建议补充方法、测量条件或局限性原文后再试。")
        return
    if result["dropped"]:
        st.caption(f"已跳过 {result['dropped']} 项不满足来源、数值或格式要求的建议。")
    st.markdown("### 选择一个问题深入论证")
    index = st.selectbox(
        "候选问题",
        list(range(len(choices))),
        format_func=lambda i: f"{i+1} · {choices[i]['question']}",
        key=_seed("idea_" + result["id"], result.get("index", 0)),
        label_visibility="collapsed",
    )
    result["index"] = index
    idea = choices[index]
    key = result["id"] + "_" + str(index)
    state = result.setdefault("work", {}).setdefault(index, {})
    with st.container(border=True):
        st.markdown("#### 原文能支持什么？")
        refs = "、".join(e["id"] for e in idea["sources"])
        st.write(idea["basis"] + f"　[{refs}]")
        for src in idea["sources"]:
            st.caption(f"[{src['id']}] {src['paper']} · P{src['page']} · {src['field']}")
            st.text(src["quote"])
            st.button(
                f"核对原文 [{src['id']}] · P{src['page']}",
                key=f"jump_{key}_{src['id']}",
                on_click=open_source,
                args=(topic, src["paper"], src["page"], src["quote"], src["id"]),
                kwargs={"back": True},
            )
        st.markdown("#### 待验证的贡献")
        st.write(idea["contribution"])
        st.write("**最小验证方案**　" + idea["design"])
        st.write("**什么结果会推翻假设**　" + idea["falsifier"])
        st.write("**可行性风险**　" + idea["risk"])
        st.write("**备选方案**　" + idea["fallback"])
    with st.container(border=True):
        comparison, matches = _comparison(idea, state, key, screens, api_key)
    with st.container(border=True):
        answer, feedback = _mentor(idea, state, key, api_key, result["constraints"])
    md = argument.markdown(
        idea, result["focus"], result["constraints"], answer, feedback, comparison, matches
    )
    a, b, c = st.columns(3)
    a.download_button("下载论证稿", md, "proposal.md", "text/markdown", use_container_width=True)
    saved = any(n.get("topic") == topic and n["content"] == md for n in st.session_state.notes)
    if b.button("已保存" if saved else "保存到笔记", disabled=saved, use_container_width=True):
        save_project_note(
            {
                "id": uuid.uuid4().hex,
                "topic": topic,
                "ts": project.timestamp(),
                "tags": ["选题论证"],
                "question": idea["question"],
                "content": md,
            }
        )
    c.button("转为开题草稿", on_click=_make_draft, args=(topic, idea), use_container_width=True)
    st.caption("转为草稿会替换工作台中未保存的草稿。已保存的计划不受影响。建议先保存本页记录。")


def render_argument_tab(api_key):
    topic = st.session_state.active_topic
    data = st.session_state.topics[topic]
    plan, screens, _ = project.project_state(st.session_state.notes, topic)
    report = st.session_state.get("review_reports", {}).get(topic)
    sources = argument.sources(topic, data["chunks"], report, st.session_state.notes)
    section_header("选题论证")
    st.markdown("### 哪个问题值得继续做？")
    st.caption(
        "从原文差异提出假设，再检索相似工作、检查可行性并练习回答导师。生成方案与每次点评各调用一次模型。"
    )
    if not sources:
        st.info(
            "请先在研读空间选择全库范围，展开「文献对比与综述」，选择至少两篇论文并抽取证据。没有论文时可先检索或从侧栏上传 PDF。"
        )
        a, b = st.columns(2)
        a.button("去学术检索", on_click=navigate, args=(SEARCH,), use_container_width=True)
        b.button(
            "去研读空间",
            on_click=navigate,
            args=(READ,),
            kwargs={"plan": plan["project"]["plan"] if plan else None},
            use_container_width=True,
        )
        return
    workspace = st.session_state.setdefault("argument_work", {}).setdefault(topic, {})
    labels = list(sources)
    last = workspace.get("source")
    if st.session_state.pop("use_live_matrix", False):
        last = labels[0]
        st.session_state.pop(f"matrix_{topic}", None)
    label = st.selectbox(
        "论证依据", labels, key=_seed(f"matrix_{topic}", last if last in labels else labels[0])
    )
    workspace["source"] = label
    source = sources[label]
    evidence = source["evidence"]
    if label.startswith("历史快照"):
        st.caption("使用当时保存的版本，可能包含后来排除的条目。请重新检查下方原文。")
    if source["skipped"]:
        st.warning(f"有 {source['skipped']} 条摘录已无法在当前论文对应页定位，已跳过。")
    source_id = argument.fingerprint(topic, label, source)
    cached = workspace.setdefault("sources", {}).setdefault(source_id, {})
    with st.expander(f"检查原文与排除条目 · {len(evidence)} 条"):
        for entry in evidence:
            st.caption(f"[{entry['id']}] {entry['paper']} · P{entry['page']} · {entry['field']}")
            st.text(entry["quote"])
        excluded = st.multiselect(
            "本次不使用",
            [e["id"] for e in evidence],
            key=_seed("exclude_ideas_" + source_id, cached.get("excluded", [])),
        )
    cached["excluded"] = excluded
    kept = [e for e in evidence if e["id"] not in excluded]
    count = len({e["paper"] for e in kept})
    if count < 2:
        st.info("保留的摘录须来自至少两篇已入库论文。可恢复资料，或在研读空间补查缺失项。")
        return
    focus = st.text_input(
        "想论证的研究问题",
        max_chars=400,
        key=_seed("idea_focus_" + source_id, cached.get("focus", source["focus"])),
    ).strip()
    constraints = st.text_input(
        "可用时间、样本、算力或数据限制（可选）",
        placeholder="例如，只能使用公开数据，六周内完成实验",
        max_chars=500,
        key=_seed("idea_limits_" + source_id, cached.get("constraints", "")),
    ).strip()
    cached.update(focus=focus, constraints=constraints)
    version = argument.fingerprint(kept, focus, constraints)
    st.caption(
        f"将向 DeepSeek 发送 {count} 篇论文的 {len(kept)} 条保留摘录、问题与限制。引用检查不能替代语义复核。"
    )
    if not api_key:
        st.info("请先配置 DeepSeek API Key。")
    if st.button("分析可能的研究空白与可行性", type="primary", disabled=not api_key):
        with st.spinner("正在比对原文并核对跨篇引用…"):
            try:
                ideas, dropped = argument.propose(
                    get_deepseek_llm(api_key), kept, focus, constraints
                )
                cached["result"] = dict(
                    id=uuid.uuid4().hex,
                    version=version,
                    ideas=ideas,
                    dropped=dropped,
                    focus=focus,
                    constraints=constraints,
                )
            except Exception as exc:
                logger.warning("argument_generation_failed error=%s", type(exc).__name__)
                st.error(
                    model_error(exc, "未取得完整分析。之前的结果已保留，请检查模型配置后重试。")
                )
    result = cached.get("result")
    if result and result["version"] == version:
        _render_idea(topic, result, screens, api_key)
    elif result:
        st.info("依据、问题或限制已变化，旧版论证已隐藏。请重新生成或恢复原设置。")
