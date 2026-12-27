"""离线比较每篇 24 个切片的取样覆盖率，不调用模型或向量库。"""

import argparse
from statistics import mean

from eval.metrics import expected_keys, file_sha256, page_recall
from eval.run_local import load_chunks, load_dataset
from services.retrieval import select_representative_chunks
from services.review import TEMPLATES, select_evidence


def compare(docs, questions):
    groups = {}
    for doc in docs:
        groups.setdefault(doc.metadata["source_paper"], []).append(doc)
    baseline = {p: select_representative_chunks(pool, max_chunks=24) for p, pool in groups.items()}
    rows = []
    for item in questions:
        expected = expected_keys(item.get("expected"))
        if not expected or item.get("negative"):
            continue
        papers = [item["paper"]] if item.get("paper") else list(groups)
        old = [doc for p in papers for doc in baseline[p]]
        new = [
            doc
            for p in papers
            for doc in select_evidence(groups[p], TEMPLATES["通用调研"], item["question"])
        ]
        rows.append(
            (item["id"], len(papers), page_recall(old, expected), page_recall(new, expected))
        )
    return rows


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--chunks", default="eval/chunks_er.json")
    parser.add_argument("--dataset", default="eval/questions_er_v2.jsonl")
    args = parser.parse_args()
    print("chunks", file_sha256(args.chunks), "dataset", file_sha256(args.dataset))
    rows = compare(load_chunks(args.chunks), load_dataset(args.dataset))
    for label, subset in [
        ("all", rows),
        ("single", [r for r in rows if r[1] == 1]),
        ("multi", [r for r in rows if r[1] > 1]),
    ]:
        if subset:
            print(
                label,
                len(subset),
                "page recall",
                *(round(mean(r[i] for r in subset), 4) for i in (2, 3))
            )
            print("full hits", *(sum(r[i] == 1 for r in subset) for i in (2, 3)))
    print("regressions", [r[0] for r in rows if r[2] > r[3]])
