"""Tests for the Gemini question generator and the website review/request code. Run: python -m pytest tests"""
import base64
import copy
import datetime
import json
import os
import sys
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
sys.path.insert(0, str(ROOT / "scripts" / "generator"))

import convert  # noqa: E402
import coverage  # noqa: E402
import extra_checks  # noqa: E402
import generate  # noqa: E402
import request_crypto  # noqa: E402
import review_apply  # noqa: E402
from schema import Draft  # noqa: E402

CFG = yaml.safe_load((ROOT / "generator.yaml").read_text())
SYL = {sid: {"id": sid, "level": "SL", "topic": sid.rsplit(".", 1)[0], "topic_title": "T", "text": "t",
             "term_index": 0} for sid in ["A1.1.3", "A1.1.4", "B1.1.5", "A2.1.1", "C1.2.3"]}
SYL["A3.2.1"] = dict(SYL["A1.1.3"], id="A3.2.1", level="HL", topic="A3.2")
CTS = {"State": {"marks": [1]}, "Outline": {"marks": [2]}, "Explain": {"marks": [3, 4]},
       "Evaluate": {"marks": [4]}, "Discuss": {"marks": [4]}}
TARGET = {"marks": 6, "difficulty": 2, "statements": ["A1.1.3", "A1.1.4"], "topics": ["A1.1"]}


def cov(**kw):
    c = coverage.coverage([], SYL)
    c.update(kw)
    return c


def good():
    return Draft.model_validate(json.loads((ROOT / "tests" / "fixtures" / "good_draft.json").read_text()))


def question(draft=None, qid="folding-camping-stool"):
    return convert.to_question(draft or good(), qid, target=TARGET, case_study=None, model="test-model")


def errors_for(q):
    return generate.validate(q, SYL, CTS, cov(), CFG)


def test_good_draft_passes_and_round_trips():
    q = question()
    assert errors_for(q) == []
    assert yaml.safe_load(convert.to_yaml(q)) == q
    assert q["status"] == "draft" and q["source"]["generated_by"] == "gemini"
    assert "&amp;" in q["stimulus"][0]["text"]            # bare & was escaped
    assert sum(q["stimulus"][1]["table"]["widths_mm"]) <= 161


@pytest.mark.parametrize("change, message", [
    (lambda d: d["parts"][2].update(command_term="Discuss", question="Discuss why prototype B is best, using Table 1."),
     "Discuss"),
    (lambda d: d["parts"][1].update(question="Outline one benefit of using a gearbox in the stool."), "HL-only"),
    (lambda d: d["parts"][2].update(marks=2), "mark pattern"),
    (lambda d: d["parts"][0].update(answers=["Anthropometric data"]), "more marking points"),
    (lambda d: d["stimulus"].insert(2, {"kind": "table", "table_caption": "Table 2: Prices",
                                        "table_rows": [["A", "B"], ["1", "2"]]}), "Table 2 is not referred"),
    (lambda d: d["parts"][0].update(syllabus=["A3.2.1"]), "HL only"),
    (lambda d: d["stimulus"].pop(3), "Data written for this practice paper"),
    (lambda d: d["stimulus"][0].update(text="Too short."), "words"),
])
def test_bad_drafts_are_caught(change, message):
    d = json.loads((ROOT / "tests" / "fixtures" / "good_draft.json").read_text())
    change(d)
    errs = errors_for(question(Draft.model_validate(d)))
    assert any(message in e for e in errs), errs


def test_difficulty_3_needs_data_part():
    d = json.loads((ROOT / "tests" / "fixtures" / "good_draft.json").read_text())
    d["difficulty"] = 3
    d["parts"][2]["question"] = "Explain why prototype B is the most appropriate design (Table 1 may help)."
    q = question(Draft.model_validate(d))
    q["parts"][2]["question"] = "Explain why prototype B is the most appropriate design."
    assert any("difficulty 3" in e for e in extra_checks.check(q))


def test_clean_markup():
    assert convert.clean("a & b <b>x</b> <sup>2</sup> <script>") == \
        "a &amp; b <b>x</b> <super>2</super> &lt;script&gt;"


def test_choose_target_and_case_study():
    c = cov()
    t = coverage.choose_target(c, SYL, CFG, marks=10, difficulty=3)
    assert t["marks"] == 10 and all(SYL[s]["level"] == "SL" for s in t["statements"])
    cat = [{"reference": "R1", "suits_topics": ["C1.2"]}, {"reference": "R2", "suits_topics": ["A1.1"]}]
    assert coverage.choose_case_study(cat, TARGET, c, 2)["reference"] == "R2"
    c["refs"]["R2"] = 2
    assert coverage.choose_case_study(cat, TARGET, c, 2)["reference"] == "R1"
    c["refs"]["R1"] = 2
    assert coverage.choose_case_study(cat, TARGET, c, 2) is None
    with pytest.raises(ValueError):
        coverage.choose_target(c, SYL, CFG, statements=["A3.2.1"], level="SL")


class FakeGemini:
    """Replays canned replies, so the write/repair/review loop can be tested without the API."""
    model = "fake"

    def __init__(self, replies):
        self.replies, self.calls = list(replies), 0

    def ask(self, contents, schema, temperature=None, **kw):
        self.calls += 1
        r = self.replies.pop(0)
        return schema.model_validate(r)


def run_fake(replies):
    gem = FakeGemini(replies)
    log = {"steps": []}
    q, result = generate.write_one(gem, TARGET, None, [], cov(), SYL, CTS, CFG, "", [], log)
    return q, result, gem


def test_loop_repairs_then_passes_review():
    good_d = json.loads((ROOT / "tests" / "fixtures" / "good_draft.json").read_text())
    bad = copy.deepcopy(good_d)
    bad["parts"][2]["marks"] = 2
    q, result, gem = run_fake([bad, good_d, {"passed": True, "problems": [], "fixes": []}])
    assert result == "passed" and q and gem.calls == 3


def test_loop_gives_up_after_repairs():
    bad = json.loads((ROOT / "tests" / "fixtures" / "good_draft.json").read_text())
    bad["parts"][2]["marks"] = 2
    q, result, gem = run_fake([bad] * (CFG["repair_attempts"] + 1))
    assert q is None and result == "failed the checks" and gem.calls == CFG["repair_attempts"] + 1


def test_loop_rejected_twice_by_reviewer():
    good_d = json.loads((ROOT / "tests" / "fixtures" / "good_draft.json").read_text())
    no = {"passed": False, "problems": ["too easy"], "fixes": ["add a judgement"]}
    q, result, _ = run_fake([good_d, no, good_d, no])
    assert q is None and result == "failed review"


# ---------------------------------------------------------------- website requests and reviews
SAMPLE = """id: x
title: X  # a comment
status: draft
parts:
- label: a
  question: >-
    State something.
"""


def test_review_apply_changes_only_status():
    out = review_apply.apply(SAMPLE, "rejected", "Alex", "Too easy", when=datetime.date(2026, 11, 25))
    assert "title: X  # a comment" in out and "status: rejected" in out
    d = yaml.safe_load(out)
    assert d["review_history"] == [{"date": "2026-11-25", "by": "Alex", "status": "rejected", "reason": "Too easy"}]
    out2 = review_apply.apply(out, "reviewed", "Sam")
    d2 = yaml.safe_load(out2)
    assert d2["status"] == "reviewed" and len(d2["review_history"]) == 2
    assert out2.count("review_history:") == 1
    with pytest.raises(ValueError):
        review_apply.apply(SAMPLE, "deleted", "Alex")


def test_request_round_trip_and_tamper():
    import time
    salt = os.urandom(16)
    req = {"kind": "review", "sent": time.time() * 1000, "by": "Alex", "items": []}
    text = request_crypto.seal_request(req, "pw-123456", salt, 100_000)
    assert request_crypto.open_request(text, "review", "pw-123456")["by"] == "Alex"
    for bad_pw, kind in (("wrong-pass", "review"), ("pw-123456", "generate")):
        with pytest.raises(request_crypto.BadRequest):
            request_crypto.open_request(text, kind, bad_pw)
    env = json.loads(base64.b64decode(text))
    blob = bytearray(base64.b64decode(env["data"]))
    blob[-1] ^= 1
    env["data"] = base64.b64encode(bytes(blob)).decode()
    with pytest.raises(request_crypto.BadRequest):
        request_crypto.open_request(base64.b64encode(json.dumps(env).encode()).decode(), "review", "pw-123456")
    old = request_crypto.seal_request(dict(req, sent=0), "pw-123456", salt, 100_000)
    with pytest.raises(request_crypto.BadRequest):
        request_crypto.open_request(old, "review", "pw-123456")


# ---------------------------------------------------------------- Drive sign-in
def test_drive_signs_in_as_person_when_oauth_secret_set(monkeypatch):
    import fetch_drive
    monkeypatch.setenv("DRIVE_FOLDER_ID", "folder123")
    monkeypatch.setenv("GDRIVE_OAUTH_JSON", json.dumps({"client_id": "id", "client_secret": "s", "refresh_token": "r"}))
    monkeypatch.delenv("GDRIVE_SERVICE_ACCOUNT_JSON", raising=False)
    svc, folder, who = fetch_drive.service()
    assert folder == "folder123" and who == "your Google account"
    creds = svc._http.credentials
    assert creds.refresh_token == "r" and creds.client_id == "id"


def test_drive_oauth_secret_must_be_complete(monkeypatch):
    import fetch_drive
    monkeypatch.setenv("DRIVE_FOLDER_ID", "folder123")
    monkeypatch.setenv("GDRIVE_OAUTH_JSON", json.dumps({"client_id": "id"}))
    with pytest.raises(SystemExit):
        fetch_drive.service()


def test_catalogue_topic_ids_accepts_names_and_ids():
    import catalogue
    assert catalogue.topic_ids(["A1.1", "B2.1 The design process", "Inclusive design", "Ergonomics (A1.1)",
                                "A3.2", "Production systems", "nonsense"]) == ["A1.1", "B2.1", "C1.2", "A3.2", "B4.1"]


def test_out_of_credit_is_recognised():
    import gemini

    class FakeError(Exception):
        code = 402
    assert gemini.out_of_credit(FakeError("Your prepayment credits are depleted."))
    assert not gemini.out_of_credit(ValueError("404 model not found"))


class CreditGoneGemini(FakeGemini):
    def ask(self, contents, schema, temperature=None, **kw):
        import gemini
        raise gemini.QuotaError(gemini.CREDIT_MSG)


