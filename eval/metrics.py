"""检索评测指标：页级召回、MRR、证据命中。

约定：文档 metadata 里的 page 是 0 基（PDF 第 1 页为 0），
评测数据集里的页码是给人看的 1 基页码。
"""

import hashlib
from pathlib import Path


def file_sha256(path):
    """文件内容指纹，写入评测结果便于核对题集与语料版本。"""
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def doc_key(doc):
    md = getattr(doc, "metadata", None) or {}
    try:
        page = int(md.get("page") or 0)
    except (TypeError, ValueError):
        page = 0
    return str(md.get("source_paper") or ""), page + 1


def expected_keys(evidence):
    keys = set()
    for item in evidence or []:
        paper = str(item.get("paper") or "")
        for page in item.get("pages") or []:
            try:
                keys.add((paper, int(page)))
            except (TypeError, ValueError):
                continue
    return keys


def page_recall(docs, expected, k=None):
    """命中页数 / 期望页数；没有期望页时返回 None。"""
    if not expected:
        return None
    subset = docs[:k] if k else docs
    got = {doc_key(d) for d in subset}
    return len(got & expected) / len(expected)


def mrr(docs, expected):
    """首个命中片段的名次倒数；未命中为 0。"""
    for rank, doc in enumerate(docs, 1):
        if doc_key(doc) in expected:
            return 1.0 / rank
    return 0.0


def citation_hit(docs, expected):
    """证据池里是否至少覆盖一个期望页。"""
    return bool({doc_key(d) for d in docs} & expected)


def paper_coverage(docs, expected, k=None):
    """前 k 条结果覆盖的期望论文比例；无期望论文时返回 None。"""
    expected_papers = {p for p, _ in expected} if expected else set()
    if not expected_papers:
        return None
    subset = docs[:k] if k else docs
    got_papers = {doc_key(d)[0] for d in subset}
    return len(expected_papers & got_papers) / len(expected_papers)


def evaluate_retrieved(retrieved, pages, expected, k=5, negative=False):
    """单题统一指标口径，供 run_local.py 与 run_eval.py 共同调用。

    recall_at_k 严格在前 k 条检索切片上计算；any_page_hit 仅表示证据池至少包含一个期望页，
    full_page_hit 表示证据池覆盖全部期望页。二者都不代表 LLM 答案引用正确。
    """
    any_hit = citation_hit(pages, expected) if not negative else None
    return {
        "recall_at_k": None if negative else page_recall(retrieved, expected, k=k),
        "mrr": None if negative else mrr(retrieved[:k], expected),
        "page_recall": None if negative else page_recall(pages, expected),
        "any_page_hit": any_hit,
        "full_page_hit": None if negative else (page_recall(pages, expected) == 1.0),
        # 兼容旧版 summary / 图表字段名，含义等同于 any_page_hit
        "citation_hit": any_hit,
        "paper_coverage": None if negative else paper_coverage(retrieved, expected, k=k),
        "expected_papers": len({p for p, _ in expected}) if expected else 0,
        "negative": bool(negative),
    }


def summarize_rows(rows, k=5):
    """汇总检索指标，并单列跨论文子集表现与负样本题数。"""
    pos = [r for r in rows if not r.get("negative")]
    cross = [r for r in pos if r.get("expected_papers", 1) > 1]
    single = [r for r in pos if r.get("expected_papers", 1) <= 1]
    summary = {
        "questions": len(pos),
        "negative_questions": len(rows) - len(pos),
        f"recall@{k}": average([r["recall_at_k"] for r in pos]),
        "mrr": average([r["mrr"] for r in pos]),
        "page_recall": average([r["page_recall"] for r in pos]),
        "any_page_hit": average(
            [1.0 if r["any_page_hit"] else 0.0 for r in pos if r["any_page_hit"] is not None]
        ),
        "full_page_hit": average(
            [1.0 if r["full_page_hit"] else 0.0 for r in pos if r["full_page_hit"] is not None]
        ),
        # 兼容旧版读取方
        "citation_hit": average(
            [1.0 if r["citation_hit"] else 0.0 for r in pos if r["citation_hit"] is not None]
        ),
    }
    if cross:
        summary["cross_questions"] = len(cross)
        summary["cross_recall_at_k"] = average([r["recall_at_k"] for r in cross])
        summary["cross_paper_coverage_at_k"] = average([r["paper_coverage"] for r in cross])
    if single:
        summary["single_recall_at_k"] = average([r["recall_at_k"] for r in single])
    return summary


def average(values):
    values = [v for v in values if v is not None]
    return sum(values) / len(values) if values else 0.0
