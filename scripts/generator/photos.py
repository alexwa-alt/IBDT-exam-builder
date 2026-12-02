"""The photo bank: open-licence product photos in Drive that the generator can base questions on.

Drive layout (inside the bank folder; the robot account reads it with the Viewer access it has on the bank):
  photos/
    catalogue          a Google Sheet (or catalogue.xlsx / catalogue.csv): one row per photo, headings in row 1
    kettle.jpg, ...    the photos themselves (JPEG, PNG or WebP)

Catalogue columns (headings are matched loosely: "Product note", "product_note" and "product note" all work):
  file          the photo's file name in photos/ (required)
  id            a short name for the photo, e.g. "steel-kettle" (blank = made from the file name)
  product       what the product is, e.g. "stainless steel electric kettle"
  product_note  facts the photo can't show: materials, maker, users, price... (given to the AI as facts)
  topics        syllabus topics it suits, e.g. "A1.1, B2.1" (blank = any topic)
  author        who took the photo
  licence       CC0, Public domain, CC BY 4.0, CC BY-SA 4.0 or Own photo (NC and ND licences are refused)
  source_url    where it came from (the licence evidence)
  credit        printed under the photo as [Source: ...] (blank = made from author, licence and source)
  status        blank or "approved" = may be used; "candidate", "retired" or "rejected" = not used

The nightly build never downloads photos/ (fetch_drive.py skips it): the generator reads the catalogue and
downloads only the photo it chooses.
"""
import csv
import io
import random
import re
from pathlib import Path
from urllib.parse import urlparse

FOLDER = "photos"
CATALOGUE = "catalogue"
IMAGE_TYPES = {".jpg", ".jpeg", ".png", ".webp"}
USABLE = {"", "approved", "approve", "ok", "yes"}
UNUSED = {"candidate", "retired", "rejected", "reject", "no"}
MAX_CREDIT = 160          # longer credits crowd the figure
ALIASES = {"license": "licence", "licence_type": "licence", "note": "product_note", "notes": "product_note",
           "source": "source_url", "url": "source_url", "link": "source_url", "photographer": "author",
           "filename": "file", "file_name": "file", "photo": "file", "topic": "topics", "name": "id",
           "attribution": "credit"}
SITES = {"commons.wikimedia.org": "Wikimedia Commons", "upload.wikimedia.org": "Wikimedia Commons",
         "openverse.org": "Openverse", "www.flickr.com": "Flickr", "flickr.com": "Flickr",
         "collection.cooperhewitt.org": "Cooper Hewitt", "www.si.edu": "Smithsonian", "www.rijksmuseum.nl":
         "Rijksmuseum", "www.metmuseum.org": "The Met"}


def _key(heading):
    k = re.sub(r"[^a-z0-9]+", "_", str(heading or "").strip().lower()).strip("_")
    return ALIASES.get(k, k)


def slug(text):
    return re.sub(r"[^a-z0-9]+", "-", str(text).lower()).strip("-")[:60]


def licence_kind(text):
    """'free' (CC0 or public domain), 'by' (needs the author credited), 'own' (the school's), or None (refused:
    NC, ND or a licence we don't recognise). Returns (kind, tidy name)."""
    t = re.sub(r"[-_]+", " ", str(text or "")).strip()
    words = set(t.upper().replace("CC", " CC ").split())
    if not t:
        return None, ""
    if words & {"NC", "ND"} or re.search(r"non ?commercial|no ?deriv", t, re.I):
        return None, t
    if re.fullmatch(r"(cc\s*0|cc\s*zero)(\s*1\.0)?|(public domain|pd|pdm)(\s*mark)?(\s*1\.0)?", t, re.I):
        return "free", "CC0" if re.match(r"cc", t, re.I) else "public domain"
    if re.search(r"\b(own|school|staff|student)\b", t, re.I):
        return "own", ""
    m = re.fullmatch(r"(?:creative\s+commons\s+(?:cc\s*)?|cc\s*)(by(?:\s*sa)?)(?:\s*(\d\.\d))?(?:\s*international)?", t, re.I)
    if m:
        return "by", f"CC {re.sub(r'\s+', '-', m.group(1).upper())}" + (f" {m.group(2)}" if m.group(2) else "")
    return None, t


def site_name(url):
    host = urlparse(str(url or "")).netloc.lower()
    return SITES.get(host, host[4:] if host.startswith("www.") else host)


def default_credit(author, licence, url):
    kind, name = licence_kind(licence)
    if kind == "own":
        return author or ""
    bits = [author or "Unknown photographer", name]
    if url and site_name(url):
        bits.append(f"via {site_name(url)}")
    return ", ".join(b for b in bits if b)


def parse_topics(text):
    from catalogue import topic_ids
    return topic_ids([s for s in re.split(r"[,;/\n]+", str(text or "")) if s.strip()])


def rows_from_file(path):
    """Rows of the catalogue (.xlsx or .csv) as dicts keyed by the tidy column names, with their row numbers."""
    path = Path(path)
    if path.suffix.lower() == ".csv":
        table = list(csv.reader(io.StringIO(path.read_text(encoding="utf-8-sig"))))
    else:
        import openpyxl
        ws = openpyxl.load_workbook(path, read_only=True, data_only=True).worksheets[0]
        table = [["" if v is None else str(v) for v in row] for row in ws.iter_rows(values_only=True)]
    if not table:
        return []
    heads = [_key(h) for h in table[0]]
    rows = []
    for n, row in enumerate(table[1:], start=2):
        r = {h: str(v).strip() for h, v in zip(heads, row) if h}
        if any(r.values()):
            rows.append((n, r))
    return rows


