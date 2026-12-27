"""论文工作台的研究计划、筛选记录与组会材料。生成选题时不推断文献结论。"""

import csv
import io
import json
import re
import uuid
from datetime import datetime

PLAN_FIELDS = {
    "question": "研究问题",
    "method": "怎么做、需要什么数据",
    "risk": "最大风险与备选方案",
    "criteria": "纳入和排除标准",
    "fields": "对比维度",
    "overview": "了解领域",
    "target": "找直接证据",
    "challenge": "找局限或反例",
    "next": "下一步",
}
SEARCHES = ("overview", "target", "challenge")
DECISIONS = ("待精读", "纳入", "排除")
EXAMPLE = {
    "question": "对编程初学者，AI 分步提示与直接给出答案相比，能否改善无辅助迁移任务的表现？",
    "method": "先做结构化文献综述。把练习阶段的完成率与撤去工具后的独立测试成绩分开记录。",
    "risk": "同时报告两种干预和迁移测试的论文可能很少。可先梳理现有研究如何测量独立编程能力。",
    "criteria": "纳入明确描述初学者、反馈方式和独立后测的研究。仅有满意度或工具使用率的论文只用于背景。",
    "fields": "样本与场景，干预与对照，后测条件，主要发现，局限性",
    "overview": "programming education survey",
    "target": "programming hints learning",
    "challenge": "code generation overreliance",
    "next": "找三篇含后测的论文，检查后测时是否允许使用 AI。",
}


def propose_plans(llm, idea, constraints):
    """一次调用生成三条可比较的路径。只有用户选定的版本进入笔记。"""
    prompt = (
        "你是研究生开题导师。根据想法和可用条件提出三条实质不同、能在条件内完成的研究路径。"
        "一条尽量低成本，一条聚焦可测量的比较，一条考虑反例或边界条件。"
        "每项都写具体研究对象和可回答的问题、方法与数据来源类型、主要风险及降级方案、"
        "明确的纳入和排除标准、3到6个用中文逗号分隔的对比维度、明天能完成的第一步。"
        "这是待验证的计划，不声称存在研究空白或已有结果，不编造论文、作者、可用数据集或文献数量。"
        "overview、target、challenge 分别用于领域概览、直接证据、反例或局限，每条用2至5个英文关键词，"
        "只用空格分隔，避免句子和布尔操作符。其余用中文，每项不超过120字。"
        "仅输出 JSON 对象，plans 数组含三项，每项都用下列英文键，值为字符串。"
        + json.dumps(PLAN_FIELDS, ensure_ascii=False)
    )
    response = llm.invoke(
        [
            {"role": "system", "content": prompt},
            {
                "role": "user",
                "content": json.dumps({"想法": idea, "条件": constraints}, ensure_ascii=False),
            },
        ]
    )
    raw = response.content.strip()
    data = json.loads(re.sub(r"^```(?:json)?\s*|```$", "", raw, flags=re.I))
    items = data.get("plans") if isinstance(data, dict) else None
    if not isinstance(items, list) or len(items) != 3:
        raise ValueError("需要三个候选方案")
    plans = []
    for item in items:
        plan = {}
        for key in PLAN_FIELDS:
            value = item.get(key) if isinstance(item, dict) else None
            if not isinstance(value, str) or not value.strip() or len(value) > 300:
                raise ValueError("方案字段缺失或过长")
            plan[key] = " ".join(value.split())
        plans.append(plan)
    if len({p["question"] for p in plans}) != len(plans):
        raise ValueError("研究问题重复")
    return plans


def timestamp():
    return datetime.now().isoformat(timespec="seconds", sep=" ")


def plan_note(topic, plan):
    lines = ["## 开题计划", "", "以下为待验证的研究设计，检索词尚需结合实际命中情况调整。", ""]
    for key, label in PLAN_FIELDS.items():
        if plan.get(key):
            lines.extend([f"**{label}**　{plan[key]}", ""])
    return {
        "id": uuid.uuid4().hex,
        "ts": timestamp(),
        "topic": topic,
        "tags": ["开题计划"],
        "question": plan["question"],
        "content": "\n".join(lines).strip(),
        "project": {"kind": "plan", "plan": dict(plan)},
    }


