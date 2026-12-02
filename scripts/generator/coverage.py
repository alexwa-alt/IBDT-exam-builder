"""What the bank already covers (handoff section 8.2), and the next target to write (section 8 step 1)."""
import datetime
import random
from collections import Counter
from pathlib import Path

import yaml

SL_TOPICS = ["A1.1", "A2.1", "A2.2", "A3.1", "B1.1", "B2.1", "B2.2", "B3.1",
             "C1.1", "C1.2", "C2.1", "C2.2", "C3.1"]
# HL questions may use every topic: the SL ones and these HL-only ones.
HL_ONLY_TOPICS = ["A3.2", "A3.3", "A3.4", "A4.1", "B3.2", "B3.3", "B3.4", "B4.1", "C1.3", "C3.2", "C4.1"]
# The design challenge (HL Paper 2 questions 8-10) is about the design process: product analysis, a problem
# statement, specifications, a design and its evaluation. Most of its statements come from these topics.
CHALLENGE_TOPICS = ["B2.1", "B1.1", "C3.1", "A2.1"]
CHALLENGE_MARKS = 30
# Paper 1 multiple-choice sets: sizes drawn from these (the specimens have sets of 3, 5, 6 and 9).
# 4-5 preferred: bigger sets were rejected far more often (one weak item used to sink the set), and a set costs
# about the same whatever its size. Bigger sets (up to 10) can still be asked for.
MCQ_SET_SIZES = [4, 5, 5, 5]
MCQ_KINDS = ("mcq", "mcq-set")


def load_bank(source):
    """All readable question.yaml files under source/questions, as dicts."""
    bank = []
    for qdir in sorted(p for p in (Path(source) / "questions").iterdir() if p.is_dir()):
        try:
            q = yaml.safe_load((qdir / "question.yaml").read_text(encoding="utf-8"))
        except Exception:  # noqa: BLE001 - a broken file is the build's problem, not ours
            continue
        if isinstance(q, dict):
            q.setdefault("id", qdir.name)
            bank.append(q)
    return bank


def parts_of(q):
    """Every part of a question; a design challenge keeps its parts inside questions: [{parts: [...]}], and a
    multiple-choice question has items (each with its own syllabus statements) instead of parts."""
    if q.get("type") == "design-challenge":
        return [p for b in q.get("questions") or [] for p in b.get("parts") or []]
    if q.get("type") == "multiple-choice":
        return q.get("items") or []
    return q.get("parts") or []


def kind_of(q):
    if q.get("type") == "multiple-choice":
        return "mcq-set" if len(q.get("items") or []) > 1 else "mcq"
    return "challenge" if q.get("type") == "design-challenge" else "short"


def statements_of(q):
    return sorted({s for p in parts_of(q) for s in p.get("syllabus", [])})


