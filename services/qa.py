"""问答内核：改写双路召回、摘要收敛、证据账本与 [S#] 引用闭环。

本模块不导入 Streamlit；默认外部依赖在函数内懒加载，单测与评测通过参数注入 fake 实现。
"""

import inspect
import json
import re
import time
from dataclasses import dataclass, field
from datetime import date

from .evidence import EvidenceLedger, build_evidence_pool

_REFERENTIAL_HINTS = (
    "它",
    "这篇",
    "这篇文",
    "该文",
    "那篇",
    "第二",
    "第三",
    "上述",
    "上面",
    "这个",
    "这种",
    "它的",
    "他们",
    "前者",
    "后者",
    "its",
    "that",
    "this",
    "second",
    "the other",
    "it ",
)

_DEEP_DIVE_QUERIES = (
    "limitations future work discussion threats to validity",
    "experimental setup datasets metrics ablation results",
)


@dataclass
class QAResult:
    answer: str
    raw_answer: str
    evidence: list = field(default_factory=list)
    cited_evidence: list = field(default_factory=list)
    raw_citations: list = field(default_factory=list)
    valid_citations: list = field(default_factory=list)
    invalid_citations_removed: list = field(default_factory=list)
    missing_digest_pages: dict = field(default_factory=dict)
    rewritten_query: str = ""
    retrieval_queries: list = field(default_factory=list)
    timings: dict = field(default_factory=dict)
    mode: str = "chat"
    manifest_report: str = ""

    @property
    def source_cards(self):
        return _cards(self.cited_evidence)

    @property
    def all_source_cards(self):
        return _cards(self.evidence)

    def to_dict(self):
        return {
            "answer": self.answer,
            "raw_answer": self.raw_answer,
            "cited_sids": [item.sid for item in self.cited_evidence],
            "raw_citations": self.raw_citations,
            "valid_citations": self.valid_citations,
            "invalid_citations_removed": self.invalid_citations_removed,
            "missing_digest_pages": self.missing_digest_pages,
            "rewritten_query": self.rewritten_query,
            "retrieval_queries": self.retrieval_queries,
            "timings": self.timings,
            "mode": self.mode,
        }


def _cards(items):
    return [
        {
            "sid": item.sid,
            "paper": item.paper,
            "page": item.page,
            "label": item.label,
            "snippet": item.snippet(),
            "origin": item.origin,
        }
        for item in items
    ]


def _default_retrieve(query, target_chunks, db, search_kwargs, cache_key, cross_paper=False):
    from .retrieval import hybrid_retrieve

    return hybrid_retrieve(
        query, target_chunks, db, search_kwargs, cache_key, cross_paper=cross_paper
    )


def _default_llm_factory(api_key, temperature=0.3):
    if not api_key:
        raise RuntimeError("缺少 DEEPSEEK_API_KEY，无法调用大模型")
    from .llm import get_deepseek_llm

    return get_deepseek_llm(api_key, temperature=temperature)


def _default_digest_fn(papers, chunks, api_key, ss_key="", with_meta=True, topic_name=None):
    from .context import get_paper_digests

    return get_paper_digests(
        papers, chunks, api_key, ss_key, with_meta=with_meta, topic_name=topic_name
    )


def _default_manifest_report_fn(papers, chunks, digests, manifests, topic_name):
    from .context import format_manifest_report

    return format_manifest_report(papers, chunks, digests, manifests, topic_name)


def _default_collect_cited_fn(paper, chunks, digest, max_chunks=8):
    from .context import collect_cited_chunks

    return collect_cited_chunks(paper, chunks, digest, max_chunks=max_chunks)


def _default_coverage_fn(chunks, digest):
    from .context import cited_page_coverage

    return cited_page_coverage(chunks, digest)


def _default_ss_fetch_fn(title, ss_key):
    from .semantic_scholar import fetch_ss_paper_details_by_title

    return fetch_ss_paper_details_by_title(title, ss_key=ss_key)


