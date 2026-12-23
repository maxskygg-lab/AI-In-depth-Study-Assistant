"""从 arXiv 下载教育机器人论文，用项目同一套解析/切块流程重建切片（无需 Pinecone 密钥）。

用法：python eval/fetch_papers.py --ids 1702.04835 1710.03064 1610.09610 --out eval/chunks_edu.json
"""

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from services.pdf import (  # noqa: E402
    download_arxiv_pdf_direct,
    load_pdf_documents,
    split_documents_with_stats,
)

TOPIC = "education_robot"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--ids", nargs="+", required=True)
    ap.add_argument("--out", default="eval/chunks_edu.json")
    args = ap.parse_args()

    all_chunks = []
    for aid in args.ids:
        print(f"\n=== {aid} ===")
        try:
            path = download_arxiv_pdf_direct(aid)
        except Exception as e:
            print(f"  下载失败：{e}")
            continue
        # 用 arxiv id 作为论文名，保证唯一
        file_name = f"{aid}.pdf"
        docs = load_pdf_documents(path, file_name, TOPIC)
        chunks, dropped = split_documents_with_stats(docs)
        pages = sorted({int(c.metadata.get("page", 0)) + 1 for c in chunks})
        print(
            f"  页 {pages[0] if pages else '?'}–{pages[-1] if pages else '?'} | "
            f"{len(chunks)} 切片 | 丢弃 {dropped}"
        )
        if not chunks:
            print("  无可提取文字（可能是扫描版），跳过")
            continue
        for c in chunks:
            all_chunks.append(
                {
                    "paper": c.metadata.get("source_paper"),
                    "page": int(c.metadata.get("page", 0)) + 1,
                    "chunk_index": c.metadata.get("chunk_index"),
                    "text": c.page_content,
                }
            )

    out = ROOT / args.out
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(all_chunks, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"\n共 {len(all_chunks)} 切片 → {out}")


if __name__ == "__main__":
    main()
