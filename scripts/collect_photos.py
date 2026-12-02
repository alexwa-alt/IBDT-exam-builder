"""Collect open-licence product photos from Wikimedia Commons into the photo bank, as candidates for review.

For each product search (generator.yaml photo_collect.searches, or --search), it asks Wikimedia Commons for photos,
keeps those that are JPEG, at least photo_collect.min_width pixels wide, licensed CC0, public domain, CC BY or
CC BY-SA (photos.licence_kind) and carry no extra restrictions (personality rights, trademarks), and that the
catalogue doesn't already hold. Each one is shrunk to 1600 pixels, uploaded to Drive photos/, and added to the
catalogue with status "candidate", its author, licence, source page and the search's product name and topics.
Staff then approve or reject them in the website's Photo bank dialog.

A run takes the searches with the fewest photos in the catalogue so far (column found_by), so repeated runs spread
across products. Wikimedia limits how fast it may be asked; the script waits as long as it is told to.

Usage: python scripts/collect_photos.py [--searches 5] [--per-search 3]
       python scripts/collect_photos.py --search "solar lantern" --topics "A3.4, C2.1" [--product "solar lantern"]
       python scripts/collect_photos.py --dry-run --out found/        (no Drive: saves photos and rows locally)
       python scripts/collect_photos.py --request <encrypted request from the website's Generate dialog>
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


def search(query, want, known, min_width, **kw):
    """Up to `want` acceptable photos for query: [{title, page, url, licence, author, description, width}]."""
    res = api({"action": "query", "generator": "search", "gsrsearch": f"{query} filetype:bitmap",
               "gsrnamespace": 6, "gsrlimit": 20, "prop": "imageinfo", "iiprop": "url|size|extmetadata|mime",
               "iiurlwidth": MAX_SIDE}, **kw)
    pages = sorted((res.get("query") or {}).get("pages", {}).values(), key=lambda p: p.get("index", 0))
    out = []
    for p in pages:
        ii = (p.get("imageinfo") or [{}])[0]
        md = {k: text((v or {}).get("value")) for k, v in (ii.get("extmetadata") or {}).items()}
        kind, name = photos.licence_kind(md.get("LicenseShortName"))
        page = ii.get("descriptionurl") or ""
        if kind not in ("free", "by") or ii.get("mime") != "image/jpeg" or ii.get("width", 0) < min_width:
            continue
        if md.get("Restrictions") or page in known:      # personality rights, trademarks...; or already held
            continue
        author = md.get("Artist", "")[:80]
        if kind == "by" and not author:
            continue
        out.append({"title": p.get("title", ""), "page": page, "url": ii.get("thumburl") or ii.get("url"),
                    "licence": name, "author": author, "description": md.get("ImageDescription", "")[:300],
                    "width": ii.get("width")})
        if len(out) >= want:
            break
    return out


def shrink(data):
    from PIL import Image, ImageOps
    with Image.open(io.BytesIO(data)) as im:
        im = ImageOps.exif_transpose(im).convert("RGB")
        im.thumbnail((MAX_SIDE, MAX_SIDE))
        buf = io.BytesIO()
        im.save(buf, "JPEG", quality=88)
        return buf.getvalue()


def choose_searches(searches, rows, n):
    """The n searches with the fewest photos already in the catalogue (found_by), in their listed order."""
    counts = {}
    for _, r in rows:
        counts[r.get("found_by", "")] = counts.get(r.get("found_by", ""), 0) + 1
    ranked = sorted(enumerate(searches), key=lambda x: (counts.get(x[1]["key"], 0), x[0]))
    return [s for _, s in ranked[:n]]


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
    ap.add_argument("--dry-run", action="store_true", help="don't use Drive: save photos and rows in --out")
    ap.add_argument("--out", default="found-photos")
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
    per = max(1, min(int(args.per_search or cfg.get("per_search", 3)), 10))
    args.searches = max(1, min(int(args.searches or cfg.get("searches_per_run", 5)), 30))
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
        rows, files = [], {}
    else:
        from generator.drive import Drive
        drive = Drive()
        cat, files = photos.find_drive(drive)
        if files is None or not cat:
            say("::error::The bank folder needs a photos folder holding the catalogue Sheet (README, 'Photo bank').")
            return 1
        rows = photos.rows_from_file(photos.download_catalogue(drive, cat, work))
    known = {r.get("source_url", "") for _, r in rows} - {""}
    taken = {name.lower() for name in files} | {r.get("file", "").lower() for _, r in rows}
    chosen = searches if args.search else choose_searches(searches, rows, args.searches)

    summary("## Collect photos\n")
    added, records = [], []
    folder = drive.folder(photos.FOLDER) if drive else None
    for s in chosen:
        try:
            found = search(s["search"], per, known, min_width)
        except Exception as e:  # noqa: BLE001 - carry on with the next search
            say(f"::warning::{s['key']}: the search failed ({type(e).__name__}: {str(e)[:120]})")
            continue
        time.sleep(gap)
        say(f"{s['key']}: {len(found)} new photo(s)")
        for f in found:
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
    gh_out = os.environ.get("GITHUB_OUTPUT")
    if gh_out:
        with open(gh_out, "a") as f:
            f.write(f"added={len(added)}\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
