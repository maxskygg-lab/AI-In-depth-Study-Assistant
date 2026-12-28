"""生成当前用户的可读资料包。不遍历会话或磁盘，不接收登录凭据。"""

import io
import json
import re
import zipfile

from .bibliography import bibtex, ris
from .evidence import strip_overlap
from .notes import notes_markdown
from .personal import dataset
from .project import project_state, screening_csv


def _name(i, value):
    # 固定数字前缀避免同名、设备名和目录穿越，限制解压后的路径长度。
    label = re.sub(r'[\\/:*?"<>|\x00-\x1f]', "_", value)[:58].strip(" .")
    return f"{i:03d}-{label or '资料'}"


def _paper_text(pieces):
    lines = []
    page, previous = None, ""
    for piece in sorted(pieces, key=lambda p: (p["page"], p["chunk_index"])):
        if page != piece["page"]:
            page, previous = piece["page"], ""
            lines.append(f"\n第 {page + 1} 页\n")
        lines.append(strip_overlap(previous, piece["text"]))
        previous = piece["text"]
    return "\n".join(lines).strip() + "\n"


def _conversation(messages):
    lines = ["# 研读问答"]
    for msg in messages:
        if msg["role"] == "user":
            lines.extend(["", "## 提问", msg["content"]])
            continue
        lines.extend(["", "### 回答", msg["content"]])
        if msg.get("warning"):
            lines.append(msg["warning"])
        if msg.get("retired"):
            lines.append("此轮关联的论文已更换或移除。")
        for card in msg.get("sources", []):
            lines.extend(
                [
                    f"\n**[{card['sid']}] {card['paper']} · 第 {card['page']} 页**",
                    card.get("text") or card.get("snippet", ""),
                ]
            )
    return "\n".join(lines) + "\n"


def build_archive(state, topic=None, originals=False, warnings=()):
    journal, papers = dataset(state, [topic] if topic is not None else None)
    names = list(dict.fromkeys([*papers, *(n["topic"] for n in journal["notes"])]))
    report = {
        "topics": len(names),
        "papers": sum(len(files) for files in papers.values()),
        "notes": len(journal["notes"]),
        "answers": sum(m["role"] == "assistant" for m in journal["chat_history"]),
        "pdfs": 0,
    }
    folder_list = [
        "研究资料导出",
        "按编号分目录，笔记包含已保存的计划、文献筛选、对比和摘录。",
        "data.json 含结构化记录和论文切片。切片的 page 从 0 开始，文字版按实际页序编号。",
        "论文文字由切片拼接，可能有重复或缺页。请用 PDF 核对引文。",
        "仅包含已保存的资料和当前可见的问答。未保存的草稿、登录码和密钥不在包内。",
        "本文件包含私人研究资料，请妥善保管。",
        *warnings,
        "",
    ]
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=3) as out:
        for i, name in enumerate(names, 1):
            folder = _name(i, "默认主题" if name == "default_topic" else name) + "/"
            folder_list.append(folder)
            notes = [n for n in journal["notes"] if n["topic"] == name]
            messages = [m for m in journal["chat_history"] if m["topic"] == name]
            if notes:
                out.writestr(folder + "研究笔记.md", notes_markdown(notes))
            if messages:
                out.writestr(folder + "研读问答.md", _conversation(messages))
            _, screens, _ = project_state(notes, name)
            if screens:
                records = [n["project"] for n in screens.values()]
                out.writestr(folder + "筛选清单.csv", screening_csv(screens))
                out.writestr(folder + "参考文献.bib", bibtex(records))
                out.writestr(folder + "参考文献.ris", ris(records))
            for j, (paper, pieces) in enumerate(papers.get(name, {}).items(), 1):
                base = folder + "论文/" + _name(j, re.sub(r"(?i)\.pdf$", "", paper))
                out.writestr(base + ".txt", _paper_text(pieces))
                pdf = state.get("reader_originals", {}).get((name, paper)) if originals else None
                if pdf:
                    out.writestr(base + ".pdf", pdf, compress_type=zipfile.ZIP_STORED)
                    report["pdfs"] += 1
        folder_list.append(f"\n共 {report['papers']} 篇论文，含 {report['pdfs']} 份 PDF 原件。")
        out.writestr("说明.txt", "\n".join(folder_list))
        out.writestr("data.json", json.dumps({**journal, "papers": papers}, ensure_ascii=False))
    return buf.getvalue(), report
