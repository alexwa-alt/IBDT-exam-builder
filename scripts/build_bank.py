"""Build the DT question bank from the source folder.

For every source/questions/<id>/question.yaml it:
  1. checks the question against the syllabus, the command terms and the specimen format;
  2. draws the question (stimulus, parts and answer lines) and its markscheme as PNG page images,
     in the shape the site's paper builder already uses (pages / ms lists with sizes in mm);
  3. writes build/data/questions.json, tags.json and review.json.

Questions with errors are left out and listed in review.json. Nothing here is encrypted; the
encrypt step (a later milestone) turns build/ into the public site.

Usage: python scripts/build_bank.py [--source source] [--out build] [--only <id>]
"""
import argparse
import io
import json
import re
import shutil
import sys
from pathlib import Path

import pymupdf as fitz  # PyMuPDF, renders PDF pages to images
import yaml
from PIL import Image as PILImage
from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER, TA_RIGHT
from reportlab.lib.fonts import addMapping
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import (BaseDocTemplate, Flowable, Frame, Image, KeepTogether, PageTemplate, Paragraph,
                                Spacer, Table, TableStyle)

ROOT = Path(__file__).resolve().parent.parent
FONTS = ROOT / "fonts"
for name, file in [("Arial", "LiberationSans-Regular"), ("Arial-Bold", "LiberationSans-Bold"),
                   ("Arial-Italic", "LiberationSans-Italic"), ("Arial-BoldItalic", "LiberationSans-BoldItalic"),
                   ("DejaVu", "DejaVuSans")]:
    pdfmetrics.registerFont(TTFont(name, str(FONTS / f"{file}.ttf")))
addMapping("Arial", 0, 0, "Arial"); addMapping("Arial", 1, 0, "Arial-Bold")
addMapping("Arial", 0, 1, "Arial-Italic"); addMapping("Arial", 1, 1, "Arial-BoldItalic")

# Page geometry must match site/paper.js: question images sit beside a 13 mm number column.
Q_W, MS_W, PAGE_H = 161 * mm, 174 * mm, 257 * mm
DPI = 150

BODY = ParagraphStyle("body", fontName="Arial", fontSize=10.5, leading=14, spaceAfter=6)
SMALL = ParagraphStyle("small", parent=BODY, fontSize=8.5, leading=11, textColor=colors.HexColor("#333333"))
CAP = ParagraphStyle("cap", parent=BODY, spaceBefore=4, spaceAfter=4)
SRC = ParagraphStyle("src", parent=SMALL, alignment=TA_CENTER, fontSize=7.5, spaceBefore=2)
CELL = ParagraphStyle("cell", parent=BODY, fontSize=9.5, leading=12, spaceAfter=0)
RIGHT = ParagraphStyle("right", parent=BODY, alignment=TA_RIGHT)
TICK = ' <font name="DejaVu">\u2713</font>'

# Command terms and mark values seen in the specimen SL Paper 2, allowed alongside the department's list.
SPECIMEN_TERMS = {"State": {1, 2}, "Identify": {1, 2}, "List": {2}, "Outline": {2}, "Describe": {2},
                  "Explain": {3, 4}, "Justify": {3}, "Analyse": {3, 4}, "Evaluate": {3, 4}, "Present": {2}}
SPECIMEN_AO = {"Present": "AO2", "Construct": "AO3"}
# Short Paper 2 questions (SL, and questions 1-7 of HL Paper 2): 6 or 10 marks, parts at most [4].
SL_P2 = {"question_marks": {6, 10}, "max_part": 4}
# The HL Paper 2 design challenge (questions 8-10 of the HL specimen): one scenario, three numbered questions
# worth 6, 6 and 18 marks, parts up to [8]. Its larger parts use these command terms and marks.
CHALLENGE = {"marks": 30, "blocks": [6, 6, 18], "max_part": 8}
CHALLENGE_TERMS = {"Construct": {5, 6}, "Analyse": {6}, "Design": {5}, "Evaluate": {8}}
# Paper 1 (multiple choice): stand-alone questions and sets of questions on one case study (2-10 items), each item
# one mark with options A-D (SL and HL specimens: sets of 3, 5, 6 and 9).
MCQ = {"max_items": 10, "letters": "ABCD"}
ROMAN = ["I", "II", "III", "IV", "V", "VI"]
HL_TERMS = ["gear", "lever", "pulley", "linkage", "cam follower", "young\u2019s modulus", "young's modulus",
            "safety factor", "factor of safety", "four-pleasure", "attract/converse", "act model", "life-cycle analysis",
            "life cycle analysis", "cradle-to-grave", "injection mould", "blow mould", "rotational mould", "extrusion",
            "casting", "production system", "mass production", "batch production", "design for assembly",
            "design for manufacture", "design for process", "op-amp", "microcontroller", "transistor", "cantilever",
            "stress-strain", "yield strength", "internet of things", "4d print", "welding", "welded"]
