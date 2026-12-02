"""Collect open-licence product photos from Wikimedia Commons into the photo bank, as candidates for review.

For each product search (generator.yaml photo_collect.searches, or --search), it asks Wikimedia Commons for photos,
keeps those that are JPEG, at least photo_collect.min_width pixels wide, licensed CC0, public domain, CC BY or
CC BY-SA (photos.licence_kind) and carry no extra restrictions (personality rights, trademarks), and that the
catalogue doesn't already hold. Each one is shrunk to 1600 pixels, uploaded to Drive photos/, and added to the
catalogue with status "candidate", its author, licence, source page and the search's product name and topics.
Staff then approve or reject them in the website's Photo bank dialog.

Photos whose title, description, author or categories contain one of photo_collect.blocked_words are skipped, as
are other copies (e.g. "(cropped)") of photos already held. Descriptions that are only licence wording are left
out of the product note. Changing a search's words in generator.yaml starts it again from the top.

A run takes the searches with the fewest photos in the catalogue so far (column found_by, or the photo's id for rows
added by hand), so repeated runs spread across products. Each search remembers how far through Wikimedia's results
it has got (generation-log/photo_collect_state.json in Drive), so the next run carries on from there instead of
looking at the same photos again, and a search whose results have run out is not tried again. Wikimedia limits how
fast it may be asked; the script waits as long as it is told to.

The nightly run (--scheduled) keeps the review queue topped up: it stops as soon as photo_collect.max_waiting photos
are waiting for review (status "candidate"), and otherwise adds at most enough to reach it, within
photo_collect.nightly's searches, photos per search and time limit.

Usage: python scripts/collect_photos.py [--searches 5] [--per-search 3]
       python scripts/collect_photos.py --search "solar lantern" --topics "A3.4, C2.1" [--product "solar lantern"]
       python scripts/collect_photos.py --dry-run --out found/        (no Drive: saves photos and rows locally)
       python scripts/collect_photos.py --request <encrypted request from the website's Generate dialog>
       python scripts/collect_photos.py --scheduled        (the nightly run: tops the review queue up to max_waiting)
"""
import argparse
import datetime
import html
import io
import json
import os
import re
import sys
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

import yaml

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE / "generator"))
import photos  # noqa: E402

API = "https://commons.wikimedia.org/w/api.php"
# Wikimedia asks automated tools to say who they are, with a way to get in touch.
USER_AGENT = ("IBDT-exam-builder/1.0 (https://github.com/alexwa-alt/IBDT-exam-builder; school educational use) "
              "python-urllib")
MAX_SIDE = 1600
STATE_FILE = "photo_collect_state.json"     # in generation-log/: how far each search has got through Wikimedia
PAGE = 20                                   # results asked for at a time
MAX_PAGES = 3                               # result pages one search may look through in one run


def say(msg):
    print(msg, flush=True)


def summary(line):
    path = os.environ.get("GITHUB_STEP_SUMMARY")
    if path:
        with open(path, "a", encoding="utf-8") as f:
            f.write(line + "\n")


def fetch(url, tries=40, pause=None):
    """The bytes at url, waiting as long as Wikimedia asks whenever it says to slow down (HTTP 429 or 503)."""
    for _ in range(tries):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": USER_AGENT}),
                                        timeout=60) as r:
                return r.read()
        except urllib.error.HTTPError as e:
            if e.code not in (429, 503):
                raise
            wait = int(e.headers.get("Retry-After") or 15) + 3
            say(f"  Wikimedia asked us to wait {wait} s")
            (pause or time.sleep)(wait)
    raise RuntimeError("Wikimedia is still refusing requests; try again later")


def api(params, **kw):
    return json.loads(fetch(API + "?" + urllib.parse.urlencode(dict(params, format="json", maxlag=5)), **kw))


def text(v):
    return " ".join(re.sub(r"<[^>]+>", " ", html.unescape(str(v or ""))).split())


def title_key(title):
    """A photo's title reduced so copies of one photo match: 'File:Mouse_(123)_(cropped).jpg' -> 'mouse (123)'."""
    t = urllib.parse.unquote(str(title or "")).rsplit("/", 1)[-1]
    t = re.sub(r"^(File|Image):", "", t, flags=re.I)
    t = re.sub(r"\.(jpe?g|png|tiff?|webp)$", "", t, flags=re.I).replace("_", " ")
    t = re.sub(r"\s*\((cropped|crop|edited|retouched)[^)]*\)", "", t, flags=re.I)
    return " ".join(t.lower().split())


def blocked_pattern(words):
    """A regular expression matching any of the blocked words or phrases as whole words, or None."""
    words = [w.strip() for w in words or [] if str(w).strip()]
    return re.compile(r"\b(" + "|".join(re.escape(w) for w in words) + r")\b", re.I) if words else None


