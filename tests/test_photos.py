"""Tests for the photo bank (scripts/generator/photos.py) and its use by the generator. Run: python -m pytest tests"""
import json
import random
import sys
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
sys.path.insert(0, str(ROOT / "scripts" / "generator"))

import convert  # noqa: E402
import coverage  # noqa: E402
import generate  # noqa: E402
import photos  # noqa: E402
from test_generator import CTS, SYL, TARGET, _jpeg  # noqa: E402

HEAD = "File,ID,Product,Product note,Topics,Author,Licence,Source URL,Credit,Status\n"
WIKI = "https://commons.wikimedia.org/wiki/File:Kettle.jpg"


def bank_dir(tmp_path, rows, files=("kettle.jpg", "chair.jpg", "drill.jpg")):
    d = tmp_path / "photos"
    d.mkdir()
    for f in files:
        _jpeg(d / f)
    (d / "catalogue.csv").write_text(HEAD + "".join(r + "\n" for r in rows), encoding="utf-8")
    return d


def cov(**kw):
    c = coverage.coverage([], SYL)
    c.update(kw)
    return c


@pytest.mark.parametrize("text,kind,name", [
    ("CC0", "free", "CC0"), ("cc0 1.0", "free", "CC0"), ("Public domain", "free", "public domain"),
    ("PDM", "free", "public domain"), ("CC BY 4.0", "by", "CC BY 4.0"), ("CC-BY-SA-3.0", "by", "CC BY-SA 3.0"),
    ("Creative Commons BY-SA 4.0", "by", "CC BY-SA 4.0"), ("CC BY 2.0 International", "by", "CC BY 2.0"),
    ("Own photo", "own", ""), ("CC BY-NC 4.0", None, None), ("CC BY-NC-SA 4.0", None, None),
    ("CC BY-ND 4.0", None, None), ("All rights reserved", None, None), ("", None, None)])
def test_licences(text, kind, name):
    k, n = photos.licence_kind(text)
    assert k == kind
    if name is not None:
        assert n == name


def test_default_credit():
    assert photos.default_credit("J. Smith", "CC-BY-SA-4.0", WIKI) == "J. Smith, CC BY-SA 4.0, via Wikimedia Commons"
    assert photos.default_credit("", "CC0", "https://example.org/x") == "Unknown photographer, CC0, via example.org"
    assert photos.default_credit("A. Teacher", "Own photo", "") == "A. Teacher"


def test_catalogue_rows_are_checked(tmp_path):
    d = bank_dir(tmp_path, [
        f"kettle.jpg,Steel Kettle,electric kettle,Stainless steel body,\"A1.1, B2.1\",J. Smith,CC BY-SA 4.0,{WIKI},,",
        "chair.jpg,,stacking chair,,,,CC0,,,approved",
        "drill.jpg,,cordless drill,,,,CC BY-NC 4.0,,,",             # NC: refused
        "missing.jpg,,toaster,,,,CC0,,,",                            # no such file
        f"drill.jpg,drill2,cordless drill,,,,CC BY 4.0,{WIKI},,",     # BY without an author: refused
        "drill.jpg,drill3,cordless drill,,,,Own photo,,,candidate",  # candidates are skipped quietly
        "drill.jpg,steel-kettle,x,,,,CC0,,,",                        # duplicate id
        "drill.jpg,drill4,x,,,,CC0,,,maybe"])                        # unknown status
    usable, problems = photos.load_local(d)
    assert [e["id"] for e in usable] == ["steel-kettle", "chair"]
    k = usable[0]
    assert k["topics"] == ["A1.1", "B2.1"] and k["credit"] == "J. Smith, CC BY-SA 4.0, via Wikimedia Commons"
    assert k["ref"] == d / "kettle.jpg" and usable[1]["credit"] == "Unknown photographer, CC0"
    assert len(problems) == 5
    text = " ".join(problems)
    for bit in ("row 4", "not allowed", "missing.jpg is not in the photos folder", "must credit its author",
                "used twice", "'maybe'"):
        assert bit in text


def test_catalogue_from_xlsx(tmp_path):
    import openpyxl
    d = tmp_path / "photos"
    d.mkdir()
    _jpeg(d / "Kettle.JPG")
    wb = openpyxl.Workbook()
    wb.active.append(["file name", "Licence", "Photographer", "Source", "Notes"])
    wb.active.append(["kettle.jpg", "CC BY 4.0", "J. Smith", WIKI, "Made in Thailand"])
    wb.save(d / "catalogue.xlsx")
    usable, problems = photos.load_local(d)
    assert problems == [] and usable[0]["id"] == "kettle" and usable[0]["note"] == "Made in Thailand"
    assert photos.note_for(dict(usable[0], product="a kettle")) == "The product is: a kettle. Made in Thailand"