OLD_TERMS = ["rogers", "product champion", "entrepreneur", "inventor", "sustaining innovation", "disruptive",
             "process innovation", "end-of-pipe", "converging technolog", "conceptual model", "instrumented model",
             "eco-design", "maturity", "green legislation", "design for materials", "technology push", "market pull",
             "eco-label", "radical innovation", "incremental innovation", "dominant design", "ashby", "poka-yoke"]


# ---------------------------------------------------------------- drawing helpers
class Lines(Flowable):
    """Dotted answer lines: two per mark, as in the specimen."""
    def __init__(self, n, width, gap=8.5 * mm):
        super().__init__(); self.n, self.w, self.gap = n, width, gap
    def wrap(self, aw, ah): return self.w, self.n * self.gap + 2 * mm
    def draw(self):
        c = self.canv; c.setDash(1, 2.2); c.setLineWidth(0.6); c.setStrokeColor(colors.HexColor("#555555"))
        for i in range(self.n):
            y = self.n * self.gap - (i + 1) * self.gap + 2 * mm
            c.line(10 * mm, y, self.w, y)


def img(path, width_mm):
    w, h = PILImage.open(path).size
    width = min(width_mm * mm, Q_W)
    return Image(str(path), width=width, height=width * h / w)


def grid_table(rows, widths_mm, header=True):
    data = [[Paragraph(str(c), CELL) for c in r] for r in rows]
    scale = min(1.0, Q_W / (sum(widths_mm) * mm))       # never wider than the answer area
    t = Table(data, colWidths=[w * mm * scale for w in widths_mm], hAlign="LEFT")
    st = [("GRID", (0, 0), (-1, -1), 0.6, colors.black), ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
          ("TOPPADDING", (0, 0), (-1, -1), 3), ("BOTTOMPADDING", (0, 0), (-1, -1), 4)]
    if header:
        st.append(("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#eeeeee")))
    t.setStyle(TableStyle(st))
    return t


def indent(style, mm_):
    return ParagraphStyle(style.name + "i", parent=style, leftIndent=mm_ * mm)


class Box(Flowable):
    """An empty bordered box for a drawing answer (e.g. a Design part)."""
    def __init__(self, height, width):
        super().__init__(); self.h, self.w = height, width
    def wrap(self, aw, ah): return self.w, self.h + 2 * mm
    def draw(self):
        c = self.canv; c.setLineWidth(0.8); c.setStrokeColor(colors.HexColor("#333333"))
        c.rect(10 * mm, 1 * mm, self.w - 10 * mm, self.h)


def answer_table(spec):
    """An empty answer grid: column headings, optional row labels, cells to write in."""
    cols, rows = spec["columns"], spec.get("rows") or [""] * int(spec.get("count", 2))
    height = spec.get("height_mm", 28) * mm
    label_w = 38 * mm if any(rows) else 0
    avail = Q_W - 10 * mm - label_w
    data = [([Paragraph("", CELL)] if label_w else []) + [Paragraph(f"<b>{c}</b>", CELL) for c in cols]]
    for r in rows:
        data.append(([Paragraph(str(r), CELL)] if label_w else []) + [""] * len(cols))
    widths = ([label_w] if label_w else []) + [avail / len(cols)] * len(cols)
    t = Table(data, colWidths=widths, rowHeights=[None] + [height] * len(rows), hAlign="RIGHT", repeatRows=1)
    t.setStyle(TableStyle([("GRID", (0, 0), (-1, -1), 0.6, colors.black), ("VALIGN", (0, 0), (-1, -1), "TOP"),
                           ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#eeeeee")),
                           ("TOPPADDING", (0, 0), (-1, -1), 3), ("BOTTOMPADDING", (0, 0), (-1, -1), 4)]))
    return t


def answer_space(p):
    sp = p.get("answer_space") or {}
    if "box_mm" in sp:
        return Box(sp["box_mm"] * mm, Q_W)
    if "table" in sp:
        return answer_table(sp["table"])
    return Lines(sp.get("lines", p["marks"] * 2), Q_W)


def stimulus_story(stimulus, qdir):
    s = []
    for b in stimulus:
        if "text" in b:
            s.append(Paragraph(b["text"], BODY))
        elif "note" in b:
            s.append(Paragraph(b["note"], SMALL))
        elif "bullets" in b:
            for t in b["bullets"]:
                s.append(Paragraph(t, ParagraphStyle("bl", parent=BODY, leftIndent=6 * mm, bulletIndent=2 * mm,
                                                     spaceAfter=2), bulletText="\u2022"))
            s.append(Spacer(1, 3 * mm))
        elif "table" in b:
            t = b["table"]
            s.append(KeepTogether([Paragraph(t["caption"], CAP), grid_table(t["rows"], t["widths_mm"],
                                   t.get("header", True)), Spacer(1, 4 * mm)]))
        elif "figure" in b:
            block = [Paragraph(b["caption"], CAP), img(qdir / b["figure"], b.get("width_mm", 120))]
            if b.get("credit"):
                block.append(Paragraph(f"[Source: {b['credit']}]", SRC))
            s.append(KeepTogether(block + [Spacer(1, 4 * mm)]))
    return s