# Wikimedia descriptions that are only licence wording say nothing about the product.
LICENCE_WORDING = re.compile(r"hereby|licen[cs]e|public domain dedication|creative commons|copyright|own work"
                             r"|\bCC[- ]?(BY|0)\b", re.I)


def product_note(description):
    d = (description or "").strip()
    return "" if not d or LICENCE_WORDING.search(d) else d


def acceptable(p, known, min_width, blocked=None, titles=None):
    """The photo's details if it may be used: allowed licence, JPEG, wide enough, no extra restrictions, not held
    (known: Wikimedia pages; titles: title_key of photos held or taken this run), and no blocked word in its title,
    description, author or categories."""
    ii = (p.get("imageinfo") or [{}])[0]
    md = {k: text((v or {}).get("value")) for k, v in (ii.get("extmetadata") or {}).items()}
    kind, name = photos.licence_kind(md.get("LicenseShortName"))
    page = ii.get("descriptionurl") or ""
    if kind not in ("free", "by") or ii.get("mime") != "image/jpeg" or ii.get("width", 0) < min_width:
        return None
    if md.get("Restrictions") or page in known:      # personality rights, trademarks...; or already held
        return None
    if titles is not None and title_key(p.get("title")) in titles:      # another copy (e.g. cropped) of one held
        return None
    if blocked and blocked.search(" ".join([p.get("title", ""), md.get("ImageDescription", ""), md.get("Artist", ""),
                                             md.get("ObjectName", ""), md.get("Categories", "")])):
        return None
    author = md.get("Artist", "")[:80]
    if kind == "by" and not author:
        return None
    if titles is not None:
        titles.add(title_key(p.get("title")))
    return {"title": p.get("title", ""), "page": page, "url": ii.get("thumburl") or ii.get("url"),
            "licence": name, "author": author, "description": product_note(md.get("ImageDescription", ""))[:300],
            "width": ii.get("width")}


def search(query, want, known, min_width, offset=0, max_pages=MAX_PAGES, blocked=None, titles=None, **kw):
    """Up to `want` acceptable photos for query, looking at results from `offset` on.

    Returns (photos, next_offset): next_offset is where the next run should carry on, or None when Wikimedia has
    no more results for this search. Results looked at but not taken (not allowed, or already held) are not looked
    at again; results not yet looked at (because `want` were found) are."""
    out = []
    for _ in range(max_pages):
        res = api({"action": "query", "generator": "search", "gsrsearch": f"{query} filetype:bitmap",
                   "gsrnamespace": 6, "gsrlimit": PAGE, "gsroffset": offset, "prop": "imageinfo",
                   "iiprop": "url|size|extmetadata|mime", "iiurlwidth": MAX_SIDE}, **kw)
        pages = sorted((res.get("query") or {}).get("pages", {}).values(), key=lambda p: p.get("index", 0))
        nxt = (res.get("continue") or {}).get("gsroffset")
        for n, p in enumerate(pages, start=1):
            f = acceptable(p, known, min_width, blocked, titles)
            if f:
                out.append(f)
            if len(out) >= want:
                return out, offset + n
        if nxt is None or not pages:
            return out, None
        offset = int(nxt)
    return out, offset


def shrink(data):
    from PIL import Image, ImageOps
    with Image.open(io.BytesIO(data)) as im:
        im = ImageOps.exif_transpose(im).convert("RGB")
        im.thumbnail((MAX_SIDE, MAX_SIDE))
        buf = io.BytesIO()
        im.save(buf, "JPEG", quality=88)
        return buf.getvalue()


def choose_searches(searches, rows, n, state=None):
    """The n searches with the fewest photos already in the catalogue, skipping those whose results have run out.

    A row counts for the search in its found_by column, or (rows added by hand) the search whose key is its id.
    Rejected photos count too, so a search that mostly finds unsuitable photos doesn't keep coming first.
    Ties go to the search tried longest ago, then to the order in the list."""
    state = state or {}
    counts = {}
    for _, r in rows:
        key = r.get("found_by") or r.get("id") or ""
        counts[key] = counts.get(key, 0) + 1
    live = [(i, s) for i, s in enumerate(searches) if not (state.get(s["key"]) or {}).get("done")]
    ranked = sorted(live, key=lambda x: (counts.get(x[1]["key"], 0), (state.get(x[1]["key"]) or {}).get("last", ""),
                                         x[0]))
    return [s for _, s in ranked[:n]]


def waiting(rows):
    """How many photos are waiting for review (status candidate)."""
    return sum(1 for _, r in rows if r.get("status", "").strip().lower() == "candidate")


