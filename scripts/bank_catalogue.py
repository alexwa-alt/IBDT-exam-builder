"""Write the question catalogue: one spreadsheet row per bank question, plus a Coverage sheet that counts how many
more questions of each type the bank needs for a chosen number of full papers.

The nightly build runs this after build_bank.py and uploads the file to Drive as review/DT_question_catalogue.xlsx,
so questions such as "how many HL Paper 1 sets do we have?" are a spreadsheet look-up rather than a job for an AI.

The Coverage sheet uses formulas, so it updates if you change its "Papers' worth wanted" cell (1.5 by default) or
filter and edit the Questions sheet in your own copy.

Reads source/questions/*/question.yaml, site/data/dt/syllabus.json (for HL-only statements; if it is missing, the
HL-only topics in scripts/generator/coverage.py are used) and build/data/review.json (build problems).

Usage: python scripts/bank_catalogue.py [--source source] [--build build] [--out build/DT_question_catalogue.xlsx]
"""
import argparse
import json
import sys
from pathlib import Path

import yaml
from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts" / "generator"))
from capacity import REQUIREMENTS  # noqa: E402
from coverage import HL_ONLY_TOPICS  # noqa: E402

FILE_NAME = "DT_question_catalogue.xlsx"
# What the Kind column says (the site's kinds: short, challenge, mcq, mcq-set).
KIND_NAMES = {"short": "Short question", "challenge": "Design challenge", "mcq": "Stand-alone MCQ",
              "mcq-set": "MCQ set"}

# (heading, width, key). The Coverage formulas find columns by key, so columns can be reordered here safely.
COLUMNS = [
    ("Id", 28, "id"), ("Title", 34, "title"), ("Level", 7, "level"), ("Paper", 7, "paper"),
    ("Kind", 17, "kind"), ("Marks", 7, "marks"), ("MCQ items", 10, "items"), ("HL-content items", 10, "hl_items"),
    ("HL content", 10, "hl_content"), ("Difficulty", 10, "difficulty"), ("Status", 11, "status"),
    ("Build problems", 30, "errors"), ("Written by", 11, "writer"), ("Written on", 12, "written_on"),
    ("Source", 18, "source_type"), ("Case study / reference", 24, "reference"), ("Topics", 22, "topics"),
    ("Syllabus statements", 34, "statements"), ("Command terms", 30, "terms"), ("Image source", 14, "images"),
    ("Figure rights", 12, "figure_rights"),
]
COL = {key: get_column_letter(i) for i, (_, _, key) in enumerate(COLUMNS, 1)}

HEAD = Font(bold=True, color="FFFFFF")
HEAD_FILL = PatternFill("solid", fgColor="1F4E79")
INPUT_FILL = PatternFill("solid", fgColor="FFF2CC")
GAP_FONT = Font(bold=True, color="C00000")


def parts_of(q):
    if q.get("type") == "design-challenge":
        return [p for b in q.get("questions") or [] for p in b.get("parts") or []]
    if q.get("type") == "multiple-choice":
        return q.get("items") or []
    return q.get("parts") or []


def kind_of(q):
    if q.get("type") == "multiple-choice":
        return "mcq-set" if len(q.get("items") or []) > 1 else "mcq"
    return "challenge" if q.get("type") == "design-challenge" else "short"


def load_hl(path):
    """A function: statement id -> True if it is HL-only."""
    try:
        sy = json.loads(Path(path).read_text(encoding="utf-8"))
        levels = {s["id"]: s.get("level") for s in sy["statements"]}
        return lambda s: levels.get(s) == "HL" if s in levels else s.rsplit(".", 1)[0] in HL_ONLY_TOPICS
    except (OSError, ValueError, KeyError):
        return lambda s: s.rsplit(".", 1)[0] in HL_ONLY_TOPICS