def test_loop_passes_credit_error_up():
    import gemini
    with pytest.raises(gemini.QuotaError):
        generate.write_one(CreditGoneGemini([]), TARGET, None, [], cov(), SYL, CTS, CFG, "", [], {"steps": []})


def test_specimen_attached_to_first_writer_call_only():
    good_d = json.loads((ROOT / "tests" / "fixtures" / "good_draft.json").read_text())
    bad = copy.deepcopy(good_d)
    bad["parts"][2]["marks"] = 2
    no = {"passed": False, "problems": ["too easy"], "fixes": ["add a judgement"]}
    yes = {"passed": True, "problems": [], "fixes": []}

    class Recording(FakeGemini):
        def ask(self, contents, schema, temperature=None, **kw):
            self.seen = getattr(self, "seen", []) + [contents]
            return super().ask(contents, schema, temperature, **kw)

    gem = Recording([bad, good_d, no, good_d, yes])   # writer, repair, review, revision, review
    q, result = generate.write_one(gem, TARGET, None, [], cov(), SYL, CTS, CFG, "", ["SPECIMEN"], {"steps": []})
    assert result == "passed"
    with_specimen = ["SPECIMEN" in c for c in gem.seen]
    assert with_specimen == [True, False, False, False, False]


# ---------------------------------------------------------------- backup Gemini key
class _APIError(Exception):
    def __init__(self, code, msg):
        super().__init__(msg)
        self.code = code


def _fake_gemini(monkeypatch, behaviour):
    """A Gemini object whose client for each key follows behaviour[key]: 'ok' or 'credit'."""
    import types as pytypes
    import gemini
    from google.genai import errors

    class FakeClient:
        def __init__(self, key):
            self.key = key
            self.files = pytypes.SimpleNamespace(upload=self.upload)
            self.models = pytypes.SimpleNamespace(generate_content=self.generate)
            self.uploaded = []

        def upload(self, file, config):
            if behaviour[self.key] == "credit":
                raise _APIError(402, "Your prepayment credits are depleted.")
            self.uploaded.append(file)
            return f"{self.key}:{file}"

        def generate(self, model, contents, config):
            if behaviour[self.key] == "credit":
                raise errors.APIError(402, {"error": {"code": 402, "message": "Your prepayment credits are depleted.",
                                                      "status": "RESOURCE_EXHAUSTED"}})
            assert all(not str(c).startswith("main:") for c in contents if ":" in str(c) and "/" in str(c))
            usage = pytypes.SimpleNamespace(total_token_count=30, prompt_token_count=20, candidates_token_count=6,
                                            thoughts_token_count=4)
            return pytypes.SimpleNamespace(parsed={"passed": True, "problems": [], "fixes": []},
                                           usage_metadata=usage, contents=contents)

    monkeypatch.setenv("GEMINI_API_KEY", "main")
    monkeypatch.setenv("GEMINI_API_KEY2", "backup")
    monkeypatch.setattr(gemini.Gemini, "_make_client", lambda self, key: FakeClient(key))
    return gemini.Gemini("test-model")


def test_backup_key_used_when_main_key_out_of_credit(monkeypatch, tmp_path):
    from schema import Review
    gem = _fake_gemini(monkeypatch, {"main": "credit", "backup": "ok"})
    pdf = tmp_path / "s.pdf"
    pdf.write_bytes(b"%PDF")
    item = gem.upload(pdf)                       # main key refuses the upload -> switches to backup
    assert gem.key_name == "GEMINI_API_KEY2"
    result = gem.ask(["hello", item], Review)
    assert result == {"passed": True, "problems": [], "fixes": []}
    assert gem.input_tokens == 20 and gem.output_tokens == 10


def test_switches_key_mid_run_and_reuploads(monkeypatch, tmp_path):
    from schema import Review
    behaviour = {"main": "ok", "backup": "ok"}
    gem = _fake_gemini(monkeypatch, behaviour)
    pdf = tmp_path / "s.pdf"
    pdf.write_bytes(b"%PDF")
    item = gem.upload(pdf)
    assert gem.key_name == "GEMINI_API_KEY"
    behaviour["main"] = "credit"                 # credit runs out part-way through
    gem.ask(["hello", item], Review)
    assert gem.key_name == "GEMINI_API_KEY2" and gem.client.uploaded == [str(pdf)]


def test_quota_error_when_every_key_is_out_of_credit(monkeypatch):
    import gemini
    from schema import Review
    gem = _fake_gemini(monkeypatch, {"main": "credit", "backup": "credit"})
    with pytest.raises(gemini.QuotaError, match="every key"):
        gem.ask(["hello"], Review)


def test_backup_key_uses_backup_model_and_free_price(monkeypatch):
    from schema import Review
    import gemini
    monkeypatch.setenv("GEMINI_API_KEY", "main")
    monkeypatch.setenv("GEMINI_API_KEY2", "backup")
    gem = _fake_gemini(monkeypatch, {"main": "credit", "backup": "ok"})
    gem = gemini.Gemini("pro-model", backup_model="flash-model")
    assert gem.model == "pro-model"
    gem.ask(["hello"], Review)
    assert gem.model == "flash-model" and gem.key_name == "GEMINI_API_KEY2"
    assert gem.cost([{"input": 2, "output": 12}, {"input": 0, "output": 0}]) == 0


def test_busy_model_falls_back(monkeypatch):
    """Two 503 'high demand' replies on the backup key's model -> switch to its busy fallback and succeed."""
    import types as pytypes
    import gemini
    from google.genai import errors
    from schema import Review
    monkeypatch.setattr(gemini.time, "sleep", lambda s: None)
    calls = []

    class BusyClient:
        def __init__(self, key):
            self.models = pytypes.SimpleNamespace(generate_content=self.generate)
            self.files = pytypes.SimpleNamespace(upload=lambda **k: None)

        def generate(self, model, contents, config):
            calls.append(model)
            if model == "busy-flash":
                raise errors.ServerError(503, {"error": {"code": 503, "message": "high demand",
                                                         "status": "UNAVAILABLE"}})
            usage = pytypes.SimpleNamespace(total_token_count=1, prompt_token_count=1, candidates_token_count=0,
                                            thoughts_token_count=0)
            return pytypes.SimpleNamespace(parsed={"passed": True, "problems": [], "fixes": []},
                                           usage_metadata=usage)

    monkeypatch.setenv("GEMINI_API_KEY", "main")
    monkeypatch.delenv("GEMINI_API_KEY2", raising=False)
    monkeypatch.setattr(gemini.Gemini, "_make_client", lambda self, key: BusyClient(key))
    gem = gemini.Gemini("busy-flash", busy_fallback="older-flash")
    assert gem.ask(["hello"], Review)["passed"]
    assert calls == ["busy-flash", "busy-flash", "older-flash"] and gem.model == "older-flash"


# ---------------------------------------------------------------- call limit and reserve for the review
class CappedGemini(FakeGemini):
    """FakeGemini with a call cap, like the real wrapper's has_budget()."""

    def __init__(self, replies, max_calls):
        super().__init__(replies)
        self.max_calls = max_calls

    def has_budget(self, needed=1):
        return self.calls + needed <= self.max_calls


def test_repairs_stop_early_to_keep_a_call_for_the_review():
    good_d = json.loads((ROOT / "tests" / "fixtures" / "good_draft.json").read_text())
    bad = copy.deepcopy(good_d)
    bad["parts"][2]["marks"] = 2
    gem = CappedGemini([bad, bad, good_d, {"passed": True, "problems": [], "fixes": []}], max_calls=3)
    log = {"steps": []}
    q, result = generate.write_one(gem, TARGET, None, [], cov(), SYL, CTS, CFG, "", [], log)
    # Old behaviour: a third call repaired it, then the review hit the cap and the good draft was lost.
    assert q is None and result == "failed the checks" and gem.calls == 2
    assert any(s["step"] == "budget" for s in log["steps"])


def test_draft_that_passes_always_gets_its_review():
    good_d = json.loads((ROOT / "tests" / "fixtures" / "good_draft.json").read_text())
    bad = copy.deepcopy(good_d)
    bad["parts"][2]["marks"] = 2
    gem = CappedGemini([bad, good_d, {"passed": True, "problems": [], "fixes": []}], max_calls=3)
    q, result = generate.write_one(gem, TARGET, None, [], cov(), SYL, CTS, CFG, "", [], {"steps": []})
    assert result == "passed" and q and gem.calls == 3


def test_refusals_and_retries_do_not_count_towards_the_cap(monkeypatch):
    """A 402 on the main key and two 503s on the backup model are requests, not answered calls."""
    import types as pytypes
    import gemini
    from google.genai import errors
    from schema import Review
    monkeypatch.setattr(gemini.time, "sleep", lambda s: None)
    sent = []

    class Client:
        def __init__(self, key):
            self.key = key
            self.models = pytypes.SimpleNamespace(generate_content=self.generate)
            self.files = pytypes.SimpleNamespace(upload=lambda **k: None)

        def generate(self, model, contents, config):
            sent.append((self.key, model))
            if self.key == "main":
                raise errors.APIError(402, {"error": {"code": 402, "message": "Your prepayment credits are depleted.",
                                                      "status": "RESOURCE_EXHAUSTED"}})
            if model == "busy-flash":
                raise errors.ServerError(503, {"error": {"code": 503, "message": "high demand",
                                                         "status": "UNAVAILABLE"}})
            usage = pytypes.SimpleNamespace(total_token_count=1, prompt_token_count=1, candidates_token_count=0,
                                            thoughts_token_count=0)
            return pytypes.SimpleNamespace(parsed={"passed": True, "problems": [], "fixes": []},
                                           usage_metadata=usage)

    monkeypatch.setenv("GEMINI_API_KEY", "main")
    monkeypatch.setenv("GEMINI_API_KEY2", "backup")
    monkeypatch.setattr(gemini.Gemini, "_make_client", lambda self, key: Client(key))
    gem = gemini.Gemini("pro", max_calls=1, backup_model="busy-flash", backup_busy_fallback="older-flash")
    assert gem.ask(["hello"], Review)["passed"]
    assert len(sent) == 4 and gem.attempts == 4 and gem.calls == 1
    assert not gem.has_budget(1)
    with pytest.raises(gemini.QuotaError, match="limit of 1"):
        gem.ask(["again"], Review)


