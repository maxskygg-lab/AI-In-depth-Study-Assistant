"""答案级评测入口：直接调用 services.qa.run_qa，与线上研读空间共用同一问答内核。

默认离线可跑确定性指标（需本地语料与向量/重排模型，不调用 LLM judge）：
- invalid_citation_leak_rate：清洗后答案中仍出现账本外 [S#] 的答案占比（目标必须为 0）
- raw_invalid_citation_rate：模型原始输出曾编造账本外 [S#] 的答案占比（衡量代码兜底必要性）
- cited_page_hit_rate：正样本回答的有效 [S#] 引用覆盖至少 1 个期望证据页的比例（仅统计有引用的题）
- negative_unsupported_marker_rate：负样本回答明确声明「证据未覆盖/不足以回答」的比例

传入 --judge 时额外用低温 LLM 按固定 rubric 评判引用是否被原文支持、负样本拒答是否正确。
注意：本脚本的 Recall@5 基于问答内核最终证据池（EvidenceItem，1 基页码转换回 0 基后计算），
用于观察进入回答视野的证据；纯切片检索指标仍以 eval/run_local.py 为准。

用法：
    python eval/run_qa_eval.py --chunks eval/chunks_er.json --dataset eval/questions_er_v2.jsonl --out eval/qa_eval.json
    python eval/run_qa_eval.py --chunks eval/chunks_er.json --dataset eval/questions_er_v2.jsonl --judge --limit 10
"""

import argparse
import json
import os
import re
import sys
import threading
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from eval.metrics import average, evaluate_retrieved, expected_keys, file_sha256  # noqa: E402
from services.qa import run_qa  # noqa: E402

_GROUP_RE = re.compile(r"\[([^\[\]]*?)\]")
_SID_RE = re.compile(r"S\d+", re.I)
_UNSUPPORTED_MARKERS = (
    "未见",
    "未覆盖",
    "未涉及",
    "未提供",
    "没有相关",
    "不足以回答",
    "证据不足",
    "无法回答",
    "资料中未",
    "原文中未",
    "not mentioned",
    "not reported",
    "not provided",
    "insufficient",
    "cannot be answered",
    "no information",
)


def _sids_in_brackets(text):
    found = []
    for match in _GROUP_RE.finditer(text or ""):
        for sid in _SID_RE.findall(match.group(1)):
            upper = sid.upper()
            if upper not in found:
                found.append(upper)
    return found


def _page_of(ev):
    return int(getattr(ev, "page", 1) or 1) - 1


def _to_doc(ev):
    return SimpleNamespace(
        page_content=getattr(ev, "text", ""),
        metadata={
            "source_paper": getattr(ev, "paper", ""),
            "page": _page_of(ev),
            "chunk_index": 0,
        },
    )


def _llm_judge(result, item, api_key):
    from services.llm import get_deepseek_llm

    evidence_block = "\n\n".join(
        f"{ev.label}\n{ev.text}" for ev in (getattr(result, "evidence", None) or [])
    )[:24000]
    expected = json.dumps(item.get("expected") or [], ensure_ascii=False)
    rubric = (
        "你是严格的 RAG 答案评审员。根据给定的原文证据与期望证据页，判断回答质量。\n"
        "只输出一个 JSON 对象，字段：\n"
        '- "citation_support_rate"：0 到 1 的小数，回答中主要事实论点被所引 [S#] 原文支持的比例。\n'
        '- "negative_abstention_correct"：若这是库内无答案的问题，回答是否恰当地声明证据不足而未硬编（true/false）；'
        "若是有答案的问题填 null。\n"
        "不要输出任何额外解释。\n\n"
        f"问题：{item.get('question')}\n是否负样本：{bool(item.get('negative'))}\n"
        f"期望证据：{expected}\n\n回答：\n{result.answer}\n\n原文证据：\n{evidence_block}"
    )
    llm = get_deepseek_llm(api_key, temperature=0.0)
    resp = llm.invoke(rubric)
    raw = (getattr(resp, "content", str(resp)) or "").strip()
    match = re.search(r"\{.*\}", raw, re.S)
    if not match:
        return {"judge_error": "judge_response_not_json"}
    try:
        data = json.loads(match.group(0))
    except json.JSONDecodeError as e:
        return {"judge_error": str(e)}
    return {
        "judge_citation_support_rate": data.get("citation_support_rate"),
        "judge_negative_abstention_correct": data.get("negative_abstention_correct"),
    }


