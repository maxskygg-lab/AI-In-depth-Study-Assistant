"""从 arXiv 检索记录生成预印本题录，不补猜出版信息。"""

import re


def _line(value):
    return " ".join(str(value or "").split())


def _records(results):
    seen = set()
    for item in results:
        if "record" in item:
            record = item["record"]
            if record["id"] not in seen:
                seen.add(record["id"])
                yield record
            continue
        paper = item["obj"]
        url = _line(paper.entry_id)
        identifier = url.split("/abs/")[-1].split("?")[0].split("#")[0]
        if not identifier or identifier in seen:
            continue
        seen.add(identifier)
        yield {
            "id": identifier,
            "url": url,
            "title": _line(paper.title),
            "authors": [_line(a.name) for a in paper.authors if _line(a.name)],
            "year": str(paper.published.year) if paper.published else "",
            "category": _line(getattr(paper, "primary_category", "")),
            "doi": re.sub(
                r"^(?:https?://(?:dx\.)?doi\.org/|doi:\s*)",
                "",
                _line(getattr(paper, "doi", "")),
                flags=re.I,
            ),
            "abstract": _line(paper.summary),
        }


def paper_record(paper):
    """保留检索时的版本、作者和摘要，供跨检索的筛选记录与引用导出使用。"""
    return next(_records([{"obj": paper}]))


def _tex(text):
    special = {"\\": r"\textbackslash{}", "~": r"\textasciitilde{}", "^": r"\textasciicircum{}"}
    return "".join(special.get(c, "\\" + c if c in "#%&_{}$" else c) for c in text)


def bibtex(results):
    entries = []
    for record in _records(results):
        key = "arxiv" + re.sub(r"[^a-zA-Z0-9.-]", "-", record["id"])
        fields = {
            "title": "{" + _tex(record["title"]) + "}",
            "author": " and ".join(_tex(a) for a in record["authors"]),
            "year": record["year"],
            "eprint": record["id"],
            "archivePrefix": "arXiv",
            "primaryClass": record.get("category", ""),
            "doi": record["doi"],
            "url": record["url"],
        }
        lines = [f"  {k} = {{{v}}}" for k, v in fields.items() if v]
        entries.append("@misc{" + key + ",\n" + ",\n".join(lines) + "\n}")
    return "\n\n".join(entries) + "\n"


def ris(results):
    lines = []
    for record in _records(results):
        fields = [
            ("TY", "UNPB"),
            ("TI", record["title"]),
            *(("AU", author) for author in record["authors"]),
            ("PY", record["year"]),
            ("DB", "arXiv"),
            ("AN", record["id"]),
            ("DO", record["doi"]),
            ("UR", record["url"]),
            ("AB", record["abstract"]),
        ]
        lines.extend(f"{tag}  - {value}" for tag, value in fields if value)
        lines.extend(["ER  - ", ""])
    return "\r\n".join(lines)
