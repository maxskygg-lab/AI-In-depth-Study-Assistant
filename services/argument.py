"""从保留的逐字摘录提出待验证研究问题，隔离事实、推测和导师意见。"""

import hashlib
import json
import re
from collections import Counter

from . import review

# 只读取 review_markdown 生成的摘录区，不把综述或其他笔记当作原文。
_EXCERPT = re.compile(
    r"^\*\*\[(E[1-9]\d*)\] (.+) · P([1-9]\d{0,7}) · (.+)\*\*\n\n> ([^\n]+)$", re.M
)
_UNSUPPORTED = re.compile(
    r"填补.{0,8}空白|国内外首次|全球首创|无人研究|尚无.{0,10}研究|从未.{0,6}研究|"
    r"尚未有.{0,10}研究|没有任何研究|首次提出|研究空白已|已证实创新|"
    r"https?://|doi:|\[\s*\d+\s*\]|【?\[?[ESP]\d+\b",
    re.I,
)
_FIELDS = (
    "question",
    "basis",
    "contribution",
    "design",
    "falsifier",
    "risk",
    "fallback",
    "query",
    "counter",
    "challenge",
)


def _verified(cells, pages):
    refs = Counter(c.ref for c in cells)
    result = []
    for cell in cells:
        if not cell.ref or refs[cell.ref] != 1:
            continue
        quote = review._compact(cell.quote)
        if 12 <= len(quote) <= 260 and any(
            quote in text for text in pages.get((cell.paper, cell.page), [])
        ):
            result.append(
                {
                    "id": cell.ref,
                    "paper": cell.paper,
                    "page": cell.page,
                    "field": cell.field,
                    "quote": quote,
                }
            )
    return result


def sources(topic, chunks, report, notes):
    """实时排除优先，历史快照须显式选择，且每项引文都必须在当前同篇同页找到。"""
    pages = {}
    for doc in chunks:
        md = doc.metadata
        try:
            page = int(md["page"]) + 1
        except (KeyError, TypeError, ValueError, OverflowError):
            continue
        if page > 0 and md.get("topic", topic) == topic:
            pages.setdefault((md.get("source_paper"), page), []).append(
                review._compact(doc.page_content)
            )
    options = []
    if report:
        cells = review.reviewed_cells(report["cells"], report["excluded"])
        options.append(("当前对比矩阵", report["request"][2], [c for c in cells if c.ref]))
    for note in reversed(notes):
        if note.get("topic") != topic or "结构化对比矩阵" not in note.get("tags", []):
            continue
        body = note["content"]
        if not body.startswith("### 文献对比矩阵\n"):
            continue
        _, marker, tail = body.rpartition("\n### 原文摘录\n")
        if not marker:
            continue
        cells = [
            review.Cell(
                paper.replace(r"\|", "|"),
                field.replace(r"\|", "|"),
                quote=quote,
                page=int(page),
                ref=ref,
            )
            for ref, paper, page, field, quote in _EXCERPT.findall(tail)
        ]
        label = f"历史快照 · {note['ts']} · {note['question'][:48]} · {note['id'][:6]}"
        options.append((label, note["question"], cells))
    result = {}
    for label, focus, cells in options:
        evidence = _verified(cells, pages)
        result[label] = {
            "focus": focus,
            "evidence": evidence,
            "skipped": len(cells) - len(evidence),
        }
    return result


def fingerprint(*parts):
    return hashlib.sha256(
        json.dumps(parts, ensure_ascii=False, sort_keys=True).encode()
    ).hexdigest()


def _field(item, key):
    value = item.get(key)
    if not isinstance(value, str):
        return ""
    value = review._compact(value)
    if len(value) > 350 or _UNSUPPORTED.search(value) or review._CITATION.search(value):
        return ""
    return value


def _query_ok(value):
    return (
        2 <= len(value.split()) <= 7
        and bool(re.fullmatch(r"[A-Za-z0-9 .+-]+", value))
        and bool(re.search(r"[A-Za-z]", value))
        and not set(value.split()).intersection({"AND", "OR", "ANDNOT"})
    )


def propose(llm, evidence, focus, constraints):
    by_id = {e["id"]: e for e in evidence}
    if len(by_id) != len(evidence) or len({e["paper"] for e in evidence}) < 2:
        raise ValueError("请选择至少两篇论文的证据")
    items = review._ask(
        llm,
        "你是开题评审。只根据提供的摘录，找出值得复核的测量差异、适用边界或方法分歧。"
        "不能从摘录缺失推断原文或整个领域没有研究。证据不够则返回空数组。"
        "给出最多三项有区别的候选问题，按在现有条件下可验证的程度排序。"
        "每项 refs 引用来自至少两篇不同论文的原文编号，使用输入中的准确编号。"
        "basis 只陈述这些摘录直接支持的事实，数值原样保留，说明是否可比。其他字段为建议或问题。"
        "禁止使用首创、无人研究等断言。不要编造作者、年份、数据、论文名或参考文献。"
        "不得在正文写引用编号或页码。每个字段不超过 120 字。严格返回以下 JSON 格式："
        '{"ideas":[{"question":"可检验的研究问题","refs":["E1","E4"],'
        '"basis":"两篇原文的具体差异","contribution":"如果得到验证，可能新增什么认识",'
        '"design":"按资源约束说明样本或数据、对照、指标与最低成本的试验",'
        '"falsifier":"出现什么观察应否定假设或放弃选题",'
        '"risk":"最可能失败的环节与需要先确认的条件","fallback":"条件不足时的缩小方案",'
        '"query":"查同类研究的2到5个英文关键词","counter":"查相反证据的另一组英文关键词",'
        '"challenge":"导师针对该设计最难回答的一个具体质疑？"}]}。检索词只用空格分隔，不用引号或操作符。',
        {"研究问题": focus, "现实限制": constraints, "已保留的原文": evidence},
        "ideas",
    )
    valid = []
    for item in items[:3]:
        refs = item.get("refs")
        if not isinstance(refs, list) or not all(isinstance(r, str) and r in by_id for r in refs):
            continue
        cited = [by_id[r] for r in dict.fromkeys(refs)]
        if len({e["paper"] for e in cited}) < 2:
            continue
        obj = {k: _field(item, k) for k in _FIELDS}
        if not all(obj.values()) or any(o["question"] == obj["question"] for o in valid):
            continue
        if (
            not all(_query_ok(obj[k]) for k in ("query", "counter"))
            or obj["query"].lower() == obj["counter"].lower()
        ):
            continue
        if not review._numbers(obj["basis"]) <= review._numbers(
            " ".join(e["quote"] for e in cited)
        ):
            continue
        valid.append({**obj, "sources": cited})
    return valid, len(items) - len(valid)