def test_choose_prefers_matching_topics_and_unused_photos():
    bank = [{"id": "a", "topics": ["C1.1"]}, {"id": "b", "topics": []}, {"id": "c", "topics": ["A1.1"]},
            {"id": "d", "topics": ["A1.1", "B1.1"]}]
    rng = random.Random(1)
    assert photos.choose(bank, TARGET, cov(), 2, rng)["id"] in ("c", "d")
    used = cov(photo_ids={"c": 2, "d": 1})
    assert photos.choose(bank, TARGET, used, 2, rng)["id"] == "d"
    assert photos.choose(bank, TARGET, cov(photo_ids={"c": 2, "d": 2}), 2, rng)["id"] == "b"   # any-topic photo
    assert photos.choose(bank, TARGET, cov(photo_ids={"b": 2, "c": 2, "d": 2}), 2, rng) is None  # "a" doesn't suit
    assert photos.choose(bank, TARGET, cov(photo_ids={"a": 9}), 2, rng, wanted="A")["id"] == "a"
    with pytest.raises(ValueError):
        photos.choose(bank, TARGET, cov(), 2, rng, wanted="zzz")


def test_want_photo_follows_the_target_share():
    cfg = {"target_share": {"bank_photo": 0.3}}
    assert photos.want_photo(cov(total=10, bank_photo_questions=1), cfg, "short")
    assert not photos.want_photo(cov(total=10, bank_photo_questions=4), cfg, "short")
    assert not photos.want_photo(cov(total=10), cfg, "mcq")
    assert not photos.want_photo(cov(total=10), {"target_share": {}}, "short")


def test_coverage_counts_bank_photo_questions():
    bank = [{"id": "q1", "source": {"photo": "abc", "photo_id": "steel-kettle"}},
            {"id": "q2", "source": {"photo": "abc", "photo_id": "steel-kettle"}},
            {"id": "q3", "source": {"photo": "def"}}, {"id": "q4", "status": "rejected",
                                                        "source": {"photo_id": "chair"}}]
    c = coverage.coverage(bank, SYL)
    assert c["photo_ids"] == {"steel-kettle": 2} and c["bank_photo_questions"] == 2


def test_fetch_drive_never_downloads_the_photo_bank():
    import fetch_drive
    assert "photos" in fetch_drive.SKIP_FOLDERS


def test_photo_block_lists_questions_on_the_same_bank_photo():
    bank = [{"title": "Kettle one", "source": {"photo_id": "steel-kettle"}, "parts": [{"question": "State a material."}]}]
    text = generate.photo_block({"sha256": "0" * 64, "id": "steel-kettle", "note": "The product is: a kettle."}, bank)
    assert "Kettle one" in text and "The product is: a kettle." in text


class FakeGemini:
    """Stands in for gemini.Gemini in a whole dry run: replays a draft and a passing review."""
    instances = []

    def __init__(self, model, *a, **kw):
        self.model, self.calls, self.attempts, self.tokens = "fake", 0, 0, 0
        self.input_tokens = self.output_tokens = 0
        self.key_name, self.uploads, self.prompts = "fake", [], []
        FakeGemini.instances.append(self)

    def upload(self, path, mime=None):
        self.uploads.append(Path(path).name)
        return f"UPLOAD:{Path(path).name}"

    def has_budget(self, n):
        return True

    def cost(self, prices):
        return 0.0

    def ask(self, contents, schema, **kw):
        self.calls += 1
        self.prompts.append(contents)
        if schema.__name__ == "Review":
            return schema.model_validate({"passed": True, "problems": [], "fixes": []})
        d = json.loads((ROOT / "tests" / "fixtures" / "good_draft.json").read_text())
        if self.uploads:      # a photo question must refer to Figure 1
            d["figure_caption"] = "The kettle"
            d["parts"][1]["question"] = "Outline one benefit of the kettle shown in Figure 1 for its users."
        return schema.model_validate(d)


def dry_run(tmp_path, monkeypatch, *extra, rows=None):
    import gemini
    FakeGemini.instances.clear()
    monkeypatch.setattr(gemini, "Gemini", FakeGemini)
    monkeypatch.setattr(generate, "load_syllabus", lambda source: (SYL, CTS))
    src = tmp_path / "source"
    (src / "questions").mkdir(parents=True)
    cat = tmp_path / "case_studies.json"
    cat.write_text(json.dumps([{"reference": "R1", "product": "a stool", "text": "A stool.", "suits_topics": ["A1.1"]}]))
    d = bank_dir(tmp_path, rows or [
        f"kettle.jpg,Steel Kettle,electric kettle,Stainless steel body,A1.1,J. Smith,CC BY-SA 4.0,{WIKI},,"])
    out = tmp_path / "out"
    argv = ["generate.py", "--dry-run", "--source", str(src), "--catalogue", str(cat), "--photo-bank", str(d),
            "--out", str(out), "--level", "SL", "--kind", "short", "--marks", "6", "--difficulty", "2",
            "--statements", "A1.1.3,A1.1.4", "--seed", "1", *extra]
    monkeypatch.setattr(sys, "argv", argv)
    assert generate.main() == 0
    qdirs = [p for p in out.iterdir() if p.is_dir()]
    return qdirs, FakeGemini.instances[0]


