"""A small wrapper round the Gemini API (google-genai package): structured JSON replies, retries, a call cap.

Keys are read from environment variables (GitHub secrets), never from a file:
  GEMINI_API_KEY    the main (paid) key
  GEMINI_API_KEY2   optional backup (free-tier) key. It can use a different model (backup_model), e.g. Flash.

Normally the main key is tried first and the backup key is used when the main one is out of credit or has hit its
daily quota. With free_only=True (the nightly, scheduled run) the paid key is never used, even if it is set: only the
free key is tried, and the run stops when the free key's quota is used up.
"""
import json
import os
import time

KEY_VARS = ("GEMINI_API_KEY", "GEMINI_API_KEY2")


class QuotaError(RuntimeError):
    """Gemini refused because the quota is used up, or this run reached its own call limit."""


CREDIT_MSG = ("Gemini credit used up: the API key's prepaid credit or billing limit is spent. Top up or raise the "
              "limit at https://aistudio.google.com (your project -> Billing), then run again")


def out_of_credit(e):
    """True for 'payment required' (402) and prepaid-credit / billing errors from Gemini."""
    text = str(e).lower()
    return getattr(e, "code", None) == 402 or "prepayment" in text or "credits are depleted" in text \
        or "billing" in text and "resource_exhausted" in text


# Errors that mean Google never answered (the request timed out or the connection dropped). google-genai raises
# them from its HTTP library (httpx, httpx2 or aiohttp) rather than as an APIError, so match them by class name.
TRANSIENT_NAMES = {"TimeoutException", "ReadTimeout", "WriteTimeout", "ConnectTimeout", "PoolTimeout",
                   "TransportError", "ConnectError", "ReadError", "WriteError", "RemoteProtocolError",
                   "ServerDisconnectedError", "ClientOSError", "ClientConnectorError"}


def no_answer(e):
    """True if the request timed out or the connection failed, so it is worth sending again."""
    return isinstance(e, (TimeoutError, ConnectionError)) or \
        any(c.__name__ in TRANSIENT_NAMES for c in type(e).__mro__)


def daily_quota(e):
    text = str(e).lower()
    return getattr(e, "code", None) == 429 and "quota" in text and "per day" in text


class Upload:
    """A file to send with a request. It is uploaded lazily, once per key, because an uploaded file belongs to the
    key (project) that uploaded it and cannot be used after switching to the backup key."""

    def __init__(self, path, mime):
        self.path, self.mime = str(path), mime