def image_source(q):
    """A short answer to "where do its figures come from" (the site's build_bank.image_sources is fuller)."""
    figures = [b for b in q.get("stimulus") or [] if isinstance(b, dict) and "figure" in b]
    for blk in q.get("questions") or []:
        figures += [b for b in blk.get("stimulus") or [] if isinstance(b, dict) and "figure" in b]
    if not figures:
        return "none"
    src = q.get("source") or {}
    if q.get("figure_rights") == "past-paper":
        return "past-paper"
    if src.get("photo_id"):
        return "photo bank"
    if src.get("photo"):
        return "uploaded"
    return "other"


def row_for(q, folder, is_hl, errors):
    parts = parts_of(q)
    statements = sorted({s for p in parts for s in p.get("syllabus") or []})
    kind = kind_of(q)
    src = q.get("source") or {}
    mcq = kind in ("mcq", "mcq-set")
    return {
        "id": q.get("id") or folder, "title": q.get("title") or "", "level": q.get("level") or "SL",
        "paper": int(q.get("paper") or (1 if mcq else 2)), "kind": KIND_NAMES[kind],
        "marks": q.get("marks"), "items": len(parts) if mcq else None,
        "hl_items": sum(1 for p in parts if any(is_hl(s) for s in p.get("syllabus") or [])) if mcq else None,
        "hl_content": "Yes" if any(is_hl(s) for s in statements) else "No",
        "difficulty": q.get("difficulty"), "status": q.get("status") or "",
        "errors": "; ".join(errors), "writer": src.get("generated_by") or "staff",
        "written_on": str(src.get("generated_on") or ""), "source_type": src.get("type") or "",
        "reference": str(src.get("reference") or src.get("case_study") or ""),
        "topics": ", ".join(sorted({s.rsplit(".", 1)[0] for s in statements})),
        "statements": ", ".join(statements),
        "terms": ", ".join(sorted({p["command_term"] for p in parts if p.get("command_term")})),
        "images": image_source(q), "figure_rights": q.get("figure_rights") or "original",
    }


def read_bank(source, is_hl, review):
    problems = {r["id"]: r.get("errors") or [] for r in review}
    rows = []
    for qdir in sorted(p for p in (Path(source) / "questions").iterdir() if p.is_dir()):
        try:
            q = yaml.safe_load((qdir / "question.yaml").read_text(encoding="utf-8"))
        except Exception as e:  # noqa: BLE001 - a broken file still gets a row, so it can be found
            rows.append({"id": qdir.name, "errors": f"could not read question.yaml: {e}"})
            continue
        if not isinstance(q, dict):
            rows.append({"id": qdir.name, "errors": "question.yaml is not a question"})
            continue
        rows.append(row_for(q, qdir.name, is_hl, problems.get(qdir.name, [])))
    return rows


def questions_sheet(ws, rows):
    ws.title = "Questions"
    for i, (head, width, _) in enumerate(COLUMNS, 1):
        c = ws.cell(row=1, column=i, value=head)
        c.font, c.fill = HEAD, HEAD_FILL
        c.alignment = Alignment(wrap_text=True, vertical="top")
        ws.column_dimensions[get_column_letter(i)].width = width
    for r, row in enumerate(rows, 2):
        for i, (_, _, key) in enumerate(COLUMNS, 1):
            ws.cell(row=r, column=i, value=row.get(key))
    ws.freeze_panes = "C2"
    ws.auto_filter.ref = f"A1:{get_column_letter(len(COLUMNS))}{max(2, len(rows) + 1)}"


def rng(key):
    return f"Questions!${COL[key]}:${COL[key]}"


def counted(*conds):
    """COUNTIFS conditions for questions that count: not rejected, plus the given (key, value) pairs."""
    out = [f'{rng("status")},"<>rejected"']
    for key, value in conds:
        out.append(f"{rng(key)},{json.dumps(value) if isinstance(value, str) else value}")
    return ",".join(out)


def count(*conds):
    return f"COUNTIFS({counted(*conds)})"