def _default_digest_format_fn(digests, max_chars=None):
    from .context import format_digests

    return format_digests(digests, max_chars=max_chars)


def _chunk_key(doc):
    md = getattr(doc, "metadata", {}) or {}
    return (md.get("source_paper"), md.get("page"), md.get("chunk_index"), doc.page_content[:60])


def needs_rewrite(question, history):
    """首轮不改写；有历史且问题短或含指代词时改写为独立检索式。"""
    text = (question or "").strip()
    if not history or not text:
        return False
    lowered = text.lower()
    return len(text) <= 25 or any(h in lowered for h in _REFERENTIAL_HINTS)


def _maybe_rewrite(question, history, api_key, llm_factory):
    if not needs_rewrite(question, history):
        return question
    llm = llm_factory(api_key, temperature=0.0)
    recent = [
        {"role": m.get("role", "user"), "content": str(m.get("content", ""))[:500]}
        for m in history[-6:]
        if m.get("role") in ("user", "assistant")
    ]
    instruction = (
        "根据上面的对话上下文，把用户最后这个追问改写成一个不依赖上下文也能检索的完整问题。"
        "明确指代对象（论文名、方法名、指标名），只输出改写后的问题本身，不要解释。"
    )
    try:
        resp = llm.invoke(
            [{"role": "system", "content": instruction}]
            + recent
            + [{"role": "user", "content": question}]
        )
        rewritten = (getattr(resp, "content", str(resp)) or "").strip().strip("\"'")
        if rewritten and "\n" not in rewritten and len(rewritten) <= 300:
            return rewritten
    except Exception:
        pass
    return question


def _fallback_vector_search(query, target_chunks, db, search_kwargs):
    kwargs = {k: v for k, v in search_kwargs.items() if k in ("k", "filter")}
    if "k" not in kwargs:
        kwargs["k"] = 10
    allowed = {c.page_content for c in target_chunks} if target_chunks else None
    docs = db.similarity_search(query, **kwargs)
    if allowed is not None:
        docs = [d for d in docs if d.page_content in allowed]
    return docs


def _retrieve_one(retrieve_fn, query, target_chunks, db, search_kwargs, cache_key, cross_paper):
    try:
        return retrieve_fn(
            query,
            target_chunks,
            db,
            search_kwargs,
            cache_key,
            cross_paper=cross_paper,
        )
    except Exception:
        if db is None or not hasattr(db, "similarity_search"):
            raise
        return _fallback_vector_search(query, target_chunks, db, search_kwargs)


def _interleave_merge(doc_lists, limit=None):
    merged, seen = [], set()
    max_len = max((len(lst) for lst in doc_lists), default=0)
    for rank in range(max_len):
        for lst in doc_lists:
            if rank >= len(lst):
                continue
            doc = lst[rank]
            key = _chunk_key(doc)
            if key in seen:
                continue
            seen.add(key)
            merged.append(doc)
            if limit and len(merged) >= limit:
                return merged
    return merged


def _rrf_merge_lists(lists, limit=15, rrf_k=60):
    """对多个排序列表按 _chunk_key 做 RRF 融合。"""
    scores = {}
    docs_by_key = {}
    for lst in lists:
        for rank, doc in enumerate(lst):
            key = _chunk_key(doc)
            docs_by_key[key] = doc
            scores[key] = scores.get(key, 0.0) + 1.0 / (rank + 1 + rrf_k)
    ordered = sorted(
        scores,
        key=lambda k: (-scores[k], str(k[0] or ""), k[1] or 0, k[2] or 0),
    )
    return [docs_by_key[k] for k in ordered[:limit]]


def _round_robin_by_paper(groups, paper_order, limit=15):
    pools = {p: list(groups.get(p, [])) for p in paper_order}
    out = []
    while len(out) < limit:
        progressed = False
        for p in paper_order:
            if pools[p] and len(out) < limit:
                out.append(pools[p].pop(0))
                progressed = True
        if not progressed:
            break
    return out


