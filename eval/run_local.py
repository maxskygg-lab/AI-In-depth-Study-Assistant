"""本地混合检索评测：用 InMemoryVectorStore 复现线上检索管线，无需 Pinecone。

从 eval/fetch_papers.py 导出的切片重建向量库，跑与线上一致的
BM25 + Dense → RRF → Cross-Encoder 管线，输出页级指标。

用法：python eval/run_local.py --chunks eval/chunks_edu.json --dataset eval/questions.jsonl --k 5 --out eval/baseline.json
"""

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from langchain_core.documents import Document  # noqa: E402
from langchain_core.vectorstores import InMemoryVectorStore  # noqa: E402

from eval.metrics import (  # noqa: E402
    evaluate_retrieved,
    expected_keys,
    file_sha256,
    summarize_rows,
)
from services.evidence import build_evidence_pool  # noqa: E402
from services.embeddings import get_embeddings_model  # noqa: E402
from services.retrieval import hybrid_retrieve  # noqa: E402


def load_chunks(path):
    raw = json.loads(Path(path).read_text(encoding="utf-8"))
    docs = []
    for r in raw:
        docs.append(
            Document(
                page_content=r["text"],
                metadata={
                    "source_paper": r["paper"],
                    "page": int(r["page"]) - 1,  # 0 基，与线上一致
                    "chunk_index": r.get("chunk_index"),
                    "topic": "education_robot",
                },
            )
        )
    return docs


def load_dataset(path):
    items = []
    for line in Path(path).read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if line and not line.startswith("#"):
            items.append(json.loads(line))
    return items


class LocalStore:
    """把 Pinecone 风格的 dict filter 适配成 InMemoryVectorStore 需要的 callable。"""

    def __init__(self, store):
        self._store = store

    def similarity_search(self, query, k=4, filter=None, **kwargs):
        if isinstance(filter, dict):
            flt = lambda doc: all(doc.metadata.get(kk) == vv for kk, vv in filter.items())
        else:
            flt = filter
        return self._store.similarity_search(query, k=k, filter=flt, **kwargs)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--chunks", required=True)
    ap.add_argument("--dataset", required=True)
    ap.add_argument("--k", type=int, default=5)
    ap.add_argument("--out", default="")
    args = ap.parse_args()

    docs = load_chunks(args.chunks)
    dataset = load_dataset(args.dataset)
    papers = sorted({d.metadata["source_paper"] for d in docs})
    print(f"切片 {len(docs)} 条，论文 {len(papers)} 篇，题目 {len(dataset)} 道")

    print("加载 Embedding 模型并构建本地向量库 …")
    store = InMemoryVectorStore(get_embeddings_model())
    store.add_documents(docs)
    db = LocalStore(store)

    rows = []
    for item in dataset:
        negative = bool(item.get("negative")) or not item.get("expected")
        expected = expected_keys(item.get("expected"))
        paper = str(item.get("paper") or "").strip()
        if paper:
            target = [d for d in docs if d.metadata["source_paper"] == paper]
            kwargs = {"k": 20, "filter": {"source_paper": paper}}
        else:
            target = docs
            kwargs = {"k": 15, "fetch_k": 50, "lambda_mult": 0.6}
        retrieved = hybrid_retrieve(
            item["question"],
            target,
            db,
            kwargs,
            cache_key=f"local:{paper}",
            cross_paper=not paper,
        )
        pages = build_evidence_pool(
            retrieved, [], target, max_pages=8, max_chars_per_page=4000, max_total_chars=30000
        )
        row = {
            "id": item.get("id") or "",
            "paper": paper,
            **evaluate_retrieved(retrieved, pages, expected, k=args.k, negative=negative),
        }
        rows.append(row)
        if negative:
            print(f"{row['id']:<10} 负样本题（检索指标不计入均值）")
        else:
            print(
                f"{row['id']:<10} recall@{args.k}={row['recall_at_k']:.2f} "
                f"mrr={row['mrr']:.2f} page_recall={row['page_recall']:.2f} "
                f"any_hit={row['any_page_hit']} full_hit={row['full_page_hit']}"
            )

    summary = summarize_rows(rows, k=args.k)
    print("\n== 混合检索基线汇总（Recall@k 严格取前 k 条切片） ==")
    for name, value in summary.items():
        print(f"{name}: {value:.3f}" if isinstance(value, float) else f"{name}: {value}")

    if args.out:
        meta = {
            "metrics_spec": "strict_recall_at_k_v2",
            "dataset_sha256": file_sha256(args.dataset),
            "chunks_sha256": file_sha256(args.chunks),
            "embedding_model": "sentence-transformers/all-MiniLM-L6-v2",
            "reranker_model": "cross-encoder/ms-marco-MiniLM-L-6-v2",
        }
        Path(args.out).write_text(
            json.dumps(
                {"k": args.k, "meta": meta, "summary": summary, "rows": rows},
                ensure_ascii=False,
                indent=2,
            ),
            encoding="utf-8",
        )
        print(f"\n明细已写入 {args.out}")


if __name__ == "__main__":
    main()