def entries(rows, files):
    """Usable photos and the problems found. files: {file name: Drive file id or local path} in photos/.

    Each usable photo: {"id", "file", "ref" (Drive id or path), "product", "note", "topics", "credit", "licence"}."""
    usable, problems, seen = [], [], set()
    lower = {name.lower(): ref for name, ref in files.items()}
    for n, r in rows:
        status = r.get("status", "").lower()
        if status in UNUSED:
            continue
        where = f"catalogue row {n}"
        if status not in USABLE:
            problems.append(f"{where}: status {r.get('status')!r} is not approved, candidate or retired")
            continue
        name = r.get("file", "")
        if not name:
            problems.append(f"{where}: no file name")
            continue
        pid = slug(r.get("id") or Path(name).stem)
        where += f" ({pid})"
        if pid in seen:
            problems.append(f"{where}: the id is used twice")
            continue
        if Path(name).suffix.lower() not in IMAGE_TYPES:
            problems.append(f"{where}: {name} is not a JPEG, PNG or WebP photo")
            continue
        ref = lower.get(name.lower())
        if ref is None:
            problems.append(f"{where}: {name} is not in the photos folder")
            continue
        kind, lname = licence_kind(r.get("licence"))
        if kind is None:
            problems.append(f"{where}: licence {r.get('licence') or '(blank)'!r} is not allowed (use CC0, public "
                            "domain, CC BY, CC BY-SA or Own photo; NC and ND licences are not used)")
            continue
        if kind == "by" and not r.get("author") and not r.get("credit"):
            problems.append(f"{where}: a {lname} photo must credit its author: fill in author or credit")
            continue
        if kind == "by" and not r.get("source_url"):
            problems.append(f"{where}: a {lname} photo needs its source_url (the evidence of its licence)")
            continue
        credit = r.get("credit") or default_credit(r.get("author"), r.get("licence"), r.get("source_url"))
        if len(credit) > MAX_CREDIT:
            problems.append(f"{where}: the credit is longer than {MAX_CREDIT} characters")
            continue
        seen.add(pid)
        usable.append({"id": pid, "file": name, "ref": ref, "product": r.get("product", ""),
                       "note": r.get("product_note", ""), "topics": parse_topics(r.get("topics")),
                       "credit": credit, "licence": lname or "own photo"})
    return usable, problems


def load_local(folder):
    """A local copy of photos/ (for --photo-bank and tests)."""
    folder = Path(folder)
    cat = next((p for p in sorted(folder.iterdir()) if p.stem.lower() == CATALOGUE
                and p.suffix.lower() in (".xlsx", ".csv")), None)
    if not cat:
        raise FileNotFoundError(f"{folder} has no catalogue.xlsx or catalogue.csv")
    files = {p.name: p for p in folder.iterdir() if p.is_file() and p.suffix.lower() in IMAGE_TYPES}
    return entries(rows_from_file(cat), files)


def load_drive(drive, work):
    """photos/ in Drive. Returns (usable, problems), or ([], []) when there is no photos folder yet."""
    import fetch_drive
    folder = drive.folder(FOLDER)
    if not folder:
        return [], []
    cat, files = None, {}
    for f in fetch_drive.children(drive.svc, folder):
        stem, ext = Path(f["name"]).stem.lower(), Path(f["name"]).suffix.lower()
        if f["mimeType"] == "application/vnd.google-apps.spreadsheet" and f["name"].lower() == CATALOGUE:
            cat = (f, ".xlsx", fetch_drive.EXPORTS[f["mimeType"]][0])
        elif stem == CATALOGUE and ext in (".xlsx", ".csv") and not cat:
            cat = (f, ext, None)
        elif ext in IMAGE_TYPES and f["mimeType"] != fetch_drive.FOLDER:
            files[f["name"]] = f["id"]
    if not cat:
        return [], [f"{FOLDER}/ has no catalogue (a Google Sheet called 'catalogue', or catalogue.xlsx / .csv)"]
    f, ext, export = cat
    dest = Path(work) / f"photo_catalogue{ext}"
    fetch_drive.download(drive.svc, f["id"], dest, export)
    return entries(rows_from_file(dest), files)


def want_photo(cov, cfg, kind):
    """Whether this question should use a bank photo, aiming at target_share.bank_photo: the share of questions
    (other than stand-alone multiple-choice ones, which have no case study) written on bank photos."""
    share = float((cfg.get("target_share") or {}).get("bank_photo") or 0)
    if kind == "mcq" or share <= 0:
        return False
    eligible = cov["total"] - cov["kinds"].get("mcq", 0)
    return cov.get("bank_photo_questions", 0) < share * (eligible + 1)


def choose(usable, target, cov, max_per_photo, rng=None, wanted=None):
    """Best-fitting bank photo with room for another question; photos used less come first. A photo with no
    topics suits any question; one with topics is chosen only if they share a topic with the target."""
    rng = rng or random.Random()
    used = cov.get("photo_ids") or {}
    if wanted:
        hit = [e for e in usable if e["id"] == slug(wanted)]
        if not hit:
            raise ValueError(f"photo {wanted!r} is not an approved photo in the photo bank catalogue")
        return hit[0]
    topics = set(target.get("topics") or [])
    ok = [e for e in usable if used.get(e["id"], 0) < max_per_photo and (not e["topics"] or topics & set(e["topics"]))]
    if not ok:
        return None
    return max(ok, key=lambda e: (len(topics & set(e["topics"])), -used.get(e["id"], 0), rng.random()))


def note_for(entry):
    """The facts given to the AI with the photo: the product's name and the catalogue's note."""
    bits = [f"The product is: {entry['product']}." if entry.get("product") else "", entry.get("note") or ""]
    return " ".join(b for b in bits if b).strip() or None