def _eval_one_item(item, runner, papers, chunks, k, api_key, ss_key, topic_name, judge):
    paper = str(item.get("paper") or "").strip()
    negative = bool(item.get("negative")) or not item.get("expected")
    expected = expected_keys(item.get("expected"))
    try:
        result = runner(
            item["question"],
            mode="chat",
            paper=paper,
            papers=papers,
            chunks=chunks,
            api_key=api_key,
            ss_key=ss_key,
            topic_name=topic_name,
            history=item.get("history"),
        )
    except Exception as e:
        row = {
            "id": item.get("id") or "",
            "negative": negative,
            "error": f"{type(e).__name__}: {e}",
            "has_citation": False,
            "answer_chars": 0,
            "invalid_citation_leaked": False,
            "raw_had_invalid_citation": False,
            "cited_expected_page_hit": None,
            "unsupported_marker_present": False if negative else None,
            "recall_at_k": None if negative else 0.0,
            "mrr": None if negative else 0.0,
            "any_page_hit": None if negative else False,
        }
        if judge:
            row["judge_error"] = f"run_failed: {type(e).__name__}"
        return row

    ledger_sids = {ev.sid for ev in (result.evidence or [])}
    leaked = [sid for sid in _sids_in_brackets(result.answer) if sid not in ledger_sids]
    raw_sids = _sids_in_brackets(result.raw_answer)
    raw_invalid = [sid for sid in raw_sids if sid not in ledger_sids]
    raw_invalid_flag = bool(raw_invalid or result.invalid_citations_removed)

    cited_docs = [_to_doc(ev) for ev in (result.cited_evidence or [])]
    evidence_docs = [_to_doc(ev) for ev in (result.evidence or [])]
    cited_pages = {
        (getattr(ev, "paper", ""), getattr(ev, "page", 0)) for ev in (result.cited_evidence or [])
    }
    cited_expected_hit = bool(cited_pages & expected) if expected else None
    text_l = (result.answer or "").lower()
    unsupported_marked = any(m.lower() in text_l for m in _UNSUPPORTED_MARKERS)

    ret_metrics = evaluate_retrieved(evidence_docs, evidence_docs, expected, k=k, negative=negative)
    row = {
        **ret_metrics,
        "id": item.get("id") or "",
        "negative": negative,
        "has_citation": bool(result.cited_evidence),
        "answer_chars": len(result.answer or ""),
        "answer": result.answer,
        "leaked_sids": leaked,
        "invalid_citation_leaked": bool(leaked),
        "raw_invalid_sids": raw_invalid,
        "raw_had_invalid_citation": raw_invalid_flag,
        "cited_expected_page_hit": cited_expected_hit if cited_docs else None,
        "unsupported_marker_present": unsupported_marked if negative else None,
        "timings": result.timings,
    }
    if judge:
        try:
            row.update(_llm_judge(result, item, api_key))
        except Exception as e:
            row["judge_error"] = f"{type(e).__name__}: {e}"[:200]
    return row


