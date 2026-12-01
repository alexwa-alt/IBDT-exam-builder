"""Checks for AI-written questions, on top of build_bank.check() (handoff section 9.3).

These are stricter than the nightly build: a hand-written question may break them for a good reason, but a
generated draft that breaks them goes back to Gemini to be fixed.
"""
import re

PATTERNS = {6: [[1, 2, 3], [1, 1, 2, 2]], 10: [[2, 2, 2, 4], [1, 2, 3, 4]]}
WORDS = {6: (120, 250), 10: (200, 350)}
CHALLENGE_WORDS = (300, 650)          # the whole design-challenge scenario (all its stimulus text)
MCQ_WORDS = {"set": (80, 300), "single": (0, 120)}   # Paper 1: a set's case study; a stand-alone question's context
GIVEAWAY_OPTIONS = ("all of the above", "none of the above", "all of these", "none of these", "both a and b")
JUDGEMENT = {"Evaluate", "Analyse", "Justify"}
BANNED_TERMS = {"Discuss", "Determine"}
DATA_NOTE = "data written for this practice paper"


def plain(t):
    return re.sub(r"<[^>]+>", "", str(t)).replace("&amp;", "&").replace("&lt;", "<").replace("&gt;", ">")


def all_parts(q):
    if q.get("type") == "multiple-choice":
        return q.get("items") or []
    if q.get("type") == "design-challenge":
        return [p for b in q.get("questions") or [] for p in b.get("parts") or []]
    return q.get("parts", [])


def all_stimulus(q):
    out = list(q.get("stimulus") or [])
    if q.get("type") == "design-challenge":
        for b in q.get("questions") or []:
            out += b.get("stimulus") or []
    return out


def stimulus_words(q):
    n = 0
    for b in all_stimulus(q):
        if "text" in b:
            n += len(plain(b["text"]).split())
        elif "bullets" in b:
            n += sum(len(plain(x).split()) for x in b["bullets"])
    return n


def name(p):
    return f"part ({p['label']})" if p.get("label") else f"the {p['command_term']} part"


def check_challenge(q):
    """Extra rules for a generated design challenge, following the HL specimen (questions 8-10)."""
    errors = []
    blocks = q.get("questions") or []
    if len(blocks) == 3:
        first, second, third = (b.get("parts") or [] for b in blocks)
        if not any(p["command_term"] == "Analyse" and "table" in (p.get("answer_space") or {}) for p in first):
            errors.append("question 1 of the challenge must be an Analyse part (product analysis) with a "
                          "strengths/weaknesses table to fill in")
        if not any(p["command_term"] == "Construct" for p in second):
            errors.append("question 2 of the challenge must ask the student to Construct a problem statement")
        if not any(p["command_term"] == "Design" and "box_mm" in (p.get("answer_space") or {}) for p in third):
            errors.append("question 3 of the challenge needs a Design part with a box for the drawing")
        if third and third[-1]["command_term"] != "Evaluate":
            errors.append("the last part of the challenge must be the Evaluate part")
        if not any("table" in (p.get("answer_space") or {}) for p in third):
            errors.append("question 3 of the challenge needs a design specification table to fill in")
    for b in blocks:
        parts = b.get("parts") or []
        labels = [p.get("label") or "" for p in parts]
        want = [""] if len(parts) == 1 else [chr(ord("a") + i) for i in range(len(parts))]
        if labels != want:
            errors.append(f"part labels {labels} in '{b.get('heading', '')}' should be {want}")
    return errors


# Words too common in DT questions to count as the stem "giving away" an option.
COMMON = set("""about above after again against among because before being below between design designer designers
designed designing product products material materials which would could should their there these those where while
other others using based would within without through during process user users people student students system
systems figure table option options answer correct following statement statements explain describe identify state
outline best most least likely reason reasons""".split())


def stem_echoes(stem, right, distractors):
    """Distinctive words (6+ letters) the correct option shares with the stem that no distractor uses."""
    def words(t):
        return {w for w in re.findall(r"[a-z]{6,}", plain(t).lower()) if w not in COMMON}
    shared = words(right) & words(stem)
    for d in distractors:
        shared -= words(d)
    return sorted(shared)