class Gemini:
    def __init__(self, model, temperature=0.7, max_output_tokens=16000, max_calls=50, backup_model=None,
                 busy_fallback=None, backup_busy_fallback=None, timeout_s=600, free_only=False,
                 light_thinking_level=None):
        # One entry per key that is set: (secret name, key, model, busy fallback model, slot). slot 0 = main (paid),
        # 1 = backup (free); it picks the price used in cost(), whichever order the keys are tried in.
        slots = [(KEY_VARS[0], model, busy_fallback), (KEY_VARS[1], backup_model or model, backup_busy_fallback)]
        self.keys = [(v, os.environ.get(v, "").strip(), m, fb, i) for i, (v, m, fb) in enumerate(slots)]
        self.keys = [k for k in self.keys if k[1]]
        self.free_only = free_only
        if free_only:             # scheduled runs: never the paid key
            self.keys = [k for k in self.keys if k[4] == 1]
            if not self.keys:
                raise SystemExit("This run may only use the free Gemini key (GEMINI_API_KEY2), and it is not set. "
                                 "Add it as a repository secret; the paid key is kept for runs started by staff.")
        if not self.keys:
            raise SystemExit("GEMINI_API_KEY is not set. Add your Gemini API key as a repository secret.")
        self.temperature, self.max_output_tokens = temperature, max_output_tokens
        # Thinking level for "light" calls (repairs and revisions), e.g. "low"; None = the model's default.
        self.light_thinking_level = (light_thinking_level or "").strip().upper() or None
        # Longest wait for one reply. Without a limit a request Google never answers waits until GitHub stops the
        # job (45 minutes); with one it is sent again (up to 4 tries in all).
        self.timeout_s = timeout_s
        # calls = requests that came back with an answer (these are what Google bills and what the cap counts).
        # attempts = every request sent, including refusals (402 credit, 503 busy) and retries; reported only.
        self.max_calls, self.calls, self.attempts = max_calls, 0, 0
        self.tokens = self.input_tokens = self.output_tokens = 0
        # [input, output, cached input] tokens for the main and backup key (cost). Cached input is the part of the
        # input Google served from its cache (implicit caching), billed at the cheaper cached rate.
        self.usage = [[0, 0, 0], [0, 0, 0]]
        self.cached_tokens = self.thinking_tokens = 0
        self.call_log = []                     # one entry per answered call: model, input, cached, output, thinking
        self.key_index = -1
        self._next_key()

    def _make_client(self, key):
        from google import genai  # imported here so tests can run without the package
        # Preview models (e.g. gemini-3.1-pro-preview) are only served on the v1beta API, and newer versions of
        # the google-genai package default to v1, so ask for v1beta explicitly.
        options = {"api_version": "v1beta"}
        if self.timeout_s:
            options["timeout"] = int(self.timeout_s * 1000)     # google-genai takes milliseconds
        return genai.Client(api_key=key, http_options=options)

    def _next_key(self):
        """Move to the next key. Returns False when there is none left."""
        if self.key_index + 1 >= len(self.keys):
            return False
        self.key_index += 1
        name, key, self.model, self.busy_fallback, self.slot = self.keys[self.key_index]
        self.client = self._make_client(key)
        self._files = {}                       # uploads made with the previous key can't be used
        if self.key_index:
            kind = "paid" if self.slot == 0 else "backup"
            print(f"::warning::Switched to the {kind} Gemini key ({name}), model {self.model}.", flush=True)
        elif self.free_only:
            print(f"Scheduled run: free Gemini key only ({name}), model {self.model}; the paid key is not used.",
                  flush=True)
        return True

    def cost(self, prices):
        """Estimated US dollars: prices is a list of {input, output, cached_input} per million tokens, one per key.
        Thinking counts as output. Without a cached_input price, cached tokens are charged as ordinary input."""
        total = 0.0
        for i, used in enumerate(self.usage):
            used_in, used_out, cached = (list(used) + [0, 0, 0])[:3]
            if not (used_in or used_out):
                continue
            p = prices[min(i, len(prices) - 1)] or {"input": 0, "output": 0}
            cached_price = p.get("cached_input", p["input"])
            total += ((used_in - cached) * p["input"] + cached * cached_price + used_out * p["output"]) / 1e6
        return total

    def _busy_fallback(self):
        """Google says the model is busy: switch to this key's 'busy' fallback model once. Returns True if switched."""
        fallback = self.busy_fallback
        if not fallback or fallback == self.model:
            return False
        print(f"::warning::{self.model} is busy (Google 503); switching to {fallback}.", flush=True)
        self.model = fallback
        return True

    def has_budget(self, needed=1):
        """True if this run's call cap still allows `needed` more answered calls."""
        return self.calls + needed <= self.max_calls

    @property
    def key_name(self):
        return self.keys[self.key_index][0]

    def _refused(self, e):
        """Called when Gemini refuses for credit or daily quota: switch key if possible, else raise QuotaError."""
        reason = CREDIT_MSG if out_of_credit(e) else "Gemini daily quota used up"
        print(f"::warning::{self.key_name}: {reason.split(':')[0]}.", flush=True)
        if not self._next_key():
            raise QuotaError(reason + (" (on every key)" if len(self.keys) > 1 else "")) from e

    def upload(self, path, mime="application/pdf"):
        """A PDF to attach to requests. Checks now that it can be sent, so problems show up early."""
        item = Upload(path, mime)
        self._resolve(item)
        return item

    def _resolve(self, item):
        """The uploaded-file object for item with the current key (uploading it if needed)."""
        if not isinstance(item, Upload):
            return item
        while item.path not in self._files:
            try:
                self._files[item.path] = self.client.files.upload(file=item.path, config={"mime_type": item.mime})
            except Exception as e:  # noqa: BLE001
                if out_of_credit(e) or daily_quota(e):
                    self._refused(e)          # switches key and loops, or raises QuotaError
                    continue
                raise
        return self._files[item.path]

    def available_models(self):
        """Names of the models that can write text with this key (model names are not secret)."""
        try:
            return sorted(m.name.removeprefix("models/") for m in self.client.models.list()
                          if "generateContent" in (getattr(m, "supported_actions", None) or []))
        except Exception:  # noqa: BLE001
            return []

    def ask(self, contents, schema, temperature=None, light=False):
        """contents: list of strings and uploads. Returns an instance of the Pydantic schema.
        light: a repair or revision, which gets less thinking (light_thinking_level) to save output tokens."""
        from google.genai import errors, types
        if self.calls >= self.max_calls:
            raise QuotaError(f"reached this run's limit of {self.max_calls} Gemini calls")
        if self.attempts >= 4 * self.max_calls:   # backstop: failed requests are not capped above
            raise QuotaError(f"made {self.attempts} Gemini requests without enough answers; stopping")
        extra = {}
        if light and self.light_thinking_level:
            extra["thinking_config"] = types.ThinkingConfig(thinking_level=self.light_thinking_level)
        config = types.GenerateContentConfig(
            response_mime_type="application/json", response_schema=schema,
            temperature=self.temperature if temperature is None else temperature,
            max_output_tokens=self.max_output_tokens, **extra)
        delay, attempt, busy = 20, 0, 0
        while attempt < 4:
            parts = [self._resolve(c) for c in contents]
            self.attempts += 1
            try:
                r = self.client.models.generate_content(model=self.model, contents=parts, config=config)
                self.calls += 1               # only answered requests count towards the cap
            except errors.APIError as e:
                code = getattr(e, "code", None)
                if out_of_credit(e) or daily_quota(e):
                    self._refused(e)          # switched key: try the same request again
                    continue
                if code == 400 and extra and "thinking" in str(e).lower():
                    # This model doesn't take a thinking level: use its default for the rest of the run.
                    print(f"::warning::{self.model} does not accept thinking level {self.light_thinking_level}; "
                          "using its default.", flush=True)
                    self.light_thinking_level, extra = None, {}
                    config = types.GenerateContentConfig(
                        response_mime_type="application/json", response_schema=schema,
                        temperature=self.temperature if temperature is None else temperature,
                        max_output_tokens=self.max_output_tokens)
                    continue
                if code == 404:
                    raise SystemExit(f"Gemini model {self.model!r} was not found. Models this key can use: "
                                     f"{', '.join(self.available_models()) or '(could not list them)'}. "
                                     "Change 'model:' in generator.yaml.") from e
                attempt += 1
                # 503 = model overloaded. On the free key a 429 (free-tier rate limit) also counts as busy.
                busy = busy + 1 if code == 503 or (code == 429 and self.slot == 1) else 0
                if busy >= 2 and self._busy_fallback():
                    delay, attempt, busy = 20, 0, 0   # fresh retries on the other model
                    continue
                if code in (429, 500, 502, 503, 504) and attempt < 4:
                    time.sleep(delay)
                    delay *= 2
                    continue
                raise
            except Exception as e:  # noqa: BLE001 - only "no answer" errors are retried; others go up
                if not no_answer(e):
                    raise
                attempt += 1
                print(f"::warning::Gemini did not answer ({type(e).__name__}, limit {self.timeout_s} s); "
                      + ("retrying." if attempt < 4 else "giving up."), flush=True)
                if attempt < 4:
                    time.sleep(delay)
                    delay *= 2
                    continue
                raise RuntimeError(f"Gemini did not answer after {attempt} tries "
                                   f"(each waited up to {self.timeout_s} s)") from e
            attempt += 1
            usage = getattr(r, "usage_metadata", None)
            self.tokens += getattr(usage, "total_token_count", 0) or 0
            used_in = getattr(usage, "prompt_token_count", 0) or 0
            thinking = getattr(usage, "thoughts_token_count", 0) or 0
            used_out = (getattr(usage, "candidates_token_count", 0) or 0) + thinking
            cached = min(used_in, getattr(usage, "cached_content_token_count", 0) or 0)
            self.input_tokens += used_in
            self.output_tokens += used_out
            self.cached_tokens += cached
            self.thinking_tokens += thinking
            self.usage[self.slot][0] += used_in
            self.usage[self.slot][1] += used_out
            self.usage[self.slot][2] += cached
            self.call_log.append({"model": self.model, "schema": getattr(schema, "__name__", ""), "input": used_in,
                                  "cached": cached, "output": used_out, "thinking": thinking})
            if getattr(r, "parsed", None) is not None:
                return r.parsed
            try:
                return schema.model_validate(json.loads(r.text))
            except Exception:  # noqa: BLE001 - a cut-off or malformed reply: try once more
                if attempt < 4:
                    continue
                raise
        raise RuntimeError("Gemini did not return a usable reply")
