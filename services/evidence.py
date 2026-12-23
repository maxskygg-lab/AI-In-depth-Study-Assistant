"""纯证据层：页面展开、分槽预算证据池与 [S#] 代码级引用闭环。

本模块不依赖 Streamlit，供线上问答内核与离线评测共用。
"""

import re
from dataclasses import dataclass

from langchain_core.documents import Document

_CITATION_GROUP_RE = re.compile(r"\[([^\[\]]*?)\]")
_SID_RE = re.compile(r"S\d+", re.I)


def _page(doc):
    try:
        return int(doc.metadata.get("page", 0) or 0) + 1
    except (TypeError, ValueError):
        return 1


def _chunk_index(doc):
    try:
        return int(doc.metadata.get("chunk_index", 0) or 0)
    except (TypeError, ValueError):
        return 0


def strip_overlap(previous, current, min_overlap=80, max_overlap=400):
    """去掉相邻切片之间因 chunk_overlap 产生的重复文本。"""
    if not previous:
        return current
    limit = min(len(previous), len(current), max_overlap)
    for size in range(limit, min_overlap - 1, -1):
        if previous[-size:] == current[:size]:
            return current[size:]
    return current


def _expand_unique_pages(docs, chunks, max_chars_per_page):
    """按传入顺序把 docs 展开为去重后的整页列表，不应用页数与总字数预算。"""
    if not docs:
        return []
    by_page = {}
    for chunk in chunks:
        paper = chunk.metadata.get("source_paper")
        if not paper:
            continue
        by_page.setdefault((paper, _page(chunk)), []).append(chunk)

    pages = []
    seen = set()
    for doc in docs:
        paper = doc.metadata.get("source_paper")
        page = _page(doc)
        key = (paper, page)
        if key in seen:
            continue
        page_chunks = by_page.get(key)
        if page_chunks:
            page_chunks = sorted(page_chunks, key=_chunk_index)
            parts = []
            previous = ""
            for chunk in page_chunks:
                raw = chunk.page_content.replace("\n", " ").strip()
                snippet = strip_overlap(previous, raw)
                previous = raw
                if snippet:
                    parts.append(snippet)
            text = "\n".join(parts).strip()
        else:
            text = doc.page_content.strip()
        if not text:
            continue
        if len(text) > max_chars_per_page:
            text = text[:max_chars_per_page] + "…"
        pages.append((key, Document(page_content=text, metadata={**doc.metadata, "parent": True})))
        seen.add(key)
    return pages


def expand_to_pages(docs, chunks, max_pages=8, max_chars_per_page=4000, max_total_chars=30000):
    """把检索到的碎片扩展成整页原文，同一页只保留一次，按预算截断。"""
    result = []
    total_chars = 0
    for _key, page_doc in _expand_unique_pages(docs, chunks, max_chars_per_page):
        text_len = len(page_doc.page_content)
        if total_chars + text_len > max_total_chars:
            break
        result.append(page_doc)
        total_chars += text_len
        if len(result) >= max_pages:
            break
    return result


def build_evidence_pool(
    retrieved,
    cited_docs,
    chunks,
    max_pages=8,
    max_chars_per_page=4000,
    max_total_chars=30000,
    min_retrieved_pages=None,
):
    """组装证据池：检索命中保底占位，摘要引用页只补剩余槽位，未用额度回补检索页。"""
    if max_pages <= 0:
        return []
    if min_retrieved_pages is None:
        min_retrieved_pages = (max_pages + 1) // 2
    min_retrieved_pages = max(0, min(min_retrieved_pages, max_pages))

    retrieved_pages = _expand_unique_pages(retrieved, chunks, max_chars_per_page)
    cited_pages = _expand_unique_pages(cited_docs, chunks, max_chars_per_page)

    chosen = []
    used = set()
    total_chars = 0

    def take(candidates, limit, origin):
        nonlocal total_chars
        added = 0
        for key, page_doc in candidates:
            if added >= limit or len(chosen) >= max_pages:
                break
            if key in used:
                continue
            text_len = len(page_doc.page_content)
            if total_chars + text_len > max_total_chars:
                continue
            page_doc.metadata = {**page_doc.metadata, "evidence_origin": origin}
            chosen.append(page_doc)
            used.add(key)
            total_chars += text_len
            added += 1

    take(retrieved_pages, min_retrieved_pages, "retrieved")
    take(cited_pages, max_pages - len(chosen), "cited")
    take(retrieved_pages, max_pages - len(chosen), "retrieved")
    chosen.sort(key=lambda d: 0 if d.metadata["evidence_origin"] == "retrieved" else 1)
    return chosen