def test_dry_run_writes_a_question_on_a_bank_photo(tmp_path, monkeypatch):
    qdirs, gem = dry_run(tmp_path, monkeypatch)    # an empty bank is below target_share.bank_photo
    assert len(qdirs) == 1 and (qdirs[0] / "photo.jpg").exists()
    q = yaml.safe_load((qdirs[0] / "question.yaml").read_text())
    assert q["source"]["photo_id"] == "steel-kettle" and q["source"]["type"] == "original"
    fig = next(b for b in q["stimulus"] if "figure" in b)
    assert fig["credit"] == "J. Smith, CC BY-SA 4.0, via Wikimedia Commons"
    assert gem.uploads == ["bank-steel-kettle.jpg"]
    assert "Stainless steel body" in " ".join(str(c) for c in gem.prompts[0])


def test_dry_run_with_a_named_case_study_ignores_the_bank(tmp_path, monkeypatch):
    qdirs, gem = dry_run(tmp_path, monkeypatch, "--case-study", "R1")
    q = yaml.safe_load((qdirs[0] / "question.yaml").read_text())
    assert q["source"].get("reference") == "R1" and "photo_id" not in q["source"] and gem.uploads == []


def test_dry_run_photo_prefix_asks_for_one_photo(tmp_path, monkeypatch):
    rows = [f"kettle.jpg,Steel Kettle,kettle,,C1.1,J. Smith,CC BY 4.0,{WIKI},,", "chair.jpg,chair,chair,,,,CC0,,,"]
    qdirs, _ = dry_run(tmp_path, monkeypatch, "--case-study", "photo:steel-kettle", rows=rows)
    assert yaml.safe_load((qdirs[0] / "question.yaml").read_text())["source"]["photo_id"] == "steel-kettle"


def test_dry_run_no_bank_photos(tmp_path, monkeypatch):
    qdirs, gem = dry_run(tmp_path, monkeypatch, "--no-bank-photos")
    q = yaml.safe_load((qdirs[0] / "question.yaml").read_text())
    assert "photo_id" not in q["source"] and gem.uploads == []


def test_convert_records_the_bank_photo_id(tmp_path):
    from test_generator import _photo, _photo_draft
    from schema import Draft
    p = dict(_photo(tmp_path), id="steel-kettle")
    q = convert.to_question(Draft.model_validate(_photo_draft()), "k", target=TARGET, case_study=None, model="m",
                            photo=p)
    assert q["source"]["photo_id"] == "steel-kettle"


def test_load_drive_exports_the_google_sheet(tmp_path, monkeypatch):
    import fetch_drive
    sheet = "application/vnd.google-apps.spreadsheet"
    tree = {"P": [{"id": "s1", "name": "catalogue", "mimeType": sheet},
                  {"id": "k1", "name": "kettle.jpg", "mimeType": "image/jpeg"},
                  {"id": "x1", "name": "notes.txt", "mimeType": "text/plain"}]}
    got = []

    def download(svc, fid, dest, export=None):
        got.append((fid, export))
        import openpyxl
        wb = openpyxl.Workbook()
        wb.active.append(["File", "Licence"])
        wb.active.append(["kettle.jpg", "CC0"])
        wb.save(dest)

    class FakeDrive:
        svc = None

        def folder(self, name):
            return "P" if name == "photos" else None
    monkeypatch.setattr(fetch_drive, "children", lambda svc, fid: tree[fid])
    monkeypatch.setattr(fetch_drive, "download", download)
    usable, problems = photos.load_drive(FakeDrive(), tmp_path)
    assert problems == [] and usable[0]["ref"] == "k1"
    assert got == [("s1", fetch_drive.EXPORTS[sheet][0])]
    tree["P"] = tree["P"][1:]
    assert photos.load_drive(FakeDrive(), tmp_path)[1][0].startswith("photos/ has no catalogue")


# ---------------------------------------------------------------- the website: photo_site.py and photo_review.py
def test_photo_site_builds_catalogue_and_previews(tmp_path):
    import photo_site
    d = bank_dir(tmp_path, [
        f"kettle.jpg,Steel Kettle,electric kettle,Steel body,A1.1,J. Smith,CC BY-SA 4.0,{WIKI},,",
        "chair.jpg,,stacking chair,,,,CC0,,,candidate",
        "drill.jpg,,cordless drill,,,,CC BY-NC 4.0,,,",
        "gone.jpg,,toaster,,,,CC0,,,retired"])
    src = tmp_path / "source" / "questions" / "q1"
    src.mkdir(parents=True)
    (src / "question.yaml").write_text("id: q1\nstatus: draft\nsource: {photo_id: steel-kettle}\n")
    cat, files = photos.local_files(d)
    out = tmp_path / "build"
    data = photo_site.build(photos.rows_from_file(cat), files, lambda ref, dest: dest.write_bytes(Path(ref).read_bytes()),
                            tmp_path / "source", out)
    got = {p["id"]: p for p in data["photos"]}
    assert got["steel-kettle"]["status"] == "approved" and got["steel-kettle"]["uses"] == 1
    assert got["steel-kettle"]["thumb"] == "photos/steel-kettle.jpg" and (out / "photos" / "steel-kettle.jpg").exists()
    assert got["chair"]["status"] == "candidate" and got["chair"]["problem"] is None
    assert "not allowed" in got["drill"]["problem"] and got["gone"]["status"] == "retired"
    assert "thumb" not in got["gone"]                           # its file isn't in the folder
    from PIL import Image
    assert max(Image.open(out / "photos" / "chair.jpg").size) <= photo_site.THUMB
    assert json.loads((out / "data" / "photos.json").read_text())["photos"][0]["id"] == "steel-kettle"