def compare_related(llm, idea, records):
    """核查选中摘要的局部重合，不从缺失信息推断差异。"""
    if not 1 <= len(records) <= 5:
        raise ValueError("一次可对照一至五篇论文")
    abstracts = {
        f"A{i}": review._compact(r.get("abstract"))[:4000] for i, r in enumerate(records, 1)
    }
    if not any(abstracts.values()):
        return []
    rows = review._ask(
        llm,
        "对照候选问题与设计，逐篇找摘要明确提到的共同点，并提出一个需要回到全文核对的具体问题。"
        "没有明确共同点则跳过。不得把未提及当成差异，不推断首创性或替用户判断创新。"
        "每篇最多一项。quote 必须是该摘要连续的原文，保留原语言和数字，长度12至260字符。"
        '只返回 {"matches":[{"id":"A1","quote":"原文","overlap":"具体共同点","check":"待查问题？"}]}。',
        {"问题": idea["question"], "设计": idea["design"], "摘要": abstracts},
        "matches",
    )
    matches = {}
    for row in rows:
        ref = row.get("id")
        if not isinstance(ref, str) or ref not in abstracts or ref in matches:
            continue
        quote = review._compact(row.get("quote"))
        overlap, check = _field(row, "overlap"), _field(row, "check")
        if not (12 <= len(quote) <= 260 and quote in abstracts[ref] and overlap and check):
            continue
        if not review._numbers(overlap) <= review._numbers(quote):
            continue
        record = records[int(ref[1:]) - 1]
        matches[ref] = dict(
            title=record["title"], url=record["url"], quote=quote, overlap=overlap, check=check
        )
    return [matches[k] for k in abstracts if k in matches]


def critique(llm, idea, constraints, answer):
    if not answer.strip():
        raise ValueError("请先回答导师的问题")
    items = review._ask(
        llm,
        "模拟严格但建设性的导师，针对学生的实际回答指出一个具体漏洞，提出可执行的修改和下一个追问。"
        "仅用所给材料，不以学生自述替代文献证据，不评价领域首创性。不要引入新事实或参考文献。"
        '只返回 {"feedback":[{"weakness":"尚未回答的要点","revision":"下一项修改","follow_up":"追问？"}]}。',
        {"方案和摘录": idea, "现实限制": constraints, "学生回答": answer},
        "feedback",
    )
    feedback = (
        {k: _field(items[0], k) for k in ("weakness", "revision", "follow_up")} if items else {}
    )
    if not feedback or not all(feedback.values()):
        raise ValueError("未取得完整的导师反馈")
    return feedback


def markdown(idea, focus, constraints, answer="", feedback=None, comparison="", matches=()):
    refs = ", ".join(s["id"] for s in idea["sources"])
    lines = [
        "## 选题论证 · 待验证",
        idea["question"],
        "仅基于下列摘录提出假设，尚不能据此判断整个领域的创新性。",
        f"原研究问题　{focus or '未指定'}",
        f"资源条件　{constraints or '待确认'}",
        "### 文献依据",
        f"{idea['basis']} [{refs}]",
    ]
    for src in idea["sources"]:
        lines.extend(
            [
                f"**[{src['id']}] {src['paper']} · P{src['page']} · {src['field']}**",
                f"> {src['quote']}",
            ]
        )
    lines.extend(
        [
            "### 待验证的贡献和研究设计",
            idea["contribution"],
            idea["design"],
            "**否定条件**　" + idea["falsifier"],
            "**风险**　" + idea["risk"],
            "**备选方案**　" + idea["fallback"],
            "### 相近工作与反例检索",
            "建议检索词　" + idea["query"] + " / " + idea["counter"],
            "本人核查记录　" + (comparison or "尚未记录相似工作与差异"),
        ]
    )
    if matches:
        lines.append("### 摘要对照 · 需回到全文复核")
        for match in matches:
            lines.extend(
                [
                    f"**[{match['title']}]({match['url']})**",
                    f"> {match['quote']}",
                    "可能重合　" + match["overlap"],
                    "待查全文　" + match["check"],
                ]
            )
    lines.extend(["### 模拟导师", idea["challenge"], "我的回答　" + (answer or "未作答")])
    if feedback:
        lines.extend(
            [
                "待补充　" + feedback["weakness"],
                "建议修改　" + feedback["revision"],
                "继续追问　" + feedback["follow_up"],
            ]
        )
    return "\n\n".join(lines)