def coverage(bank, syl):
    """syl: {id: statement} from syllabus.json."""
    live = [q for q in bank if q.get("status") != "rejected"]
    cov = {"total": len(live), "marks": Counter(), "difficulty": Counter(), "topics": Counter(),
           "statements": Counter(), "terms": Counter(), "photos": Counter(), "photo_ids": Counter(), "bank_photo_questions": 0, "early": 0, "refs": Counter(), "ids": {q["id"] for q in bank},
           "today": 0, "feedback": [], "levels": Counter(), "kinds": Counter(), "hl_marks": Counter(),
           "hl_short": 0, "paper_marks": Counter(), "kind_marks": Counter()}
    today = datetime.date.today().isoformat()
    today_runs = set()          # scheduled questions written today; a batch of stand-alone MCQs counts once
    for q in bank:
        src = q.get("source") or {}
        if src.get("generated_on") == today and src.get("scheduled"):   # only nightly runs are limited
            today_runs.add(src.get("batch") or q.get("id"))
            cov["today"] = len(today_runs)
        if q.get("status") == "rejected":
            for r in (q.get("review_history") or [])[-1:]:
                if r.get("reason"):
                    cov["feedback"].append(f"{q.get('title', q['id'])}: {r['reason']}")
            continue
        level, kind = q.get("level", "SL"), kind_of(q)
        cov["levels"][level] += 1
        cov["kinds"][kind] += 1
        cov["paper_marks"][int(q.get("paper") or 2)] += int(q.get("marks") or 0)
        cov["kind_marks"][kind] += int(q.get("marks") or 0)
        if kind == "short":           # the 6/10-mark mix is counted per level; challenges are always 30
            (cov["marks"] if level == "SL" else cov["hl_marks"])[q.get("marks")] += 1
        if level == "HL" and kind == "short":
            cov["hl_short"] += 1
        cov["difficulty"][q.get("difficulty")] += 1
        sts = statements_of(q)
        cov["statements"].update(sts)
        cov["terms"].update(p.get("command_term") for p in parts_of(q) if p.get("command_term"))
        if src.get("photo"):
            cov["photos"][src["photo"]] += 1
        if src.get("photo_id"):          # written on a photo from the photo bank (photos.py)
            cov["photo_ids"][src["photo_id"]] += 1
            cov["bank_photo_questions"] += 1
        cov["topics"].update({s.rsplit(".", 1)[0] for s in sts})
        if sts and all(syl.get(s, {}).get("term_index") == 0 for s in sts):
            cov["early"] += 1
        if src.get("reference"):
            cov["refs"][src["reference"]] += 1
    return cov


def summary(cov):
    """A short plain summary (no question content) for logs."""
    return (f"{cov['total']} questions; levels {dict(cov['levels'])}; kinds {dict(cov['kinds'])}; "
            f"marks by paper {dict(cov['paper_marks'])}; "
            f"SL marks {dict(cov['marks'])}; HL marks {dict(cov['hl_marks'])}; difficulty {dict(cov['difficulty'])}; "
            f"early Yr 12 {cov['early']}; topics {dict(sorted(cov['topics'].items()))}")


def _most_needed(counts, shares, total):
    return max(shares, key=lambda k: shares[k] * (total + 1) - counts.get(k, 0))


MAX_TERMS = 3          # command terms a request may ask for (a question has 3 or 4 parts)


def least_used_terms(cov, allowed, n=3):
    """The n allowed command terms the bank uses least: a soft suggestion when none were asked for."""
    return sorted(allowed, key=lambda t: (cov["terms"].get(t, 0), t))[:n]


def choose_paper(cov, cfg, kind=None, marks=None):
    """1 (multiple choice) or 2, from the kind asked for, else from the marks each paper has (target_share.paper)."""
    if kind in MCQ_KINDS:
        return 1
    if kind in ("short", "challenge") or marks:
        return 2
    shares = {int(k): v for k, v in (cfg["target_share"].get("paper") or {2: 1.0}).items()}
    return _most_needed(cov["paper_marks"], shares, sum(cov["paper_marks"].values()))


def choose_mcq_kind(cov, cfg, kind=None):
    """A stand-alone question or a set, aiming at target_share.mcq_set (the share of Paper 1 marks in sets)."""
    if kind in MCQ_KINDS:
        return kind
    share = float(cfg["target_share"].get("mcq_set", 0.8))
    set_marks, p1 = cov["kind_marks"].get("mcq-set", 0), cov["paper_marks"].get(1, 0)
    return "mcq-set" if set_marks < share * (p1 + 1) else "mcq"


def choose_level_and_kind(cov, cfg, level=None, kind=None):
    """SL or HL, and short question or design challenge, aiming at target_share in generator.yaml."""
    shares = cfg["target_share"]
    if kind == "challenge":
        level = "HL"
    if level not in ("SL", "HL"):
        level = _most_needed(cov["levels"], shares.get("level") or {"SL": 1.0}, cov["total"])
    if kind in MCQ_KINDS:
        return level, kind
    if level == "SL":
        return "SL", "short"
    if kind not in ("short", "challenge"):
        hl_total = cov["levels"].get("HL", 0)
        share = float(shares.get("challenge", 0))
        kind = "challenge" if share and cov["kinds"].get("challenge", 0) < share * (hl_total + 1) else "short"
    return "HL", kind