def test_writer_prompt_states_the_checker_limits():
    t10 = dict(TARGET, marks=10)
    text = generate.writer_prompt(t10, None, [], cov(), SYL, "")
    lo, hi = extra_checks.WORDS[10]
    assert f"between {lo} and {hi} words" in text
    assert "never" in text and '"Calculate"' in text
    assert "[4] needs 5 or more" in text


# ---------------------------------------------------------------- product photo and command terms
def _jpeg(path, size=(400, 300)):
    from PIL import Image
    Image.new("RGB", size, (200, 120, 40)).save(path, "JPEG")
    return path


def _photo(tmp_path):
    import hashlib
    path = _jpeg(tmp_path / "photo.jpg")
    return {"path": path, "upload": "PHOTO", "sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
            "note": "A camping stool made by the students", "credit": "Photo: A. Teacher"}


def _photo_draft():
    d = json.loads((ROOT / "tests" / "fixtures" / "good_draft.json").read_text())
    d["figure_caption"] = "The folding stool in use"
    d["parts"][1]["question"] = "Outline one benefit of testing the stool shown in Figure 1 with users at a campsite."
    return d


def test_photo_round_trip_and_swap_refused():
    import hashlib
    import time
    salt = os.urandom(16)
    data = b"\xff\xd8 not really a jpeg"
    req = {"kind": "generate", "sent": time.time() * 1000, "photo": {"sha256": hashlib.sha256(data).hexdigest()}}
    text = request_crypto.seal_request(req, "pw-123456", salt, 100_000)
    photo = request_crypto.seal_photo(data, "pw-123456", salt, 100_000)
    opened = request_crypto.open_request(text, "generate", "pw-123456")
    assert request_crypto.open_photo(photo, text, opened["photo"]["sha256"], "pw-123456") == data
    other = request_crypto.seal_photo(b"another photo", "pw-123456", salt, 100_000)
    with pytest.raises(request_crypto.BadRequest):
        request_crypto.open_photo(other, text, opened["photo"]["sha256"], "pw-123456")
    with pytest.raises(request_crypto.BadRequest):
        request_crypto.open_photo(photo, text, opened["photo"]["sha256"], "wrong-pass")


def test_photo_becomes_figure_1(tmp_path):
    photo = _photo(tmp_path)
    q = convert.to_question(Draft.model_validate(_photo_draft()), "stool", target=TARGET, case_study=None,
                            model="m", photo=photo)
    assert [list(b)[0] for b in q["stimulus"]][:2] == ["text", "figure"]
    fig = q["stimulus"][1]
    assert fig["figure"] == "photo.jpg" and fig["caption"] == "Figure 1: The folding stool in use"
    assert fig["credit"] == "Photo: A. Teacher" and q["source"]["photo"] == photo["sha256"][:16]
    assert convert.photo_caption("Figure 1 - a drill") == "Figure 1: A drill"
    assert convert.photo_caption(None) == "Figure 1: The product"
    assert generate.validate(q, SYL, CTS, cov(), CFG, {"photo.jpg": photo["path"]}) == []
    assert "figure file photo.jpg is missing" in " ".join(generate.validate(q, SYL, CTS, cov(), CFG))


def test_photo_question_must_refer_to_figure(tmp_path):
    photo = _photo(tmp_path)
    d = _photo_draft()
    d["parts"][1]["question"] = "Outline one benefit of testing the prototypes with users at a campsite."
    q = convert.to_question(Draft.model_validate(d), "stool", target=TARGET, case_study=None, model="m", photo=photo)
    assert any("Figure 1 is not referred to" in e for e in
               generate.validate(q, SYL, CTS, cov(), CFG, {"photo.jpg": photo["path"]}))


def test_photo_sent_with_first_draft_and_every_review(tmp_path):
    photo = _photo(tmp_path)
    no = {"passed": False, "problems": ["too easy"], "fixes": ["add a judgement"]}
    yes = {"passed": True, "problems": [], "fixes": []}

    class Recording(FakeGemini):
        def ask(self, contents, schema, temperature=None, **kw):
            self.seen = getattr(self, "seen", []) + [contents]
            return super().ask(contents, schema, temperature, **kw)

    gem = Recording([_photo_draft(), no, _photo_draft(), yes])   # writer, review, revision, review
    q, result = generate.write_one(gem, TARGET, None, [], cov(), SYL, CTS, CFG, "", ["SPECIMEN"], {"steps": []},
                                   photo)
    assert result == "passed" and q["stimulus"][1]["figure"] == "photo.jpg"
    assert ["PHOTO" in c for c in gem.seen] == [True, True, False, True]
    assert "PRODUCT IN THE ATTACHED PHOTOGRAPH" in gem.seen[0][-1] and "camping stool made by" in gem.seen[0][-1]
    assert "do not add a figure block" in gem.seen[0][-1]


def test_command_terms_target_and_check():
    t = coverage.choose_target(cov(), SYL, CFG, marks=6, command_terms=["explain", "State"],
                               allowed_terms=["Explain", "Outline", "State"])
    assert t["command_terms"] == ["Explain", "State"] and "suggested_terms" not in t
    with pytest.raises(ValueError):
        coverage.choose_target(cov(), SYL, CFG, command_terms=["Discuss"], allowed_terms=["Explain"])
    with pytest.raises(ValueError):
        coverage.choose_target(cov(), SYL, CFG, command_terms=["A", "B", "C", "D"], allowed_terms=list("ABCD"))
    c = cov()
    c["terms"].update({"Explain": 5, "State": 2})
    t2 = coverage.choose_target(c, SYL, CFG, allowed_terms=["Explain", "Outline", "State", "Analyse"])
    assert t2["suggested_terms"] == ["Analyse", "Outline", "State"]
    assert "the bank has few questions using Analyse" in generate.writer_prompt(t2, None, [], c, SYL, "")

    q = question()                                     # parts use State, Outline, Explain
    assert generate.validate(q, SYL, CTS, cov(), CFG, target=dict(TARGET, command_terms=["Explain"])) == []
    errs = generate.validate(q, SYL, CTS, cov(), CFG, target=dict(TARGET, command_terms=["Evaluate"]))
    assert any("asked for the command term 'Evaluate'" in e for e in errs)
    assert "Start at least one part with each of them" in generate.writer_prompt(
        dict(TARGET, command_terms=["Evaluate"]), None, [], cov(), SYL, "")
    assert "Discuss" not in generate.allowed_terms(CTS) and "Analyse" in generate.allowed_terms(CTS)


def test_options_from_request_with_photo(tmp_path, monkeypatch):
    import argparse
    import hashlib
    import time
    salt = os.urandom(16)
    data = _jpeg(tmp_path / "in.jpg").read_bytes()
    req = {"kind": "generate", "sent": time.time() * 1000, "by": "Alex", "count": 2, "command_terms": "Explain,State",
           "case_study": "IGNORED", "photo": {"sha256": hashlib.sha256(data).hexdigest(), "note": "n", "credit": None}}
    monkeypatch.setenv("SITE_PASSWORD", "pw-123456")
    monkeypatch.setenv("PHOTO", request_crypto.seal_photo(data, "pw-123456", salt, 100_000))
    args = argparse.Namespace(request=request_crypto.seal_request(req, "pw-123456", salt, 100_000))
    work = tmp_path / "work"
    work.mkdir()
    assert generate.options_from_request(args, work) == "Alex"
    assert Path(args.photo).read_bytes() == data and args.case_study is None and args.count == 2
    assert args.command_terms == "Explain,State" and args.product_note == "n" and args.photo_credit is None
    monkeypatch.setenv("PHOTO", "")
    with pytest.raises(ValueError):
        generate.options_from_request(argparse.Namespace(request=args.request), work)



# ---------------------------------------------------------------- HL questions and the design challenge
import build_bank  # noqa: E402

HL_SYL = dict(SYL)
for sid in ["C3.1.1", "C3.1.2", "B1.1.1", "B2.1.1", "B2.1.2", "B2.1.3"]:
    HL_SYL[sid] = dict(SYL["A1.1.3"], id=sid, topic=sid.rsplit(".", 1)[0])
for sid in ["A3.2.2", "B4.1.1", "B4.1.2"]:
    HL_SYL[sid] = dict(SYL["A1.1.3"], id=sid, level="HL", topic=sid.rsplit(".", 1)[0])
HL_CTS = dict(CTS, Analyse={"marks": [3, 4]}, Design={"marks": [3, 4, 5, 6]})


def challenge_yaml():
    return yaml.safe_load((ROOT / "tests" / "fixtures" / "challenge.yaml").read_text())


def bank_check(q, tmp_path):
    d = tmp_path / q["id"]
    d.mkdir(exist_ok=True)
    return build_bank.check(q, d, HL_SYL, HL_CTS)


def hl_short():
    q = question()
    q["level"] = "HL"
    q["parts"][2]["syllabus"] = ["A3.2.1"]
    q["parts"][2]["question"] = q["parts"][2]["question"].replace("Explain", "Explain, using the gear ratio,", 1) \
        if q["parts"][2]["question"].startswith("Explain") else q["parts"][2]["question"]
    return q


def test_hl_short_question_may_use_hl_content(tmp_path):
    q = hl_short()
    q["stimulus"][0]["text"] += " The legs lock with a lever."
    errors, warnings = bank_check(q, tmp_path)
    assert errors == [] and warnings == []
    q["level"] = "SL"
    errors, _ = bank_check(q, tmp_path)
    assert any("HL only" in e for e in errors) and any("HL-only terms" in e for e in errors)


def test_hl_short_without_hl_content_only_warns(tmp_path):
    q = question()
    q["level"] = "HL"
    errors, warnings = bank_check(q, tmp_path)
    assert errors == [] and any("could be tagged SL" in w for w in warnings)


def test_design_challenge_passes_and_renders(tmp_path):
    q = challenge_yaml()
    errors, warnings = bank_check(q, tmp_path)
    assert errors == [] and warnings == []
    assert build_bank.is_challenge(q) and len(build_bank.parts_of(q)) == 5
    assert extra_checks.check(q) == []
    pages = build_bank.render_all(build_bank.question_stories(q, tmp_path / q["id"]), build_bank.Q_W)
    assert [starts for _, starts in pages].count(True) == 2     # questions 2 and 3 start new numbers
    ms = build_bank.render_all(build_bank.markscheme_stories(q), build_bank.MS_W)
    assert [starts for _, starts in ms].count(True) == 2