def test_encrypt_site_includes_the_photo_bank(tmp_path, monkeypatch):
    import encrypt_site
    build = tmp_path / "build"
    (build / "data").mkdir(parents=True)
    for f in encrypt_site.DATA_FILES:
        (build / "data" / f).write_text("[]" if f == "questions.json" else "{}")
    (build / "photos").mkdir()
    _jpeg(build / "photos" / "kettle.jpg")
    (build / "data" / "photos.json").write_text(json.dumps({"photos": [{"id": "kettle", "thumb": "photos/kettle.jpg"}]}))
    monkeypatch.setenv("SITE_PASSWORD", "pw-123456")
    monkeypatch.setattr(sys, "argv", ["encrypt_site.py", "--build", str(build), "--out", str(tmp_path / "public")])
    encrypt_site.main()
    lock = json.loads((tmp_path / "public" / "data" / "lock.json").read_text())
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM
    import base64
    key = encrypt_site.derive_key("pw-123456", base64.b64decode(lock["salt"]))
    blob = (tmp_path / "public" / "data" / "enc" / lock["index"]).read_bytes()
    index = json.loads(AESGCM(key).decrypt(blob[:12], blob[12:], None))
    assert {"photos.json", "photos/kettle.jpg"} <= set(index["files"])
    assert not list((tmp_path / "public").rglob("*.jpg"))


def test_photo_review_changes_cells():
    import datetime
    import photo_review
    table = [["File", "ID", "Licence", "Status"], ["kettle.jpg", "Steel Kettle", "CC0", ""],
             ["chair.jpg", "", "CC0", "candidate"], [], ["drill.jpg", "", "CC0"]]
    cells, missing = photo_review.changes(table, [
        {"id": "chair", "status": "approved", "reason": ""},
        {"id": "steel-kettle", "status": "retired", "reason": "  too  blurry "},
        {"id": "toaster", "status": "approved"}], "A. Teacher", datetime.date(2026, 12, 2))
    assert missing == ["toaster"]
    assert cells[(0, 4)] == "reviewed_by" and cells[(0, 5)] == "reviewed_on" and cells[(0, 6)] == "review_note"
    assert cells[(2, 3)] == "approved" and cells[(2, 4)] == "A. Teacher" and cells[(2, 5)] == "2026-12-02"
    assert cells[(1, 3)] == "retired" and cells[(1, 6)] == "too blurry"
    assert (0, 3) not in cells                                  # status already had a column
    assert photo_review.column_letter(0) == "A" and photo_review.column_letter(27) == "AB"


def test_photo_review_edits_a_csv_catalogue(tmp_path, monkeypatch):
    import photo_review
    d = bank_dir(tmp_path, ["kettle.jpg,,kettle,,,,CC0,,,candidate"])
    saved = {}

    class FakeDrive:
        def update(self, fid, data, mime):
            saved["data"], saved["mime"] = data, mime
    monkeypatch.setattr(photos, "find_drive", lambda drive: ({"id": "c1", "name": "catalogue.csv",
                                                              "mimeType": "text/csv"}, {}))
    monkeypatch.setattr(photos, "download_catalogue", lambda drive, cat, work: d / "catalogue.csv")
    missing = photo_review.apply(FakeDrive(), [{"id": "kettle", "status": "approved", "reason": ""},
                                               {"id": "kettle", "status": "bogus"}], "A. Teacher", tmp_path)
    assert missing == [] and saved["mime"] == "text/csv"
    rows = photos.rows_from_file(_write(tmp_path / "out.csv", saved["data"]))
    assert rows[0][1]["status"] == "approved" and rows[0][1]["reviewed_by"] == "A. Teacher"
    usable, _ = photos.entries(rows, {"kettle.jpg": "x"})
    assert [e["id"] for e in usable] == ["kettle"]


def _write(path, data):
    path.write_bytes(data)
    return path


def test_review_request_with_photos_reaches_photo_review(monkeypatch):
    import review_apply
    import request_crypto
    import time
    import photo_review
    got = {}
    monkeypatch.setenv("SITE_PASSWORD", "pw-123456")
    req = request_crypto.seal_request({"kind": "review", "sent": time.time() * 1000, "by": "A. Teacher", "items": [],
                                       "photos": [{"id": "kettle", "status": "approved"},
                                                  {"id": "Bad Id!", "status": "approved"}]},
                                      "pw-123456", b"0123456789abcdef", 100_000)
    import generator.drive as gd
    monkeypatch.setattr(gd, "Drive", lambda: object())
    monkeypatch.setattr(photo_review, "apply", lambda drive, ok, by, work: got.update(ok=ok, by=by) or [])
    monkeypatch.setattr(sys, "argv", ["review_apply.py", "--request", req])
    assert review_apply.main() == 0
    assert got["ok"] == [{"id": "kettle", "status": "approved", "reason": ""}] and got["by"] == "A. Teacher"


