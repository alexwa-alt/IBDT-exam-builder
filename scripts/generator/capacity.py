"""How many full papers' worth of questions the bank holds, and what to write to add more (the "top up" run).

The rules match the Coverage sheet of the question catalogue (scripts/bank_catalogue.py), which uses the same
REQUIREMENTS: SL and HL papers never share a question; HL papers may use SL questions the SL papers don't need.
Paper layouts follow the IB specimens (FORMATS in site/app.js). Rejected questions are not counted.
"""
import math

from coverage import kind_of, parts_of

# key: (paper, what it needs, per full paper). The order is the order the top-up plan fills gaps in: SL first (HL
# papers can then borrow SL spares), HL-content questions before plain HL ones (they count for both).
REQUIREMENTS = {
    "sl1-single": ("SL Paper 1", "Stand-alone MCQs", 5),
    "sl1-set": ("SL Paper 1", "MCQ items in sets", 25),
    "sl2-6": ("SL Paper 2", "6-mark questions", 5),
    "sl2-10": ("SL Paper 2", "10-mark questions", 2),
    "hl2-dc": ("HL Paper 2", "Design challenges (30 marks)", 1),
    "hl2-hl": ("HL Paper 2", "6/10-mark questions with HL-only content (at least 3 per paper)", 3),
    "hl2-6": ("HL Paper 2", "6-mark questions", 5),
    "hl2-10": ("HL Paper 2", "10-mark questions", 2),
    "hl1-hl": ("HL Paper 1", "MCQ items on HL-only content", 8),
    "hl1-set": ("HL Paper 1", "MCQ items in sets", 33),
    "hl1-single": ("HL Paper 1", "Stand-alone MCQs", 7),
}
SET_SIZE = 5          # top-up sets: the generator's preferred size (coverage.MCQ_SET_SIZES)
STEP = 0.25           # capacity is counted in quarter papers


def counts(bank, syl):
    """The raw numbers the requirements are counted from."""
    c = {k: 0 for k in ("sl_single", "sl_set_items", "sl6", "sl10", "hl_single", "hl_set_items", "hl_items",
                        "hl6", "hl10", "hl_short_hl", "challenges")}
    for q in bank:
        if q.get("status") == "rejected":
            continue
        level, kind = q.get("level", "SL"), kind_of(q)
        lv = "sl" if level == "SL" else "hl"
        if kind == "mcq":
            c[f"{lv}_single"] += 1
        elif kind == "mcq-set":
            c[f"{lv}_set_items"] += len(q.get("items") or [])
        if kind in ("mcq", "mcq-set"):
            c["hl_items"] += sum(1 for p in parts_of(q)
                                 if any(syl.get(s, {}).get("level") == "HL" for s in p.get("syllabus") or []))
        elif kind == "challenge":
            c["challenges"] += 1
        elif q.get("marks") in (6, 10):
            c[f"{lv}{q['marks']}"] += 1
            if level == "HL" and any(syl.get(s, {}).get("level") == "HL"
                                     for p in parts_of(q) for s in p.get("syllabus") or []):
                c["hl_short_hl"] += 1
    return c


def needed(papers):
    return {k: math.ceil(round(per * papers, 6)) for k, (_, _, per) in REQUIREMENTS.items()}


def in_bank(c, papers):
    """What each requirement has, for this many papers (HL rows borrow the SL questions the SL papers don't need)."""
    need = needed(papers)
    spare = lambda have, key: max(0, have - need[key])   # noqa: E731
    return {
        "sl1-single": c["sl_single"], "sl1-set": c["sl_set_items"], "sl2-6": c["sl6"], "sl2-10": c["sl10"],
        "hl1-single": c["hl_single"] + spare(c["sl_single"], "sl1-single"),
        "hl1-set": c["hl_set_items"] + spare(c["sl_set_items"], "sl1-set"),
        "hl1-hl": c["hl_items"], "hl2-6": c["hl6"] + spare(c["sl6"], "sl2-6"),
        "hl2-10": c["hl10"] + spare(c["sl10"], "sl2-10"), "hl2-hl": c["hl_short_hl"], "hl2-dc": c["challenges"],
    }


def gaps(c, papers):
    need, have = needed(papers), in_bank(c, papers)
    return {k: need[k] - have[k] for k in REQUIREMENTS if need[k] > have[k]}


def capacity(c, limit=50):
    """The most full papers' worth (in quarter papers) the bank can make of every paper at once."""
    papers = 0.0
    while papers < limit and not gaps(c, papers + STEP):
        papers += STEP
    return papers


# What one planned question adds to the counts.
def _add(c, level, kind, marks, batch):
    lv = level.lower()
    if kind == "mcq":
        c[f"{lv}_single"] += batch
        c["hl_items"] += batch if level == "HL" else 0
    elif kind == "mcq-set":
        c[f"{lv}_set_items"] += marks
        c["hl_items"] += marks if level == "HL" else 0       # HL Paper 1 items carry HL content (choose_target)
    elif kind == "challenge":
        c["challenges"] += 1
    else:
        c[f"{lv}{marks}"] += 1
        c["hl_short_hl"] += 1 if level == "HL" else 0       # HL short questions must cite HL-only content


def plan(c, papers, batch=5, max_questions=20):
    """The questions to write so the bank holds `papers` full papers' worth of every paper.

    Returns [(level, kind, marks)]; marks is the set size for a set, None for stand-alone batches and challenges."""
    c, out = dict(c), []
    while len(out) < max_questions:
        g = gaps(c, papers)
        if not g:
            break
        key, short = next(iter(g.items()))
        if key in ("sl1-single", "hl1-single"):
            item = (key[:2].upper(), "mcq", None)
        elif key in ("sl1-set", "hl1-set", "hl1-hl"):
            size = SET_SIZE if key == "hl1-hl" else min(SET_SIZE, max(3, short))
            item = (key[:2].upper(), "mcq-set", size)
        elif key == "hl2-dc":
            item = ("HL", "challenge", None)
        elif key == "hl2-hl":
            item = ("HL", "short", 6)
        else:
            item = (key[:2].upper(), "short", int(key.split("-")[1]))
        _add(c, item[0], item[1], item[2], batch)
        out.append(item)
    return out


def describe(item):
    level, kind, marks = item
    return {"mcq": f"{level} batch of stand-alone MCQs", "mcq-set": f"{level} MCQ set of {marks}",
            "challenge": "HL design challenge"}.get(kind, f"{level} {marks}-mark question")