@pytest.mark.parametrize("change,message", [
    (lambda q: q["questions"].pop(), "worth 6, 6, 18"),
    (lambda q: q.update(level="SL"), "HL Paper 2 question"),
    (lambda q: q["questions"][2]["parts"][2].update(marks=9), "at most [8]"),
    (lambda q: q["questions"][1]["parts"][0].update(answer_space={"box_mm": 999}), "box_mm"),
    (lambda q: q["questions"][0]["parts"][0].update(marks=7), "not a mark the HL specimen uses"),
])
def test_bad_design_challenges_are_caught(tmp_path, change, message):
    q = challenge_yaml()
    change(q)
    errors, _ = bank_check(q, tmp_path)
    assert any(message in e for e in errors), errors


def test_challenge_terms_only_inside_a_challenge(tmp_path):
    q = question()
    q["parts"][2].update(command_term="Construct", question="Construct a problem statement for the stool.")
    errors, _ = bank_check(q, tmp_path)
    assert any("not in the department list" in e for e in errors)


def test_extra_checks_want_the_specimen_challenge_shape():
    q = challenge_yaml()
    q["questions"][2]["parts"][1].pop("answer_space")
    assert any("Design part with a box" in e for e in extra_checks.check(q))


def to_challenge_draft(q):
    """The challenge fixture written as Gemini's ChallengeDraft JSON."""
    def blocks(stimulus):
        out = []
        for b in stimulus:
            if "text" in b:
                out.append({"kind": "text", "text": b["text"]})
            elif "note" in b:
                out.append({"kind": "note", "text": b["note"]})
            elif "bullets" in b:
                out.append({"kind": "bullets", "bullets": b["bullets"]})
            elif "table" in b:
                out.append({"kind": "table", "table_caption": b["table"]["caption"], "table_rows": b["table"]["rows"]})
        return out

    def part(p):
        d = {k: p[k] for k in ("label", "marks", "command_term", "syllabus", "question", "answers", "notes")}
        sp = p.get("answer_space") or {}
        if "box_mm" in sp:
            d.update(answer_kind="box", box_height_mm=sp["box_mm"])
        elif "table" in sp:
            d.update(answer_kind="table", table_columns=sp["table"]["columns"], table_rows=sp["table"].get("rows"))
        else:
            d["answer_kind"] = "lines"
        return d
    return {"title": q["title"], "difficulty": q["difficulty"], "source_note": "Fictional.",
            "stimulus": blocks(q["stimulus"]),
            "questions": [{"heading": b["heading"], "stimulus": blocks(b.get("stimulus") or []),
                           "parts": [part(p) for p in b["parts"]]} for b in q["questions"]]}


def test_challenge_draft_converts_and_passes():
    from schema import ChallengeDraft
    draft = ChallengeDraft.model_validate(to_challenge_draft(challenge_yaml()))
    target = {"level": "HL", "kind": "challenge", "marks": 30, "difficulty": 2, "statements": ["B2.1.1"]}
    q = convert.to_question(draft, "shade-canopy", target=target, case_study=None, model="m")
    assert q["type"] == "design-challenge" and q["level"] == "HL" and q["marks"] == 30
    assert q["questions"][0]["parts"][0]["label"] == ""
    assert q["questions"][2]["parts"][1]["answer_space"]["box_mm"] == 150
    assert yaml.safe_load(convert.to_yaml(q)) == q
    assert generate.validate(q, HL_SYL, HL_CTS, cov(), CFG) == []


def test_hl_short_draft_keeps_its_level():
    q = convert.to_question(good(), "stool", target=dict(TARGET, level="HL"), case_study=None, model="m")
    assert q["level"] == "HL" and "type" not in q and q["source"]["target"]["level"] == "HL"


def test_choose_target_levels_and_kinds():
    import random
    syl = dict(HL_SYL)
    c = coverage.coverage([], syl)
    rng = random.Random(3)
    t = coverage.choose_target(c, syl, CFG, rng, level="HL", kind="short")
    assert t["level"] == "HL" and t["kind"] == "short" and t["marks"] in (6, 10)
    assert any(syl[s]["level"] == "HL" for s in t["statements"])
    t = coverage.choose_target(c, syl, CFG, rng, kind="challenge")
    assert (t["level"], t["kind"], t["marks"]) == ("HL", "challenge", 30) and "suggested_terms" not in t
    t = coverage.choose_target(c, syl, CFG, rng, statements=["A1.1.3"], level="HL", kind="short")
    assert any(syl[s]["level"] == "HL" for s in t["statements"])        # HL content added
    assert coverage.choose_target(c, syl, CFG, rng, statements=["A3.2.1"])["level"] == "HL"
    assert coverage.choose_target(c, syl, CFG, rng, level="HL")["kind"] == "challenge"   # none in the bank yet
    with pytest.raises(ValueError):
        coverage.choose_target(c, syl, CFG, rng, statements=["A3.2.1"], level="SL")
    assert coverage.choose_target(c, syl, CFG, rng)["level"] == "SL"      # empty bank: SL is furthest below


def test_coverage_counts_levels_kinds_and_challenge_parts():
    c = coverage.coverage([dict(challenge_yaml()), dict(question(), level="HL")], HL_SYL)
    assert c["levels"] == {"HL": 2} and c["kinds"] == {"challenge": 1, "short": 1}
    assert c["statements"]["A3.2.1"] == 1 and c["terms"]["Construct"] == 2
    assert c["hl_marks"] == {6: 1} and not c["marks"]


def test_rules_and_prompts_follow_the_level():
    sl = generate.rules_text(TARGET, HL_SYL)
    hl = generate.rules_text(dict(TARGET, level="HL", kind="short"), HL_SYL)
    assert "banned in SL questions" in sl and "A3.2" not in sl and "50 marks" in sl
    assert "banned in SL questions" not in hl and "HL only: `A3.2.1–2, B4.1.1–2`" in hl and "80 marks" in hl
    ch = generate.writer_prompt({"level": "HL", "kind": "challenge", "marks": 30, "difficulty": 2,
                                 "statements": ["B2.1.1"]}, None, [], cov(), HL_SYL, "")
    assert "DESIGN CHALLENGE" in ch and "6, 6 and 18" in ch and "$" not in ch
    w = generate.writer_prompt(dict(TARGET, level="HL", kind="short"), None, [], cov(), HL_SYL, "")
    assert "Higher Level Paper 2" in w and "$" not in w
    r = generate.reviewer_prompt(challenge_yaml(), {"level": "HL", "kind": "challenge", "marks": 30,
                                                    "difficulty": 2, "statements": ["B2.1.1"]}, HL_SYL)
    assert "design challenge" in r and "$" not in r


def test_challenge_loop_uses_challenge_schema_and_hl_specimen():
    seen = []

    class Gem(FakeGemini):
        def ask(self, contents, schema, temperature=None, **kw):
            seen.append((schema.__name__, contents[0] if contents else None))
            return super().ask(contents, schema, temperature, **kw)
    gem = Gem([to_challenge_draft(challenge_yaml()), {"passed": True, "problems": [], "fixes": []}])
    target = {"level": "HL", "kind": "challenge", "marks": 30, "difficulty": 2, "statements": ["B2.1.1"]}
    q, result = generate.write_one(gem, target, None, [], cov(), HL_SYL, HL_CTS, CFG, "",
                                   lambda level, paper=2, kind="short": [f"specimen {level}"], {"steps": []})
    assert result == "passed" and q["type"] == "design-challenge"
    assert seen[0] == ("ChallengeDraft", "specimen HL") and seen[1][0] == "Review"


def test_options_from_request_level_and_type(monkeypatch):
    import argparse
    import time
    salt = os.urandom(16)
    req = {"kind": "generate", "sent": time.time() * 1000, "count": 1, "level": "HL", "question_type": "challenge"}
    monkeypatch.setenv("SITE_PASSWORD", "pw-123456")
    args = argparse.Namespace(request=request_crypto.seal_request(req, "pw-123456", salt, 100_000))
    generate.options_from_request(args, Path("."))
    assert args.level == "HL" and args.kind == "challenge"
    req.update(level="XL", question_type="anything")
    args = argparse.Namespace(request=request_crypto.seal_request(req, "pw-123456", salt, 100_000))
    generate.options_from_request(args, Path("."))
    assert args.level is None and args.kind is None


# ---------------------------------------------------------------- requests Google never answers
class ReadTimeout(Exception):
    """Stands in for httpx/httpx2 ReadTimeout (matched by class name, like the real ones)."""


def _timeout_client(fail_times, calls):
    import types as pytypes

    class Client:
        def __init__(self, key):
            self.models = pytypes.SimpleNamespace(generate_content=self.generate)
            self.files = pytypes.SimpleNamespace(upload=lambda **k: None)

        def generate(self, model, contents, config):
            calls.append(model)
            if len(calls) <= fail_times:
                raise ReadTimeout("The read operation timed out")
            usage = pytypes.SimpleNamespace(total_token_count=1, prompt_token_count=1, candidates_token_count=0,
                                            thoughts_token_count=0)
            return pytypes.SimpleNamespace(parsed={"passed": True, "problems": [], "fixes": []}, usage_metadata=usage)
    return Client


def test_no_answer_is_retried(monkeypatch, capsys):
    import gemini
    from schema import Review
    monkeypatch.setattr(gemini.time, "sleep", lambda s: None)
    monkeypatch.setenv("GEMINI_API_KEY", "main")
    monkeypatch.delenv("GEMINI_API_KEY2", raising=False)
    calls = []
    monkeypatch.setattr(gemini.Gemini, "_make_client", lambda self, key: _timeout_client(1, calls)(key))
    gem = gemini.Gemini("pro", timeout_s=30)
    assert gem.ask(["hello"], Review)["passed"]
    assert len(calls) == 2 and gem.calls == 1 and gem.attempts == 2
    assert "did not answer" in capsys.readouterr().out


def test_never_answering_gives_up_after_four_tries(monkeypatch):
    import gemini
    from schema import Review
    monkeypatch.setattr(gemini.time, "sleep", lambda s: None)
    monkeypatch.setenv("GEMINI_API_KEY", "main")
    monkeypatch.delenv("GEMINI_API_KEY2", raising=False)
    calls = []
    monkeypatch.setattr(gemini.Gemini, "_make_client", lambda self, key: _timeout_client(99, calls)(key))
    gem = gemini.Gemini("pro", timeout_s=30)
    with pytest.raises(RuntimeError, match="did not answer after 4 tries"):
        gem.ask(["hello"], Review)
    assert len(calls) == 4 and gem.calls == 0