def check_mcq(q):
    """Extra rules for generated Paper 1 multiple-choice questions (the common item-writing faults)."""
    errors = []
    items = q.get("items") or []
    for it in items:
        name = f"item ({it['label']})" if it.get("label") else "the item"
        opts = [plain(o).strip() for o in it.get("options") or []]
        stem = plain(it.get("stem", "")).strip()
        if stem and stem[-1] not in "?:":
            errors.append(f"{name}: end the stem with '?' or ':'")
        bad = [o for o in opts if o.lower().rstrip(".") in GIVEAWAY_OPTIONS]
        if bad:
            errors.append(f"{name}: don't use '{bad[0]}' as an option")
        letter = str(it.get("answer", "")).strip().upper()
        if len(opts) == 4 and letter in "ABCD" and len(letter) == 1:
            right = opts["ABCD".index(letter)]
            others = [len(o) for k, o in enumerate(opts) if k != "ABCD".index(letter)]
            if len(right) > 25 and len(right) > 1.5 * sum(others) / len(others):
                errors.append(f"{name}: the correct option is much longer than the others (a giveaway); make the "
                              "options similar in length")
            elif len(right) > 30 and len(right) >= 1.2 * max(others):
                errors.append(f"{name}: the correct option is clearly the longest (a giveaway); make one or more "
                              "distractors as long and as detailed, or shorten the correct option")
            echoes = stem_echoes(stem, right, [o for k, o in enumerate(opts) if k != "ABCD".index(letter)])
            if len(echoes) >= 2:
                errors.append(f"{name}: the correct option repeats the stem's wording ({', '.join(echoes)}) and no "
                              "distractor does (a giveaway); reword it, or give distractors the same words")
        if it.get("statements") and not all(re.search(r"\bI", o) for o in opts):
            errors.append(f"{name}: a combination item's options must name the statements, e.g. 'I and II only'")
        if not plain(it.get("explanation", "")).strip():
            errors.append(f"{name}: add an explanation (why the answer is right and the others wrong)")
    if len(items) >= 3:
        letters = [str(it.get("answer", "")).strip().upper() for it in items]
        top = max(letters.count(x) for x in set(letters))
        if top > -(-len(items) // 2):
            errors.append(f"the answers are {', '.join(letters)}: spread them across A-D (no letter more than "
                          f"{-(-len(items) // 2)} times)")
    return errors


def check(q, used_refs=None, max_per_case=2, used_ids=()):
    """Returns a list of error strings (empty = passes)."""
    errors = []
    if q.get("type") == "multiple-choice":
        return check_mcq_question(q, used_refs, max_per_case, used_ids)
    marks = q.get("marks")
    challenge = q.get("type") == "design-challenge"
    parts = all_parts(q)
    if challenge:
        errors += check_challenge(q)
    else:
        pattern = [p["marks"] for p in parts]
        if marks in PATTERNS and pattern not in PATTERNS[marks]:
            allowed = " or ".join("+".join(map(str, x)) for x in PATTERNS[marks])
            errors.append(f"mark pattern {'+'.join(map(str, pattern))} is not {allowed}")
        if marks == 10 and parts and (parts[-1]["marks"] != 4 or parts[-1]["command_term"] not in JUDGEMENT):
            errors.append("the last part of a 10-mark question must be a 4-mark Evaluate, Analyse or Justify")
        labels = [p["label"] for p in parts]
        if labels != [chr(ord("a") + i) for i in range(len(parts))]:
            errors.append(f"part labels {labels} should be a, b, c… in order")
    for p in parts:
        if p["command_term"] in BANNED_TERMS:
            errors.append(f"{name(p)}: '{p['command_term']}' is not allowed")
        if len(p.get("answers", [])) <= p["marks"]:
            errors.append(f"{name(p)}: give more marking points than marks "
                          f"({len(p.get('answers', []))} points for [{p['marks']}])")
        if p["marks"] >= 3 and p["command_term"] in JUDGEMENT | {"Explain", "Construct", "Design"} \
                and "[" not in p.get("notes", ""):
            errors.append(f"{name(p)}: notes must say how marks are awarded, e.g. 'Award [1] for…'")
        if p["command_term"] == "Evaluate":
            joined = " ".join(p["answers"])
            if not all(k in joined for k in ("Strength", "Limitation", "Conclusion")):
                errors.append(f"{name(p)}: Evaluate answers need Strength:, Limitation: and Conclusion: points")

    # Tables and figures: numbered 1, 2, … in order, and each one referred to in some part.
    errors += numbering_errors(q, " ".join(plain(p["question"]) for p in parts))

    tables = [b for b in all_stimulus(q) if "table" in b]
    if not tables:
        errors.append("add at least one data table (generated questions have no pictures)")
    else:
        notes = " ".join(plain(b["note"]).lower() for b in all_stimulus(q) if "note" in b)
        if DATA_NOTE not in notes:
            errors.append("end the stimulus with the note 'Data written for this practice paper.'")
    if q.get("difficulty") == 3 and not any(re.search(r"\bTable\s+\d", plain(p["question"])) and p["marks"] >= 2
                                            for p in parts):
        errors.append("difficulty 3 needs a part worth [2] or more that uses data from a table")

    if challenge or marks in WORDS:
        lo, hi = CHALLENGE_WORDS if challenge else WORDS[marks]
        n = stimulus_words(q)
        if not lo <= n <= hi:
            what = "design challenge" if challenge else f"{marks}-mark question"
            errors.append(f"stimulus text is {n} words; aim for {lo}–{hi} for a {what}")

    errors += common_checks(q, used_refs, max_per_case, used_ids)
    return errors


def numbering_errors(q, questions_text):
    """Tables and figures numbered 1, 2, … in order, each referred to in a part or item, none made up."""
    errors = []
    for kind, key in (("Table", "table"), ("Figure", "figure")):
        caps = []
        for b in all_stimulus(q):
            if key == "table" and "table" in b:
                caps.append(b["table"].get("caption", ""))
            elif key == "figure" and "figure" in b:
                caps.append(b.get("caption", ""))
        nums = []
        for c in caps:
            m = re.match(rf"\s*{kind}\s+(\d+)\s*:", plain(c))
            if not m:
                errors.append(f"{kind.lower()} caption {plain(c)!r} should start '{kind} n: '")
            else:
                nums.append(int(m.group(1)))
        if nums and nums != list(range(1, len(nums) + 1)):
            errors.append(f"{kind}s are numbered {nums}; number them 1, 2, … in order")
        for n in nums:
            if not re.search(rf"\b{kind}\s+{n}\b", questions_text):
                errors.append(f"{kind} {n} is not referred to in any part")
        for n in {int(x) for x in re.findall(rf"\b{kind}\s+(\d+)", questions_text)} - set(nums):
            errors.append(f"a part refers to {kind} {n}, which does not exist")
    return errors


def check_mcq_question(q, used_refs=None, max_per_case=2, used_ids=()):
    errors = check_mcq(q)
    items = q.get("items") or []
    errors += numbering_errors(q, " ".join(plain(it.get("stem", "")) + " " +
                                           " ".join(plain(o) for o in it.get("options") or []) for it in items))
    if any("table" in b for b in all_stimulus(q)):
        notes = " ".join(plain(b["note"]).lower() for b in all_stimulus(q) if "note" in b)
        if DATA_NOTE not in notes:
            errors.append("end the stimulus with the note 'Data written for this practice paper.'")
    lo, hi = MCQ_WORDS["set" if len(items) > 1 else "single"]
    n = stimulus_words(q)
    if not lo <= n <= hi:
        what = "multiple-choice set" if len(items) > 1 else "stand-alone multiple-choice question"
        errors.append(f"stimulus text is {n} words; aim for {lo}–{hi} for a {what}")
    return errors + common_checks(q, used_refs, max_per_case, used_ids)


def common_checks(q, used_refs=None, max_per_case=2, used_ids=()):
    errors = []
    if q.get("id") in used_ids:
        errors.append(f"id {q.get('id')!r} is already in the bank")
    ref = (q.get("source") or {}).get("reference")
    if ref and used_refs is not None and used_refs.get(ref, 0) >= max_per_case:
        errors.append(f"case study {ref} already has {used_refs[ref]} question(s)")
    return errors
