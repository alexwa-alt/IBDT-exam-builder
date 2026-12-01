"""Tests for the Claude wrapper (scripts/generator/claude.py), with a fake client: no key, no network, no cost."""
import sys
import types as pytypes
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
sys.path.insert(0, str(ROOT / "scripts" / "generator"))

anthropic = pytest.importorskip("anthropic")
import claude  # noqa: E402
import convert  # noqa: E402
import generate  # noqa: E402
from gemini import QuotaError  # noqa: E402
from schema import Review  # noqa: E402


def _reply(parsed, stop="end_turn", read=0, write=0):
    usage = pytypes.SimpleNamespace(input_tokens=100, cache_read_input_tokens=read, cache_creation_input_tokens=write,
                                    output_tokens=50)
    return pytypes.SimpleNamespace(parsed_output=parsed, stop_reason=stop, usage=usage, model="claude-test")


class FakeStream:
    def __init__(self, reply):
        self.reply = reply

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def get_final_message(self):
        if isinstance(self.reply, Exception):
            raise self.reply
        return self.reply


def make(monkeypatch, replies, **kw):
    sent = []

    def stream(**request):
        sent.append(request)
        return FakeStream(replies.pop(0))

    client = pytypes.SimpleNamespace(beta=pytypes.SimpleNamespace(messages=pytypes.SimpleNamespace(stream=stream)))
    monkeypatch.setenv("ANTHROPIC_API_KEY", "test")
    monkeypatch.setattr(claude.Claude, "_make_client", lambda self, key: client)
    return claude.Claude("claude-test", **kw), sent


def test_needs_key(monkeypatch):
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    with pytest.raises(SystemExit):
        claude.Claude("claude-test")


def test_ask_returns_parsed_and_counts(monkeypatch):
    ok = Review(passed=True, problems=[], fixes=[])
    gem, sent = make(monkeypatch, [_reply(ok, read=900, write=0)])
    assert gem.ask(["Review this"], Review, temperature=0.2) is ok
    req = sent[0]
    assert req["output_format"] is Review and req["fallbacks"] == "default" and "temperature" not in req
    assert req["output_config"] == {"effort": "high"}
    assert gem.calls == 1 and gem.input_tokens == 1000 and gem.cached_tokens == 900 and gem.output_tokens == 50
    # 100 fresh at $4, 900 cached at $0.2, 50 out at $20 per million
    prices = [{"input": 4.0, "output": 20.0, "cached_input": 0.2, "cache_write": 5.0}]
    assert gem.cost(prices) == pytest.approx((100 * 4 + 900 * 0.2 + 50 * 20) / 1e6)


def test_files_sent_inline_and_cached_only_when_reused(monkeypatch, tmp_path):
    pdf = tmp_path / "s.pdf"
    pdf.write_bytes(b"%PDF-1.4 test")
    ok = Review(passed=True, problems=[], fixes=[])
    gem, sent = make(monkeypatch, [_reply(ok) for _ in range(4)])
    up = gem.upload(pdf)
    gem.ask([up, "Write a question"], Review)            # first use: not cached (it may never be reused)
    gem.ask(["Review it"], Review)
    gem.ask([up, "Write another"], Review)               # second use with the same schema: cached from now on
    from schema import Draft
    gem.ask([up, "Write a different kind"], Draft)       # another schema can't share that cache: first use again
    first, again, other = (sent[k]["messages"][0]["content"] for k in (0, 2, 3))
    assert first[0]["type"] == "document" and "cache_control" not in first[0]
    assert first[1] == {"type": "text", "text": "Write a question"}
    assert again[0]["cache_control"] == {"type": "ephemeral", "ttl": "5m"}
    assert "cache_control" not in other[0]


def test_runs_of_one_type_cache_from_the_first_use(monkeypatch, tmp_path):
    pdf = tmp_path / "s.pdf"
    pdf.write_bytes(b"%PDF-1.4 test")
    gem, sent = make(monkeypatch, [_reply(Review(passed=True, problems=[], fixes=[]))])
    gem.cache_from_first_use = True
    gem.ask([gem.upload(pdf), "x"], Review)
    assert sent[0]["messages"][0]["content"][0]["cache_control"]["type"] == "ephemeral"


def test_cut_off_reply_is_retried(monkeypatch):
    ok = Review(passed=True, problems=[], fixes=[])
    gem, _ = make(monkeypatch, [_reply(None, stop="max_tokens"), _reply(ok)])
    assert gem.ask(["x"], Review) is ok and gem.calls == 2


def test_refusal_fails_the_question(monkeypatch):
    gem, _ = make(monkeypatch, [_reply(None, stop="refusal")])
    with pytest.raises(RuntimeError):
        gem.ask(["x"], Review)


def test_no_credit_stops_the_run(monkeypatch):
    import httpx2 as httpx
    resp = httpx.Response(400, request=httpx.Request("POST", "https://api.anthropic.com/v1/messages"))
    err = anthropic.BadRequestError("Your credit balance is too low to access the Anthropic API.", response=resp,
                                    body=None)
    gem, _ = make(monkeypatch, [err])
    with pytest.raises(QuotaError):
        gem.ask(["x"], Review)