def test_other_errors_are_not_retried(monkeypatch):
    import gemini
    import types as pytypes
    from schema import Review
    monkeypatch.setenv("GEMINI_API_KEY", "main")
    monkeypatch.delenv("GEMINI_API_KEY2", raising=False)

    def boom(**k):
        raise ValueError("bad request built by us")
    monkeypatch.setattr(gemini.Gemini, "_make_client", lambda self, key: pytypes.SimpleNamespace(
        models=pytypes.SimpleNamespace(generate_content=boom)))
    with pytest.raises(ValueError):
        gemini.Gemini("pro").ask(["hello"], Review)


def test_client_gets_the_time_limit(monkeypatch):
    import gemini
    seen = {}

    class FakeGenai:
        @staticmethod
        def Client(api_key, http_options):
            seen.update(http_options)
            return object()
    import google
    monkeypatch.setattr(google, "genai", FakeGenai, raising=False)
    monkeypatch.setitem(sys.modules, "google.genai", FakeGenai)
    monkeypatch.setenv("GEMINI_API_KEY", "main")
    monkeypatch.delenv("GEMINI_API_KEY2", raising=False)
    gemini.Gemini("pro", timeout_s=600)
    assert seen == {"api_version": "v1beta", "timeout": 600000}
    assert CFG["request_timeout_s"] == 600


def test_retopic_saves_each_batch_and_shows_progress(capsys):
    import catalogue
    from schema import TopicsReply

    class Gem:
        calls = 0

        def ask(self, contents, schema):
            Gem.calls += 1
            refs = [line.split()[2] for line in contents[0].splitlines() if line.startswith("CASE STUDY ")]
            return TopicsReply.model_validate({"items": [{"reference": r, "suits_topics": ["A3.2", "B2.1"]}
                                                         for r in refs]})
    items = [{"reference": f"R{i}", "product": "p", "text": "t", "suits_topics": ["A1.1"], "data": "none"}
             for i in range(6)]
    saves = []
    catalogue.retopic(Gem(), items, lambda x: saves.append([c["suits_topics"] for c in x]), "test")
    assert Gem.calls == 2 and len(saves) == 2
    assert saves[0][:4] == [["A3.2", "B2.1"]] * 4 and saves[0][4] == ["A1.1"]     # saved after the first batch
    assert all(c["suits_topics"] == ["A3.2", "B2.1"] for c in items)
    out = capsys.readouterr().out
    assert "asking about case studies 1–4 of 6" in out and "5–6 of 6" in out


def test_retopic_matches_loose_references_or_reply_order():
    import catalogue
    from schema import TopicsReply
    items = [{"reference": "26M.2.SL.TZ1.6", "text": "t"}, {"reference": "25N.2.SL.TZ0.5", "text": "t"}]

    def gem_with(refs):
        class Gem:
            calls = 0

            def ask(self, contents, schema):
                return TopicsReply.model_validate({"items": [{"reference": r, "suits_topics": ["B4.1"]}
                                                             for r in refs]})
        return Gem()
    catalogue.retopic(gem_with(["26m 2 SL TZ1 6 (Hippo Roller)", "25N.2.SL.TZ0.5"]), items, lambda x: None, "t")
    assert [c["suits_topics"] for c in items] == [["B4.1"], ["B4.1"]]
    for c in items:
        c["suits_topics"] = ["A1.1"]
    catalogue.retopic(gem_with(["Case 1", "Case 2"]), items, lambda x: None, "t")      # same count: by order
    assert [c["suits_topics"] for c in items] == [["B4.1"], ["B4.1"]]
    with pytest.raises(SystemExit, match="No case study was re-tagged"):
        catalogue.retopic(gem_with(["Case 1"]), items, lambda x: None, "t")


def test_published_page_asks_for_the_current_scripts(tmp_path):
    """Each local script/stylesheet gets ?v=<fingerprint>, so browsers can't pair a new page with an old app.js."""
    import encrypt_site
    (tmp_path / "app.js").write_text("one")
    (tmp_path / "vendor").mkdir()
    (tmp_path / "vendor" / "lib.js").write_text("lib")
    page = tmp_path / "index.html"
    page.write_text('<link rel="stylesheet" href="https://fonts.example/x.css"><script src="app.js"></script>'
                    '<script src="vendor/lib.js"></script><script src="missing.js"></script>')
    encrypt_site.add_versions(page)
    first = page.read_text()
    assert 'src="app.js?v=' in first and 'src="vendor/lib.js?v=' in first
    assert 'href="https://fonts.example/x.css"' in first and 'src="missing.js"' in first
    (tmp_path / "app.js").write_text("two")
    page.write_text('<script src="app.js"></script>')
    encrypt_site.add_versions(page)
    old_v, new_v = first.split("app.js?v=")[1][:10], page.read_text().split("app.js?v=")[1][:10]
    assert old_v != new_v                       # a changed file gets a new address


# ---------------------------------------------------------------- key order: free key only on nightly runs
def _order_client(sent, busy_models=(), busy_code=503):
    import types as pytypes
    from google.genai import errors

    class Client:
        def __init__(self, key):
            self.key = key
            self.models = pytypes.SimpleNamespace(generate_content=self.generate)
            self.files = pytypes.SimpleNamespace(upload=lambda **k: None)

        def generate(self, model, contents, config):
            sent.append((self.key, model))
            if model in busy_models:
                cls = errors.ServerError if busy_code >= 500 else errors.ClientError
                raise cls(busy_code, {"error": {"code": busy_code, "message": "high demand / rate limit",
                                                "status": "UNAVAILABLE"}})
            usage = pytypes.SimpleNamespace(total_token_count=10, prompt_token_count=5, candidates_token_count=5,
                                            thoughts_token_count=0)
            return pytypes.SimpleNamespace(parsed={"passed": True, "problems": [], "fixes": []},
                                           usage_metadata=usage)
    return Client


def test_free_only_never_uses_the_paid_key(monkeypatch):
    import gemini
    from schema import Review
    sent = []
    monkeypatch.setenv("GEMINI_API_KEY", "main")
    monkeypatch.setenv("GEMINI_API_KEY2", "backup")
    monkeypatch.setattr(gemini.Gemini, "_make_client", lambda self, key: _order_client(sent)(key))
    gem = gemini.Gemini("pro", backup_model="flash", free_only=True)
    gem.ask(["hello"], Review)
    assert sent == [("backup", "flash")] and gem.key_name == "GEMINI_API_KEY2"
    assert [k[0] for k in gem.keys] == ["GEMINI_API_KEY2"]
    assert gem.cost([{"input": 2, "output": 12}, {"input": 0, "output": 0}]) == 0


def test_default_order_still_uses_paid_key_first(monkeypatch):
    import gemini
    from schema import Review
    sent = []
    monkeypatch.setenv("GEMINI_API_KEY", "main")
    monkeypatch.setenv("GEMINI_API_KEY2", "backup")
    monkeypatch.setattr(gemini.Gemini, "_make_client", lambda self, key: _order_client(sent)(key))
    gem = gemini.Gemini("pro", backup_model="flash")
    gem.ask(["hello"], Review)
    assert sent == [("main", "pro")]


@pytest.mark.parametrize("code", [503, 429])
def test_free_only_busy_switches_model_not_key(monkeypatch, code):
    import gemini
    from schema import Review
    monkeypatch.setattr(gemini.time, "sleep", lambda s: None)
    sent = []
    monkeypatch.setenv("GEMINI_API_KEY", "main")
    monkeypatch.setenv("GEMINI_API_KEY2", "backup")
    monkeypatch.setattr(gemini.Gemini, "_make_client",
                        lambda self, key: _order_client(sent, busy_models={"flash"}, busy_code=code)(key))
    gem = gemini.Gemini("pro", backup_model="flash", backup_busy_fallback="older-flash", free_only=True)
    assert gem.ask(["hello"], Review)["passed"]
    assert sent == [("backup", "flash"), ("backup", "flash"), ("backup", "older-flash")]
    assert all(key == "backup" for key, _ in sent)


def test_free_only_stops_when_free_quota_used(monkeypatch):
    from schema import Review
    import gemini
    _fake_gemini(monkeypatch, {"main": "ok", "backup": "credit"})
    gem = gemini.Gemini("pro", backup_model="flash", free_only=True)
    with pytest.raises(gemini.QuotaError):
        gem.ask(["hello"], Review)
    assert gem.key_name == "GEMINI_API_KEY2"


def test_free_only_without_free_key_refuses_to_start(monkeypatch):
    import gemini
    monkeypatch.setenv("GEMINI_API_KEY", "main")
    monkeypatch.delenv("GEMINI_API_KEY2", raising=False)
    with pytest.raises(SystemExit, match="only use the free Gemini key"):
        gemini.Gemini("pro", backup_model="flash", free_only=True)


def test_scheduled_runs_get_no_paid_key():
    """The workflow gives the paid secret only to runs started by staff, and runs the nightly one --free-only."""
    wf = yaml.safe_load((ROOT / ".github" / "workflows" / "generate.yml").read_text())
    step = next(s for s in wf["jobs"]["generate"]["steps"] if s.get("id") == "gen")
    assert step["env"]["GEMINI_API_KEY"] == "${{ github.event_name != 'schedule' && secrets.GEMINI_API_KEY || '' }}"
    assert step["env"]["FREE_ONLY"] == "${{ github.event_name == 'schedule' }}"
    assert '[ "$FREE_ONLY" = "true" ] && args+=(--free-only --scheduled)' in step["run"]


# ---------------------------------------------------------------- Paper 1 (multiple choice)
P1_SYL = dict(HL_SYL)
for sid in ["A2.1.1", "A3.1.1", "C2.1.1", "B1.1.2"]:
    P1_SYL[sid] = dict(SYL["A1.1.3"], id=sid, topic=sid.rsplit(".", 1)[0])
for sid in ["A3.3.1"]:
    P1_SYL[sid] = dict(SYL["A1.1.3"], id=sid, level="HL", topic=sid.rsplit(".", 1)[0])


def mcq_yaml(name="mcq_set"):
    return yaml.safe_load((ROOT / "tests" / "fixtures" / f"{name}.yaml").read_text())


def p1_check(q, tmp_path):
    d = tmp_path / q["id"]
    d.mkdir(exist_ok=True)
    return build_bank.check(q, d, P1_SYL, HL_CTS)


