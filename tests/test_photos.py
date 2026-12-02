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
