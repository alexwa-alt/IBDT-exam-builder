"""Tests for the question catalogue spreadsheet (scripts/bank_catalogue.py). Run: python -m pytest tests"""
import shutil
import subprocess
import sys
from pathlib import Path

import openpyxl
import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

import bank_catalogue  # noqa: E402

FIXTURES = ROOT / "tests" / "fixtures"


@pytest.fixture
def bank(tmp_path):
    for name in ("challenge", "mcq_set", "mcq_single"):
        d = tmp_path / "source" / "questions" / name
        d.mkdir(parents=True)
        shutil.copy(FIXTURES / f"{name}.yaml", d / "question.yaml")
    broken = tmp_path / "source" / "questions" / "broken"
    broken.mkdir()
    (broken / "question.yaml").write_text("id: [unclosed\n")
    return tmp_path


def test_one_row_per_question(bank):
    out = bank / "cat.xlsx"
    rows = bank_catalogue.build(bank / "source", bank / "build", out)
    assert len(rows) == 4
    by_id = {r["id"]: r for r in rows}
    assert by_id["broken"]["errors"].startswith("could not read")
    wb = openpyxl.load_workbook(out)
    assert wb.sheetnames == ["Coverage", "Questions"]
    ws = wb["Questions"]
    heads = [c.value for c in ws[1]]
    kinds = {ws.cell(row=r, column=1).value: ws.cell(row=r, column=heads.index("Kind") + 1).value
             for r in range(2, ws.max_row + 1)}
    assert kinds["market-stall-shade"] == "Design challenge"
    items = {ws.cell(row=r, column=1).value: ws.cell(row=r, column=heads.index("MCQ items") + 1).value
             for r in range(2, ws.max_row + 1)}
    assert items["refillable-bottle-set"] == 5


def test_coverage_formulas_point_at_real_columns(bank):
    out = bank / "cat.xlsx"
    bank_catalogue.build(bank / "source", bank / "build", out)
    ws = openpyxl.load_workbook(out)["Coverage"]
    formulas = [c.value for row in ws.iter_rows() for c in row if isinstance(c.value, str) and c.value.startswith("=")]
    assert formulas and not any("{" in f for f in formulas)      # every {have:..}/{need:..} was filled in


@pytest.mark.skipif(not shutil.which("soffice"), reason="LibreOffice not installed")
def test_coverage_values(bank, tmp_path):
    out = bank / "cat.xlsx"
    bank_catalogue.build(bank / "source", bank / "build", out)
    calc = tmp_path / "calc"
    subprocess.run(["soffice", "--headless", "--convert-to", "xlsx", "--outdir", str(calc), str(out)],
                   check=True, capture_output=True, timeout=120)
    ws = openpyxl.load_workbook(calc / "cat.xlsx", data_only=True)["Coverage"]
    got = {(r[0], r[1]): r[3:6] for r in ws.iter_rows(min_row=7, max_row=17, values_only=True)}
    assert got[("SL Paper 1", "MCQ items in sets")] == (38, 5, 33)        # the fixture set has 5 items
    assert got[("HL Paper 2", "Design challenges (30 marks)")] == (2, 1, 1)


# ---------------------------------------------------------------- capacity.py (the top-up run)
sys.path.insert(0, str(ROOT / "scripts" / "generator"))
import capacity  # noqa: E402


def fake_bank(**n):
    """sl_single=20 → 20 SL stand-alone MCQs, sl_set=(5, 5) → two SL sets of 5, sl6=3 → three SL 6-mark ..."""
    bank = []
    for lv in ("sl", "hl"):
        st = ["A3.2.1"] if lv == "hl" else ["A1.1.1"]
        level = lv.upper()
        bank += [{"level": level, "type": "multiple-choice", "items": [{"syllabus": st}]}] * n.get(f"{lv}_single", 0)
        bank += [{"level": level, "type": "multiple-choice", "items": [{"syllabus": st}] * k}
                 for k in n.get(f"{lv}_set", ())]
        for marks in (6, 10):
            bank += [{"level": level, "marks": marks, "parts": [{"syllabus": st}]}] * n.get(f"{lv}{marks}", 0)
    bank += [{"level": "HL", "type": "design-challenge", "marks": 30,
              "questions": [{"parts": [{"syllabus": ["B2.1.1"]}]}]}] * n.get("challenges", 0)
    return bank


SYL = {"A1.1.1": {"level": "SL"}, "B2.1.1": {"level": "SL"}, "A3.2.1": {"level": "HL"}}


def test_capacity_and_top_up_plan():
    c = capacity.counts(fake_bank(sl_single=5, sl_set=(5,) * 5, sl6=5, sl10=2, hl_single=7, hl_set=(5,) * 7,
                                  hl6=5, hl10=2, challenges=1), SYL)
    assert capacity.capacity(c) == 1.0
    plan = capacity.plan(c, 1.25)
    after = dict(c)
    for level, kind, marks in plan:
        capacity._add(after, level, kind, marks, 5)
    assert not capacity.gaps(after, 1.25)
    assert capacity.capacity(after) >= 1.25
    assert len(plan) < 15


def test_rejected_questions_do_not_count():
    bank = fake_bank(sl6=5) + [{"level": "SL", "marks": 6, "status": "rejected", "parts": []}]
    assert capacity.counts(bank, SYL)["sl6"] == 5


def test_plan_is_empty_when_nothing_is_needed():
    c = capacity.counts(fake_bank(sl_single=5), SYL)
    assert capacity.plan(c, 0) == []