def test_mcq_set_and_single_pass_and_render(tmp_path):
    for name in ("mcq_set", "mcq_single"):
        q = mcq_yaml(name)
        assert p1_check(q, tmp_path) == ([], []), name
        assert extra_checks.check(q) == [], name
        pages = build_bank.render_all(build_bank.question_stories(q, tmp_path / q["id"]), build_bank.Q_W)
        ms = build_bank.render_all(build_bank.markscheme_stories(q), build_bank.MS_W)
        assert pages and ms and not any(starts for _, starts in pages)    # one question number
    assert build_bank.kind_of(mcq_yaml()) == "mcq-set" and build_bank.kind_of(mcq_yaml("mcq_single")) == "mcq"
    assert len(build_bank.parts_of(mcq_yaml())) == 5


@pytest.mark.parametrize("change,message", [
    (lambda q: q["items"][0]["options"].pop(), "exactly 4 options"),
    (lambda q: q["items"][0].update(answer="E"), "answer must be one of A, B, C or D"),
    (lambda q: q["items"][1].update(label="c"), "item labels"),
    (lambda q: q.update(marks=4), "marks must equal the number of items"),
    (lambda q: q["items"][0]["options"].__setitem__(1, "Observation"), "must all be different"),
    (lambda q: q.update(stimulus=[]), "needs a stimulus"),
    (lambda q: q["items"][0].update(syllabus=["A3.3.1"]), "HL only"),
    (lambda q: q["items"][0].update(stem="Which gear ratio is used?"), "HL-only terms"),
    (lambda q: q.update(paper=2), "Paper 1 question"),
])
def test_bad_mcqs_are_caught(tmp_path, change, message):
    q = mcq_yaml()
    change(q)
    errors, _ = p1_check(q, tmp_path)
    assert any(message in e for e in errors), errors


@pytest.mark.parametrize("change,message", [
    (lambda q: q["items"][0].update(options=["Observation of real users in their own homes over several weeks",
                                             "Survey", "Review", "Panel"]), "much longer"),
    (lambda q: q["items"][4].update(options=["The students are the intended users", "All of the above",
                                             "Students cost less", "Testing is quick"]), "All of the above"),
    (lambda q: [it.update(answer="A") for it in q["items"][:4]], "spread them across A-D"),
    (lambda q: q["items"][2].update(options=["Two of them", "One", "Three", "None"]), "name the statements"),
    (lambda q: q["items"][0].update(stem="Name the research method used"), "end the stem"),
    (lambda q: q["items"][1].update(explanation=""), "add an explanation"),
    (lambda q: q["items"][1].update(stem="Using Table 2, which prototype is lightest?"), "Table 2, which does not exist"),
])
def test_extra_checks_catch_mcq_giveaways(change, message):
    q = mcq_yaml()
    change(q)
    assert any(message in e for e in extra_checks.check(q)), extra_checks.check(q)


def set_review(bad=None, set_problems=()):
    """A SetReview reply for the 5-item fixture set. bad: {label: [major problems]}."""
    bad = bad or {}
    return {"set_problems": list(set_problems), "set_fixes": [], "items": [
        {"label": lab, "problems": bad.get(lab, []), "minor_problems": [], "fixes": ["fix it"] if lab in bad else []}
        for lab in "abcde"]}


def to_mcq_draft(q):
    stim = [{"kind": "text", "text": b["text"]} if "text" in b else
            {"kind": "note", "text": b["note"]} if "note" in b else
            {"kind": "table", "table_caption": b["table"]["caption"], "table_rows": b["table"]["rows"]}
            for b in q.get("stimulus") or []]
    return {"title": q["title"], "difficulty": q["difficulty"], "source_note": "Fictional.", "stimulus": stim,
            "items": [{"label": it["label"], "stem": it["stem"], "statements": it.get("statements") or [],
                       "options": it["options"], "answer": it["answer"], "syllabus": it["syllabus"],
                       "explanation": it["explanation"], "case_study_fact": "Table 1", "distractor_reasons":
                       ["slip", "slip", "slip"], "key_defence": "only one fits"} for it in q["items"]]}


def test_mcq_draft_converts_and_passes():
    from schema import MCQDraft
    draft = MCQDraft.model_validate(to_mcq_draft(mcq_yaml()))
    target = {"level": "SL", "kind": "mcq-set", "paper": 1, "marks": 5, "difficulty": 2, "statements": ["A2.1.1"]}
    q = convert.to_question(draft, "bottle-set", target=target, case_study=None, model="m")
    assert (q["paper"], q["type"], q["marks"], q["level"]) == (1, "multiple-choice", 5, "SL")
    assert [it["label"] for it in q["items"]] == list("abcde") and "statements" not in q["items"][0]
    assert q["items"][2]["statements"][0].startswith("fewer")
    assert yaml.safe_load(convert.to_yaml(q)) == q
    assert generate.validate(q, P1_SYL, HL_CTS, cov(), CFG) == []


def test_choose_target_for_paper_1():
    import random
    c = coverage.coverage([], P1_SYL)
    rng = random.Random(5)
    t = coverage.choose_target(c, P1_SYL, CFG, rng, kind="mcq")
    assert (t["paper"], t["kind"], t["marks"], t["batch"]) == (1, "mcq", 1, CFG["mcq_batch"])
    assert 1 < len(t["statements"]) <= CFG["mcq_batch"]      # about one statement per question (tiny test syllabus)
    t = coverage.choose_target(c, P1_SYL, CFG, rng, kind="mcq", level="HL")
    assert P1_SYL[t["statements"][0]]["level"] == "HL"
    t = coverage.choose_target(c, P1_SYL, CFG, rng, kind="mcq-set", marks=6, command_terms=["Explain"])
    assert (t["paper"], t["marks"]) == (1, 6) and "command_terms" not in t
    assert coverage.choose_target(c, P1_SYL, CFG, rng, kind="mcq-set")["marks"] in coverage.MCQ_SET_SIZES
    with pytest.raises(ValueError):
        coverage.choose_target(c, P1_SYL, CFG, rng, kind="mcq-set", marks=12)
    # Coverage counts marks by paper, so a bank with only Paper 2 marks asks for Paper 1 next.
    c = coverage.coverage([dict(question(), marks=10)] * 3, P1_SYL)
    assert coverage.choose_target(c, P1_SYL, CFG, rng)["paper"] == 1


def test_mcq_prompts_and_loop():
    target = {"level": "HL", "kind": "mcq-set", "paper": 1, "marks": 5, "difficulty": 2, "statements": ["A2.1.1"]}
    w = generate.writer_prompt(target, None, [], cov(), P1_SYL, "")
    assert "SET of 5 multiple-choice" in w and "Higher Level Paper 1" in w and "$" not in w
    assert "HL Paper 1 = **40 one-mark" in w and "banned in SL" not in w
    sl = generate.writer_prompt(dict(target, level="SL", kind="mcq", marks=1), None, [], cov(), P1_SYL, "")
    assert "ONE stand-alone" in sl and "banned in SL questions" in sl and "$" not in sl
    r = generate.reviewer_prompt(mcq_yaml(), target, P1_SYL)
    assert "one defensible best answer" in r and "$" not in r
    seen = []

    class Gem(FakeGemini):
        def ask(self, contents, schema, temperature=None, **kw):
            seen.append((schema.__name__, contents[0] if contents else None))
            return super().ask(contents, schema, temperature, **kw)
    gem = Gem([to_mcq_draft(mcq_yaml()), set_review()])
    q, result = generate.write_one(gem, dict(target, level="SL"), None, [], cov(), P1_SYL, HL_CTS, CFG, "",
                                   lambda level, paper=2, kind="short": [f"specimen {level} P{paper}"], {"steps": []})
    assert result == "passed" and q["type"] == "multiple-choice"
    assert seen[0] == ("MCQDraft", "specimen SL P1") and seen[1][0] == "SetReview"


def test_options_from_request_paper_1(monkeypatch):
    import argparse
    import time
    req = {"kind": "generate", "sent": time.time() * 1000, "count": 1, "level": "SL", "question_type": "mcq-set",
           "marks": "5"}
    monkeypatch.setenv("SITE_PASSWORD", "pw-123456")
    args = argparse.Namespace(request=request_crypto.seal_request(req, "pw-123456", os.urandom(16), 100_000))
    generate.options_from_request(args, Path("."))
    assert (args.level, args.kind, args.marks) == ("SL", "mcq-set", "5")


def test_reviewers_accept_extra_statements():
    """Writers may cite other valid statements; reviewers must not reject a draft for that (a run did)."""
    p2 = generate.reviewer_prompt(question(), TARGET, SYL)
    p1 = generate.reviewer_prompt(mcq_yaml(), {"level": "SL", "kind": "mcq-set", "paper": 1, "marks": 5,
                                               "difficulty": 2, "statements": ["A2.1.1"]}, P1_SYL)
    for text in (p2, p1):
        assert "main focus, not a limit" in text and "Don't reject a draft for that" in text


# ---------------------------------------------------------------- cost estimates (Generate dialog)
def test_cost_record_keeps_paid_attempts_by_type():
    import costs
    t = {"level": "HL", "kind": "mcq-set", "marks": 5}
    logs = [{"target": t, "cost_usd": 0.42, "calls": 4, "id": "set-a"},
            {"target": t, "cost_usd": 0.40, "calls": 4},                              # rejected
            {"target": dict(t, kind="short", marks=6), "cost_usd": 0.0, "calls": 4},  # free key: not kept
            {"target": {}, "cost_usd": 0.3}]                                          # nothing tried
    rec = costs.update(None, logs, date="2026-11-30")
    assert [(e["type"], e["size"], e["added"], e["usd"]) for e in rec["entries"]] == \
        [("HL-mcq-set", 5, True, 0.42), ("HL-mcq-set", 5, False, 0.4)]
    # Rolling window per type, oldest dropped; a damaged old file is ignored.
    more = costs.update(rec, [{"target": t, "cost_usd": 0.5, "calls": 5}] * 3, window=3)
    assert [e["usd"] for e in more["entries"]] == [0.5, 0.5, 0.5]
    assert costs.update("not a dict", logs)["entries"][0]["type"] == "HL-mcq-set"
    assert costs.update({"entries": [{"junk": 1}, "x"]}, [])["entries"] == []


