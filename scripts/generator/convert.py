"""Turn Gemini's Draft (schema.py) into a question.yaml dictionary and YAML text, following FORMAT.md.

Code, not Gemini, writes the YAML, so quoting, markup escaping and table widths are always right.
"""
import datetime
import re

import yaml

ALLOWED_TAGS = ("b", "i", "super", "sub")
TEXT_WIDTH_MM = 161
TAG_RE = re.compile(r"</?(?:%s)>" % "|".join(ALLOWED_TAGS))


def clean(text):
    """Escape & and < > that are not part of the allowed markup; tidy spaces; map sup -> super."""
    t = " ".join(str(text or "").split())
    t = re.sub(r"<(/?)sup>", r"<\1super>", t)
    t = re.sub(r"&(?!(?:amp|lt|gt|quot|#\d+);)", "&amp;", t)
    out, pos = [], 0
    for m in TAG_RE.finditer(t):
        out.append(t[pos:m.start()].replace("<", "&lt;").replace(">", "&gt;"))
        out.append(m.group(0))
        pos = m.end()
    out.append(t[pos:].replace("<", "&lt;").replace(">", "&gt;"))
    return "".join(out)


def plain_len(text):
    return len(re.sub(r"<[^>]+>|&\w+;", "x", text))


def table_widths(rows, total=TEXT_WIDTH_MM):
    """Column widths in mm from the longest cell in each column (header counts less), summing to <= total."""
    cols = max(len(r) for r in rows)
    weights = []
    for c in range(cols):
        cells = [plain_len(r[c]) if c < len(r) else 0 for r in rows]
        longest = max(cells[1:] or [0])
        weights.append(min(60, max(6, longest, cells[0] * 0.6)))
    natural = sum(w * 2.2 + 6 for w in weights)        # about 2.2 mm per character plus padding
    width = min(total, max(natural, 30 * cols))
    widths = [round(width * w / sum(weights)) for w in weights]
    widths = [max(12, w) for w in widths]
    while sum(widths) > total:                          # minimums may push past the page width
        i = widths.index(max(widths))
        widths[i] -= sum(widths) - total
    return widths


def unique_id(title, used):
    base = re.sub(r"[^a-z0-9]+", "-", title.lower()).strip("-")[:40].strip("-") or "question"
    qid, n = base, 2
    while qid in used:
        qid, n = f"{base}-{n}", n + 1
    return qid


PHOTO_FILE = "photo.jpg"
PHOTO_WIDTH_MM = 90


def photo_caption(text):
    """'Figure 1: ...' from Gemini's caption, whatever it wrote at the start."""
    t = re.sub(r"^\s*(figure|fig\.?)\s*\d*\s*[:.\-–]?\s*", "", clean(text or ""), flags=re.I).strip()
    return "Figure 1: " + (t[:1].upper() + t[1:] if t else "The product")


def convert_stimulus(blocks):
    stimulus = []
    for b in blocks or []:
        kind = b.get("kind")
        if kind == "text" and b.get("text"):
            stimulus.append({"text": clean(b["text"])})
        elif kind == "note" and b.get("text"):
            stimulus.append({"note": clean(b["text"])})
        elif kind == "bullets" and b.get("bullets"):
            stimulus.append({"bullets": [clean(x) for x in b["bullets"]]})
        elif kind == "table" and b.get("table_rows"):
            rows = [[clean(c) for c in r] for r in b["table_rows"] if r]
            n = max(len(r) for r in rows)
            rows = [r + [""] * (n - len(r)) for r in rows]
            stimulus.append({"table": {"caption": clean(b.get("table_caption") or ""),
                                       "widths_mm": table_widths(rows), "rows": rows}})
    return stimulus