HEAD = ParagraphStyle("head", parent=BODY, fontName="Arial-Bold", fontSize=11.5, spaceAfter=8)


OPTION = ParagraphStyle("option", parent=BODY, leftIndent=8 * mm, firstLineIndent=-8 * mm, spaceAfter=3)
STATEMENT = ParagraphStyle("statement", parent=BODY, leftIndent=10 * mm, firstLineIndent=-10 * mm, spaceAfter=2)


def mcq_item_story(it):
    """One multiple-choice item: (label) stem, optional I/II/III statements, options A-D (no answer lines)."""
    label = f"({it['label']})" if it.get("label") else ""
    inner = [Paragraph(it["stem"], BODY)]
    for k, st in enumerate(it.get("statements") or []):
        inner.append(Paragraph(f"{ROMAN[k]}.&nbsp;&nbsp;{st}", STATEMENT))
    if it.get("statements"):
        inner.append(Spacer(1, 2 * mm))
    for letter, opt in zip(MCQ["letters"], it.get("options") or []):
        inner.append(Paragraph(f"{letter}.&nbsp;&nbsp;&nbsp;{opt}", OPTION))
    t = Table([[Paragraph(label, BODY), inner]], colWidths=[10 * mm, Q_W - 10 * mm])
    t.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "TOP"), ("LEFTPADDING", (0, 0), (-1, -1), 0),
                           ("RIGHTPADDING", (0, 0), (-1, -1), 0)]))
    return KeepTogether([Spacer(1, 3 * mm), t, Spacer(1, 3 * mm)])


def block_story(block, qdir):
    s = [Paragraph(block["heading"], HEAD)] if block["heading"] else []
    s += stimulus_story(block["stimulus"], qdir)
    if block.get("mcq"):
        return s + [mcq_item_story(it) for it in block["parts"]]
    for p in block["parts"]:
        label = f"({p['label']})" if p.get("label") else ""
        t = Table([[Paragraph(label, BODY), Paragraph(p["question"], BODY),
                    Paragraph(f"[{p['marks']}]", RIGHT)]], colWidths=[10 * mm, Q_W - 26 * mm, 16 * mm])
        t.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "TOP"), ("LEFTPADDING", (0, 0), (-1, -1), 0),
                               ("RIGHTPADDING", (0, 0), (-1, -1), 0)]))
        space = answer_space(p)
        if isinstance(space, Table):        # a tall grid may split across pages; keep only its start with the part
            s += [KeepTogether([Spacer(1, 3 * mm), t]), Spacer(1, 2 * mm), space, Spacer(1, 3 * mm)]
        else:
            s.append(KeepTogether([Spacer(1, 3 * mm), t, space, Spacer(1, 2 * mm)]))
    return s


def question_stories(q, qdir):
    """One story per numbered question (one for a short question, three for a design challenge)."""
    return [block_story(b, qdir) for b in blocks(q)]


def mcq_markscheme(block):
    """Paper 1: item, answer and the explanation for teachers (the printed paper uses a compact answer key)."""
    hdr = [Paragraph(f"<b>{h}</b>", CELL) for h in ("Item", "Answer", "Why")]
    rows = [hdr]
    for it in block["parts"]:
        rows.append([Paragraph(f"({it['label']})" if it.get("label") else "", CELL),
                     Paragraph(f"<b>{str(it.get('answer', '')).strip().upper()}</b>",
                               ParagraphStyle("c", parent=CELL, alignment=TA_CENTER)),
                     Paragraph(it.get("explanation") or "", CELL)])
    t = Table(rows, colWidths=[14 * mm, 18 * mm, MS_W - 32 * mm], repeatRows=1)
    t.setStyle(TableStyle([("GRID", (0, 0), (-1, -1), 0.6, colors.black), ("VALIGN", (0, 0), (-1, -1), "TOP"),
                           ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#eeeeee")),
                           ("TOPPADDING", (0, 0), (-1, -1), 4), ("BOTTOMPADDING", (0, 0), (-1, -1), 5)]))
    return [t, Spacer(1, 2 * mm), Paragraph(f"<b>Total: [{len(block['parts'])}]</b>", RIGHT)]