def test_call_cap(monkeypatch):
    ok = Review(passed=True, problems=[], fixes=[])
    gem, _ = make(monkeypatch, [_reply(ok)], max_calls=1)
    gem.ask(["x"], Review)
    assert not gem.has_budget()
    with pytest.raises(QuotaError):
        gem.ask(["x"], Review)


def test_generated_by_follows_model():
    from test_generator import TARGET, good
    q = convert.to_question(good(), "stool", target=TARGET, case_study=None, model="claude-opus-5-5")
    assert q["source"]["generated_by"] == "claude"


def _main(tmp_path, monkeypatch, *extra):
    import json
    from schema import Draft
    from test_generator import CTS, SYL
    (tmp_path / "src" / "questions").mkdir(parents=True)
    cat = tmp_path / "cat.json"
    cat.write_text(json.dumps([{"reference": "R1", "product": "p", "text": "t", "suits_topics": ["A1.1"]}]))
    draft = json.loads((ROOT / "tests" / "fixtures" / "good_draft.json").read_text())

    def stream(**request):
        schema = request["output_format"]
        data = draft if schema is Draft else {"passed": True, "problems": [], "fixes": []}
        return FakeStream(_reply(schema.model_validate(data)))
    client = pytypes.SimpleNamespace(beta=pytypes.SimpleNamespace(messages=pytypes.SimpleNamespace(stream=stream)))
    monkeypatch.setattr(claude.Claude, "_make_client", lambda self, key: client)
    monkeypatch.setattr(generate, "load_syllabus", lambda source: (SYL, CTS))
    monkeypatch.setenv("ANTHROPIC_API_KEY", "test")
    monkeypatch.delenv("GITHUB_STEP_SUMMARY", raising=False)
    monkeypatch.delenv("GITHUB_OUTPUT", raising=False)
    monkeypatch.setattr(sys, "argv", ["generate.py", "--engine", "claude", "--dry-run", "--source",
                                      str(tmp_path / "src"), "--catalogue", str(cat), "--out", str(tmp_path / "out"),
                                      "--count", "1", "--level", "SL", "--kind", "short", "--marks", "6", *extra])
    return generate.main()


def test_claude_run_end_to_end(tmp_path, monkeypatch):
    import json
    import yaml
    assert _main(tmp_path, monkeypatch) == 0
    saved = list((tmp_path / "out").glob("*/question.yaml"))
    assert len(saved) == 1
    source = yaml.safe_load(saved[0].read_text())["source"]
    assert source["generated_by"] == "claude" and source["model"] == "claude-opus-5-5"
    log = json.loads(next((tmp_path / "out").glob("log_*.json")).read_text())
    assert log["engine"] == "claude" and log["key_used"] == "ANTHROPIC_API_KEY"


def test_claude_never_runs_on_schedule(tmp_path, monkeypatch):
    assert _main(tmp_path, monkeypatch, "--scheduled") == 1
    assert not (tmp_path / "out").exists()


def test_light_calls_use_revision_effort(monkeypatch):
    ok = Review(passed=True, problems=[], fixes=[])
    gem, sent = make(monkeypatch, [_reply(ok), _reply(ok)], revision_effort="medium")
    gem.ask(["x"], Review)
    gem.ask(["x"], Review, light=True)
    assert [r["output_config"]["effort"] for r in sent] == ["high", "medium"]


def test_specimen_as_text_is_a_cached_text_document(monkeypatch, tmp_path):
    txt = tmp_path / "s.txt"
    txt.write_text("[page 1]\nQuestion 1", encoding="utf-8")
    ok = Review(passed=True, problems=[], fixes=[])
    gem, sent = make(monkeypatch, [_reply(ok)])
    gem.cache_from_first_use = True
    gem.ask([gem.upload(txt, "text/plain"), "intro", "prompt"], Review)
    block = sent[0]["messages"][0]["content"][0]
    assert block["source"] == {"type": "text", "media_type": "text/plain", "data": "[page 1]\nQuestion 1"}
    assert block["cache_control"]["type"] == "ephemeral"


def test_test_mix_tries_every_type_at_both_levels(tmp_path, monkeypatch):
    import json
    _main(tmp_path, monkeypatch, "--test-mix")
    log = json.loads(next((tmp_path / "out").glob("log_*.json")).read_text())
    tried = [(q["target"]["level"], q["target"]["kind"]) for q in log["questions"]]
    assert tried == generate.TEST_MIX


def test_plain_text_specimen_is_the_default_and_pdf_can_be_asked_for(tmp_path, monkeypatch):
    import json
    assert generate.yaml.safe_load((ROOT / "generator.yaml").read_text())["claude"]["specimen_as_text"] is True
    _main(tmp_path, monkeypatch, "--specimen-as-pdf")
    log = json.loads(next((tmp_path / "out").glob("log_*.json")).read_text())
    assert log["specimen_as_text"] is False