def test_site_request_for_any_bank_photo(tmp_path, monkeypatch):
    rows = [f"kettle.jpg,Steel Kettle,kettle,,C1.1,J. Smith,CC BY 4.0,{WIKI},,"]   # topics don't match the target
    qdirs, _ = dry_run(tmp_path, monkeypatch, "--bank-photo", "any", rows=rows)
    assert yaml.safe_load((qdirs[0] / "question.yaml").read_text())["source"]["photo_id"] == "steel-kettle"


def test_options_from_request_reads_bank_photo(tmp_path, monkeypatch):
    import argparse
    monkeypatch.setattr("request_crypto.open_request", lambda text, kind: {"kind": "generate", "bank_photo": "any",
                                                                          "case_study": "R1"})
    args = argparse.Namespace(request="x", photo=None)
    generate.options_from_request(args, tmp_path)
    assert args.bank_photo == "any" and args.case_study is None


def test_image_sources_for_the_site_filter():
    import build_bank
    fig = {"figure": "f.png", "caption": "Figure 1: x"}
    photo = {"figure": "photo.jpg", "caption": "Figure 1: x", "credit": "J. Smith, CC BY-SA 4.0, via Wikimedia Commons"}
    assert build_bank.image_sources({"stimulus": [{"text": "t"}]}) == ["none"]
    assert build_bank.image_sources({"figure_rights": "past-paper", "stimulus": [fig]}) == ["past-paper"]
    assert build_bank.image_sources({"source": {"photo": "ab"}, "stimulus": [dict(photo, credit="Photo: A. Teacher")]}) \
        == ["uploaded"]
    assert build_bank.image_sources({"source": {"photo": "ab", "photo_id": "k", "photo_site": "Wikimedia Commons"},
                                     "stimulus": [dict(photo, credit="J. Smith, CC0")]}) == ["wikimedia"]
    assert build_bank.image_sources({"stimulus": [photo]}) == ["wikimedia"]          # a hand-written credit
    assert build_bank.image_sources({"source": {"photo": "ab", "photo_id": "k", "photo_site": "Openverse"},
                                     "stimulus": [dict(photo, credit="X, CC0"), fig]}) == ["other"]
    challenge = {"type": "design-challenge", "stimulus": [fig],
                 "questions": [{"parts": []}, {"stimulus": [dict(photo)], "parts": []}]}
    assert build_bank.image_sources(challenge) == ["other", "wikimedia"]


def test_bank_photo_records_where_it_came_from(tmp_path, monkeypatch):
    qdirs, _ = dry_run(tmp_path, monkeypatch)
    assert yaml.safe_load((qdirs[0] / "question.yaml").read_text())["source"]["photo_site"] == "Wikimedia Commons"


# ---------------------------------------------------------------- collect_photos.py
def _commons_reply(pages):
    return json.dumps({"query": {"pages": {str(i): p for i, p in enumerate(pages)}}}).encode()


def _page(i, licence="CC BY-SA 4.0", artist="<a href='x'>J. Smith</a>", width=3000, mime="image/jpeg", extra=None):
    md = {"LicenseShortName": {"value": licence}, "Artist": {"value": artist},
          "ImageDescription": {"value": "<b>A kettle</b> on a table"}, **(extra or {})}
    return {"index": i, "title": f"File:K{i}.jpg", "imageinfo": [{
        "descriptionurl": f"https://commons.wikimedia.org/wiki/File:K{i}.jpg", "thumburl": f"https://upload/k{i}.jpg",
        "width": width, "mime": mime, "extmetadata": md}]}


def test_collect_search_keeps_only_allowed_photos(monkeypatch):
    import collect_photos
    pages = [_page(1), _page(2, licence="CC BY-NC 4.0"), _page(3, width=600), _page(4, mime="image/png"),
             _page(5, extra={"Restrictions": {"value": "personality"}}), _page(6, artist=""),
             _page(7, licence="CC0", artist=""), _page(8), _page(9)]
    monkeypatch.setattr(collect_photos, "fetch", lambda url, **kw: _commons_reply(pages))
    got, nxt = collect_photos.search("kettle", 3, {"https://commons.wikimedia.org/wiki/File:K8.jpg"}, 1000)
    assert [g["title"] for g in got] == ["File:K1.jpg", "File:K7.jpg", "File:K9.jpg"]
    assert nxt == 9                         # three found by the 9th result: the next run starts at the 10th
    got, nxt = collect_photos.search("kettle", 10, set(), 1000)
    assert len(got) == 4 and nxt is None    # all looked at, no "continue" in the reply: no more results
    assert got[0]["author"] == "J. Smith" and got[0]["licence"] == "CC BY-SA 4.0"
    assert got[0]["description"] == "A kettle on a table"


