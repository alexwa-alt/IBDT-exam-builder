"""The running record of what generating questions costs, shown as estimates in the website's Generate dialog.

Each run adds one entry per question it tried to Drive generation-log/costs.json: the question's type (e.g.
"HL-mcq-set"), its size (marks), whether it passed and was added, and the dollars and Gemini calls it used. Only
paid-key attempts are kept (the free key costs nothing, and runs started from the website use the paid key). The
file holds no question content. The nightly site build encrypts it into the site, where staff.js averages it.
"""
import datetime

FILE = "costs.json"
WINDOW = 30            # most recent paid attempts kept per type, so old prices and pass rates age out


def type_key(target):
    """'SL-short', 'HL-short', 'HL-challenge', 'SL-mcq', 'HL-mcq-set', ... (level and kind)."""
    return f"{target.get('level', 'SL')}-{target.get('kind', 'short')}"


def entry(log, date=None):
    """A cost record for one question's log entry, or None if it cost nothing (free key) or wasn't tried."""
    usd = float(log.get("cost_usd") or 0)
    target = log.get("target") or {}
    if usd <= 0 or not target:
        return None
    if target.get("batch"):        # a batch of stand-alone MCQs: size = questions tried, added = how many passed
        size, added = int(target["batch"]), len(log.get("ids") or [])
    else:
        size, added = int(target.get("marks") or 0), int(bool(log.get("id")))
    return {"type": type_key(target), "size": size, "added": added, "usd": round(usd, 4),
            "calls": int(log.get("calls") or 0), "date": date or datetime.date.today().isoformat(),
            **({"batch": True} if target.get("batch") else {})}


def update(old, logs, window=WINDOW, date=None):
    """The summary after adding this run's question logs. old: the previous file's contents (any shape)."""
    entries = []
    if isinstance(old, dict) and isinstance(old.get("entries"), list):
        entries = [e for e in old["entries"] if isinstance(e, dict) and e.get("type") and "usd" in e]
    entries += [e for e in (entry(log, date) for log in logs) if e]
    kept, seen = [], {}
    for e in reversed(entries):              # newest first: keep the last `window` of each type
        seen[e["type"]] = seen.get(e["type"], 0) + 1
        if seen[e["type"]] <= window:
            kept.append(e)
    kept.reverse()
    return {"updated": datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds"),
            "window": window, "entries": kept}
