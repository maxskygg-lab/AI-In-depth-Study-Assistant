"""把评测结果渲染成汇报用图表（前后对比 + 基线指标）。

输入：
    eval/bm25_compare.json   （compare_bm25.py --out 产物）
    eval/baseline.json       （run_eval.py --out 产物，可选）
输出：
    eval/figures/bm25_before_after.png
    eval/figures/hybrid_baseline.png   （有 baseline.json 时）

用法：python eval/make_charts.py
"""

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FIG_DIR = ROOT / "eval" / "figures"

import matplotlib  # noqa: E402

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402

# 中文字体（Windows）
for _f in ("Microsoft YaHei", "SimHei", "PingFang SC"):
    try:
        matplotlib.font_manager.findfont(_f, fallback_to_default=False)
        plt.rcParams["font.family"] = _f
        break
    except Exception:
        continue
plt.rcParams["axes.unicode_minus"] = False

INK = "#2B3A52"
BRAND = "#3355D1"
BEFORE = "#A9B5C6"
AFTER = "#3355D1"
JADE = "#0E8F64"


def _load(name):
    p = ROOT / "eval" / name
    if not p.exists():
        return None
    return json.loads(p.read_text(encoding="utf-8"))


def _style(ax):
    for s in ("top", "right"):
        ax.spines[s].set_visible(False)
    for s in ("left", "bottom"):
        ax.spines[s].set_color("#D5DDE8")
    ax.tick_params(colors=INK, labelsize=11)
    ax.yaxis.grid(True, color="#EEF2F7", linewidth=1)
    ax.set_axisbelow(True)


def bm25_chart(data, suffix=""):
    k = data.get("k", 5)
    labels = [f"Recall@{k}", "MRR"]
    before = [data["before"]["recall"], data["before"]["mrr"]]
    after = [data["after"]["recall"], data["after"]["mrr"]]

    fig, ax = plt.subplots(figsize=(7.2, 4.4), dpi=160)
    x = range(len(labels))
    w = 0.36
    b1 = ax.bar([i - w / 2 for i in x], before, w, label="优化前 · 按字符切词", color=BEFORE)
    b2 = ax.bar([i + w / 2 for i in x], after, w, label="优化后 · 按词切词", color=AFTER)
    for bars in (b1, b2):
        for r in bars:
            ax.text(
                r.get_x() + r.get_width() / 2,
                r.get_height() + 0.015,
                f"{r.get_height():.2f}",
                ha="center",
                va="bottom",
                fontsize=11,
                color=INK,
                fontweight="bold",
            )
    ax.set_xticks(list(x))
    ax.set_xticklabels(labels)
    ax.set_ylim(0, max(after + before) * 1.25 + 0.05)
    ax.set_ylabel("得分（0–1）", color=INK)
    ax.set_title(
        "BM25 切词修复：检索质量前后对比", color=INK, fontsize=14, fontweight="bold", pad=14
    )
    ax.legend(frameon=False, fontsize=10, loc="upper right")
    _style(ax)
    fig.tight_layout()
    FIG_DIR.mkdir(parents=True, exist_ok=True)
    out = FIG_DIR / f"bm25_before_after{suffix}.png"
    fig.savefig(out, bbox_inches="tight")
    plt.close(fig)
    print(f"已生成 {out}")


def baseline_chart(data, suffix=""):
    s = data.get("summary", {})
    k = data.get("k", 5)
    items = [
        (f"Recall@{k}", s.get(f"recall@{k}", 0)),
        ("MRR", s.get("mrr", 0)),
        ("整页召回", s.get("page_recall", 0)),
        ("证据沾边率(≥1页)", s.get("any_page_hit", s.get("citation_hit", 0))),
    ]
    labels = [a for a, _ in items]
    vals = [b for _, b in items]
    fig, ax = plt.subplots(figsize=(7.6, 4.4), dpi=160)
    bars = ax.bar(labels, vals, 0.5, color=[BRAND, BRAND, JADE, JADE])
    for r in bars:
        ax.text(
            r.get_x() + r.get_width() / 2,
            r.get_height() + 0.015,
            f"{r.get_height():.2f}",
            ha="center",
            va="bottom",
            fontsize=11,
            color=INK,
            fontweight="bold",
        )
    ax.set_ylim(0, 1.12)
    ax.set_ylabel("得分（0–1）", color=INK)
    n = s.get("questions", "?")
    ax.set_title(
        f"混合检索基线（{n} 题 · 页级证据）", color=INK, fontsize=14, fontweight="bold", pad=14
    )
    _style(ax)
    fig.tight_layout()
    FIG_DIR.mkdir(parents=True, exist_ok=True)
    out = FIG_DIR / f"hybrid_baseline{suffix}.png"
    fig.savefig(out, bbox_inches="tight")
    plt.close(fig)
    print(f"已生成 {out}")


def main():
    import argparse

    ap = argparse.ArgumentParser()
    ap.add_argument("--bm25", default="bm25_compare_er.json")
    ap.add_argument("--baseline", default="baseline_er.json")
    ap.add_argument("--suffix", default="_er")
    args = ap.parse_args()

    bm = _load(args.bm25)
    base = _load(args.baseline)
    if bm:
        bm25_chart(bm, args.suffix)
    else:
        print(f"缺少 eval/{args.bm25}，先跑 compare_bm25.py")
    if base:
        baseline_chart(base, args.suffix)
    else:
        print(f"（可选）缺少 eval/{args.baseline}，先跑 run_local.py")


if __name__ == "__main__":
    main()