def convert_part(p, single=False):
    part = {"label": "" if single else str(p["label"]).strip("() ").lower(), "marks": int(p["marks"]),
            "command_term": p["command_term"].strip().capitalize(),
            "syllabus": [s.strip() for s in p["syllabus"]],
            "question": clean(p["question"]), "answers": [clean(a) for a in p["answers"]],
            "notes": clean(p["notes"])}
    kind = p.get("answer_kind")
    if kind == "box":
        part["answer_space"] = {"box_mm": max(80, min(200, int(p.get("box_height_mm") or 140)))}
    elif kind == "table" and p.get("table_columns"):
        table = {"columns": [clean(c) for c in p["table_columns"]]}
        if p.get("table_rows"):
            table["rows"] = [clean(r) for r in p["table_rows"]]
            table["height_mm"] = max(14, min(40, 150 // len(p["table_rows"])))
        part["answer_space"] = {"table": table}
    return part


def to_question(draft, qid, *, target, case_study, model, photo=None):
    """draft: schema.Draft or schema.ChallengeDraft (or a dict of the same shape). Returns a dict in FORMAT.md
    order. A ChallengeDraft (it has "questions") becomes a design challenge: type design-challenge, level HL.

    photo: for a question based on a product photo, {"sha256": ..., "credit": ...}. The photo becomes Figure 1,
    after the first paragraph of the stimulus, from the file photo.jpg saved beside question.yaml.
    """
    d = draft if isinstance(draft, dict) else draft.model_dump()
    challenge = "questions" in d and d.get("questions") is not None
    mcq = "items" in d and d.get("items") is not None
    stimulus = convert_stimulus(d["stimulus"])
    if photo:
        fig = {"figure": PHOTO_FILE, "caption": photo_caption(d.get("figure_caption")), "width_mm": PHOTO_WIDTH_MM}
        if photo.get("credit"):
            fig["credit"] = clean(photo["credit"])
        first_text = next((i for i, b in enumerate(stimulus) if "text" in b), -1)
        stimulus.insert(first_text + 1, fig)
    if challenge:
        questions = []
        for b in d["questions"]:
            parts = b.get("parts") or []
            block = {"heading": clean(b.get("heading") or "")}
            extra = convert_stimulus(b.get("stimulus"))
            if extra:
                block["stimulus"] = extra
            block["parts"] = [convert_part(p, single=len(parts) == 1) for p in parts]
            questions.append(block)
        marks = sum(p["marks"] for b in questions for p in b["parts"])
    elif mcq:
        n = len(d["items"])
        items = []
        for k, it in enumerate(d["items"]):
            item = {"label": "" if n == 1 else chr(ord("a") + k), "stem": clean(it["stem"])}
            if it.get("statements"):
                item["statements"] = [clean(x) for x in it["statements"]]
            item.update({"options": [clean(o) for o in it["options"]],
                         "answer": str(it["answer"]).strip().upper()[:1],
                         "syllabus": [x.strip() for x in it["syllabus"]], "explanation": clean(it.get("explanation"))})
            items.append(item)
        marks = n
    else:
        parts = [convert_part(p) for p in d["parts"]]
        marks = int(d["marks"])
    if case_study:
        source = {"type": "past-paper case study", "reference": case_study["reference"]}
    else:
        source = {"type": "original"}
    if photo:
        source["photo"] = photo["sha256"][:16]     # groups questions written on the same photo
    note = clean(d.get("source_note") or "")
    if d.get("past_paper_images"):
        note += " Past-paper images that could be added: " + clean(d["past_paper_images"])
    source["note"] = note.strip()
    source["generated_by"] = "claude" if str(model).startswith("claude") else "gemini"
    source["generated_on"] = datetime.date.today().isoformat()
    source["model"] = model
    source["target"] = {"statements": target["statements"], "marks": target["marks"],
                        "difficulty": target["difficulty"]}
    level = "HL" if challenge else target.get("level", "SL")
    if level == "HL":
        source["target"]["level"] = level
    if target.get("command_terms"):
        source["target"]["command_terms"] = list(target["command_terms"])
    q = {"id": qid, "title": clean(d["title"]), "level": level, "paper": 1 if mcq else 2}
    if challenge:
        q["type"] = "design-challenge"
    elif mcq:
        q["type"] = "multiple-choice"
    q.update({"marks": marks, "difficulty": int(d["difficulty"]), "status": "draft", "source": source,
              "figure_rights": "original", "stimulus": stimulus})
    if challenge:
        q["questions"] = questions
    elif mcq:
        q["items"] = items
    else:
        q["parts"] = parts
    return q


class _Dumper(yaml.SafeDumper):
    pass


def _str(dumper, s):
    style = ">" if len(s) > 90 and "\n" not in s and s == s.strip() else None
    return dumper.represent_scalar("tag:yaml.org,2002:str", s, style=style)


def _list(dumper, items):
    """Short lists of plain values on one line ([A1.1.3, B1.1.2]); everything else as a block list."""
    flow = all(isinstance(x, (str, int)) and len(str(x)) < 40 for x in items) and len(str(items)) < 100
    return dumper.represent_sequence("tag:yaml.org,2002:seq", items, flow_style=flow)


_Dumper.add_representer(str, _str)
_Dumper.add_representer(list, _list)


def to_yaml(q):
    """YAML text that reads back to exactly q (checked); folded >- blocks for long text where safe."""
    text = yaml.dump(q, Dumper=_Dumper, sort_keys=False, allow_unicode=True, width=110, default_flow_style=False)
    if yaml.safe_load(text) != q:   # never trust the pretty form blindly
        text = yaml.safe_dump(q, sort_keys=False, allow_unicode=True, width=110)
    assert yaml.safe_load(text) == q
    return text