def _match_subquery_paper(raw_name, papers):
    """把 LLM 返回的论文标识匹配回 papers 列表中的真实文件名；匹配不到返回 None。"""
    name = str(raw_name or "").strip().lower()
    if not name:
        return None
    for p in papers:
        if p.lower() == name:
            return p
    for p in papers:
        stem = re.sub(r"\.pdf$", "", p.lower())
        key = stem[:24]
        if key and (key in name or (len(name) >= 8 and name in stem)):
            return p
    if name.isdigit() and 1 <= int(name) <= len(papers):
        return papers[int(name) - 1]
    return None


def _plan_cross_subqueries(question, papers, api_key, llm_factory):
    """跨论文范围下用低温 LLM 判断是否比较题并按论文文件名配对子查询；异常回退为空。"""
    if len(papers) < 2 or not api_key:
        return []
    pool = list(papers[:8])
    titles = "\n".join(f"- {p}" for p in pool)
    prompt = (
        "你是学术检索助手。用户在一个包含以下论文的文献库中提问：\n"
        f"{titles}\n\n"
        "请判断该问题是否需要对比/综合多篇论文（而非只查某一篇的具体细节）。\n"
        "输出严格 JSON，不要多余文字：\n"
        '{"comparative": true/false, "items": [{"paper": "上面论文的完整文件名（原样照抄）", "query": "该论文的英文检索式"}]}\n'
        "要求：comparative=false 时 items 为空数组；comparative=true 时每个参与对比的论文各给一条 item，"
        "paper 字段必须原样照抄上面的完整文件名（即使问题先提第二篇再提第一篇，也要按内容归到正确的论文）。\n"
        "每条 query 结合该论文的研究对象/主题词和用户问的具体维度（如 conclusion、method、sample size 等），"
        "6~18 个英文词的关键词短语、不写完整长句；原问题中属于该论文的数字（如 171、57、18）"
        "和专有名词/缩写（如 CodeHelp、ChatGPT）必须原样保留，不得改写成英文单词。\n\n"
        f"用户问题：{question}"
    )
    try:
        llm = llm_factory(api_key, temperature=0.0)
        resp = llm.invoke([{"role": "user", "content": prompt}])
        raw = (getattr(resp, "content", str(resp)) or "").strip()
        match = re.search(r"\{.*\}", raw, re.S)
        if not match:
            return []
        data = json.loads(match.group(0))
        if not data.get("comparative"):
            return []
        pairs, seen = [], set()
        for item in data.get("items") or []:
            if not isinstance(item, dict):
                continue
            p = _match_subquery_paper(item.get("paper"), pool)
            q = str(item.get("query") or "").strip()
            if p and q and p not in seen:
                seen.add(p)
                pairs.append((p, q))
        if len(pairs) >= 2:
            return pairs
        # 兼容未按 items 格式返回的旧结构；按位置配对仅作兜底
        subs = [str(s).strip() for s in (data.get("subqueries") or []) if str(s).strip()]
        if len(subs) >= 2:
            return list(zip(pool, subs))
        return []
    except Exception:
        return []


def _call_digest_fn(digest_fn, papers, chunks, api_key, ss_key, topic_name):
    kwargs = {"with_meta": True}
    try:
        params = inspect.signature(digest_fn).parameters
        accepts_kwargs = any(p.kind == inspect.Parameter.VAR_KEYWORD for p in params.values())
        if "topic_name" in params or accepts_kwargs:
            kwargs["topic_name"] = topic_name
    except (TypeError, ValueError):
        pass
    return digest_fn(papers, chunks, api_key, ss_key, **kwargs)


def _format_digests_safe(digests, max_chars):
    try:
        return _default_digest_format_fn(digests, max_chars=max_chars)
    except Exception:
        text = "\n\n".join(f"【{p}】\n{d.get('digest', '')}" for p, d in digests.items())
        return text[:max_chars] + ("\n…（摘要背景已截断）" if len(text) > max_chars else "")