def total_items(*conds, key="items"):
    return f"SUMIFS({rng(key)},{counted(*conds)})"


# Coverage rows: (paper, what it needs, per full paper, "in bank" formula, how it is counted).
# {need:LABEL} and {have:LABEL} refer to another row's Needed / In bank cell. HL papers may use SL questions, so an
# HL row counts HL questions plus any SL ones the SL papers don't need. SL and HL papers never share a question.
SL1, SL2 = "SL Paper 1", "SL Paper 2"
HL1, HL2 = "HL Paper 1", "HL Paper 2"
COVERAGE = [
    ("sl1-single", SL1, "Stand-alone MCQs", 5, count(("level", "SL"), ("kind", "Stand-alone MCQ")),
     "SL stand-alone MCQs"),
    ("sl1-set", SL1, "MCQ items in sets", 25, total_items(("level", "SL"), ("kind", "MCQ set")),
     "Items in SL MCQ sets (a set of 5 counts 5)"),
    ("hl1-single", HL1, "Stand-alone MCQs", 7,
     count(("level", "HL"), ("kind", "Stand-alone MCQ")) + "+MAX(0,{have:sl1-single}-{need:sl1-single})",
     "HL stand-alone MCQs, plus SL ones the SL papers don't need"),
    ("hl1-set", HL1, "MCQ items in sets", 33,
     total_items(("level", "HL"), ("kind", "MCQ set")) + "+MAX(0,{have:sl1-set}-{need:sl1-set})",
     "Items in HL MCQ sets, plus SL set items the SL papers don't need"),
    ("hl1-hl", HL1, "MCQ items on HL-only content", 8, total_items(key="hl_items"),
     "MCQ items citing an HL-only statement"),
    ("sl2-6", SL2, "6-mark questions", 5, count(("level", "SL"), ("kind", "Short question"), ("marks", 6)),
     "SL 6-mark questions"),
    ("sl2-10", SL2, "10-mark questions", 2, count(("level", "SL"), ("kind", "Short question"), ("marks", 10)),
     "SL 10-mark questions"),
    ("hl2-6", HL2, "6-mark questions", 5,
     count(("level", "HL"), ("kind", "Short question"), ("marks", 6)) + "+MAX(0,{have:sl2-6}-{need:sl2-6})",
     "HL 6-mark questions, plus SL ones the SL papers don't need"),
    ("hl2-10", HL2, "10-mark questions", 2,
     count(("level", "HL"), ("kind", "Short question"), ("marks", 10)) + "+MAX(0,{have:sl2-10}-{need:sl2-10})",
     "HL 10-mark questions, plus SL ones the SL papers don't need"),
    ("hl2-hl", HL2, "6/10-mark questions with HL-only content (at least 3 per paper)", 3,
     count(("level", "HL"), ("kind", "Short question"), ("hl_content", "Yes")),
     "HL 6- and 10-mark questions citing an HL-only statement"),
    ("hl2-dc", HL2, "Design challenges (30 marks)", 1, count(("kind", "Design challenge")), "Design challenges"),
]