def block_markscheme(block):
    if block.get("mcq"):
        return mcq_markscheme(block)
    hdr = [Paragraph(f"<b>{h}</b>", CELL) for h in ("Part", "Answers", "Notes", "Total")]
    rows = [hdr]
    for p in block["parts"]:
        rows.append([Paragraph(f"({p['label']})" if p.get("label") else "", CELL),
                     [Paragraph(a + TICK, CELL, bulletText="\u2022") for a in p["answers"]],
                     Paragraph(p["notes"], CELL),
                     Paragraph(str(p["marks"]), ParagraphStyle("c", parent=CELL, alignment=TA_CENTER))])
    t = Table(rows, colWidths=[12 * mm, 88 * mm, MS_W - 116 * mm, 16 * mm], repeatRows=1)
    t.setStyle(TableStyle([("GRID", (0, 0), (-1, -1), 0.6, colors.black), ("VALIGN", (0, 0), (-1, -1), "TOP"),
                           ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#eeeeee")),
                           ("TOPPADDING", (0, 0), (-1, -1), 4), ("BOTTOMPADDING", (0, 0), (-1, -1), 5)]))
    marks = sum(p["marks"] for p in block["parts"])
    return [t, Spacer(1, 2 * mm), Paragraph(f"<b>Total: [{marks}]</b>", RIGHT)]


def markscheme_stories(q):
    return [block_markscheme(b) for b in blocks(q)]


def render_all(stories, width):
    """Render each story; returns [(image, starts_new_question)] with True on the first page of every story
    after the first (the site draws the next question number there)."""
    out = []
    for i, story in enumerate(stories):
        for k, im in enumerate(render(story, width)):
            out.append((im, i > 0 and k == 0))
    return out


def render(story, width):
    """Lay the story out on pages of the given width, then return cropped PNG pages."""
    buf = io.BytesIO()
    doc = BaseDocTemplate(buf, pagesize=(width, PAGE_H), leftMargin=0, rightMargin=0, topMargin=0, bottomMargin=0)
    doc.addPageTemplates([PageTemplate(id="p", frames=[Frame(0, 0, width, PAGE_H, id="f", leftPadding=0,
                                                              rightPadding=0, topPadding=0, bottomPadding=0)])])
    doc.build(story)
    pages = []
    pdf = fitz.open(stream=buf.getvalue(), filetype="pdf")
    for page in pdf:
        pix = page.get_pixmap(dpi=DPI)
        im = PILImage.frombytes("RGB", (pix.width, pix.height), pix.samples)
        bbox = PILImage.eval(im.convert("L"), lambda v: 255 - v).getbbox()
        bottom = min(im.height, (bbox[3] if bbox else 1) + int(2 * DPI / 25.4))
        im = im.crop((0, 0, im.width, bottom))
        pages.append(im)
    return pages


# ---------------------------------------------------------------- checks
def plain(t):
    return re.sub(r"<[^>]+>", "", str(t))


def is_challenge(q):
    return q.get("type") == "design-challenge"


def is_mcq(q):
    return q.get("type") == "multiple-choice"


def kind_of(q):
    """short (Paper 2, 6/10 marks), challenge (HL Paper 2 design challenge), mcq (one Paper 1 question) or
    mcq-set (several Paper 1 questions on one case study)."""
    if is_mcq(q):
        return "mcq-set" if len(q.get("items") or []) > 1 else "mcq"
    return "challenge" if is_challenge(q) else "short"


def blocks(q):
    """The numbered questions inside a bank item: [{heading, stimulus, parts}].

    A short question is one block. A design challenge is three blocks printed as consecutive question numbers;
    its shared stimulus is printed at the start of the first."""
    if is_challenge(q):
        return [{"heading": b.get("heading") or "",
                 "stimulus": ((q.get("stimulus") or []) if i == 0 else []) + (b.get("stimulus") or []),
                 "parts": b.get("parts") or []}
                for i, b in enumerate(q.get("questions") or [])]
    if is_mcq(q):     # one numbered question whose "parts" are its multiple-choice items
        return [{"heading": "", "stimulus": q.get("stimulus") or [], "parts": q.get("items") or [], "mcq": True}]
    return [{"heading": "", "stimulus": q.get("stimulus") or [], "parts": q.get("parts") or []}]


def parts_of(q):
    return [p for b in blocks(q) for p in b["parts"]]


def stimulus_of(q):
    return [x for b in blocks(q) for x in b["stimulus"]]


IMAGE_SOURCES = ("past-paper", "wikimedia", "uploaded", "none", "other")   # the site's "Image source" filter


def image_sources(q):
    """Where a question's figures come from, for the site's Image source filter (a question can have several):
    past-paper (figure_rights: past-paper), wikimedia (a photo-bank photo from Wikimedia Commons, or a credit naming
    it), uploaded (a photo uploaded on the website's Generate dialog), other, or none (no figures)."""
    src = q.get("source") or {}
    found = []
    for b in stimulus_of(q):
        if "figure" not in b:
            continue
        credit = str(b.get("credit") or "").lower()
        if q.get("figure_rights") == "past-paper":
            kind = "past-paper"
        elif b["figure"] == "photo.jpg" and src.get("photo") and not src.get("photo_id"):
            kind = "uploaded"
        elif "wikimedia" in credit or (b["figure"] == "photo.jpg" and src.get("photo_id")
                                       and "wikimedia" in str(src.get("photo_site") or "").lower()):
            kind = "wikimedia"
        else:
            kind = "other"
        if kind not in found:
            found.append(kind)
    return found or ["none"]


