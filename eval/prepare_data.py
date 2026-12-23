"""评测数据准备：定位线上主题的真实 namespace，恢复切片并导出供人工出题。

背景：线上启用登录鉴权后，工作区标识 = sha1(登录邮箱)[:16]，本地无登录会落到
"default"，导致 make_namespace 对不上线上数据。本脚本直接扫描索引里各 namespace
的 topic 元数据，找到目标主题的真实 namespace，再临时接管 make_namespace 完成恢复。

用法（仓库根目录）：
    python eval/prepare_data.py --topic er --out eval/chunks_er.json
"""

import argparse
import json
import os
import sys
import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


def _load_secrets():
    """脚本场景下没有 st.secrets，把 .streamlit/secrets.toml 注入环境变量，
    走 services.config 的 os.getenv 回退。必须在导入 services.config 之前调用。"""
    p = ROOT / ".streamlit" / "secrets.toml"
    if p.exists():
        with open(p, "rb") as f:
            data = tomllib.load(f)
        for k, v in data.items():
            if isinstance(v, str):
                os.environ.setdefault(k, v)


_load_secrets()

import streamlit as st  # noqa: E402

from services import vectorstore  # noqa: E402
from services.config import PINECONE_API_KEY, PINECONE_INDEX_NAME  # noqa: E402


def find_namespace_for_topic(topic):
    """扫描索引，返回 topic 元数据等于目标主题的那个 namespace。"""
    from pinecone import Pinecone

    idx = Pinecone(api_key=PINECONE_API_KEY).Index(PINECONE_INDEX_NAME)
    stats = idx.describe_index_stats()
    ns_map = getattr(stats, "namespaces", None) or {}
    hits = []
    for ns, info in ns_map.items():
        name = ns if isinstance(ns, str) else getattr(ns, "name", "")
        count = (
            info.get("vector_count", 0)
            if isinstance(info, dict)
            else getattr(info, "vector_count", 0)
        )
        if not name or name.startswith(("notes-", "topics-", "manifests-", "digests-")):
            continue
        # 取一条样本看 topic 元数据
        try:
            sample = idx.query(
                vector=[0.0] * _index_dim(idx), top_k=1, namespace=name, include_metadata=True
            )
            matches = getattr(sample, "matches", None) or []
            for m in matches:
                md = getattr(m, "metadata", None) or {}
                t = str(md.get("topic") or "").strip()
                if t:
                    hits.append((name, t, int(count or 0)))
        except Exception as e:
            print(f"  跳过 {name}: {e}")
    return hits


def _index_dim(idx):
    try:
        desc = idx.describe_index_stats()
        return int(getattr(desc, "dimension", 384) or 384)
    except Exception:
        return 384


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--topic", required=True)
    ap.add_argument("--out", default="")
    args = ap.parse_args()

    _load_secrets()
    if not PINECONE_API_KEY:
        raise SystemExit("缺少 PINECONE_API_KEY")

    print(f"扫描索引 {PINECONE_INDEX_NAME} 中含 topic 元数据的 namespace …")
    hits = find_namespace_for_topic(args.topic)
    for name, t, count in hits:
        print(f"  namespace={name[:16]}… topic={t!r} vectors={count}")

    target = [h for h in hits if h[1] == args.topic]
    if not target:
        raise SystemExit(f"没有找到 topic={args.topic!r} 的 namespace；上面是全部候选。")
    ns = target[0][0]
    print(f"\n命中目标主题 {args.topic!r} → namespace={ns}")

    # 接管 make_namespace，让 restore 用上真实 namespace
    vectorstore.make_namespace = lambda topic_name: ns if topic_name == args.topic else ns

    st.session_state["topics"] = {args.topic: {"files": [], "chunks": [], "db": None}}
    st.session_state["active_topic"] = args.topic
    vectorstore.restore_topic_from_pinecone(args.topic)
    t = st.session_state["topics"][args.topic]
    print(f"恢复：{len(t['files'])} 篇论文、{len(t['chunks'])} 个切片")
    for f in t["files"]:
        n = sum(1 for c in t["chunks"] if c.metadata.get("source_paper") == f)
        pages = sorted(
            {
                int(c.metadata.get("page", 0)) + 1
                for c in t["chunks"]
                if c.metadata.get("source_paper") == f
            }
        )
        print(f"  - {f}: {n} 切片, 页 {pages[0] if pages else '?'}–{pages[-1] if pages else '?'}")

    if args.out:
        payload = [
            {
                "paper": c.metadata.get("source_paper"),
                "page": int(c.metadata.get("page", 0)) + 1,
                "chunk_index": c.metadata.get("chunk_index"),
                "text": c.page_content,
            }
            for c in t["chunks"]
        ]
        Path(args.out).write_text(
            json.dumps(payload, ensure_ascii=False, indent=1), encoding="utf-8"
        )
        print(f"\n切片已导出到 {args.out}（{len(payload)} 条）")


if __name__ == "__main__":
    main()