def test_run_logs_each_questions_own_cost(tmp_path, monkeypatch):
    """generate.main records cost_usd and calls per question and adds paid attempts to costs.json in Drive."""
    import costs
    saved = {}

    class FakeDrive:
        def read_json(self, folder, name):
            return saved.get(name)

        def write_json(self, folder, name, obj):
            saved[name] = obj
    rec = costs.update(saved.get("costs.json"), [{"target": {"level": "SL", "kind": "short", "marks": 6},
                                                   "cost_usd": 0.44, "calls": 4}])
    FakeDrive().write_json("generation-log", costs.FILE, rec)
    assert saved["costs.json"]["entries"][0]["type"] == "SL-short"
    src = (ROOT / "scripts" / "generator" / "generate.py").read_text()
    assert 'log["cost_usd"] = round(gem.cost(prices) - cost_before, 4)' in src
    assert "costs.update(old, run[\"questions\"])" in src


def test_fetch_drive_takes_only_costs_json_from_generation_log(tmp_path, monkeypatch):
    import fetch_drive
    tree = {"top": [{"id": "q", "name": "questions", "mimeType": fetch_drive.FOLDER},
                    {"id": "g", "name": "generation-log", "mimeType": fetch_drive.FOLDER}],
            "q": [{"id": "q1", "name": "a.yaml", "mimeType": "text/plain"}],
            "g": [{"id": "log1", "name": "2026-11-30_101042.json", "mimeType": "application/json"},
                  {"id": "c1", "name": "costs.json", "mimeType": "application/json"}]}
    got = []
    monkeypatch.setattr(fetch_drive, "children", lambda drive, fid: tree[fid])
    monkeypatch.setattr(fetch_drive, "download", lambda drive, fid, dest, export=None: got.append((fid, dest.name)))
    fetch_drive.fetch(None, "top", tmp_path)
    assert ("c1", "costs.json") in got and not any(fid == "log1" for fid, _ in got)
    assert ("q1", "a.yaml") in got


def test_site_settings_carry_the_baht_rate():
    import encrypt_site
    assert encrypt_site.site_settings()["usd_to_thb"] == CFG["usd_to_thb"] > 0


# ---------------------------------------------------------------- cheaper generation (30 Nov 2026 cost review)
def test_specimen_pages_are_cut_out(tmp_path):
    import pymupdf
    src = tmp_path / "full.pdf"
    with pymupdf.open() as doc:
        for n in range(1, 11):
            doc.new_page().insert_text((72, 72), f"page {n}")
        doc.save(str(src))
    assert generate.page_numbers("2-4, 8") == [2, 3, 4, 8]
    out = generate.extract_pages(src, "2-4, 8, 30", tmp_path / "part.pdf")    # 30 is past the end: skipped
    with pymupdf.open(str(out)) as d:
        assert [d[i].get_text().strip() for i in range(d.page_count)] == ["page 2", "page 3", "page 4", "page 8"]
    with pytest.raises(ValueError):
        generate.extract_pages(src, "40-41", tmp_path / "none.pdf")


def test_each_kind_of_question_has_its_specimen_pages():
    pages = CFG["drive"]["specimen_pages"]
    keys = {generate.specimen_key(lv, p, k) for lv in ("SL", "HL") for p, k in ((1, "mcq"), (1, "mcq-set"), (2, "short"))}
    keys.add(generate.specimen_key("HL", 2, "challenge"))
    assert keys == set(pages) == set(generate.SPECIMEN_INTRO)
    assert all(len(generate.page_numbers(r)) < 40 for r in pages.values())     # never the whole 144-page file


def test_sets_are_four_or_five_questions():
    assert set(coverage.MCQ_SET_SIZES) <= {4, 5}


def test_cached_and_thinking_tokens_are_logged_and_priced(monkeypatch):
    import types as pytypes
    import gemini
    from schema import Review

    class Client:
        def __init__(self, key):
            self.models = pytypes.SimpleNamespace(generate_content=self.generate)

        def generate(self, model, contents, config):
            usage = pytypes.SimpleNamespace(total_token_count=0, prompt_token_count=100_000, candidates_token_count=1_000,
                                            thoughts_token_count=4_000, cached_content_token_count=60_000)
            return pytypes.SimpleNamespace(parsed={"passed": True, "problems": [], "fixes": []}, usage_metadata=usage)
    monkeypatch.setenv("GEMINI_API_KEY", "main")
    monkeypatch.delenv("GEMINI_API_KEY2", raising=False)
    monkeypatch.setattr(gemini.Gemini, "_make_client", lambda self, key: Client(key))
    gem = gemini.Gemini("pro")
    gem.ask(["x"], Review)
    assert gem.call_log == [{"model": "pro", "schema": "Review", "input": 100_000, "cached": 60_000,
                             "output": 5_000, "thinking": 4_000}]
    assert (gem.cached_tokens, gem.thinking_tokens) == (60_000, 4_000)
    # 40k uncached x $2 + 60k cached x $0.20 + 5k output x $12 (per million)
    assert gem.cost([CFG["price_per_million"]]) == pytest.approx(0.08 + 0.012 + 0.06)
    assert gem.cost([{"input": 2.0, "output": 12.0}]) == pytest.approx(0.2 + 0.06)   # no cached price: full rate


def _single_draft(title, answer="A", options=None):
    d = to_mcq_draft(mcq_yaml("mcq_single"))
    d["title"] = title
    d["items"][0].update(answer=answer, options=options or ["3", "0.33", "32", "64"])
    return d


def test_batch_keeps_the_good_ones_and_fixes_or_drops_the_rest():
    target = {"level": "HL", "kind": "mcq", "paper": 1, "marks": 1, "batch": 3, "difficulty": 2,
              "statements": ["A3.3.1"]}
    bad = _single_draft("Gear three", options=["3", "0.33", "32"])         # only 3 options: fails the checks
    replies = [
        {"questions": [_single_draft("Gear one"), _single_draft("Gear two"), bad]},
        {"questions": [_single_draft("Gear three fixed")]},                    # repair of the bad one
        {"reviews": [{"number": 1, "passed": True, "problems": [], "fixes": []},
                     {"number": 2, "passed": False, "problems": ["Item gives the answer away"], "fixes": ["Reword"]},
                     {"number": 3, "passed": True, "problems": [], "fixes": []}]},
        {"questions": [_single_draft("Gear two revised")]},                    # revision of the rejected one
        {"reviews": [{"number": 1, "passed": False, "problems": ["Still a giveaway"], "fixes": []}]},
    ]
    gem = FakeGemini(replies)
    log = {"steps": []}
    qs, result = generate.write_mcq_batch(gem, target, [], cov(), P1_SYL, HL_CTS, CFG,
                                          lambda *a: ["specimen"], log, batch_id="b1")
    assert [q["title"] for q in qs] == ["Gear one", "Gear three fixed"] and result == "2 of 3 passed"
    assert len({q["id"] for q in qs}) == 2 and all(q["source"]["batch"] == "b1" for q in qs)
    assert gem.calls == 5 and not gem.replies
    import notes
    assert notes.problems_in(log) == ["Item gives the answer away", "Still a giveaway"]


def test_batch_costs_and_daily_cap():
    import costs
    t = {"level": "SL", "kind": "mcq", "marks": 1, "batch": 5}
    e = costs.entry({"target": t, "cost_usd": 0.27, "ids": ["a", "b", "c"]})
    assert (e["type"], e["size"], e["added"], e["batch"]) == ("SL-mcq", 5, 3, True)
    today = datetime.date.today().isoformat()
    bank = [dict(question(qid=f"q{i}"), source={"generated_on": today, "batch": "b1", "scheduled": True})
            for i in range(5)]
    bank.append(dict(question(qid="solo"), source={"generated_on": today, "scheduled": True}))
    bank.append(dict(question(qid="staff"), source={"generated_on": today}))      # staff-started: not counted
    assert coverage.coverage(bank, SYL)["today"] == 2          # the batch of 5 counts once


def test_reviewer_notes_reach_the_writer():
    import notes
    target = {"level": "HL", "kind": "mcq-set", "paper": 1, "marks": 5, "difficulty": 2, "statements": ["A2.1.1"]}
    logs = [{"target": target, "steps": [{"step": "review", "passed": False, "problems": ["Item b is recall"]},
                                        {"step": "review", "passed": True, "problems": ["minor"]}]}]
    n = notes.update({"HL-mcq-set": ["older"]}, logs)
    assert n["HL-mcq-set"] == ["older", "Item b is recall"]
    assert notes.update("junk", [])  == {}
    c = cov(review_notes=n)
    w = generate.writer_prompt(target, None, [], c, P1_SYL, "")
    assert "RECENTLY SENT BACK" in w and "Item b is recall" in w
    assert "Why drafts are sent back" in w                                     # the standing list of objections
    assert "RECENTLY SENT BACK" not in generate.writer_prompt(dict(target, level="SL"), None, [], c, P1_SYL, "")



def _run_main_on_full_day(tmp_path, monkeypatch, extra_args):
    """generate.main on a bank already holding 8 scheduled questions from today; returns the Gemini requests made."""
    import types as pytypes
    import gemini
    today = datetime.date.today().isoformat()
    for i in range(8):
        d = tmp_path / "src" / "questions" / f"night-{i}"
        d.mkdir(parents=True)
        q = dict(question(qid=f"night-{i}"))
        q["source"] = {"type": "original", "generated_on": today, "scheduled": True}
        (d / "question.yaml").write_text(convert.to_yaml(q))
    cat = tmp_path / "cat.json"
    cat.write_text(json.dumps([{"reference": "R1", "product": "p", "text": "t", "suits_topics": ["A1.1"]}]))
    asked = []

    class Client:
        def __init__(self, key):
            self.models = pytypes.SimpleNamespace(generate_content=lambda **k: asked.append(k) or (_ for _ in ()).throw(
                RuntimeError("stop here")))
    monkeypatch.setattr(gemini.Gemini, "_make_client", lambda self, key: Client(key))
    monkeypatch.setattr(generate, "load_syllabus", lambda source: (SYL, CTS))
    monkeypatch.setenv("GEMINI_API_KEY", "main")
    monkeypatch.setenv("GEMINI_API_KEY2", "free")
    monkeypatch.delenv("GITHUB_STEP_SUMMARY", raising=False)
    monkeypatch.delenv("GITHUB_OUTPUT", raising=False)
    monkeypatch.setattr(sys, "argv", ["generate.py", "--dry-run", "--source", str(tmp_path / "src"), "--catalogue",
                                      str(cat), "--out", str(tmp_path / "out"), "--count", "1", "--level", "SL",
                                      "--kind", "short"] + extra_args)
    generate.main()
    return asked


def test_daily_limit_stops_scheduled_runs(tmp_path, monkeypatch, capsys):
    assert _run_main_on_full_day(tmp_path, monkeypatch, ["--scheduled", "--free-only"]) == []
    assert "Daily limit of 8 questions from scheduled runs reached" in capsys.readouterr().out