def part_name(p, bi=None):
    """'part (b)', or 'question 2 of the challenge' for an unlabelled single part."""
    if p.get("label"):
        return f"part ({p['label']})" + (f" of question {bi + 1}" if bi is not None else "")
    return f"question {bi + 1}" if bi is not None else "the part"


def check_answer_space(sp, name):
    """answer_space: {lines: n} | {box_mm: h} | {table: {columns: [...], rows: [...], height_mm: h}}."""
    if not isinstance(sp, dict) or len(sp) != 1 or next(iter(sp)) not in ("lines", "box_mm", "table"):
        return [f"{name}: answer_space must be one of lines, box_mm or table"]
    k, v = next(iter(sp.items()))
    if k == "lines" and not (isinstance(v, int) and 1 <= v <= 40):
        return [f"{name}: answer_space lines must be a whole number from 1 to 40"]
    if k == "box_mm" and not (isinstance(v, (int, float)) and 20 <= v <= 220):
        return [f"{name}: answer_space box_mm must be between 20 and 220"]
    if k == "table":
        if not isinstance(v, dict) or not v.get("columns") or not isinstance(v["columns"], list):
            return [f"{name}: an answer_space table needs a list of columns"]
        if "rows" in v and not isinstance(v["rows"], list):
            return [f"{name}: answer_space table rows must be a list"]
    return []


def check_mcq(q, qdir, syl):
    """Paper 1: a stand-alone multiple-choice question (one item) or a set on one case study."""
    errors, warnings = [], []
    for f in ("id", "title", "level", "paper", "marks", "difficulty", "status", "items"):
        if f not in q:
            errors.append(f"missing field {f!r}")
    if errors:
        return errors, warnings
    if q["id"] != qdir.name:
        errors.append(f"id {q['id']!r} does not match folder name {qdir.name!r}")
    if q["level"] not in ("SL", "HL"):
        errors.append(f"level must be SL or HL, not {q['level']!r}")
    if q["paper"] != 1:
        errors.append("a multiple-choice question is a Paper 1 question (paper: 1)")
    items = q["items"] or []
    if not 1 <= len(items) <= MCQ["max_items"]:
        errors.append(f"a multiple-choice question has 1 to {MCQ['max_items']} items, not {len(items)}")
    if q["marks"] != len(items):
        errors.append(f"marks must equal the number of items ({len(items)}), not {q['marks']}")
    labels = [str(it.get("label") or "") for it in items]
    want = [""] if len(items) == 1 else [chr(ord("a") + i) for i in range(len(items))]
    if items and labels != want:
        errors.append(f"item labels {labels} should be {want}")
    if len(items) > 1 and not q.get("stimulus"):
        errors.append("a multiple-choice set needs a stimulus (the case study the items are about)")
    for it in items:
        name = f"item ({it.get('label')})" if it.get("label") else "the item"
        if not plain(it.get("stem", "")).strip():
            errors.append(f"{name}: no stem (question)")
        opts = it.get("options") or []
        if len(opts) != 4:
            errors.append(f"{name}: needs exactly 4 options, not {len(opts)}")
        elif len({plain(o).strip().lower() for o in opts}) != 4 or not all(plain(o).strip() for o in opts):
            errors.append(f"{name}: the 4 options must all be different and not blank")
        if str(it.get("answer", "")).strip().upper() not in MCQ["letters"] or len(str(it.get("answer", "")).strip()) != 1:
            errors.append(f"{name}: answer must be one of A, B, C or D, not {it.get('answer')!r}")
        sts = it.get("statements")
        if sts is not None and not (isinstance(sts, list) and 2 <= len(sts) <= len(ROMAN)):
            errors.append(f"{name}: statements must be a list of 2 to {len(ROMAN)} statements")
        for sid in it.get("syllabus") or []:
            st = syl.get(sid)
            if not st:
                errors.append(f"{name}: syllabus statement {sid} does not exist")
            elif q["level"] == "SL" and st["level"] == "HL":
                errors.append(f"{name}: {sid} is HL only")
        if not it.get("syllabus"):
            errors.append(f"{name}: no syllabus statements")
        if not plain(it.get("explanation", "")).strip():
            warnings.append(f"{name}: no explanation (shown to teachers in the markscheme view)")
    for b in stimulus_of(q):
        if "figure" in b and not (qdir / b["figure"]).exists():
            errors.append(f"figure file {b['figure']} is missing")
    text = plain(json.dumps(q, ensure_ascii=False)).lower()
    if q["level"] == "SL":
        found = [t for t in HL_TERMS if re.search(r"\b" + re.escape(t), text)]
        if found:
            errors.append(f"HL-only terms in an SL question: {', '.join(found)}")
    found = [t for t in OLD_TERMS if re.search(r"\b" + re.escape(t), text)]
    if found:
        errors.append(f"old-syllabus terms: {', '.join(found)}")
    return errors, warnings


