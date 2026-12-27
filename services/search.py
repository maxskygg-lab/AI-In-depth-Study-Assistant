"""构建 arXiv 检索式，固定每次检索的范围与排序参数。"""

import math
import re
from datetime import date


def build_query(text, category="", journal=""):
    text = text.strip()
    if not text:
        raise ValueError("请输入关键词")
    if re.search(r'\b(?:AND|OR|ANDNOT)\b|["():]', text):
        query = f"({text})"
    else:
        query = " AND ".join("all:" + word for word in text.split())
    if category:
        cats = category.strip("()").split(" OR ")
        query += " AND (" + " OR ".join("cat:" + cat for cat in cats) + ")"
    venues = [s.strip().replace('"', "") for s in re.split("[,，]", journal) if s.strip()]
    if venues:
        query += " AND (" + " OR ".join(f'jr:"{v}" OR co:"{v}"' for v in venues) + ")"
    return query


def rank_results(items, mode, relevance_weight):
    """分页加载后沿用发起检索时的排序。默认相关性和最新顺序由 arXiv 返回。"""
    if "引用量" in mode:
        items.sort(key=lambda x: x.get("citations") or 0, reverse=True)
    elif "综合" in mode or "影响力" in mode:
        for item in items:
            age = max(0, date.today().year - item["obj"].published.year)
            bonus = {0: 40, 1: 20, 2: 10}.get(age, 0) if "影响力" in mode else max(0, 30 - age * 10)
            influence = min(100, math.log10((item.get("citations") or 0) + 1) / 3 * 100 + bonus)
            score = item.get("sim_score")
            item["total_score"] = (
                influence
                if score is None
                else score * relevance_weight + influence * (1 - relevance_weight)
            )
        items.sort(key=lambda x: x["total_score"], reverse=True)
