"""The reviewer's recent objections, shown to the writer so it stops making the same mistakes.

After every run, the problems the reviewer gave when it rejected a draft are added to Drive
generation-log/review_notes.json, grouped by question type (e.g. "HL-mcq-set"); the last KEEP of each type are
kept. The writer prompt for the next question of that type lists the most recent ones. The file holds only the
reviewer's short criticisms, never question text, and stays in the private Drive folder.
"""
FILE = "review_notes.json"
KEEP = 20          # objections kept per type
SHOW = 10          # shown to the writer


def problems_in(log):
    """The problems from every failed review in one question's log (single drafts and batches)."""
    out = []
    for step in log.get("steps") or []:
        if step.get("step") == "review" and not step.get("passed"):
            out += [str(p) for p in step.get("problems") or []]
        elif step.get("step") == "set_review":
            out += [str(p) for p in step.get("set_problems") or []]
            for r in step.get("items") or []:
                if not r.get("passed"):
                    out += [f"Item ({r.get('label')}): {p}" for p in r.get("problems") or []]
        elif step.get("step") == "batch_review":
            for r in step.get("reviews") or []:
                if not r.get("passed"):
                    out += [str(p) for p in r.get("problems") or []]
    return out


def update(old, logs):
    """The notes after adding this run's question logs. old: the previous file's contents (any shape)."""
    import costs
    notes = {k: [str(x) for x in v] for k, v in old.items() if isinstance(v, list)} if isinstance(old, dict) else {}
    for log in logs:
        target = log.get("target") or {}
        if not target:
            continue
        found = [p[:300] for p in problems_in(log)]
        if found:
            key = costs.type_key(target)
            notes[key] = (notes.get(key, []) + found)[-KEEP:]
    return notes


def block(notes, target):
    """The writer-prompt section for this target's type ('' if there are no notes yet)."""
    import costs
    recent = (notes or {}).get(costs.type_key(target)) or []
    if not recent:
        return ""
    return ("THE REVIEWER RECENTLY SENT BACK DRAFTS OF THIS KIND FOR THESE REASONS; DON'T REPEAT THEM\n" +
            "\n".join(f"- {p}" for p in recent[-SHOW:]))