def check(q, qdir, syl, cts):
    if is_mcq(q) or q.get("paper") == 1:
        return check_mcq(q, qdir, syl)
    errors, warnings = [], []
    challenge = is_challenge(q)
    for f in ("id", "title", "level", "paper", "marks", "difficulty", "status", "stimulus",
              "questions" if challenge else "parts"):
        if f not in q:
            errors.append(f"missing field {f!r}")
    if errors:
        return errors, warnings
    if q["id"] != qdir.name:
        errors.append(f"id {q['id']!r} does not match folder name {qdir.name!r}")
    if q["level"] not in ("SL", "HL"):
        errors.append(f"level must be SL or HL, not {q['level']!r}")
    if q.get("type", "short") not in ("short", "design-challenge"):
        errors.append(f"type must be short or design-challenge, not {q.get('type')!r}")
    bl = blocks(q)
    parts = parts_of(q)
    total = sum(p["marks"] for p in parts)
    if total != q["marks"]:
        errors.append(f"parts add up to {total}, not {q['marks']}")
    if challenge:
        if q["level"] != "HL" or q["paper"] != 2:
            errors.append("a design challenge is an HL Paper 2 question (level: HL, paper: 2)")
        if q["marks"] != CHALLENGE["marks"]:
            errors.append(f"a design challenge is worth {CHALLENGE['marks']} marks, not {q['marks']}")
        got = [sum(p["marks"] for p in b["parts"]) for b in bl]
        if got != CHALLENGE["blocks"]:
            errors.append(f"a design challenge has {len(CHALLENGE['blocks'])} questions worth "
                          f"{', '.join(map(str, CHALLENGE['blocks']))} marks, not {', '.join(map(str, got)) or 'none'}")
        for bi, b in enumerate(bl):
            if not b["parts"]:
                errors.append(f"question {bi + 1} of the challenge has no parts")
            labels = [p.get("label") or "" for p in b["parts"]]
            if len(labels) > 1 and labels != [chr(ord("a") + i) for i in range(len(labels))]:
                errors.append(f"question {bi + 1}: part labels {labels} should be a, b, c… in order")
            for p in b["parts"]:
                if p["marks"] > CHALLENGE["max_part"]:
                    errors.append(f"{part_name(p, bi)} is worth {p['marks']}; challenge parts are at most "
                                  f"[{CHALLENGE['max_part']}]")
    elif q["paper"] == 2:
        if q["marks"] not in SL_P2["question_marks"]:
            errors.append(f"Paper 2 questions are worth 6 or 10 marks, not {q['marks']}")
        for p in parts:
            if p["marks"] > SL_P2["max_part"]:
                errors.append(f"part ({p['label']}) is worth {p['marks']}; Paper 2 parts are at most [4]")
    for bi, b in enumerate(bl):
        where = bi if challenge else None
        for p in b["parts"]:
            name = part_name(p, where)
            ct, m = p.get("command_term"), p.get("marks")
            extra = CHALLENGE_TERMS.get(ct, set()) if challenge else set()
            allowed = set(cts.get(ct, {}).get("marks", [])) | SPECIMEN_TERMS.get(ct, set()) | extra
            if ct not in cts and ct not in SPECIMEN_TERMS and not extra:
                errors.append(f"{name}: command term {ct!r} is not in the department list or the specimen")
            elif m not in allowed:
                if m > SL_P2["max_part"] and not challenge:
                    pass        # already reported above
                elif m > SL_P2["max_part"] and m not in extra:
                    errors.append(f"{name}: {ct} [{m}] is not a mark the HL specimen uses for that term "
                                  f"(allowed: {sorted(extra) or 'none'})")
                else:
                    warnings.append(f"{name}: {ct} [{m}] is outside the usual marks {sorted(allowed)}")
            words = plain(p["question"]).split()
            first = words[0] if words else ""
            if first == "Using":
                first = plain(p["question"]).split(",", 1)[-1].split()[0].capitalize()
            if first != ct:
                errors.append(f"{name}: wording starts with {first!r} but the command term is {ct!r}")
            for sid in p.get("syllabus", []):
                st = syl.get(sid)
                if not st:
                    errors.append(f"{name}: syllabus statement {sid} does not exist")
                elif q["level"] == "SL" and st["level"] == "HL":
                    errors.append(f"{name}: {sid} is HL only")
            if not p.get("syllabus"):
                errors.append(f"{name}: no syllabus statements")
            if not p.get("answers"):
                errors.append(f"{name}: no markscheme answers")
            if "answer_space" in p:
                errors += check_answer_space(p["answer_space"], name)
    for b in stimulus_of(q):
        if "figure" in b and not (qdir / b["figure"]).exists():
            errors.append(f"figure file {b['figure']} is missing")
    text = plain(json.dumps(q, ensure_ascii=False)).lower()
    if q["level"] == "SL":
        found = [t for t in HL_TERMS if re.search(r"\b" + re.escape(t), text)]
        if found:
            errors.append(f"HL-only terms in an SL question: {', '.join(found)}")
    elif not challenge and not hl_content(q, syl):
        warnings.append("an HL question that cites no HL-only statement (it could be tagged SL)")
    found = [t for t in OLD_TERMS if re.search(r"\b" + re.escape(t), text)]
    if found:
        errors.append(f"old-syllabus terms: {', '.join(found)}")
    return errors, warnings