def test_collect_waits_when_wikimedia_says_so(monkeypatch):
    import collect_photos
    import urllib.error
    calls, waits = [], []

    class Resp:
        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def read(self):
            return b"ok"

    def urlopen(req, timeout=None):
        calls.append(req.get_header("User-agent"))
        if len(calls) < 3:
            raise urllib.error.HTTPError(req.full_url, 429, "slow down", {"Retry-After": "12"}, None)
        return Resp()
    monkeypatch.setattr(collect_photos.urllib.request, "urlopen", urlopen)
    assert collect_photos.fetch("https://x", pause=waits.append) == b"ok"
    assert waits == [15, 15] and "github.com" in calls[0]


def test_collect_chooses_the_least_collected_searches():
    import collect_photos
    s = [{"key": k} for k in ("a", "b", "c", "d")]
    rows = [(2, {"found_by": "a"}), (3, {"found_by": "a"}), (4, {"found_by": "c"})]
    assert [x["key"] for x in collect_photos.choose_searches(s, rows, 2)] == ["b", "d"]
    taken = {"kettle.jpg"}
    assert collect_photos.unique_name("kettle", taken) == "kettle-2.jpg" and "kettle-2.jpg" in taken


def test_collect_dry_run_writes_candidates(tmp_path, monkeypatch):
    import collect_photos
    from PIL import Image
    import io as _io
    buf = _io.BytesIO()
    Image.new("RGB", (3000, 2000), "red").save(buf, "JPEG")

    def fetch(url, **kw):
        return _commons_reply([_page(1), _page(2)]) if "api.php" in url else buf.getvalue()
    monkeypatch.setattr(collect_photos, "fetch", fetch)
    monkeypatch.setattr(collect_photos.time, "sleep", lambda s: None)
    monkeypatch.setattr(sys, "argv", ["collect_photos.py", "--dry-run", "--out", str(tmp_path), "--search", "electric kettle",
                                      "--topics", "A3.1", "--per-search", "2"])
    assert collect_photos.main() == 0
    rows = json.loads((tmp_path / "new_rows.json").read_text())
    assert [r["file"] for r in rows] == ["electric-kettle.jpg", "electric-kettle-2.jpg"]
    assert rows[0]["status"] == "candidate" and rows[0]["found_by"] == "electric-kettle" and rows[0]["topics"] == "A3.1"
    assert max(Image.open(tmp_path / "electric-kettle.jpg").size) == collect_photos.MAX_SIDE
    # the rows pass the catalogue's own checks once a member of staff approves them
    approved = [(i + 2, {k: str(v) for k, v in dict(r, status="approved").items()}) for i, r in enumerate(rows)]
    usable, problems = photos.entries(approved, {r["file"]: "x" for r in rows})
    assert problems == [] and len(usable) == 2


def test_new_catalogue_rows_extend_the_headings():
    import photo_review
    table = [["File", "Licence", "Status"], ["a.jpg", "CC0", "approved"]]
    heads, rows = photo_review.new_cells(table, [{"file": "b.jpg", "licence": "CC0", "status": "candidate",
                                                  "found_by": "kettle"}])
    assert heads == ["File", "Licence", "Status", "found_by"] and rows == [["b.jpg", "CC0", "candidate", "kettle"]]


def test_generator_yaml_searches_are_well_formed():
    cfg = yaml.safe_load((ROOT / "generator.yaml").read_text())["photo_collect"]
    assert len(cfg["searches"]) >= 20
    for s in cfg["searches"]:
        assert s["search"] and s["product"] and photos.parse_topics(s["topics"])


def test_collect_reads_a_website_request(tmp_path, monkeypatch):
    import collect_photos
    import request_crypto
    import time
    from PIL import Image
    import io as _io
    buf = _io.BytesIO()
    Image.new("RGB", (2000, 1500), "blue").save(buf, "JPEG")
    monkeypatch.setattr(collect_photos, "fetch",
                        lambda url, **kw: _commons_reply([_page(1), _page(2)]) if "api.php" in url else buf.getvalue())
    monkeypatch.setattr(collect_photos.time, "sleep", lambda s: None)
    monkeypatch.setenv("SITE_PASSWORD", "pw-123456")
    req = request_crypto.seal_request({"kind": "collect", "sent": time.time() * 1000, "search": "solar lantern",
                                       "product": "solar camping lantern", "topics": "A3.4", "per_search": "1"},
                                      "pw-123456", b"0123456789abcdef", 100_000)
    monkeypatch.setattr(sys, "argv", ["collect_photos.py", "--dry-run", "--out", str(tmp_path), "--request", req])
    assert collect_photos.main() == 0
    rows = json.loads((tmp_path / "new_rows.json").read_text())
    assert [r["product"] for r in rows] == ["solar camping lantern"] and rows[0]["topics"] == "A3.4"
    bad = request_crypto.seal_request({"kind": "generate", "sent": time.time() * 1000}, "pw-123456",
                                      b"0123456789abcdef", 100_000)
    monkeypatch.setattr(sys, "argv", ["collect_photos.py", "--dry-run", "--out", str(tmp_path), "--request", bad])
    assert collect_photos.main() == 1