def unique_name(base, taken):
    name, n = f"{base}.jpg", 2
    while name.lower() in taken:
        name, n = f"{base}-{n}.jpg", n + 1
    taken.add(name.lower())
    return name


def record(found, s, name):
    note = f"Wikimedia description: {found['description']}" if found["description"] else ""
    return {"file": name, "id": Path(name).stem, "product": s["product"], "product_note": note,
            "topics": s.get("topics", ""), "author": found["author"], "licence": found["licence"],
            "source_url": found["page"], "credit": "", "status": "candidate", "found_by": s["key"],
            "found_on": datetime.date.today().isoformat()}


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--searches", type=int, help="how many of the listed searches to run")
    ap.add_argument("--per-search", type=int, help="photos to add per search")
    ap.add_argument("--search", help="search for this instead of the listed searches, e.g. 'solar lantern'")
    ap.add_argument("--product", help="with --search: the product name for the catalogue (default: the search)")
    ap.add_argument("--topics", default="", help="with --search: syllabus topics, e.g. 'A3.4, C2.1'")
    ap.add_argument("--request", help="encrypted request from the website (kind 'collect')")
    ap.add_argument("--scheduled", action="store_true",
                    help="the nightly run: stop once photo_collect.max_waiting photos wait for review; use "
                         "photo_collect.nightly's searches, photos per search and time limit")
    ap.add_argument("--dry-run", action="store_true", help="don't use Drive: save photos and rows in --out")
    ap.add_argument("--out", default="found-photos")
    ap.add_argument("--catalogue", help="with --dry-run: a local catalogue.csv or .xlsx to read (default: none)")
    args = ap.parse_args()
    if args.request:
        from request_crypto import BadRequest, open_request
        try:
            req = open_request(args.request, "collect")
        except BadRequest as e:
            say(f"::error::{e}")
            return 1
        args.search = str(req.get("search") or "")[:100] or None
        args.product = str(req.get("product") or "")[:80] or None
        args.topics = str(req.get("topics") or "")[:60]
        for k in ("searches", "per_search"):
            try:
                setattr(args, k, int(req.get(k)) if req.get(k) else None)
            except (TypeError, ValueError):
                setattr(args, k, None)
    for k in ("search", "product", "topics"):
        if getattr(args, k) is not None and not str(getattr(args, k)).strip():
            setattr(args, k, None if k != "topics" else "")

    cfg = (yaml.safe_load((ROOT / "generator.yaml").read_text(encoding="utf-8")) or {}).get("photo_collect") or {}
    nightly = cfg.get("nightly") or {}
    if args.scheduled:
        args.search = None
        args.searches = args.searches or nightly.get("searches")
        args.per_search = args.per_search or nightly.get("per_search")
    per = max(1, min(int(args.per_search or cfg.get("per_search", 3)), 10))
    args.searches = max(1, min(int(args.searches or cfg.get("searches_per_run", 5)), 30))
    deadline = time.time() + 60 * float(nightly.get("max_minutes", 40)) if args.scheduled else None
    min_width = int(cfg.get("min_width", 1000))
    gap = float(cfg.get("seconds_between_requests", 4))
    if args.search:
        product = (args.product or args.search).strip()[:80]
        searches = [{"key": photos.slug(args.search), "search": args.search.strip()[:100], "product": product,
                     "topics": args.topics}]
    else:
        searches = [dict(s, key=s.get("key") or photos.slug(s["search"]), product=s.get("product") or s["search"])
                    for s in cfg.get("searches") or []]
        if not searches:
            say("::error::No searches: add photo_collect.searches to generator.yaml, or use --search.")
            return 1

    work = Path(tempfile.mkdtemp(prefix="photos-"))
    drive = cat = None
    if args.dry_run:
        rows, files = (photos.rows_from_file(args.catalogue) if args.catalogue else []), {}
    else:
        from generator.drive import Drive
        drive = Drive()
        cat, files = photos.find_drive(drive)
        if files is None or not cat:
            say("::error::The bank folder needs a photos folder holding the catalogue Sheet (README, 'Photo bank').")
            return 1
        rows = photos.rows_from_file(photos.download_catalogue(drive, cat, work))
    known = {r.get("source_url", "") for _, r in rows} - {""}
    titles = {title_key(u) for u in known}          # so another copy of a photo already held is skipped
    blocked = blocked_pattern(cfg.get("blocked_words"))
    taken = {name.lower() for name in files} | {r.get("file", "").lower() for _, r in rows}
    state = load_state(drive, args)
    budget = None
    if args.scheduled:
        cap, now = int(cfg.get("max_waiting", 200)), waiting(rows)
        if now >= cap:
            say(f"{now} photos are waiting for review (the limit is {cap}): nothing to collect tonight.")
            summary(f"## Collect photos\n\n{now} photos are already waiting for review (limit {cap}), so nothing "
                    "was collected. Approve or reject some in the website's Photo bank dialog.")
            return finish(0)
        budget = cap - now
        say(f"{now} photos waiting for review; collecting up to {min(budget, args.searches * per)} tonight.")
    chosen = searches if args.search else choose_searches(searches, rows, args.searches, state)

    summary("## Collect photos\n")
    added, records = [], []
    folder = drive.folder(photos.FOLDER) if drive else None
    for s in chosen:
        if (budget is not None and len(added) >= budget) or (deadline and time.time() > deadline):
            say("Stopping: " + ("the review queue is full." if budget is not None and len(added) >= budget
                                else "tonight's time is up."))
            break
        want = per if budget is None else min(per, budget - len(added))
        st = state.setdefault(s["key"], {})
        if st.get("search") != s["search"]:     # new search words (or a new search): start from the top
            st.clear()
            st["search"] = s["search"]
        try:
            found, nxt = search(s["search"], want, known, min_width, offset=int(st.get("offset", 0)),
                                blocked=blocked, titles=titles)
        except Exception as e:  # noqa: BLE001 - carry on with the next search
            say(f"::warning::{s['key']}: the search failed ({type(e).__name__}: {str(e)[:120]})")
            continue
        st["last"] = datetime.date.today().isoformat()
        if nxt is None:
            st["done"] = True           # Wikimedia has no more results: don't try this search again
        else:
            st["offset"] = nxt
        time.sleep(gap)
        say(f"{s['key']}: {len(found)} new photo(s)" + (" (no more results)" if nxt is None else ""))
        for f in found:
            if deadline and time.time() > deadline:
                break
            try:
                data = shrink(fetch(f["url"]))
            except Exception as e:  # noqa: BLE001
                say(f"::warning::{s['key']}: a photo could not be downloaded ({type(e).__name__})")
                continue
            time.sleep(gap)
            name = unique_name(photos.slug(s["product"])[:40] or s["key"], taken)
            if args.dry_run:
                Path(args.out).mkdir(parents=True, exist_ok=True)
                (Path(args.out) / name).write_bytes(data)
            else:
                drive.write(folder, name, data, "image/jpeg")
            known.add(f["page"])
            records.append(record(f, s, name))
            added.append(name)
            summary(f"- `{name}` ({f['licence']}): [{f['title']}]({f['page']})")
    save_state(drive, args, state)
    if args.dry_run:
        Path(args.out).mkdir(parents=True, exist_ok=True)
        (Path(args.out) / "new_rows.json").write_text(json.dumps(records, indent=1, ensure_ascii=False))
    elif records:
        import photo_review
        try:
            photo_review.append(drive, cat, records, work)
        except Exception as e:  # noqa: BLE001
            say(f"::error::The photos were uploaded but the catalogue could not be updated ({type(e).__name__}: "
                f"{str(e)[:200]}). Add rows for them by hand: {', '.join(added)}")
            return 1
    summary(f"\n{len(added)} photo(s) added to the photo bank as candidates. Approve or reject them in the "
            "website's Photo bank dialog (after the site rebuilds).")
    say(f"Done: {len(added)} photo(s) added as candidates.")
    return finish(len(added))