def hl_content(q, syl):
    """True if any part cites an HL-only statement."""
    return any(syl.get(s, {}).get("level") == "HL" for p in parts_of(q) for s in p.get("syllabus", []))


def write_review_pack(pack, path):
    """One A4 PDF of every rendered question and markscheme, for staff to review and comment on in Drive."""
    doc = fitz.open()
    pw, ph = 595.3, 841.9          # A4 in points
    margin, y, page, current = 36.0, None, None, None
    for q, kind, im in pack:
        w_pt = im.width * 72 / DPI
        h_pt = im.height * 72 / DPI
        scale = min(1.0, (pw - 2 * margin) / w_pt)
        w_pt, h_pt = w_pt * scale, h_pt * scale
        new_q = current != (q["id"], kind)
        if page is None or new_q or y + h_pt > ph - margin:
            page = doc.new_page(width=pw, height=ph)
            y = margin
            if new_q:
                label = (f"{q['title']}  \u2013  {q['marks']} marks  \u2013  {q['status']}  \u2013  id: {q['id']}"
                         if kind == "q" else f"Markscheme: {q['title']}")
                page.insert_text((margin, y + 10), label, fontsize=10, fontname="helv")
                y += 22
            current = (q["id"], kind)
        b = io.BytesIO(); im.convert("RGB").save(b, format="JPEG", quality=72, optimize=True)  # keeps the pack small
        page.insert_image(fitz.Rect(margin, y, margin + w_pt, y + h_pt), stream=b.getvalue())
        y += h_pt + 8
    if len(doc):
        doc.save(str(path), deflate=True)


