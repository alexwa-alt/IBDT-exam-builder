"""One-off (re-runnable): list every case study in the past-paper PDF, for the generator to choose from.

Gemini reads the PDF twice: first to list the case studies and their pages, then once per case study to
extract its text, data, figures and the topics it suits. The result is saved privately in Drive as
reference/case_studies.json (never in this public repository). Alex can open and correct that file in Drive.

Usage:
  python scripts/generator/catalogue.py                  read the PDF named in generator.yaml, save to Drive
  python scripts/generator/catalogue.py --pdf file.pdf --out case_studies.json   (local test)
"""
import argparse
import json
import re
import sys
import tempfile
from pathlib import Path

import yaml

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent.parent
sys.path.insert(0, str(HERE.parent))
sys.path.insert(0, str(HERE))

from coverage import HL_ONLY_TOPICS, SL_TOPICS  # noqa: E402
from schema import CaseStudy, CaseStudyIndex  # noqa: E402
from syllabus_import import TOPICS  # noqa: E402

ALL_TOPICS = SL_TOPICS + HL_ONLY_TOPICS
TOPIC_NAMES = "; ".join(f"{t} {TOPICS[t]}{' (HL only)' if t in HL_ONLY_TOPICS else ''}" for t in ALL_TOPICS)


def topic_ids(items):
    """Topic ids (SL or HL) from whatever Gemini wrote: 'A1.1', 'A1.1 Ergonomics', 'Ergonomics (A1.1)' or
    'Ergonomics'."""
    names = {TOPICS[t].lower(): t for t in ALL_TOPICS}
    found = []
    for item in items:
        ids = re.findall(r"[ABC]\d\.\d", item) or [names.get(item.strip().lower())]
        found += [t for t in ids if t in ALL_TOPICS and t not in found]
    return found


EXTRACT = ("Extract the case study {ref} ({product}), pages {first}–{last} of this PDF.\n"
           "- text: copy the case-study (stimulus) text WORD FOR WORD, every sentence, in order, including any "
           "text in figure labels or bullet lists. Do not summarise, shorten or paraphrase. Do not include the "
           "question parts themselves.\n"
           "- data: every table or number in the stimulus, written out as text (or 'none').\n"
           "- figures: every figure's caption and the PDF page it is on.\n"
           "- original_questions: a one-line summary of each original question part.\n"
           "- suits_topics: which of these new-syllabus topics (SL, and HL only) the case study could support "
           "well, as ids only "
           "(e.g. A1.1): {topics}.")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--pdf")
    ap.add_argument("--out")
    ap.add_argument("--fresh", action="store_true", help="redo every case study, not only missing ones")
    ap.add_argument("--retopic", action="store_true",
                    help="only redo suits_topics (SL and HL topics) of the saved case studies, from their text")
    args = ap.parse_args()
    cfg = yaml.safe_load((ROOT / "generator.yaml").read_text(encoding="utf-8"))
    from gemini import Gemini
    gem = Gemini(cfg["model"], 0.1, 32000, max_calls=80, backup_model=cfg.get("backup_model"),
                 busy_fallback=cfg.get("busy_fallback_model"), backup_busy_fallback=cfg.get("backup_busy_fallback_model"),
                 timeout_s=cfg.get("request_timeout_s", 600))

    drive = None
    if not args.out or not args.retopic:
        from drive import Drive
        drive = Drive()

    def load():
        if args.out:
            p = Path(args.out)
            return json.loads(p.read_text(encoding="utf-8")) if p.exists() else []
        return drive.read_json(cfg["drive"]["reference_folder"], "case_studies.json") or []

    def save(items):
        """Saved after every case study, so an error part-way through keeps the work done so far."""
        if args.out:
            Path(args.out).write_text(json.dumps(items, indent=1, ensure_ascii=False), encoding="utf-8")
        else:
            drive.write_json(cfg["drive"]["reference_folder"], "case_studies.json", items)

    if args.retopic:
        return retopic(gem, load(), save, args.out or f"Drive {cfg['drive']['reference_folder']}/case_studies.json")
    pdf = Path(args.pdf) if args.pdf else drive.download(cfg["drive"]["past_papers_pdf"],
                                                         Path(tempfile.mkdtemp()) / "past_papers.pdf")
    out = [] if args.fresh else load()
    done = {c["reference"] for c in out}
    if done:
        print(f"{len(done)} case studies already catalogued; only missing ones will be added (--fresh redoes all)")

    doc = gem.upload(pdf)
    index = gem.ask([doc, "This PDF is a collection of IB Design Technology exam questions, each built on a case "
                     "study (a product or context with text, figures and sometimes data). List every case study "
                     "with its IB reference exactly as printed (e.g. 26M.2.SL.TZ1.6), the product, and the PDF "
                     "page numbers (1 = first page of the file) where it starts and ends."], CaseStudyIndex)
    print(f"found {len(index.case_studies)} case studies")
    for item in index.case_studies:
        if item.reference in done:
            continue
        done.add(item.reference)
        cs = gem.ask([doc, EXTRACT.format(ref=item.reference, product=item.product, first=item.first_page,
                                          last=item.last_page, topics=TOPIC_NAMES)], CaseStudy)
        d = cs.model_dump()
        d["reference"] = item.reference
        d["suits_topics"] = topic_ids(d["suits_topics"])
        out.append(d)
        save(out)
        print(f"  {item.reference}: {len(d['text'].split())} words, {len(d['figures'])} figures, "
              f"topics {', '.join(d['suits_topics']) or 'none'}")
    where = args.out or f"Drive {cfg['drive']['reference_folder']}/case_studies.json"
    print(f"saved {len(out)} case studies to {where} ({gem.calls} Gemini calls)")


