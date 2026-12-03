"""Turn the build output into the public, password-protected site.

Copies the site code (site/) into the output folder and adds the question data and images, each encrypted
separately with the staff password. Nothing readable about the questions is written in the clear.

  password --PBKDF2-HMAC-SHA256 (600,000 rounds, random 16-byte salt)--> 256-bit key
  each file --AES-256-GCM (fresh random 12-byte nonce)--> data/enc/<random name>.bin  (nonce + ciphertext)

data/lock.json (public) holds only the salt, the number of rounds, the format version, an encrypted "check"
value the browser uses to test a password, and the random name of the encrypted index. The index maps the
real file names (questions.json, images/<id>_q1.png, ...) to their random names.

Usage: SITE_PASSWORD=... python scripts/encrypt_site.py [--build build] [--site site] [--out public]
"""
import argparse
import base64
import datetime
import hashlib
import json
import os
import re
import secrets
import shutil
import sys
from pathlib import Path

from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.pbkdf2 import PBKDF2HMAC

ROOT = Path(__file__).resolve().parent.parent
VERSION = 1
ITERATIONS = 600_000
CHECK_TEXT = b"dt-bank password check"   # the browser decrypts this to test a password
DATA_FILES = ["questions.json", "tags.json", "syllabus.json"]


def b64(b):
    return base64.b64encode(b).decode("ascii")


def derive_key(password, salt, iterations=ITERATIONS):
    kdf = PBKDF2HMAC(algorithm=hashes.SHA256(), length=32, salt=salt, iterations=iterations)
    return kdf.derive(password.encode("utf-8"))


def seal(aes, data):
    nonce = secrets.token_bytes(12)
    return nonce + aes.encrypt(nonce, data, None)


def site_settings():
    """Settings the website reads: the US dollar to Thai baht rate (generator.yaml) for its cost estimates."""
    settings = {}
    try:
        import yaml
        cfg = yaml.safe_load((Path(__file__).resolve().parent.parent / "generator.yaml").read_text(encoding="utf-8"))
        if float(cfg.get("usd_to_thb") or 0) > 0:
            settings["usd_to_thb"] = float(cfg["usd_to_thb"])
        settings["price_per_million"] = cfg.get("price_per_million")
        settings["max_questions_per_photo"] = int(cfg.get("max_questions_per_photo") or 2)
        pc = cfg.get("photo_collect") or {}     # defaults for the Generate dialog's "Find more photos"
        settings["photo_collect"] = {"searches_per_run": int(pc.get("searches_per_run") or 5),
                                     "per_search": int(pc.get("per_search") or 3),
                                     "searches": len(pc.get("searches") or [])}
    except Exception:  # noqa: BLE001 - the site still works (in US dollars only) without them
        pass
    return settings