def _pick_statements(pool, topics_in_order, n_topics, n_statements, cov, rng, fixed=()):
    chosen_topics = list(dict.fromkeys(list(fixed) + topics_in_order[:1]))
    rest = [t for t in topics_in_order[1:6] if t not in chosen_topics]
    chosen_topics += rng.sample(rest, min(max(0, n_topics - len(chosen_topics)), len(rest)))
    sts = []
    for i in range(n_statements):
        t = chosen_topics[i % len(chosen_topics)]
        options = [sid for sid, s in pool.items() if s["topic"] == t and sid not in sts]
        if options:
            options.sort(key=lambda sid: (cov["statements"].get(sid, 0), rng.random()))
            sts.append(options[0])
    return sts


def choose_target(cov, syl, cfg, rng=None, marks=None, difficulty=None, statements=None, command_terms=None,
                  allowed_terms=None, level=None, kind=None):
    """Pick level, kind, marks, difficulty and statement ids, aiming at the bank's gaps. Explicit values win.

    level: "SL" or "HL"; kind: "short" (a 6/10-mark question) or "challenge" (the 30-mark HL design challenge).
    An HL short question always cites at least one HL-only statement (otherwise it would just be an SL question).
    command_terms: terms that must each start at least one part (at most MAX_TERMS, all in allowed_terms).
    Without them the target carries "suggested_terms", the least-used ones, which Gemini may ignore."""
    rng = rng or random.Random()
    shares = cfg["target_share"]
    total = cov["total"]
    if level is None and kind != "challenge" and any(syl.get(x, {}).get("level") == "HL" for x in statements or []):
        level = "HL"              # HL-only statements were asked for, so it must be an HL question
    paper = choose_paper(cov, cfg, kind, marks)
    if paper == 1:
        kind = choose_mcq_kind(cov, cfg, kind)
    level, kind = choose_level_and_kind(cov, cfg, level, kind)
    if kind == "mcq":
        marks = 1
    elif kind == "mcq-set":
        marks = int(marks) if marks else rng.choice(MCQ_SET_SIZES)
        if not 2 <= marks <= 10:
            raise ValueError(f"a multiple-choice set has 2 to 10 questions, not {marks}")
    elif kind == "challenge":
        marks = CHALLENGE_MARKS
    else:
        counts = cov["marks"] if level == "SL" else cov["hl_marks"]
        n = sum(counts.values())
        marks = int(marks or _most_needed(counts, {int(k): v for k, v in shares["marks"].items()}, n))
        if marks not in (6, 10):
            raise ValueError(f"short questions are worth 6 or 10 marks, not {marks}")
    difficulty = int(difficulty or _most_needed(cov["difficulty"],
                                                {int(k): v for k, v in shares["difficulty"].items()}, total))
    allowed_topics = SL_TOPICS if level == "SL" else SL_TOPICS + HL_ONLY_TOPICS
    ok = {sid: s for sid, s in syl.items() if s["topic"] in allowed_topics and (level == "HL" or s["level"] == "SL")}
    hl_only = {sid: s for sid, s in ok.items() if s["level"] == "HL"}
    if statements:
        bad = [s for s in statements if s not in ok]
        if bad:
            raise ValueError(f"not {level} statements: {', '.join(bad)}")
        sts = list(statements)
        if level == "HL" and kind != "challenge" and hl_only and not any(s in hl_only for s in sts):
            extra = min(hl_only, key=lambda sid: (cov["statements"].get(sid, 0), rng.random()))
            sts.append(extra)     # an HL question needs HL content; add the least-used HL-only statement
    elif kind in MCQ_KINDS:
        batch = int(cfg.get("mcq_batch") or 1) if kind == "mcq" else 1
        n_statements = batch if kind == "mcq" else min(marks, rng.choice([3, 4]))    # one per stand-alone question
        n_topics = min(n_statements, 3) if kind == "mcq" else min(n_statements, rng.choice([2, 3]))
        topics = sorted({s["topic"] for s in ok.values()}, key=lambda t: (cov["topics"].get(t, 0), rng.random()))
        fixed = ()
        if level == "HL":         # HL Paper 1 items carry HL content
            hl_topics = sorted({s["topic"] for s in hl_only.values()},
                               key=lambda t: (cov["topics"].get(t, 0), rng.random()))
            fixed = hl_topics[:1]
            topics = [t for t in topics if t not in fixed]
        pool = hl_only if level == "HL" and kind == "mcq" else ok
        sts = _pick_statements(pool, topics if pool is ok else sorted({s["topic"] for s in pool.values()},
                               key=lambda t: (cov["topics"].get(t, 0), rng.random())),
                               n_topics, n_statements, cov, rng, fixed)
    elif kind == "challenge":
        pool = ok
        core = sorted([t for t in CHALLENGE_TOPICS if any(s["topic"] == t for s in pool.values())],
                      key=lambda t: (cov["topics"].get(t, 0), rng.random()))
        others = sorted({s["topic"] for s in pool.values()} - set(core),
                        key=lambda t: (cov["topics"].get(t, 0), rng.random()))
        sts = _pick_statements(pool, core, 3, 3, cov, rng) + _pick_statements(pool, others, 2, 2, cov, rng)
    else:
        early = level == "SL" and cov["early"] < shares["early_year_12"] * (total + 1)
        pool = {sid: s for sid, s in ok.items() if not early or s["term_index"] == 0}
        topics = sorted({s["topic"] for s in pool.values()},
                        key=lambda t: (cov["topics"].get(t, 0), rng.random()))
        n_topics = 2 if marks == 6 else 3
        n_statements = rng.choice([2, 3]) if marks == 6 else rng.choice([3, 4])
        fixed = ()
        if level == "HL":         # lead with the least-covered HL-only topic
            hl_topics = sorted({s["topic"] for s in hl_only.values()},
                               key=lambda t: (cov["topics"].get(t, 0), rng.random()))
            fixed = hl_topics[:1]
            topics = [t for t in topics if t not in fixed]
        sts = _pick_statements(pool, topics, n_topics, n_statements, cov, rng, fixed)
    target = {"level": level, "kind": kind, "paper": paper, "marks": marks, "difficulty": difficulty,
              "statements": sorted(set(sts)),
              **({"batch": int(cfg.get("mcq_batch") or 1)} if kind == "mcq" and int(cfg.get("mcq_batch") or 1) > 1
                 else {}),
              "topics": sorted({s.rsplit(".", 1)[0] for s in sts})}
    if command_terms and kind not in MCQ_KINDS:     # multiple-choice items have no command terms
        terms = list(dict.fromkeys(t.strip().capitalize() for t in command_terms if t.strip()))
        bad = [t for t in terms if allowed_terms is not None and t not in allowed_terms]
        if bad:
            raise ValueError(f"not allowed command terms: {', '.join(bad)}")
        if len(terms) > MAX_TERMS:
            raise ValueError(f"choose at most {MAX_TERMS} command terms")
        target["command_terms"] = terms
    elif allowed_terms and kind == "short":    # multiple-choice items have no command terms
        target["suggested_terms"] = least_used_terms(cov, allowed_terms)
    return target


def choose_case_study(catalogue, target, cov, max_per_case, rng=None, reference=None):
    """Best-fitting case study with room for another question; unused ones first."""
    rng = rng or random.Random()
    if reference:
        hit = [c for c in catalogue if c["reference"] == reference]
        if not hit:
            raise ValueError(f"case study {reference} is not in the catalogue")
        return hit[0]
    ok = [c for c in catalogue if cov["refs"].get(c["reference"], 0) < max_per_case]
    if not ok:
        return None
    return max(ok, key=lambda c: (len(set(c.get("suits_topics", [])) & set(target["topics"])),
                                  -cov["refs"].get(c["reference"], 0), rng.random()))