def _common_rules():
    return (
        f"当前日期：{date.today().isoformat()}。\n"
        "1. 发表年份、时间范围与论文归属以系统提供的元数据与原文证据为准；"
        "不得因为年份超出你的训练认知而怀疑、剔除或替换检索到的文献。\n"
        "2. 引用具体事实时使用证据编号格式 [S1] 或 [S1, S2]，只能引用下方列出的 [S#] 编号。"
        "不要自己另编编号，不要自行输出参考文献列表、检索参数记录或验证状态。\n"
        "3. 严格区分「本次提供的证据中未见」与「原文未报告」：证据未覆盖时写"
        "「在本次提供的原文证据中未见……」，不得断言原文没有报告；未被证据覆盖的部分如实说明。\n"
        "4. 若问题在本次证据中完全找不到依据，直接说明库内证据不足以回答该问题，不要硬编答案。\n"
    )


def _build_system_prompt(
    mode,
    question,
    paper,
    digest_text,
    ss_context,
    manifest_report,
    ledger,
    deep_dive_focus=None,
):
    rules = _common_rules()
    if mode == "completeness":
        return (
            "用户请求资料完整性体检。以下是系统代码生成的确定性页级体检报告。\n"
            + rules
            + "5. 只根据体检报告回答，不编造报告中没有的页码。\n"
            "6. 明确区分：页级索引是否完整、摘要引用页是否有原文、论文本身是否未报告某项。\n"
            "7. 给出实用结论：当前资料能否支撑结构化对比/具体问答；若有空页或低质量页，建议 OCR 或重传。\n\n"
            f"### 页级体检报告\n{manifest_report}"
        )

    if mode == "deep_dive":
        base = (
            f"你是一名资深学术审稿人，正在对论文《{paper}》做单篇深度解读。\n"
            + rules
            + "5. 严格按下面 7 段框架 + 总结 + 通俗例子输出，结构用 Markdown 二级/三级标题：\n"
            "   ## 1. 基础信息分析\n"
            "   ## 2. 理论框架分析\n"
            "   ## 3. 方法论评估\n"
            "   ## 4. 研究发现分析\n"
            "   ## 5. 创新性评估\n"
            "   ## 6. 价值与影响\n"
            "   ## 7. 局限与展望（每一条局限紧跟一条对应的可执行改进建议，成对出现）\n"
            "   ## 总结\n"
            "   ## 一个通俗例子解释研究方法\n"
            "6. 每个具体论点、数字与方法细节都标注 [S#]；摘要只用于建立整体理解，核心论据以原文证据为准。\n"
            "7. 若某一章节在证据中覆盖不足，在该小节内明确写「本次证据未充分覆盖该部分」，不要编满字数。\n"
            f"用户本次特别关注：{question}\n"
        )
        if deep_dive_focus:
            base += f"补充检索重点：{deep_dive_focus}\n"
        return (
            base
            + f"{ss_context}\n\n### 论文结构化摘要（背景参考）\n{digest_text}\n\n"
            + (f"### 原文证据（唯一可引用的 [S#] 来源）\n{ledger.format_for_prompt()}")
        )

    if paper:
        role = f"你正在辅助用户精读论文《{paper}》。"
        body_rules = "先用结构化摘要建立整体理解，再用原文证据深入、具体地回答问题（保留关键数据与算法步骤，公式用 LaTeX）。"
    else:
        role = "你是一名学术顾问，正在回答跨论文对比与综合问题。"
        body_rules = (
            "明确指出不同观点来自哪篇论文并标注 [S#]；涉及多篇对比时使用 Markdown 表格；"
            "摘要仅作背景理解，具体数字与结论以 [S#] 原文证据为准。"
        )
    return (
        f"{role}\n{rules}5. {body_rules}\n6. 直接回答用户问题，不要输出无关的资料完整性审计。\n"
        f"{ss_context}\n\n### 论文结构化摘要（背景参考，非直接引用来源）\n{digest_text or '（无）'}\n\n"
        f"### 原文证据（唯一可引用的 [S#] 来源）\n{ledger.format_for_prompt()}"
    )