@dataclass(frozen=True)
class EvidenceItem:
    """一条编号证据；page 为 1 基页码，与模型看到的 [S# | 文件 (P页码)] 一致。"""

    sid: str
    paper: str
    page: int
    text: str
    origin: str = "retrieved"

    @property
    def label(self):
        return f"[{self.sid} | {self.paper} (P{self.page})]"

    def snippet(self, max_chars=220):
        compact = " ".join(self.text.split())
        return compact if len(compact) <= max_chars else compact[:max_chars] + "…"

    def to_dict(self, max_chars=None):
        text = self.text if max_chars is None else self.snippet(max_chars)
        return {
            "sid": self.sid,
            "paper": self.paper,
            "page": self.page,
            "text": text,
            "origin": self.origin,
        }


class EvidenceLedger:
    """把证据池固化为 S1..Sn 账本；模型只能引用账本内编号，后端按账本还原出处。"""

    def __init__(self, items):
        self.items = list(items)
        self.by_sid = {item.sid: item for item in self.items}

    @classmethod
    def from_pages(cls, pages):
        items = []
        for idx, doc in enumerate(pages, 1):
            md = getattr(doc, "metadata", {}) or {}
            items.append(
                EvidenceItem(
                    sid=f"S{idx}",
                    paper=str(md.get("source_paper") or "未知"),
                    page=_page(doc),
                    text=doc.page_content.strip(),
                    origin=str(md.get("evidence_origin") or "retrieved"),
                )
            )
        return cls(items)

    def __len__(self):
        return len(self.items)

    def format_for_prompt(self):
        if not self.items:
            return "（本次检索未获得可引用的原文证据）"
        return "\n\n".join(f"{item.label}\n{item.text}" for item in self.items)

    def validate_citations(self, text):
        """校验答案中的 [S#]（兼容 [S1, S2]），剔除账本外编号并返回引用明细。

        旧式 P12 文本不计入有效 [S#] 引用；含未知 S 编号的括号组只保留其中有效编号。
        """
        raw = []
        invalid = []

        def replace(match):
            inner = match.group(1)
            found = [m.upper() for m in _SID_RE.findall(inner)]
            if not found:
                return match.group(0)
            for sid in found:
                if sid not in raw:
                    raw.append(sid)
            valid_here = []
            for sid in found:
                if sid in self.by_sid:
                    if sid not in valid_here:
                        valid_here.append(sid)
                elif sid not in invalid:
                    invalid.append(sid)
            return f"[{', '.join(valid_here)}]" if valid_here else ""

        cleaned = _CITATION_GROUP_RE.sub(replace, text or "")
        cleaned = re.sub(r"\[\s*\]|（\s*）|\(\s*\)", "", cleaned)
        cleaned = re.sub(r"[ \t]{2,}", " ", cleaned)
        cleaned = re.sub(r"[ \t]+([，。；、,.!?;:])", r"\1", cleaned)
        cleaned = re.sub(r"([（(])[ \t]+", r"\1", cleaned)
        cleaned = re.sub(r"[ \t]+([）)])", r"\1", cleaned)
        cleaned = re.sub(r"\n{3,}", "\n\n", cleaned).strip()

        valid = []
        for item in self.items:
            if re.search(rf"\b{re.escape(item.sid)}\b", cleaned) and item.sid not in valid:
                valid.append(item.sid)
        cited_items = [self.by_sid[sid] for sid in valid]
        return {
            "text": cleaned,
            "raw_citations": raw,
            "valid_citations": valid,
            "invalid_citations_removed": invalid,
            "cited_items": cited_items,
        }

    def source_cards(self, items=None):
        cards = []
        for item in self.items if items is None else items:
            cards.append(
                {
                    "sid": item.sid,
                    "paper": item.paper,
                    "page": item.page,
                    "label": item.label,
                    "snippet": item.snippet(),
                    "origin": item.origin,
                }
            )
        return cards
