"""Put the photo bank (Drive photos/) into the website: its catalogue and a small preview of every photo.

Writes build/data/photos.json and build/photos/<id>.jpg (about 360 pixels across). encrypt_site.py then
encrypts them with the staff password like everything else. The site uses them for the Generate dialog's
"A photo from the photo bank" picker and the Photo bank dialog (approve, reject and retire photos).

photos.json: {"photos": [{"id", "file", "status", "problem", "product", "note", "topics", "author", "licence",
"source_url", "credit", "uses", "thumb", "reviewed_by", "reviewed_on", "review_note"}], "built": "...",
"problems": [...]}, where uses is how many questions in the bank (not rejected) were written on the photo.

Usage: python scripts/photo_site.py [--source source] [--build build]                (from Drive photos/)
       python scripts/photo_site.py --local local-photos [--source source] [--build build]   (testing)
Without a photos/ folder it writes nothing, and the site simply has no photo bank.
"""
import argparse
import datetime
import json
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE / "generator"))
import photos  # noqa: E402

THUMB = 360


def thumbnail(src, dest):
    from PIL import Image, ImageOps
    with Image.open(src) as im:
        im = ImageOps.exif_transpose(im).convert("RGB")
        im.thumbnail((THUMB, THUMB))
        dest.parent.mkdir(parents=True, exist_ok=True)
        im.save(dest, "JPEG", quality=80)


def uses_in_bank(source):
    """{photo id: questions written on it}, from source/questions (rejected questions don't count)."""
    import coverage
    counts = {}
    qdir = Path(source) / "questions"
    if not qdir.is_dir():
        return counts
    for q in coverage.load_bank(source):
        pid = (q.get("source") or {}).get("photo_id")
        if pid and q.get("status") != "rejected":
            counts[pid] = counts.get(pid, 0) + 1
    return counts


def build(rows, files, fetch, source, out, problems=()):
    """rows, files: as photos.check takes them; fetch(ref, dest) puts the photo at dest. Returns photos.json."""
    uses = uses_in_bank(source)
    items, problems = [], list(problems)
    with tempfile.TemporaryDirectory() as tmp:
        for e in photos.check(rows, files):
            item = {k: e[k] for k in ("id", "file", "status", "problem", "product", "note", "topics", "author",
                                      "licence", "source_url", "credit", "reviewed_by", "reviewed_on",
                                      "review_note")}
            item["uses"] = uses.get(e["id"], 0)
            if e["ref"] is not None:
                try:
                    raw = Path(tmp) / f"{e['id']}{Path(e['file']).suffix.lower()}"
                    fetch(e["ref"], raw)
                    thumbnail(raw, Path(out) / "photos" / f"{e['id']}.jpg")
                    item["thumb"] = f"photos/{e['id']}.jpg"
                except Exception as err:  # noqa: BLE001 - one bad file shouldn't stop the site build
                    item["problem"] = item["problem"] or f"the photo could not be opened ({type(err).__name__})"
                    problems.append(f"{e['id']}: the photo could not be opened ({type(err).__name__})")
            items.append(item)
    data = {"photos": items, "problems": problems,
            "built": datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds")}
    (Path(out) / "data").mkdir(parents=True, exist_ok=True)
    (Path(out) / "data" / "photos.json").write_text(json.dumps(data, indent=1, ensure_ascii=False), encoding="utf-8")
    return data


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--source", default="source")
    ap.add_argument("--build", default="build")
    ap.add_argument("--local", help="local copy of photos/ (with catalogue.xlsx or catalogue.csv)")
    args = ap.parse_args()
    if args.local:
        cat, files = photos.local_files(args.local)
        data = build(photos.rows_from_file(cat), files, lambda ref, dest: dest.write_bytes(Path(ref).read_bytes()),
                     args.source, args.build)
    else:
        from generator.drive import Drive
        drive = Drive()
        with tempfile.TemporaryDirectory() as work:
            rows, files, problems = photos.read_drive(drive, work)
            if not files and not rows and not problems:
                print("The photo bank is empty (or Drive has no photos/ folder): the site has no photo bank.")
                return 0
            data = build(rows, files, lambda ref, dest: drive.download(ref, dest), args.source, args.build,
                         problems)
    counts = {}
    for p in data["photos"]:
        counts[p["status"] or "unknown"] = counts.get(p["status"] or "unknown", 0) + 1
    print(f"Photo bank: {len(data['photos'])} photo(s) {counts}")
    for p in data["problems"]:
        print(f"::warning::Photo bank: {p}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