def arxiv_key(entry):
    """同一预印本按版本无关的完整编号归并，保留旧式学科前缀。"""
    value = entry.split("/abs/")[-1].split("?")[0].split("#")[0]
    return re.sub(r"v\d+$", "", value)


def screening_note(topic, record, decision, reason, query, previous=None):
    if decision not in DECISIONS or (decision == "排除" and not reason.strip()):
        raise ValueError("请填写筛选决定和排除原因")
    now = timestamp()
    previous = previous or {}
    prior = previous.get("project", {})
    if prior and (
        previous["topic"] != topic or arxiv_key(prior["record"]["url"]) != arxiv_key(record["url"])
    ):
        raise ValueError("筛选对象不一致")
    data = {
        "kind": "screen",
        "record": record,
        "decision": decision,
        "reason": reason.strip(),
        "query": query,
        "first_seen": prior.get("first_seen", now),
    }
    return {
        "id": previous.get("id") or uuid.uuid4().hex,
        "ts": now,
        "topic": topic,
        "tags": ["文献筛选", decision],
        "question": record["title"],
        "content": (
            f"**{decision}**　{reason.strip() or '尚未记录理由'}\n\n"
            f"[arXiv · {record['id']}]({record['url']})　{record['year']}\n\n"
            f"检索式　{query or '未记录'}"
        ),
        "project": data,
    }


def project_state(notes, topic):
    plan, screens, findings = None, {}, []
    for note in sorted(notes, key=lambda n: n.get("ts", "")):
        if note.get("topic") != topic:
            continue
        data = note.get("project", {})
        if data.get("kind") == "plan" and isinstance(data.get("plan"), dict):
            plan = note
        elif data.get("kind") == "screen" and data.get("record", {}).get("url"):
            screens[arxiv_key(data["record"]["url"])] = note
        else:
            findings.append(note)
    return plan, screens, findings[::-1]


def screening_csv(screens):
    stream = io.StringIO(newline="")
    writer = csv.writer(stream)
    writer.writerow(
        ["标题", "年份", "arXiv", "DOI", "决定", "理由", "检索式", "首次记录", "更新", "链接"]
    )
    for note in screens.values():
        data = note["project"]
        r = data["record"]
        row = [
            r["title"],
            r["year"],
            r["id"],
            r["doi"],
            data["decision"],
            data["reason"],
            data["query"],
            data["first_seen"],
            note["ts"],
            r["url"],
        ]
        writer.writerow(
            ["'" + s if s.lstrip().startswith(("=", "+", "-", "@")) else s for s in row]
        )
    return stream.getvalue().encode("utf-8-sig")


def meeting_brief(topic, plan, screens, findings, discussion):
    lines = [f"# 组会讨论稿 · {topic}", "", timestamp()[:10], ""]
    if plan:
        lines.extend([plan["content"], ""])
    lines.extend(["## 文献筛选", ""])
    for decision in DECISIONS:
        rows = [n["project"] for n in screens.values() if n["project"]["decision"] == decision]
        lines.extend([f"### {decision}（{len(rows)}）", ""])
        for row in rows:
            record = row["record"]
            lines.append(f"- [{record['title']}]({record['url']})　{row['reason'] or '未填理由'}")
        lines.append("")
    lines.extend(
        ["## 请导师讨论", "", discussion.strip() or "研究范围是否可行？需要补充哪类证据？", ""]
    )
    if findings:
        lines.extend(
            [
                "## 选取的研读笔记",
                "",
                "各笔记的引用编号仅在本条笔记内有效，结论请对照原文复核。",
                "",
            ]
        )
        for note in findings:
            lines.extend(
                ["---", "", f"### {note.get('question') or '研读笔记'}", "", note["content"], ""]
            )
    return "\n".join(lines)
