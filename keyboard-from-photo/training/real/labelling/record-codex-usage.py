"""Record one headless Codex run (`codex exec --json`) in the token ledger, one entry per model response.

    python3 record-codex-usage.py <stream.jsonl> [--note "..."] [--codex-home ~/.codex]

The stream's `thread.started` line names the thread; Codex's own session file for it
(`<codex home>/sessions/YYYY/MM/DD/rollout-*-<thread>.jsonl`) has a `token_usage_record` for every response, with the
response id and that response's usage (checked 2026-11-15: it adds up to the stream's `turn.completed` usage). The model
is the one the session's `turn_context` names, the only model id Codex writes down (the ChatGPT plan's responses carry
no other). Nothing is estimated: a run without a session file or without usage records exits 3, so that run-on-pro.sh
stops using Codex. Responses already in the ledger (a second call on the same stream) are skipped, not counted twice.
Exit 4 when the run ended on the plan's usage limit (its last `rate_limits` say a limit was reached), after recording.
"""

import argparse
import json
import subprocess
import sys
from pathlib import Path

LEDGER = Path(__file__).resolve().parents[4] / "token-accounting" / "bin" / "tokenledger"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("stream", type=Path)
    ap.add_argument("--note", default="real-photo review batch")
    ap.add_argument("--codex-home", type=Path, default=Path.home() / ".codex")
    a = ap.parse_args()

    thread, failed = None, None
    for line in a.stream.read_text(errors="replace").splitlines():
        try:
            event = json.loads(line)
        except ValueError:
            continue
        if event.get("type") == "thread.started":
            thread = event.get("thread_id")
        elif event.get("type") in ("turn.failed", "error"):
            failed = event
    if not thread:
        print(f"no thread in {a.stream}: nothing recorded", file=sys.stderr)
        return 3
    files = sorted((a.codex_home / "sessions").glob(f"*/*/*/rollout-*-{thread}.jsonl"))
    if len(files) != 1:
        print(f"{len(files)} session files for thread {thread}: nothing recorded", file=sys.stderr)
        return 3

    model, records, limits = None, [], None
    for line in files[0].read_text(errors="replace").splitlines():
        try:
            event = json.loads(line)
        except ValueError:
            continue
        payload = event.get("payload") or {}
        if event.get("type") == "turn_context":
            model = payload.get("model") or model
        elif event.get("type") == "token_usage_record" and payload.get("response_id") and payload.get("usage"):
            records.append((model, event.get("timestamp"), payload))
        elif isinstance(payload, dict) and payload.get("type") == "token_count" and payload.get("rate_limits"):
            limits = payload["rate_limits"]
    if not records or any(m is None for m, _, _ in records):
        print(f"no usage (or no model) in {files[0]}: nothing recorded", file=sys.stderr)
        return 3

    for model, at, rec in records:
        done = subprocess.run([sys.executable, str(LEDGER), "record", "--provider", "openai", "--model", model,
                               "--usage-json", json.dumps(rec["usage"], sort_keys=True), "--normalizer", "codex",
                               "--request-id", rec["response_id"], *(["--occurred-at", at] if at else []),
                               "--tool", "codex-exec", "--part", "keyboard",
                               "--note", f"{a.note}; codex thread {thread}"], capture_output=True, text=True)
        if done.returncode and "already recorded" in done.stderr:
            continue
        if done.returncode:
            print(done.stderr, file=sys.stderr)
            return 1
        print(done.stdout.strip())
    if failed:
        print(f"the run failed: {json.dumps(failed)[:300]}", file=sys.stderr)
    reached = limits and (limits.get("rate_limit_reached_type") or any(
        (limits.get(w) or {}).get("used_percent", 0) >= 100 for w in ("primary", "secondary")))
    return 4 if reached else (2 if failed else 0)


if __name__ == "__main__":
    sys.exit(main())