def _ref_key(ref):
    """'26M.2.SL.TZ1.6', '26M 2 SL TZ1 6' and '26m.2.sl.tz1.6 (Hippo Roller)' all give '26M2SLTZ16'."""
    return re.sub(r"[^A-Z0-9]", "", str(ref).upper().split("(")[0])


def retopic(gem, items, save, where, batch=4):
    """Ask again which topics (now including HL-only ones) each saved case study suits, from its saved text.
    Everything else in the catalogue (including hand corrections) is kept."""
    from schema import TopicsReply
    updated = 0
    for i in range(0, len(items), batch):
        chunk = items[i:i + batch]
        print(f"asking about case studies {i + 1}–{i + len(chunk)} of {len(items)}…", flush=True)
        text = "\n\n".join(f"CASE STUDY {c['reference']} ({c.get('product', '')})\n{c.get('text', '')}\n"
                            f"Data: {c.get('data') or 'none'}" for c in chunk)
        reply = gem.ask([f"For each IB Design Technology case study below, in the same order, list which of these "
                         f"new-syllabus topics (SL, and HL only) it could support well, as ids only (e.g. A1.1): "
                         f"{TOPIC_NAMES}. Copy each case study's reference exactly as given after 'CASE STUDY'.\n\n"
                         + text], TopicsReply)
        got = {_ref_key(r.reference): topic_ids(r.suits_topics) for r in reply.items}
        in_order = [topic_ids(r.suits_topics) for r in reply.items] if len(reply.items) == len(chunk) else None
        for k, c in enumerate(chunk):
            topics = got.get(_ref_key(c["reference"])) or (in_order[k] if in_order else None)
            if topics:
                c["suits_topics"] = topics
                updated += 1
                print(f"  {c['reference']}: topics {', '.join(topics)}", flush=True)
            else:
                print(f"::warning::{c['reference']}: no topics in Gemini's reply; kept the old ones.", flush=True)
        save(items)
    print(f"re-tagged {updated} of {len(items)} case studies in {where} ({gem.calls} Gemini calls)", flush=True)
    if items and not updated:
        raise SystemExit("No case study was re-tagged: Gemini's replies did not match. Run it again.")


if __name__ == "__main__":
    from gemini import QuotaError
    try:
        main()
    except QuotaError as e:
        print(f"::error::{e}. Case studies finished so far are saved; the next run carries on from there.")
        sys.exit(1)