def test_site_settings_carry_photo_collect_defaults():
    import encrypt_site
    pc = encrypt_site.site_settings()["photo_collect"]
    assert pc["searches_per_run"] >= 1 and pc["per_search"] >= 1 and pc["searches"] >= 20



# ---------------------------------------------------------------- nightly collecting (review queue kept topped up)
def test_collect_search_carries_on_where_it_left_off(monkeypatch):
    import collect_photos
    asked = []

    def fetch(url, **kw):
        import urllib.parse
        q = dict(urllib.parse.parse_qsl(urllib.parse.urlparse(url).query))
        off = int(q["gsroffset"])
        asked.append(off)
        pages = [_page(off + i, licence="CC BY-NC 4.0") for i in range(1, 21)] if off == 0 else \
            [_page(off + 1), _page(off + 2), _page(off + 3)]
        reply = {"query": {"pages": {str(p["index"]): p for p in pages}}}
        if off == 0:
            reply["continue"] = {"gsroffset": 20}
        return json.dumps(reply).encode()
    monkeypatch.setattr(collect_photos, "fetch", fetch)
    got, nxt = collect_photos.search("kettle", 2, set(), 1000)
    assert asked == [0, 20] and len(got) == 2 and nxt == 22     # 20 refused + 2 taken; the 3rd is left for next time
    got, nxt = collect_photos.search("kettle", 2, set(), 1000, offset=nxt)
    assert [g["title"] for g in got] == ["File:K23.jpg", "File:K24.jpg"] and nxt == 24
    got, nxt = collect_photos.search("kettle", 5, set(), 1000, offset=nxt)
    assert [g["title"] for g in got] == ["File:K25.jpg", "File:K26.jpg", "File:K27.jpg"] and nxt is None


def test_choose_searches_counts_hand_added_photos_and_skips_finished():
    import collect_photos
    s = [{"key": k} for k in ("drill", "kettle", "lamp", "mouse")]
    rows = [(2, {"id": "drill", "status": "approved"}), (3, {"found_by": "kettle", "id": "kettle-2"}),
            (4, {"found_by": "kettle", "status": "rejected"})]
    state = {"lamp": {"done": True}, "mouse": {"last": "2026-12-01"}}
    assert [x["key"] for x in collect_photos.choose_searches(s, rows, 3, state)] == ["mouse", "drill", "kettle"]
    state["mouse"]["last"] = "2026-12-02"
    rows.append((5, {"found_by": "mouse"}))
    assert [x["key"] for x in collect_photos.choose_searches(s, rows, 2, state)] == ["drill", "mouse"]


def _nightly(tmp_path, monkeypatch, waiting_now, cap, nightly):
    import collect_photos
    from PIL import Image
    import io as _io
    buf = _io.BytesIO()
    Image.new("RGB", (2000, 1500), "green").save(buf, "JPEG")
    calls = []

    def fetch(url, **kw):
        if "api.php" not in url:
            return buf.getvalue()
        calls.append(url)
        n = len(calls) * 10
        return _commons_reply([_page(n + i) for i in range(1, 6)])
    monkeypatch.setattr(collect_photos, "fetch", fetch)
    monkeypatch.setattr(collect_photos.time, "sleep", lambda s: None)
    real = yaml.safe_load((ROOT / "generator.yaml").read_text())
    real["photo_collect"].update(max_waiting=cap, nightly=nightly)
    monkeypatch.setattr(collect_photos.yaml, "safe_load", lambda text: real)
    out = tmp_path / "out"
    out.mkdir()
    cat = tmp_path / "catalogue.csv"
    cat.write_text("file,status,found_by\n" + "".join(f"w{i}.jpg,candidate,x\n" for i in range(waiting_now)))
    monkeypatch.setattr(sys, "argv", ["collect_photos.py", "--dry-run", "--out", str(out), "--scheduled",
                                      "--catalogue", str(cat)])
    assert collect_photos.main() == 0
    new = json.loads((out / "new_rows.json").read_text()) if (out / "new_rows.json").exists() else []
    return new, calls, out


def test_nightly_stops_when_the_queue_is_full(tmp_path, monkeypatch):
    new, calls, _ = _nightly(tmp_path, monkeypatch, waiting_now=200, cap=200,
                             nightly={"searches": 8, "per_search": 3, "max_minutes": 40})
    assert new == [] and calls == []                 # didn't even ask Wikimedia


def test_nightly_tops_up_to_the_limit_and_remembers_where_it_got_to(tmp_path, monkeypatch):
    new, calls, out = _nightly(tmp_path, monkeypatch, waiting_now=195, cap=200,
                               nightly={"searches": 8, "per_search": 3, "max_minutes": 40})
    assert len(new) == 5 and len(calls) == 2         # 3 from the first search, 2 from the second, then full
    assert all(r["status"] == "candidate" for r in new)
    state = json.loads((out / "photo_collect_state.json").read_text())
    first, second = new[0]["found_by"], new[-1]["found_by"]
    assert state[first]["offset"] == 3 and state[second]["offset"] == 2 and state[first]["last"]