# ---------------------------------------------------------------- main
def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--source", default=str(ROOT / "source"))
    ap.add_argument("--out", default=str(ROOT / "build"))
    ap.add_argument("--only")
    args = ap.parse_args()
    src, out = Path(args.source), Path(args.out)
    cfg = yaml.safe_load((ROOT / "config.yaml").read_text(encoding="utf-8"))
    sylfile = ROOT / "site" / "data" / "dt" / "syllabus.json"
    sy = json.loads(sylfile.read_text(encoding="utf-8"))
    syl = {s["id"]: s for s in sy["statements"]}
    cts = {c["term"]: c for c in sy["command_terms"]}

    if out.exists() and not args.only:
        shutil.rmtree(out)
    (out / "images").mkdir(parents=True, exist_ok=True)
    (out / "data").mkdir(parents=True, exist_ok=True)
    shutil.copy(sylfile, out / "data" / "syllabus.json")
    if (src / "costs.json").is_file():      # the generator's cost record, for the Generate dialog's estimates
        shutil.copy(src / "costs.json", out / "data" / "costs.json")
    guides = sorted((src / "guide").glob("*.pdf")) if (src / "guide").is_dir() else []
    if guides:                              # the user guide (Drive guide/), for the site's Download guide button
        shutil.copy(guides[-1], out / "data" / "guide.pdf")
        if len(guides) > 1:
            print(f"note: {len(guides)} PDFs in guide/; using {guides[-1].name} (the last by name)")

    (out / "review_only").mkdir(parents=True, exist_ok=True)
    questions, tags, review, pack = [], {}, [], []
    for qdir in sorted(p for p in (src / "questions").iterdir() if p.is_dir()):
        if args.only and qdir.name != args.only:
            continue
        try:
            q = yaml.safe_load((qdir / "question.yaml").read_text(encoding="utf-8"))
        except Exception as e:  # noqa: BLE001 - report any YAML problem
            review.append({"id": qdir.name, "errors": [f"could not read question.yaml: {e}"], "warnings": []})
            continue
        errors, warnings = check(q, qdir, syl, cts)
        if q.get("status") not in cfg["publish_statuses"]:
            warnings.append(f"status {q.get('status')!r} is not published (publish_statuses in config.yaml)")
        if q.get("figure_rights") == "past-paper" and not cfg["include_past_paper_figures"]:
            warnings.append("left out: uses past-paper figures and include_past_paper_figures is false")
        if errors or warnings:
            review.append({"id": qdir.name, "errors": errors, "warnings": warnings})
        if errors:
            continue
        on_site = q.get("status") in cfg["publish_statuses"] and \
            (q.get("figure_rights") != "past-paper" or cfg["include_past_paper_figures"])

        def save(pages, kind):
            items = []
            for k, (im, starts) in enumerate(pages, 1):
                name = f"{q['id']}_{kind}{k}.png"
                im.save((out / "images" if on_site else out / "review_only") / name, optimize=True)
                pack.append((q, kind, im))
                item = {"image": f"images/{name}", "w_mm": round(im.width * 25.4 / DPI, 1),
                        "h_mm": round(im.height * 25.4 / DPI, 1)}
                if starts:
                    item["new_number"] = True
                items.append(item)
            return items

        try:   # a drawing error (usually bad <b>/<i> markup or a bare &) leaves out this question only
            q_pages = render_all(question_stories(q, qdir), Q_W)
            ms_pages = render_all(markscheme_stories(q), MS_W)
        except Exception as e:  # noqa: BLE001 - report any rendering problem against the question
            reason = " ".join(str(e).split())[:300]
            entry = next((r for r in review if r["id"] == qdir.name), None)
            if entry is None:
                entry = {"id": qdir.name, "errors": [], "warnings": []}
                review.append(entry)
            entry["errors"].append("could not be drawn; check that every <b>, <i>, <super> and <sub> tag is "
                                   f"closed and that & is written &amp; ({reason})")
            continue
        pages = save(q_pages, "q")
        ms = save(ms_pages, "ms")
        if not on_site:
            print(f"rendered {q['id']} for the review pack only")
            continue
        parts = parts_of(q)
        statements = sorted({s for p in parts for s in p["syllabus"]})
        topics = sorted({syl[s]["topic"] for s in statements})
        ao = {}
        for p in parts:
            if not p.get("command_term"):
                continue           # multiple-choice items have no command term
            a = cts.get(p["command_term"], {}).get("ao") or SPECIMEN_AO.get(p["command_term"], "AO2")
            ao[a] = ao.get(a, 0) + p["marks"]
        taught = [syl[s]["term_index"] for s in statements if syl[s]["term_index"] is not None]
        questions.append({"id": q["id"], "title": q["title"], "level": q["level"], "paper": q["paper"],
                          "kind": kind_of(q), "numbers": len(blocks(q)),
                          "pages": pages, "ms": ms, "ms_status": "ok",
                          "source": q.get("source", {}), "figure_rights": q.get("figure_rights", "original")})
        if is_mcq(q):    # the printed answer key (the paper builder adds question numbers: "8a. C")
            questions[-1]["answers"] = [{"label": it.get("label") or "", "answer": str(it["answer"]).strip().upper()}
                                        for it in q["items"]]
        tags[q["id"]] = {
            "status": q["status"], "marks": q["marks"], "difficulty": q["difficulty"],
            "statements": statements, "topics": topics,
            "rows": sorted({syl[s]["row"] for s in statements}),
            "command_terms": sorted({p["command_term"] for p in parts if p.get("command_term")}),
            "level": q["level"], "kind": kind_of(q),
            "hl_content": hl_content(q, syl),
            "hl_marks": sum(1 for p in parts if any(syl.get(x, {}).get("level") == "HL" for x in p.get("syllabus", [])))
                        if is_mcq(q) else None,
            "ao_marks": ao,
            "taught_by": max(taught) if taught else None,   # index into syllabus.terms
            "generated": (q.get("source") or {}).get("generated_by"),   # e.g. "gemini" for AI-written drafts
            "review": (q.get("review_history") or [None])[-1],         # latest website review decision
            "units": sorted({u for s in statements for u in syl[s]["units"]}),
            "image_sources": image_sources(q),
            "text": " ".join([q["title"]] + [plain(b.get("text", "")) for b in stimulus_of(q)] +
                             [plain(p.get("question") or p.get("stem") or "") for p in parts]),
        }
        print(f"built {q['id']}: {len(pages)} question page(s), {len(ms)} markscheme page(s)")

    write_review_pack(pack, out / "review_pack.pdf")
    (out / "data" / "questions.json").write_text(json.dumps(questions, indent=1, ensure_ascii=False), encoding="utf-8")
    (out / "data" / "tags.json").write_text(json.dumps(tags, indent=1, ensure_ascii=False), encoding="utf-8")
    (out / "data" / "review.json").write_text(json.dumps(review, indent=1, ensure_ascii=False), encoding="utf-8")
    print(f"{len(questions)} questions built; {sum(1 for r in review if r['errors'])} with errors "
          f"(see {out / 'data' / 'review.json'})")
    for r in review:
        for e in r["errors"]:
            print(f"  ERROR {r['id']}: {e}")
        for w in r["warnings"]:
            print(f"  note  {r['id']}: {w}")
    return 1 if any(r["errors"] for r in review) else 0


if __name__ == "__main__":
    sys.exit(main())