def evaluate_qa(
    dataset,
    chunks,
    run_fn=None,
    k=5,
    api_key="",
    ss_key="",
    topic_name="er",
    judge=False,
    limit=None,
    workers=1,
    checkpoint_path="",
):
    """对题集逐题运行问答内核并汇总答案级指标；run_fn 可注入 fake 供离线单测。"""
    runner = run_fn or run_qa
    papers = sorted(
        {d.metadata.get("source_paper") for d in chunks if d.metadata.get("source_paper")}
    )
    items = dataset[:limit] if limit else dataset

    def summarize(all_rows):
        return _summarize_rows(all_rows, k, judge)

    if workers <= 1:
        rows = []
        for item in items:
            rows.append(
                _eval_one_item(item, runner, papers, chunks, k, api_key, ss_key, topic_name, judge)
            )
        if checkpoint_path:
            _write_output(checkpoint_path, rows, summarize(rows), k, judge, partial=True)
        return {"k": k, "summary": summarize(rows), "rows": rows}

    ordered = [None] * len(items)
    lock = threading.Lock()
    done_count = 0
    with ThreadPoolExecutor(max_workers=workers) as pool:
        futures = {
            pool.submit(
                _eval_one_item,
                item,
                runner,
                papers,
                chunks,
                k,
                api_key,
                ss_key,
                topic_name,
                judge,
            ): idx
            for idx, item in enumerate(items)
        }
        for fut in as_completed(futures):
            idx = futures[fut]
            ordered[idx] = fut.result()
            with lock:
                done_count += 1
                completed = [r for r in ordered if r is not None]
                if checkpoint_path:
                    _write_output(
                        checkpoint_path, completed, summarize(completed), k, judge, partial=True
                    )
                r = ordered[idx]
                print(
                    f"[{done_count}/{len(items)}] {r['id']:<10} "
                    f"leak={r['invalid_citation_leaked']} cited={r['has_citation']} "
                    f"err={r.get('error', '')[:40]}",
                    flush=True,
                )
    rows = ordered
    return {"k": k, "summary": summarize(rows), "rows": rows}


def _write_output(path, rows, summary, k, judge, partial=False):
    payload = {"k": k, "partial": partial, "summary": summary, "rows": rows}
    Path(path).write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")


def _summarize_rows(rows, k, judge):

    pos = [r for r in rows if not r["negative"]]
    neg = [r for r in rows if r["negative"]]
    cited_pos = [r for r in pos if r["has_citation"]]
    summary = {
        "questions_total": len(rows),
        "positive_questions": len(pos),
        "negative_questions": len(neg),
        "invalid_citation_leak_rate": average(
            [1.0 if r["invalid_citation_leaked"] else 0.0 for r in rows]
        ),
        "answers_with_invalid_leak": sum(1 for r in rows if r["invalid_citation_leaked"]),
        "raw_invalid_citation_rate": average(
            [1.0 if r["raw_had_invalid_citation"] else 0.0 for r in rows]
        ),
        "answers_with_raw_invalid_citation": sum(1 for r in rows if r["raw_had_invalid_citation"]),
        "positive_citation_rate": average([1.0 if r["has_citation"] else 0.0 for r in pos]),
        "cited_expected_page_hit_rate": average(
            [1.0 if r["cited_expected_page_hit"] else 0.0 for r in cited_pos]
        ),
        "negative_unsupported_marker_rate": average(
            [1.0 if r["unsupported_marker_present"] else 0.0 for r in neg]
        ),
        f"recall@{k}": average([r["recall_at_k"] for r in pos]),
        "mrr": average([r["mrr"] for r in pos]),
        "any_page_hit": average([1.0 if r["any_page_hit"] else 0.0 for r in pos]),
    }

    if judge:
        support_vals = [
            r["judge_citation_support_rate"]
            for r in pos
            if isinstance(r.get("judge_citation_support_rate"), (int, float))
        ]
        neg_vals = [
            1.0 if r["judge_negative_abstention_correct"] else 0.0
            for r in neg
            if isinstance(r.get("judge_negative_abstention_correct"), bool)
        ]
        summary["judge_citation_support_rate"] = average(support_vals)
        summary["judge_negative_abstention_correct_rate"] = average(neg_vals)

    return summary


def load_chunks(path):
    from langchain_core.documents import Document

    raw = json.loads(Path(path).read_text(encoding="utf-8"))
    return [
        Document(
            page_content=r["text"],
            metadata={
                "source_paper": r["paper"],
                "page": int(r["page"]) - 1,
                "chunk_index": r.get("chunk_index"),
            },
        )
        for r in raw
    ]


def load_dataset(path):
    return [
        json.loads(line)
        for line in Path(path).read_text(encoding="utf-8").splitlines()
        if line.strip() and not line.startswith("#")
    ]