def _stream_llm_text(llm, messages):
    if hasattr(llm, "stream"):
        for chunk in llm.stream(messages):
            content = getattr(chunk, "content", chunk)
            if isinstance(content, str) and content:
                yield content
    else:
        resp = llm.invoke(messages)
        content = getattr(resp, "content", resp)
        if content:
            yield str(content)


def stream_qa(
    question,
    *,
    mode="chat",
    paper="",
    papers=None,
    chunks=None,
    db=None,
    manifests=None,
    topic_name="",
    api_key="",
    ss_key="",
    history=None,
    intent=None,
    retrieve_fn=None,
    llm_factory=None,
    digest_fn=None,
    manifest_report_fn=None,
    ss_fetch_fn=None,
):
    """流式问答：yield stage / delta 事件，最后 yield {'type': 'done', 'result': QAResult}。"""
    if mode not in ("chat", "completeness", "deep_dive"):
        raise ValueError(f"不支持的问答模式: {mode}")
    if mode == "deep_dive" and not paper:
        raise ValueError("深度解读需要先选择单篇论文范围")

    papers = list(papers or [])
    chunks = list(chunks or [])
    history = list(history or [])
    retrieve_fn = retrieve_fn or _default_retrieve
    llm_factory = llm_factory or _default_llm_factory
    digest_fn = digest_fn or _default_digest_fn
    manifest_report_fn = manifest_report_fn or _default_manifest_report_fn
    ss_fetch_fn = ss_fetch_fn or _default_ss_fetch_fn

    timings = {}
    started_total = time.perf_counter()

    # 1. 资料体检：确定性页级报告为主，不让检索证据干扰
    if mode == "completeness":
        report_papers = [paper] if paper else papers
        yield {"type": "stage", "stage": "manifest", "label": "正在核对页级索引与缺失页清单…"}
        t0 = time.perf_counter()
        manifest_report = manifest_report_fn(report_papers, chunks, {}, manifests or {}, topic_name)
        timings["manifest"] = (time.perf_counter() - t0) * 1000

        yield {"type": "stage", "stage": "llm", "label": "正在整理资料体检结论…"}
        sys_prompt = _build_system_prompt(
            "completeness", question, paper, "", "", manifest_report, EvidenceLedger([])
        )
        t0 = time.perf_counter()
        raw_parts = []
        try:
            llm = llm_factory(api_key, temperature=0.0)
            for piece in _stream_llm_text(
                llm,
                [{"role": "system", "content": sys_prompt}, {"role": "user", "content": question}],
            ):
                raw_parts.append(piece)
                yield {"type": "delta", "text": piece}
        except Exception:
            raw_parts = [manifest_report]
        timings["llm"] = (time.perf_counter() - t0) * 1000
        timings["total"] = (time.perf_counter() - started_total) * 1000
        raw_answer = "".join(raw_parts)
        checked = EvidenceLedger([]).validate_citations(raw_answer)
        result = QAResult(
            answer=checked["text"],
            raw_answer=raw_answer,
            raw_citations=checked["raw_citations"],
            invalid_citations_removed=checked["invalid_citations_removed"],
            timings=timings,
            mode=mode,
            manifest_report=manifest_report,
        )
        yield {"type": "done", "result": result}
        return

    # 2. 追问改写（首轮跳过）
    yield {"type": "stage", "stage": "rewrite", "label": "正在理解问题与对话上下文…"}
    t0 = time.perf_counter()
    # 深度解读多为固定按钮提示词，不应被上一轮的闲聊历史改写带偏检索方向
    rewritten_query = (
        _maybe_rewrite(question, history, api_key, llm_factory) if mode == "chat" else question
    )
    timings["rewrite"] = (time.perf_counter() - t0) * 1000

    # 3. 多路检索召回
    cross_paper = not paper
    target_chunks = (
        [c for c in chunks if c.metadata.get("source_paper") == paper] if paper else chunks
    )
    search_kwargs = {"k": 20, "filter": {"source_paper": paper}} if paper else {"k": 15}
    scope_key = f"{topic_name}:{paper or 'all'}"
    retrieval_queries = [question]
    if rewritten_query and rewritten_query != question:
        retrieval_queries.append(rewritten_query)

    yield {
        "type": "stage",
        "stage": "retrieval",
        "label": f"正在检索原文证据（{'跨论文' if cross_paper else '单篇'}范围）…",
    }
    t0 = time.perf_counter()
    doc_lists = [
        _retrieve_one(retrieve_fn, q, target_chunks, db, search_kwargs, scope_key, cross_paper)
        for q in retrieval_queries
    ]
    docs = _interleave_merge(doc_lists)

    if cross_paper and mode == "chat" and len(papers) >= 2 and api_key:
        subq_pairs = _plan_cross_subqueries(question, papers, api_key, llm_factory)
        if subq_pairs:
            groups = {}
            for p, sq in subq_pairs:
                p_target = [c for c in target_chunks if c.metadata.get("source_paper") == p]
                sub_docs = _retrieve_one(
                    retrieve_fn,
                    sq,
                    p_target,
                    db,
                    {"k": 15, "filter": {"source_paper": p}},
                    f"{scope_key}:subq:{p}",
                    False,
                )
                g_by_p = [d for d in docs if d.metadata.get("source_paper") == p]
                groups[p] = _rrf_merge_lists([g_by_p, sub_docs], limit=15)
            ordered_papers = []
            for d in docs:
                src = d.metadata.get("source_paper")
                if src in groups and src not in ordered_papers:
                    ordered_papers.append(src)
            for p in groups:
                if p not in ordered_papers:
                    ordered_papers.append(p)
            limit = int(search_kwargs.get("k") or 15)
            docs = _round_robin_by_paper(groups, ordered_papers, limit=limit)
            retrieval_queries.extend(sq for _, sq in subq_pairs)

    if mode == "deep_dive":
        section_lists = [
            _retrieve_one(
                retrieve_fn, q, target_chunks, db, search_kwargs, f"{scope_key}:deep", False
            )
            for q in _DEEP_DIVE_QUERIES
        ]
        section_docs = _interleave_merge(section_lists, limit=30)
        seen = {_chunk_key(d) for d in docs}
        extra = [d for d in section_docs if _chunk_key(d) not in seen]
        docs = docs + extra
        retrieval_queries.extend(_DEEP_DIVE_QUERIES)
    timings["retrieval"] = (time.perf_counter() - t0) * 1000

    # 4. 摘要收敛：单篇带本篇；全库默认只带检索命中的前 3 篇；显式综述才扩到全部（有字符上限）
    yield {"type": "stage", "stage": "digest", "label": "正在整理论文摘要背景…"}
    t0 = time.perf_counter()
    if paper:
        digest_papers = [paper]
        digest_budget = 5000
    elif intent == "survey":
        digest_papers = list(papers)
        digest_budget = 9000
    else:
        digest_papers = []
        for d in docs:
            src = d.metadata.get("source_paper")
            if src and src not in digest_papers and (not papers or src in papers):
                digest_papers.append(src)
            if len(digest_papers) >= 3:
                break
        for p in papers:
            if len(digest_papers) >= 3:
                break
            if p not in digest_papers:
                digest_papers.append(p)
        digest_budget = 4500

    digests = {}
    cited_docs = []
    missing_digest_pages = {}
    if digest_papers and api_key:
        try:
            digests = _call_digest_fn(digest_fn, digest_papers, chunks, api_key, ss_key, topic_name)
        except Exception:
            digests = {}
    if digests:
        collect_fn = _default_collect_cited_fn
        coverage_fn = _default_coverage_fn
        for p in digest_papers:
            info = digests.get(p) or {}
            digest_text_p = info.get("digest", "")
            if not digest_text_p:
                continue
            try:
                cited_docs.extend(
                    collect_fn(
                        p, chunks, digest_text_p, max_chunks=12 if len(digest_papers) <= 2 else 8
                    )
                )
                _, _, missing = coverage_fn(
                    [c for c in chunks if c.metadata.get("source_paper") == p], digest_text_p
                )
                if missing:
                    missing_digest_pages[p] = missing
            except Exception:
                continue
    timings["digest"] = (time.perf_counter() - t0) * 1000

    # 5. 证据池与编号账本
    yield {"type": "stage", "stage": "evidence", "label": "正在编排可引用原文证据…"}
    t0 = time.perf_counter()
    max_pages = 14 if mode == "deep_dive" else (10 if paper else 12)
    max_total = 48000 if mode == "deep_dive" else (36000 if paper else 42000)
    evidence_pages = build_evidence_pool(
        docs,
        cited_docs,
        chunks,
        max_pages=max_pages,
        max_chars_per_page=4000,
        max_total_chars=max_total,
    )
    ledger = EvidenceLedger.from_pages(evidence_pages)
    digest_text = _format_digests_safe(digests, digest_budget) if digests else ""

    ss_context = ""
    if paper:
        try:
            ss_data = ss_fetch_fn(paper, ss_key)
        except Exception:
            ss_data = None
        if ss_data:
            tldr = (ss_data.get("tldr") or {}).get("text", "无")
            authors = ", ".join(a.get("name", "") for a in (ss_data.get("authors") or []))
            ss_context = (
                "\n\n【Semantic Scholar 元数据】\n"
                f"标题: {ss_data.get('title')}\n作者: {authors}\n"
                f"年份/发表处: {ss_data.get('year')} / {ss_data.get('venue')}\n"
                f"总引用: {ss_data.get('citationCount')}\n官方TLDR: {tldr}"
            )
    timings["evidence"] = (time.perf_counter() - t0) * 1000

    # 6. 生成与引用闭环
    yield {"type": "stage", "stage": "llm", "label": "正在生成回答并核对引用编号…"}
    t0 = time.perf_counter()
    sys_prompt = _build_system_prompt(
        mode,
        question,
        paper,
        digest_text,
        ss_context,
        "",
        ledger,
        deep_dive_focus="；".join(_DEEP_DIVE_QUERIES) if mode == "deep_dive" else None,
    )
    messages = [{"role": "system", "content": sys_prompt}]
    for m in history[-12:]:
        if m.get("role") in ("user", "assistant"):
            messages.append({"role": m["role"], "content": m["content"]})
    messages.append({"role": "user", "content": question})

    raw_parts = []
    llm = llm_factory(api_key, temperature=0.2 if mode == "deep_dive" else 0.3)
    for piece in _stream_llm_text(llm, messages):
        raw_parts.append(piece)
        yield {"type": "delta", "text": piece}
    timings["llm"] = (time.perf_counter() - t0) * 1000
    timings["total"] = (time.perf_counter() - started_total) * 1000

    raw_answer = "".join(raw_parts)
    checked = ledger.validate_citations(raw_answer)
    result = QAResult(
        answer=checked["text"],
        raw_answer=raw_answer,
        evidence=ledger.items,
        cited_evidence=checked["cited_items"],
        raw_citations=checked["raw_citations"],
        valid_citations=checked["valid_citations"],
        invalid_citations_removed=checked["invalid_citations_removed"],
        missing_digest_pages=missing_digest_pages,
        rewritten_query=rewritten_query if rewritten_query != question else "",
        retrieval_queries=retrieval_queries,
        timings=timings,
        mode=mode,
    )
    yield {"type": "done", "result": result}


def run_qa(question, **kwargs):
    """同步执行 stream_qa，返回 QAResult，供离线评测与测试直接调用。"""
    result = None
    for event in stream_qa(question, **kwargs):
        if event["type"] == "done":
            result = event["result"]
    return result
