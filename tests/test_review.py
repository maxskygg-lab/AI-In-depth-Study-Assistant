import csv
import io
import json
from types import SimpleNamespace

import pytest
from langchain_core.documents import Document

from services import review


class Model:
    def __init__(self, **data):
        self.data = data
        self.requests = []

    def invoke(self, messages):
        self.requests.append(json.loads(messages[1]["content"]))
        return SimpleNamespace(content=json.dumps(self.data, ensure_ascii=False))


QUOTE = "A total of 52 students completed the task."


def doc(text=QUOTE, paper="a.pdf", page=4):
    return Document(page_content=text, metadata={"source_paper": paper, "page": page})


def entry(**overrides):
    return {"sid": "S1", "field": "样本", "value": "52 人", "quote": QUOTE, **overrides}


def test_review_uses_source_metadata_and_separate_paper_context():
    llm = Model(cells=[entry(page=42, paper="b.pdf")])
    chunks = [doc(QUOTE.replace("52 ", "52\n")), doc("Other paper", "b.pdf")]
    cells, count = review.extract_row(llm, "a.pdf", chunks, ["样本", "测量"], "样本有多大", 2)
    assert count == 1 and "b.pdf" not in llm.requests[0]["片段"]
    assert cells[0].ref == "E3" and cells[0].page == 5 and cells[0].paper == "a.pdf"
    assert cells[1].status == review.MISSING


@pytest.mark.parametrize(
    "bad",
    [
        entry(sid="S2"),
        entry(quote="A total of 52 subjects completed the task."),
        entry(value="52% 的学生"),
        entry(value="452 人"),
        entry(value="52 人 [S1]"),
        entry(quote="52"),
        entry(sid=["S1"]),
    ],
)
def test_mismatches_are_withheld(bad):
    cells, _ = review.extract_row(Model(cells=[bad]), "a.pdf", [doc()], ["样本"])
    assert cells == [review.Cell("a.pdf", "样本", review.REJECTED)]


def test_missing_page_does_not_invent_first_page_or_call_llm():
    cells, count = review.extract_row(None, "a.pdf", [doc(page=None), doc(page=-1)], ["样本"])
    assert not count and not cells[0].ref


def test_failed_model_response_is_not_treated_as_missing_evidence():
    with pytest.raises(ValueError):
        review.extract_row(Model(cells="broken"), "a.pdf", [doc()], ["样本"])


def test_focus_and_representatives_share_a_fixed_budget():
    docs = [doc(f"A standard paragraph number {i}", page=i) for i in range(70)]
    docs[23] = doc("unusual esoteric finding", page=23)
    selected = review.select_evidence(docs, ["核心方法"], "unusual esoteric", 6)
    assert len(selected) == 6 and docs[23] in selected and docs[0] in selected


def test_rejected_sentences_and_excluded_material_never_enter_exports_or_prompt():
    cells = [
        review.Cell("a|b", "样本", "原文匹配", "52 人", QUOTE, 5, "E1"),
        review.Cell("study", "样本", "原文匹配", "机密", "excluded content", 3, "E2"),
        review.Cell("other", "样本", "原文匹配", "定性研究", "qualitative study", 1, "E3"),
    ]
    reviewed = review.reviewed_cells(cells, ["E2"])
    llm = Model(
        sentences=[
            {"text": "样本包含52人。", "refs": ["E1"]},
            {"text": "两项研究的研究设计不同。", "refs": ["E1", "E3"]},
            {"text": "数值为80。", "refs": ["E1"]},
            {"text": "被排除。", "refs": ["E2", "E1"]},
            {"text": "无来源。", "refs": []},
            {"text": "错误来源 [E2]。", "refs": ["E3"]},
            {"text": "未知。", "refs": ["E999"]},
        ]
    )
    draft, dropped = review.synthesize(llm, reviewed)
    assert dropped == 5 and draft == "样本包含52人。 [E1]\n\n两项研究的研究设计不同。 [E1, E3]"
    md = review.review_markdown(reviewed, "哪种设计？", draft)
    assert r"a\|b" in md and "P5" in md and QUOTE in md
    exported = review.review_csv(reviewed, "=formula").decode("utf-8-sig")
    for output in [exported, md, str(llm.requests)]:
        assert "机密" not in output and "excluded content" not in output
    rows = list(csv.DictReader(io.StringIO(exported)))
    assert rows[0]["研究问题"] == "'=formula"
    assert rows[1]["状态"] == review.EXCLUDED
    assert rows[2]["证据编号"] == "E3"


def test_one_paper_cannot_stand_in_for_a_comparison():
    cells = [
        review.Cell("a", "结果", "原文匹配", "52 人", QUOTE, 1, "E1"),
        review.Cell("b", "结果", "原文匹配", "52 人", QUOTE, 2, "E2"),
    ]
    model = Model(sentences=[{"text": "共 52 人。", "refs": ["E1"]}])
    assert review.synthesize(model, cells) == ("", 1)


def test_supplement_only_uses_unseen_text_and_preserves_other_refs():
    docs = [doc(f"Group {i} had a new outcome reported.", page=i) for i in range(28)]
    fields = ["研究问题", "样本"]
    initial = review.select_evidence(docs, fields)
    remaining = [d for d in docs if d not in initial]
    llm = Model(cells=[entry(value="新的发现", quote=remaining[0].page_content)])
    cells = [
        review.Cell("a.pdf", "研究问题", "原文匹配", "研究", QUOTE, 1, "E1"),
        review.Cell("a.pdf", "样本"),
    ]
    added, size = review.supplement_cell(llm, docs, cells, 1, fields, "", "outcome")
    assert size == 4 and added.ref == "E2"
    assert added.page == remaining[0].metadata["page"] + 1
    assert all(d.page_content not in llm.requests[0]["片段"] for d in initial)
    with pytest.raises(ValueError):
        review.supplement_cell(llm, docs, cells, 0, fields, "", "")
    _, count = review.supplement_cell(None, initial, cells, 1, fields, "", "")
    assert count == 0