def test_nightly_takes_its_settings_from_generator_yaml(tmp_path, monkeypatch):
    new, calls, _ = _nightly(tmp_path, monkeypatch, waiting_now=0, cap=200,
                             nightly={"searches": 2, "per_search": 1, "max_minutes": 40})
    assert len(new) == 2 and len(calls) == 2


def test_waiting_counts_candidates_only():
    import collect_photos
    rows = [(2, {"status": "candidate"}), (3, {"status": "Candidate "}), (4, {"status": "approved"}), (5, {})]
    assert collect_photos.waiting(rows) == 2


def test_product_list_is_long_and_keeps_the_existing_keys():
    cfg = yaml.safe_load((ROOT / "generator.yaml").read_text())["photo_collect"]
    keys = [s["key"] for s in cfg["searches"]]
    assert len(keys) >= 150 and len(keys) == len(set(keys))
    for k in ("cordless-drill", "desk-lamp", "modular-phone", "bike-lock"):    # photos already in the bank
        assert k in keys
    assert cfg["max_waiting"] == 200 and cfg["nightly"]["searches"] >= 1


# ---------------------------------------------------------------- collecting filters (after the first nightly test)
def test_blocked_words_keep_unsuitable_photos_out(monkeypatch):
    import collect_photos
    cfg = yaml.safe_load((ROOT / "generator.yaml").read_text())["photo_collect"]
    blocked = collect_photos.blocked_pattern(cfg["blocked_words"])
    pages = [_page(1, extra={"ImageDescription": {"value": "Part of Epstein Files released by the DOJ"}}),
             _page(2, artist="Federal Bureau of Investigation"),
             _page(3, extra={"Categories": {"value": "Crime scene photographs|Offices"}}),
             _page(4, extra={"ImageDescription": {"value": "An ergonomic office chair with mesh back"}}),
             _page(5, extra={"ImageDescription": {"value": "A helmet that protects against head injury"}})]
    monkeypatch.setattr(collect_photos, "fetch", lambda url, **kw: _commons_reply(pages))
    got, _ = collect_photos.search("office chair", 5, set(), 1000, blocked=blocked)
    assert [g["title"] for g in got] == ["File:K4.jpg", "File:K5.jpg"]
    assert collect_photos.blocked_pattern([]) is None
    assert not blocked.search("glue gun and smoke alarm")          # whole words only


def test_copies_of_a_photo_already_held_are_skipped(monkeypatch):
    import collect_photos
    held = "https://commons.wikimedia.org/wiki/File:Wireless_Ergonomic_Keyboard_(2173702909).jpg"
    titles = {collect_photos.title_key(held)}
    pages = [_page(1), _page(2)]
    pages[0]["title"] = "File:Wireless_Ergonomic_Keyboard_(2173702909)_(cropped).jpg"
    pages[1]["title"] = "File:Another keyboard.jpg"
    dup = dict(_page(3), title="File:Another_keyboard_(cropped).jpg")      # a copy of one taken in this run
    monkeypatch.setattr(collect_photos, "fetch", lambda url, **kw: _commons_reply(pages + [dup]))
    got, _ = collect_photos.search("keyboard", 5, set(), 1000, titles=titles)
    assert [g["title"] for g in got] == ["File:Another keyboard.jpg"]
    assert collect_photos.title_key("File:Mouse_(1)_(cropped).JPG") == collect_photos.title_key(
        "https://commons.wikimedia.org/wiki/File:Mouse_%281%29.jpg") == "mouse (1)"


def test_licence_wording_is_left_out_of_the_product_note():
    import collect_photos
    assert collect_photos.product_note("I hereby affirm that I am the creator... CC0 1.0 Universal") == ""
    assert collect_photos.product_note("Own work") == ""
    assert collect_photos.product_note("A white Monobloc chair in a garden.") == "A white Monobloc chair in a garden."


def test_new_search_words_start_a_search_again(tmp_path, monkeypatch):
    import collect_photos
    from PIL import Image
    import io as _io
    import urllib.parse
    buf = _io.BytesIO()
    Image.new("RGB", (2000, 1500), "blue").save(buf, "JPEG")
    offsets = []

    def fetch(url, **kw):
        if "api.php" not in url:
            return buf.getvalue()
        offsets.append(int(dict(urllib.parse.parse_qsl(urllib.parse.urlparse(url).query))["gsroffset"]))
        return _commons_reply([_page(1)])
    monkeypatch.setattr(collect_photos, "fetch", fetch)
    monkeypatch.setattr(collect_photos.time, "sleep", lambda s: None)
    out = tmp_path / "out"
    out.mkdir()
    (out / "photo_collect_state.json").write_text(json.dumps(
        {"hand-crank-radio": {"done": True, "search": "Freeplay wind-up radio"}}))
    monkeypatch.setattr(sys, "argv", ["collect_photos.py", "--dry-run", "--out", str(out), "--search", "hand crank radio",
                                      "--per-search", "1"])
    assert collect_photos.main() == 0
    state = json.loads((out / "photo_collect_state.json").read_text())
    assert offsets == [0] and state["hand-crank-radio"]["search"] == "hand crank radio"