def main():
    ap = argparse.ArgumentParser(description="基于共享问答内核的答案级评测")
    ap.add_argument("--chunks", required=True)
    ap.add_argument("--dataset", required=True)
    ap.add_argument("--k", type=int, default=5)
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--ids", default="", help="逗号分隔的题目 id 子集，优先于 --limit")
    ap.add_argument("--judge", action="store_true")
    ap.add_argument("--workers", type=int, default=4)
    ap.add_argument("--api-key", default="")
    ap.add_argument("--out", default="")
    args = ap.parse_args()

    from eval.run_local import LocalStore
    from services.embeddings import get_embeddings_model
    from langchain_core.vectorstores import InMemoryVectorStore

    docs = load_chunks(args.chunks)
    dataset = load_dataset(args.dataset)
    if args.ids:
        wanted = {x.strip() for x in args.ids.split(",") if x.strip()}
        dataset = [d for d in dataset if d.get("id") in wanted]
    api_key = args.api_key or os.getenv("DEEPSEEK_API_KEY", "")
    ss_key = os.getenv("SS_API_KEY", "")
    if not api_key or not ss_key:
        try:
            from services.config import SS_API_KEY, USER_API_KEY

            api_key = api_key or USER_API_KEY
            ss_key = ss_key or SS_API_KEY
        except Exception:
            pass
    if not api_key:
        raise SystemExit("未找到 DEEPSEEK_API_KEY，无法运行真实问答评测。")

    # 与线上一致：把向量库句柄交给默认 hybrid_retrieve（在 qa 内通过 db.similarity_search 调用）
    store = InMemoryVectorStore(get_embeddings_model())
    store.add_documents(docs)
    db = LocalStore(store)

    # 预热摘要一次（禁用上云，避免评测数据写入用户 Pinecone），多线程共享内存缓存
    import services.digests as digests_mod
    from services.context import get_paper_digests

    digests_mod.save_digest_to_cloud = lambda *a, **kw: True
    papers_all = sorted({d.metadata["source_paper"] for d in docs})
    digest_cache = get_paper_digests(papers_all, docs, api_key, ss_key, topic_name="eval_er_v2")
    retrieve_lock = threading.Lock()

    def safe_digest_fn(wanted, chunks, key, ss="", **kw):
        return {p: digest_cache[p] for p in wanted if p in digest_cache}

    def runner(question, **kwargs):
        kwargs["db"] = db
        kwargs["digest_fn"] = safe_digest_fn
        # hybrid_retrieve 内部读写 st.session_state BM25 缓存并跑 torch 模型，串行化保证线程安全
        orig_retrieve = kwargs.get("retrieve_fn")

        def locked_retrieve(*a, **kw):
            with retrieve_lock:
                if orig_retrieve:
                    return orig_retrieve(*a, **kw)
                from services.retrieval import hybrid_retrieve

                return hybrid_retrieve(*a, **kw)

        kwargs["retrieve_fn"] = locked_retrieve
        return run_qa(question, **kwargs)

    out = evaluate_qa(
        dataset,
        docs,
        run_fn=runner,
        k=args.k,
        api_key=api_key,
        ss_key=ss_key,
        judge=args.judge,
        limit=args.limit or None,
        workers=max(1, args.workers),
        checkpoint_path=args.out,
    )
    for row in out["rows"]:
        print(
            f"{row['id']:<12} leak={row['invalid_citation_leaked']} "
            f"raw_invalid={row['raw_had_invalid_citation']} cited={row['has_citation']}"
        )
    print("\n== 答案级指标汇总 ==")
    for name, value in out["summary"].items():
        print(f"{name}: {value:.3f}" if isinstance(value, float) else f"{name}: {value}")

    if args.out:
        out["meta"] = {
            "metrics_spec": "qa_answer_citations_v1",
            "dataset_sha256": file_sha256(args.dataset),
            "chunks_sha256": file_sha256(args.chunks),
            "llm_judge": bool(args.judge),
        }
        Path(args.out).write_text(json.dumps(out, ensure_ascii=False, indent=2), encoding="utf-8")
        print(f"\n明细已写入 {args.out}")


if __name__ == "__main__":
    main()