def test_daily_limit_does_not_apply_to_staff_runs(tmp_path, monkeypatch, capsys):
    assert _run_main_on_full_day(tmp_path, monkeypatch, []) != []          # it went on to ask Gemini
    assert "Daily limit" not in capsys.readouterr().out


def test_scheduled_questions_are_marked(tmp_path, monkeypatch):
    import types as pytypes
    import gemini
    (tmp_path / "src" / "questions").mkdir(parents=True)
    cat = tmp_path / "cat.json"
    cat.write_text(json.dumps([{"reference": "R1", "product": "p", "text": "t", "suits_topics": ["A1.1"]}]))
    draft = json.loads((ROOT / "tests" / "fixtures" / "good_draft.json").read_text())

    class Client:
        def __init__(self, key):
            self.models = pytypes.SimpleNamespace(generate_content=self.generate)

        def generate(self, model, contents, config):
            schema = config.response_schema
            data = draft if schema.__name__ == "Draft" else {"passed": True, "problems": [], "fixes": []}
            usage = pytypes.SimpleNamespace(total_token_count=1, prompt_token_count=1, candidates_token_count=1,
                                            thoughts_token_count=0, cached_content_token_count=0)
            return pytypes.SimpleNamespace(parsed=schema.model_validate(data), usage_metadata=usage)
    monkeypatch.setattr(gemini.Gemini, "_make_client", lambda self, key: Client(key))
    monkeypatch.setattr(generate, "load_syllabus", lambda source: (SYL, CTS))
    monkeypatch.setenv("GEMINI_API_KEY2", "free")
    monkeypatch.delenv("GITHUB_STEP_SUMMARY", raising=False)
    monkeypatch.delenv("GITHUB_OUTPUT", raising=False)
    monkeypatch.setattr(sys, "argv", ["generate.py", "--dry-run", "--source", str(tmp_path / "src"), "--catalogue",
                                      str(cat), "--out", str(tmp_path / "out"), "--count", "1", "--level", "SL",
                                      "--kind", "short", "--marks", "6", "--scheduled", "--free-only"])
    generate.main()
    saved = list((tmp_path / "out").glob("*/question.yaml"))
    assert len(saved) == 1 and yaml.safe_load(saved[0].read_text())["source"]["scheduled"] is True


# ------------------------------------------------------------------ item-by-item set review, cues, light calls
SET_TARGET = {"level": "SL", "kind": "mcq-set", "paper": 1, "marks": 5, "difficulty": 2, "statements": ["A2.1.1"]}


def run_set(replies, cfg=None):
    seen = []

    class Gem(FakeGemini):
        def ask(self, contents, schema, temperature=None, **kw):
            seen.append((schema.__name__, kw.get("light", False)))
            return super().ask(contents, schema, temperature, **kw)
    gem = Gem(replies)
    log = {"steps": []}
    q, result = generate.write_one(gem, SET_TARGET, None, [], cov(), P1_SYL, HL_CTS, cfg or CFG, "", [], log)
    return q, result, seen, log


def test_set_rewrites_one_item_and_drops_a_hopeless_one():
    draft = to_mcq_draft(mcq_yaml())
    new_b = dict(draft["items"][1], stem="Using Table 1, which bottle holds the most water per gram of plastic?")
    hopeless = ["wrong key", "recall", "cue"]                     # 3 major problems: dropped, not rewritten
    q, result, seen, log = run_set([draft, set_review({"b": ["weak distractor"], "d": hopeless}),
                                    {"items": [new_b]}, set_review()])
    assert result == "passed (4 of 5 items kept)" and q["marks"] == 4
    assert [it["label"] for it in q["items"]] == ["a", "b", "c", "d"]
    assert q["items"][1]["stem"].startswith("Using Table 1, which bottle")
    assert seen == [("MCQDraft", False), ("SetReview", False), ("MCQItems", True), ("SetReview", False)]
    import notes
    assert "Item (d): wrong key" in notes.problems_in(log)


def test_set_keeps_passing_items_without_another_review_when_only_dropping():
    q, result, seen, _ = run_set([to_mcq_draft(mcq_yaml()), set_review({"e": ["a", "b", "c"]})])
    assert result == "passed (4 of 5 items kept)" and len(seen) == 2


def test_set_fails_when_too_few_items_pass():
    bad = {lab: ["x", "y", "z"] for lab in "abc"}
    q, result, seen, _ = run_set([to_mcq_draft(mcq_yaml()), set_review(bad)])
    assert q is None and "2 of 5 items passed" in result and len(seen) == 2


def test_set_problems_mean_one_full_revision():
    draft = to_mcq_draft(mcq_yaml())
    q, result, seen, _ = run_set([draft, set_review(set_problems=["the table contradicts the text"]), draft,
                                  set_review()])
    assert result == "passed" and seen[2] == ("MCQDraft", True)


def test_minor_problems_alone_pass_and_hopeless_drafts_are_not_revised():
    good_d = json.loads((ROOT / "tests" / "fixtures" / "good_draft.json").read_text())
    q, result, gem = run_fake([good_d, {"passed": False, "problems": [], "minor_problems": ["polish"], "fixes": []}])
    assert result == "passed"
    q, result, gem = run_fake([good_d, {"passed": False, "problems": list("abcdef"), "fixes": []}])
    assert q is None and "too many problems" in result and gem.calls == 2


def test_answers_are_spread_and_numbers_ordered():
    items = [{"label": k, "stem": "s?", "options": ["w", "x", "y", "z"], "answer": "D", "explanation": "z fits"}
             for k in "abcd"]
    items.append({"label": "e", "stem": "s?", "options": ["12 N", "3 N", "7.5 N", "40 N"], "answer": "C",
                  "explanation": "7.5 N is the moment divided by the distance"})
    items.append({"label": "f", "stem": "s?", "options": ["w", "x", "y", "z"], "answer": "D",
                  "explanation": "B is wrong because it ignores friction"})
    convert.balance_answers(items, "seed")
    assert items[4]["options"] == ["3 N", "7.5 N", "12 N", "40 N"] and items[4]["answer"] == "B"
    assert items[5]["answer"] == "D" and items[5]["options"] == ["w", "x", "y", "z"]     # names letters: left alone
    assert all(it["options"]["ABCD".index(it["answer"])] in ("z", "7.5 N") for it in items)
    letters = [it["answer"] for it in items]
    assert max(letters.count(x) for x in "ABCD") <= 2


def test_cue_checks():
    item = {"label": "", "stem": "Which fixing suits the wardrobe's removable shelves?", "explanation": "e",
            "options": ["A housing joint glued in place", "A dowel joint glued in place",
                        "A mortise and tenon joint", "Shelf pins, so shelves stay removable"], "answer": "D"}
    errors = extra_checks.check_mcq({"items": [item]})
    assert any("repeats the stem's wording" in e for e in errors)
    item = dict(item, options=["Steel", "Pine", "Glass", "Aluminium alloy, because it resists corrosion outdoors"],
                stem="Which material?", answer="D")
    assert any("longest" in e or "much longer" in e for e in extra_checks.check_mcq({"items": [item]}))


def test_gemini_light_calls_use_less_thinking(monkeypatch):
    import types as pytypes
    import gemini
    from schema import Review
    configs = []

    class Client:
        def __init__(self, key):
            self.models = pytypes.SimpleNamespace(generate_content=self.generate)

        def generate(self, model, contents, config):
            configs.append(config)
            usage = pytypes.SimpleNamespace(total_token_count=1, prompt_token_count=1, candidates_token_count=1)
            return pytypes.SimpleNamespace(parsed=Review(passed=True, problems=[], fixes=[]), usage_metadata=usage)
    monkeypatch.setenv("GEMINI_API_KEY", "k")
    monkeypatch.setattr(gemini.Gemini, "_make_client", lambda self, key: Client(key))
    gem = gemini.Gemini("pro", light_thinking_level="low")
    gem.ask(["x"], Review)
    gem.ask(["x"], Review, light=True)
    assert configs[0].thinking_config is None and str(configs[1].thinking_config.thinking_level).endswith("LOW")


def test_dropping_the_items_that_used_a_table_removes_the_table():
    hopeless = ["x", "y", "z"]
    q, result, seen, log = run_set([to_mcq_draft(mcq_yaml()), set_review({"b": hopeless, "d": hopeless})])
    assert result == "passed (3 of 5 items kept)", log["steps"][-1]
    assert not any("table" in b for b in q["stimulus"]) and len(seen) == 2


def test_unreferenced_tables_are_removed_and_the_rest_renumbered():
    def table(n):
        return {"table": {"caption": f"Table {n}: data {n}", "rows": [["a"], ["1"]]}}
    q = {"stimulus": [{"text": "Intro."}, table(1), table(2), table(3), {"text": "Table 3 shows the costs."}],
         "items": [{"stem": "Using Table 2, which?", "options": ["Table 2 row", "b", "c", "d"],
                    "explanation": "Read Table 2."}]}
    convert.drop_unreferenced_tables(q)
    captions = [b["table"]["caption"] for b in q["stimulus"] if "table" in b]
    assert captions == ["Table 1: data 2", "Table 2: data 3"]       # Table 1 removed; 3 kept (the text names it)
    assert q["items"][0]["stem"] == "Using Table 1, which?" and q["items"][0]["options"][0] == "Table 1 row"
    assert q["items"][0]["explanation"] == "Read Table 1." and q["stimulus"][-1]["text"] == "Table 2 shows the costs."


def test_reviewer_is_told_when_a_context_is_invented_on_purpose():
    r = generate.reviewer_prompt(mcq_yaml(), SET_TARGET, P1_SYL, fictional=True)
    assert generate.FICTIONAL_NOTE in r
    assert generate.FICTIONAL_NOTE not in generate.reviewer_prompt(mcq_yaml(), SET_TARGET, P1_SYL)
    seen = []

    class Gem(FakeGemini):
        def ask(self, contents, schema, temperature=None, **kw):
            seen.append(contents[-1])
            return super().ask(contents, schema, temperature, **kw)
    good_d = json.loads((ROOT / "tests" / "fixtures" / "good_draft.json").read_text())
    generate.write_one(Gem([good_d, {"passed": True, "problems": [], "fixes": []}]), TARGET, None, [], cov(), SYL,
                       CTS, CFG, "", [], {"steps": []})
    assert generate.FICTIONAL_NOTE in seen[1]