def add_versions(index_html):
    """Add ?v=<fingerprint of the file> to every local script and stylesheet in the page.

    GitHub Pages lets browsers keep files for about 10 minutes, so just after an update a browser could pair the
    new page with an old cached app.js (new filter boxes left empty, for example). A changed file gets a new
    address, so the browser always fetches the matching version."""
    html = index_html.read_text(encoding="utf-8")

    def versioned(m):
        attr, name = m.group(1), m.group(2)
        path = index_html.parent / name
        if not path.is_file():
            return m.group(0)
        digest = hashlib.sha256(path.read_bytes()).hexdigest()[:10]
        return f'{attr}="{name}?v={digest}"'
    html = re.sub(r'(src|href)="(?!https?:|//|#|data:)([^"?#]+\.(?:js|css))"', versioned, html)
    index_html.write_text(html, encoding="utf-8")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--build", default=str(ROOT / "build"))
    ap.add_argument("--site", default=str(ROOT / "site"))
    ap.add_argument("--out", default=str(ROOT / "public"))
    args = ap.parse_args()
    build, site, out = Path(args.build), Path(args.site), Path(args.out)

    password = os.environ.get("SITE_PASSWORD", "")
    if not password:
        sys.exit("SITE_PASSWORD is not set. Set it to the staff password, for example:\n"
                 "  SITE_PASSWORD='...' python scripts/encrypt_site.py")
    if len(password) < 8:
        print("warning: the site password is shorter than 8 characters, which makes it easy to guess",
              file=sys.stderr)
    for f in DATA_FILES:
        if not (build / "data" / f).exists():
            sys.exit(f"{build / 'data' / f} is missing. Run syllabus_import.py and build_bank.py first.")

    # 1. Fresh output folder holding the site code only (never site/data, which holds unencrypted files).
    if out.exists():
        shutil.rmtree(out)
    shutil.copytree(site, out, ignore=shutil.ignore_patterns("data", ".*"))
    (out / ".nojekyll").write_text("")          # tells GitHub Pages to serve the files as they are
    add_versions(out / "index.html")
    enc = out / "data" / "enc"
    enc.mkdir(parents=True)

    # 2. Key and cipher.
    salt = secrets.token_bytes(16)
    aes = AESGCM(derive_key(password, salt))

    # 3. Encrypt each file under a random name.
    files = {}

    def put(real_name, data):
        name = secrets.token_hex(16) + ".bin"
        (enc / name).write_bytes(seal(aes, data))
        files[real_name] = name

    for f in DATA_FILES:
        put(f, (build / "data" / f).read_bytes())
    # Optional: the generator's cost record (types, counts and dollars), shown as estimates in the Generate dialog.
    if (build / "data" / "costs.json").is_file():
        put("costs.json", (build / "data" / "costs.json").read_bytes())
    put("settings.json", json.dumps(site_settings()).encode("utf-8"))
    # Optional: the user guide PDF (Drive guide/), for the Download guide button. It shows real questions, so it is
    # encrypted like them.
    if (build / "data" / "guide.pdf").is_file():
        put("guide.pdf", (build / "data" / "guide.pdf").read_bytes())
    # Optional: the photo bank's catalogue and previews (photo_site.py), for the Generate and Photo bank dialogs.
    if (build / "data" / "photos.json").is_file():
        put("photos.json", (build / "data" / "photos.json").read_bytes())
        for p in json.loads((build / "data" / "photos.json").read_text(encoding="utf-8")).get("photos", []):
            if p.get("thumb") and (build / p["thumb"]).is_file():
                put(p["thumb"], (build / p["thumb"]).read_bytes())
    # Optional: a fine-grained GitHub token (Actions: read and write on this repository only) that lets the
    # site's Generate and Review buttons start workflows. Encrypted like everything else.
    token = os.environ.get("GEN_DISPATCH_TOKEN", "").strip()
    if token:
        put("dispatch.json", json.dumps({"token": token, "repo": os.environ.get("GITHUB_REPOSITORY", ""),
                                         "ref": os.environ.get("GITHUB_REF_NAME", "main")}).encode("utf-8"))
    questions = json.loads((build / "data" / "questions.json").read_text(encoding="utf-8"))
    for q in questions:
        for page in q["pages"] + q["ms"]:
            put(page["image"], (build / page["image"]).read_bytes())

    index = {"version": VERSION, "files": files,
             "built": datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds")}
    index_name = secrets.token_hex(16) + ".bin"
    (enc / index_name).write_bytes(seal(aes, json.dumps(index).encode("utf-8")))

    # 4. The only public, unencrypted data file.
    lock = {"version": VERSION, "kdf": "PBKDF2-HMAC-SHA256", "iterations": ITERATIONS, "salt": b64(salt),
            "cipher": "AES-256-GCM", "check": b64(seal(aes, CHECK_TEXT)), "index": index_name}
    (out / "data" / "lock.json").write_text(json.dumps(lock, indent=1), encoding="utf-8")
    print(f"encrypted {len(files)} files ({len(questions)} questions) into {enc}")


if __name__ == "__main__":
    main()
