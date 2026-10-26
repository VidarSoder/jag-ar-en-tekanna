"""Ask DeepSeek (v4.1 flash, through opencode) about one image, and record what it cost.

Calls go through opencode's shared background service (`opencode run`, a few seconds
each), with the `label-review` agent from opencode/opencode.json: no tools, so it can only
look and answer. Usage is not taken from the run's output stream (the shared service can
end it before the usage event) but from opencode's own database, where every finished
assistant message keeps the exact tokens, cost, provider and model. Each one is recorded
in the project's token ledger right after the call (CLAUDE.md), keyed by its message id,
with `tool` saying what it was for. `reconcile()` records any label-review message the
ledger is still missing (a call cut off midway, say).
"""

import json
import os
import sqlite3
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[2]
sys.path.insert(0, str(REPO / "token-accounting"))
import tokenledger  # noqa: E402
from tokenledger.ledger import LedgerError  # noqa: E402

OPENCODE = os.environ.get("OPENCODE", os.path.expanduser("~/.opencode/bin/opencode"))
DB = Path(os.path.expanduser("~/.local/share/opencode/opencode.db"))
MODEL = "opencode-go/deepseek-v4.1-flash"
AGENT = "label-review"


def _messages(where, args):
    with sqlite3.connect(f"file:{DB}?mode=ro", uri=True, timeout=30) as db:
        rows = db.execute(f"select id, session_id, data from session_message where type = 'assistant' and {where}", args).fetchall()
    return [(mid, sid, json.loads(data)) for mid, sid, data in rows]


def _already(mid, sid, data):
    """Recorded already: under this message id, or (calls recorded by hand, by part id)
    an entry naming this session with exactly this usage."""
    ledger = REPO / "token-accounting" / "records" / "token-ledger.jsonl"
    for line in ledger.read_text().splitlines():
        e = json.loads(line)
        if e.get("request_id") == mid:
            return True
        if sid in json.dumps(e.get("source", {})) and e.get("raw_usage") == data["tokens"]:
            return True
    return False


def _record(mid, sid, data, purpose):
    """One finished assistant message -> one ledger entry. Returns its tokens, or None if
    it is not finished yet or already recorded."""
    if "tokens" not in data or not data.get("time", {}).get("completed") or _already(mid, sid, data):
        return None
    when = datetime.fromtimestamp(data["time"]["completed"] / 1000, timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")
    try:
        return tokenledger.record_usage(data["model"]["providerID"], data["model"]["id"], data["tokens"], request_id=mid, normalizer="opencode",
                                        occurred_at=when, tool=f"mug-from-photo labeling: {purpose} (session {sid}, cost {data.get('cost', 0)} USD)")
    except LedgerError:
        return None  # already recorded


def ask(question, image, purpose, timeout=300):
    """image: a file to show, or None. Returns (answer text, [ledger tokens per model
    request], cost in USD as opencode reported it)."""
    attach = ["-f", str(image)] if image else []
    out = subprocess.run([OPENCODE, "run", "--agent", AGENT, "-m", MODEL, "--format", "json", *attach, question],
                         cwd=HERE / "opencode", env={**os.environ, "PWD": str(HERE / "opencode")},  # opencode finds its config from PWD
                         stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=timeout)  # opencode reads stdin when it is not a terminal
    text, session = [], None
    for line in out.stdout.splitlines():
        try:
            event = json.loads(line)
        except json.JSONDecodeError:
            continue
        session = session or event.get("sessionID")
        if event.get("type") == "text":
            text.append(event["part"].get("text", ""))
        elif event.get("type") == "error":
            raise RuntimeError(f"opencode: {event.get('error')}")
    if not session:
        raise RuntimeError(f"opencode gave no session ({out.returncode}): {out.stderr[-300:]}")
    steps, cost = [], 0.0
    for _ in range(40):  # the message is written as it finishes; wait for it
        rows = _messages("session_id = ?", (session,))
        if rows and all(d.get("time", {}).get("completed") for _, _, d in rows):
            break
        time.sleep(0.25)
    for mid, sid, data in rows:
        tokens = _record(mid, sid, data, purpose)
        if tokens:
            steps.append(tokens)
            cost += data.get("cost", 0) or 0
    return "".join(text), steps, cost


def reconcile():
    """Record every finished label-review message that the ledger does not have yet."""
    n = 0
    for mid, sid, data in _messages("json_extract(data, '$.agent') = ?", (AGENT,)):
        n += _record(mid, sid, data, "label-review call recorded by reconcile") is not None
    return n


def answer_json(text):
    """The JSON object in an answer (models sometimes wrap it in a code block)."""
    start, end = text.find("{"), text.rfind("}")
    try:
        return json.loads(text[start:end + 1]) if start >= 0 and end > start else None
    except json.JSONDecodeError:
        return None


if __name__ == "__main__":
    print(reconcile(), "label-review calls recorded")