def finish(added):
    gh_out = os.environ.get("GITHUB_OUTPUT")
    if gh_out:
        with open(gh_out, "a") as f:
            f.write(f"added={added}\n")
    return 0


def log_folder():
    cfg = yaml.safe_load((ROOT / "generator.yaml").read_text(encoding="utf-8")) or {}
    return (cfg.get("drive") or {}).get("log_folder", "generation-log")


def load_state(drive, args):
    """{search key: {"offset", "done", "last"}}: how far each search has got through Wikimedia's results."""
    try:
        if args.dry_run:
            p = Path(args.out) / STATE_FILE
            return json.loads(p.read_text()) if p.exists() else {}
        return drive.read_json(log_folder(), STATE_FILE) or {}
    except Exception as e:  # noqa: BLE001 - start again rather than fail
        say(f"::warning::Could not read {STATE_FILE} ({type(e).__name__}); starting the searches from the top.")
        return {}


def save_state(drive, args, state):
    try:
        if args.dry_run:
            Path(args.out).mkdir(parents=True, exist_ok=True)
            (Path(args.out) / STATE_FILE).write_text(json.dumps(state, indent=1))
        else:
            drive.write_json(log_folder(), STATE_FILE, state)
    except Exception as e:  # noqa: BLE001 - the photos still count; next run repeats some searches
        say(f"::warning::Could not save {STATE_FILE} ({type(e).__name__}).")


if __name__ == "__main__":
    sys.exit(main())
