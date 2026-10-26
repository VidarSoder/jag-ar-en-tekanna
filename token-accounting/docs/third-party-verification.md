# Verifying the ledger as a third party

This page is for someone who does not trust this project's tooling. Everything
here can be checked with Python's standard library, `jq` and `git`.

## 1. The hash chain

The canonical JSON form is Python's
`json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=False)`,
encoded as UTF-8. This script checks every entry and prints the head hash:

```python
import hashlib, json, sys
prev = "0" * 64
for i, line in enumerate(open(sys.argv[1], encoding="utf-8")):
    e = json.loads(line)
    body = {k: v for k, v in e.items() if k != "hash"}
    h = hashlib.sha256(json.dumps(body, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode()).hexdigest()
    assert e["seq"] == i and e["prev"] == prev and e["hash"] == h, f"entry {i} fails"
    prev = h
print("chain OK, head", prev)
```

## 2. The history

Every commit since the policy came into force states its ledger head in a
`Token-Ledger-Head` trailer:

```bash
git log --format='%h %(trailers:key=Token-Ledger-Head,valueonly)' -- token-accounting/records/token-ledger.jsonl audit/token-ledger.jsonl
git log -p --follow -- token-accounting/records/token-ledger.jsonl   # every change should add lines only
```

`token-accounting/bin/tokenledger verify-history` runs the full set of commit
rules ([rules.md](rules.md)).

## 3. Totals, straight from the source

With access to the Claude Code transcripts on the machine that did the work,
recompute the totals without the ledger and compare them with
`tokenledger report`:

```bash
cat ~/.claude/projects/-Users-vidar-personal-jag-ar-en-tekanna/*.jsonl \
  | jq -s '[.[] | select(.type=="assistant" and .message.model!="<synthetic>" and .message.usage)]
           | group_by(.message.id) | map(max_by(.message.usage.output_tokens))
           | group_by(.message.model) | map({model: .[0].message.model, requests: length,
               output: (map(.message.usage.output_tokens)|add)})'
```

Add `*/subagents/*.jsonl` to include subagents. Messages copied across files
share an id and are grouped together.

## What this does and does not prove

- **Tamper-evident, not tamper-proof.** Editing, deleting or reordering any
  entry breaks the chain. Someone with write access could still rebuild the
  whole chain from scratch. What would expose that is outside the file:
  the ledger is committed and pushed, every commit names its head hash, and
  any head hash handed to a third party pins everything before it.
- **Provider reconciliation.** `request_id` and `message_id` are the provider's
  own identifiers. Usage exports from the provider's console can be matched
  against them independently of anything on this machine.
- **Evidence expires.** Claude Code deletes transcripts after
  `cleanupPeriodDays` (default 30). The ledger keeps the numbers and the hash of
  each source line, but `verify --transcripts` can only check lines whose files
  still exist. Raise `cleanupPeriodDays` in `~/.claude/settings.json` to keep
  evidence longer.
- **Coverage.** Recorded automatically: Claude Code sessions whose working
  directory is this repo or a worktree inside it. Recorded by rule (R8): calls
  made by project code. Not recorded: sessions started elsewhere unless added
  with `tokenledger sync --include <dir>`, and tools that don't report to the
  ledger.
- **Tokens, not cost.** Prices change. `raw_usage` keeps everything needed to
  price the requests later (cache TTLs, service tier, speed).
