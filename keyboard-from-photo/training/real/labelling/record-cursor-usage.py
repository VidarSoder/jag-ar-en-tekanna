"""Record one headless Cursor run in the token ledger, from its own stream-json output.

    python3 record-cursor-usage.py <stream.jsonl> [--note "..."]

Cursor reports the model on its `system` line and, on its `result` line, the request id and the usage of the whole
session (checked 2026-11-09: seven requests in one run were all counted). Nothing is estimated: a stream without a
`result` line has no usage to record, which exits 3 so that run-on-pro.sh stops using Cursor. A connection retry during
the run is named in the entry's note, because the total's completeness across a retry is not established.
"""

import argparse
import collections
import json
import subprocess
import sys
from pathlib import Path

LEDGER = Path(__file__).resolve().parents[4] / "token-accounting" / "bin" / "tokenledger"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("stream", type=Path)
    ap.add_argument("--note", default="real-photo review batch")
    a = ap.parse_args()

    model, result, seen = None, None, collections.Counter()
    for line in a.stream.read_text(errors="replace").splitlines():
        try:
            event = json.loads(line)
        except ValueError:
            continue                                         # a non-JSON line from the CLI, e.g. a warning
        seen[event.get("type")] += 1
        if event.get("type") == "system" and event.get("subtype") == "init":
            model = event.get("model")
        elif event.get("type") == "result":
            result = event

    if not result or not model or not result.get("usage") or not result.get("request_id"):
        print(f"no usage reported by Cursor in {a.stream}: nothing recorded", file=sys.stderr)
        return 3
    usage = result["usage"]
    note = a.note + (f"; {seen['retry']} retry events in the stream" if seen["retry"] else "")
    subprocess.run([sys.executable, str(LEDGER), "record", "--provider", "cursor", "--model", model,
                    "--input", str(usage["inputTokens"]), "--output", str(usage["outputTokens"]),
                    "--cache-read-input", str(usage["cacheReadTokens"]),
                    "--cache-creation-input", str(usage["cacheWriteTokens"]),
                    "--request-id", result["request_id"], "--tool", "cursor-agent", "--part", "keyboard", "--note", note],
                   check=True)
    return 2 if result.get("is_error") else 0


if __name__ == "__main__":
    sys.exit(main())