def coverage_sheet(ws):
    ws["A1"] = "How many more questions the bank needs"
    ws["A1"].font = Font(bold=True, size=14)
    ws["A3"] = "Papers' worth wanted (of each of the four papers):"
    ws["C3"] = 1.5
    ws["C3"].fill, ws["C3"].font = INPUT_FILL, Font(bold=True)
    ws["A4"] = ("Counts every question that is not rejected (drafts included). SL and HL papers never share a "
                "question; HL papers may use SL questions the SL papers don't need. Change the yellow cell to "
                "recalculate. Paper layouts follow the IB specimens (FORMATS in site/app.js).")
    ws["A4"].alignment = Alignment(wrap_text=True, vertical="top")
    ws.merge_cells("A4:G4")
    ws.row_dimensions[4].height = 45
    heads = ["Paper", "What it needs", "Per full paper", "Needed", "In bank", "Still to write", "How 'In bank' is counted"]
    widths = [13, 44, 10, 10, 10, 12, 56]
    top = 6
    for i, (h, w) in enumerate(zip(heads, widths), 1):
        c = ws.cell(row=top, column=i, value=h)
        c.font, c.fill = HEAD, HEAD_FILL
        c.alignment = Alignment(wrap_text=True)
        ws.column_dimensions[get_column_letter(i)].width = w
    where = {key: top + 1 + n for n, (key, *_) in enumerate(COVERAGE)}
    for key, paper, what, per, have, how in COVERAGE:
        r = where[key]
        have = have.replace("{have:", "{E:").replace("{need:", "{D:")
        for col in "DE":
            for k, rr in where.items():
                have = have.replace("{" + col + ":" + k + "}", f"{col}{rr}")
        ws.cell(row=r, column=1, value=paper)
        ws.cell(row=r, column=2, value=what)
        assert per == REQUIREMENTS[key][2], key        # the top-up run (capacity.py) counts the same way
        ws.cell(row=r, column=3, value=per)
        ws.cell(row=r, column=4, value=f"=ROUNDUP(C{r}*$C$3,0)")
        ws.cell(row=r, column=5, value="=" + have)
        ws.cell(row=r, column=6, value=f"=MAX(0,D{r}-E{r})").font = GAP_FONT
        ws.cell(row=r, column=7, value=how)
    ws.freeze_panes = f"A{top + 1}"

    # The bank at a glance: every level and kind.
    r = top + len(COVERAGE) + 3
    ws.cell(row=r, column=1, value="The bank by type").font = Font(bold=True, size=12)
    r += 1
    for i, h in enumerate(["Level", "Kind", "Questions", "MCQ items", "Rejected"], 1):
        c = ws.cell(row=r, column=i, value=h)
        c.font, c.fill = HEAD, HEAD_FILL
    for level in ("SL", "HL"):
        for kind in ("Stand-alone MCQ", "MCQ set", "Short question", "Design challenge"):
            if level == "SL" and kind == "Design challenge":
                continue
            r += 1
            ws.cell(row=r, column=1, value=level)
            ws.cell(row=r, column=2, value=kind)
            ws.cell(row=r, column=3, value="=" + count(("level", level), ("kind", kind)))
            if kind.startswith(("Stand", "MCQ")):
                ws.cell(row=r, column=4, value="=" + total_items(("level", level), ("kind", kind)))
            ws.cell(row=r, column=5, value=f'=COUNTIFS({rng("level")},"{level}",{rng("kind")},"{kind}",'
                                           f'{rng("status")},"rejected")')
    for level, kind, marks in (("SL", "Short question", 6), ("SL", "Short question", 10),
                               ("HL", "Short question", 6), ("HL", "Short question", 10)):
        r += 1
        ws.cell(row=r, column=1, value=level)
        ws.cell(row=r, column=2, value=f"  of which {marks}-mark")
        ws.cell(row=r, column=3, value="=" + count(("level", level), ("kind", kind), ("marks", marks)))


def build(source, build_dir, out):
    syl = ROOT / "site" / "data" / "dt" / "syllabus.json"
    try:
        review = json.loads((Path(build_dir) / "data" / "review.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        review = []
    rows = read_bank(source, load_hl(syl), review)
    wb = Workbook()
    questions_sheet(wb.active, rows)
    coverage_sheet(wb.create_sheet("Coverage", 0))
    wb.active = 0
    Path(out).parent.mkdir(parents=True, exist_ok=True)
    wb.save(out)
    return rows


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--source", default=str(ROOT / "source"))
    ap.add_argument("--build", default=str(ROOT / "build"))
    ap.add_argument("--out", default=str(ROOT / "build" / FILE_NAME))
    args = ap.parse_args()
    rows = build(args.source, args.build, args.out)
    print(f"wrote {args.out}: {len(rows)} questions")


if __name__ == "__main__":
    main()
