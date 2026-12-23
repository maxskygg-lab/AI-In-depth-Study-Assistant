"""BM25 切词修复的「优化前 / 优化后」对照评测。

背景：早期 BM25 把语料与查询都按**单个字符**切分（list(text.lower())），
导致任意含相同字母的片段都拿到相近分数，英文关键词匹配基本失效。
修复后改为按词切分（services.retrieval.tokenize：英文按词、中文二元组、去停用词）。

本脚本在同一份切片、同一套问题上，分别用两种切词跑纯 BM25 检索，
输出 Recall@k 与 MRR 的前后对照。只依赖 rank-bm25，不碰生产检索管线，
不需要向量模型 / Pinecone，可离线复现。

用法（仓库根目录）：
    python eval/compare_bm25.py --chunks eval/chunks_er.json --dataset eval/questions.jsonl --k 5
"""

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from rank_bm25 import BM25Okapi  # noqa: E402

from eval.metrics import average, expected_keys, mrr, page_recall  # noqa: E402
from services.retrieval import tokenize  # noqa: E402


class _Doc:
    def __init__(self, text, paper, page):
        self.page_content = text
        self.metadata = {"source_paper": paper, "page": page - 1}  # metrics 用 0 基


def load_chunks(path):
    raw = json.loads(Path(path).read_text(encoding="utf-8"))
    return [_Doc(r["text"], r["paper"], int(r["page"])) for r in raw]


def load_dataset(path):
    items = []
    for line in Path(path).read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if line and not line.startswith("#"):
            items.append(json.loads(line))
    return items


def bm25_rank(docs, query_tokens, corpus_tokens, k):
    bm25 = BM25Okapi(corpus_tokens)
    scores = bm25.get_scores(query_tokens)
    order = sorted(range(len(docs)), key=lambda i: scores[i], reverse=True)
    return [docs[i] for i in order[:k]]


def run(docs, dataset, k, mode):
    if mode == "before":
        corpus = [list(d.page_content.lower()) for d in docs]
        qtok = lambda q: list(q.lower())  # noqa: E731
    else:
        corpus = [tokenize(d.page_content) for d in docs]
        qtok = tokenize

    recalls, mrrs = [], []
    for item in dataset:
        expected = expected_keys(item.get("expected"))
        if not expected:
            continue
        paper = str(item.get("paper") or "").strip()
        if paper:
            idxs = [i for i, d in enumerate(docs) if d.metadata["source_paper"] == paper]
        else:
            idxs = list(range(len(docs)))
        subset = [docs[i] for i in idxs]
        sub_corpus = [corpus[i] for i in idxs]
        top = bm25_rank(subset, qtok(item["question"]), sub_corpus, k)
        recalls.append(page_recall(top, expected))
        mrrs.append(mrr(top, expected))
    return average(recalls), average(mrrs), len(recalls)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--chunks", required=True)
    ap.add_argument("--dataset", required=True)
    ap.add_argument("--k", type=int, default=5)
    ap.add_argument("--out", default="")
    args = ap.parse_args()

    docs = load_chunks(args.chunks)
    dataset = load_dataset(args.dataset)
    print(f"切片 {len(docs)} 条，题目 {len(dataset)} 道，k={args.k}\n")

    before_r, before_m, n = run(docs, dataset, args.k, "before")
    after_r, after_m, _ = run(docs, dataset, args.k, "after")

    print(f"{'指标':<14}{'优化前(按字符)':<18}{'优化后(按词)':<18}{'提升':<12}")
    print(
        f"{'Recall@' + str(args.k):<14}{before_r:<18.3f}{after_r:<18.3f}{after_r - before_r:+.3f}"
    )
    print(f"{'MRR':<14}{before_m:<18.3f}{after_m:<18.3f}{after_m - before_m:+.3f}")
    print(f"\n有效题目数：{n}")

    if args.out:
        payload = {
            "k": args.k,
            "questions": n,
            "before": {"recall": before_r, "mrr": before_m, "tokenization": "char"},
            "after": {"recall": after_r, "mrr": after_m, "tokenization": "word"},
        }
        Path(args.out).write_text(
            json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8"
        )
        print(f"结果已写入 {args.out}")


if __name__ == "__main__":
    main()
