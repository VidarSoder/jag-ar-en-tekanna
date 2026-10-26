# Token usage audit

This project records every model request made while working on it (how many
tokens, and which model) in an append-only, hash-chained ledger:
[`audit/token-ledger.jsonl`](audit/token-ledger.jsonl). It is committed with
the code, so git history is also the history of the ledger.

This document is written so that someone who does not trust this project's
tooling can check the ledger on their own.

## What is recorded, and when

| Source | How it gets in | When |
|---|---|---|
| Claude Code sessions in this repo (main agent and subagents, any model) | `.claude/settings.json` hooks run `bin/tokenledger hook` | after every turn (`Stop`), every subagent (`SubagentStop`), and at `SessionEnd` |
| Same, as a backstop | `.githooks/pre-commit` runs `sync` + `verify` and stages the ledger | every commit |
| Any other provider or tool | `bin/tokenledger record ...` or `tokenledger.record_usage(...)` from code | when the call is made |

Claude Code transcripts are read from `~/.claude/projects/<encoded repo path>*/`,
which covers sessions started in this repo and in worktrees inside it. Two
quirks of those transcripts are handled explicitly:

- One API response is written as several lines sharing one message id, and
  only the last carries the final output count. The ledger keeps the final count.
- Resumed or forked sessions copy earlier messages into new files. A message id
  is counted once, however many files it appears in.

Lines with model `<synthetic>` are created locally by Claude Code without
calling a model and are not recorded.

## Entry format (schema v1)

One JSON object per line. Every entry has:

| Field | Meaning |
|---|---|
| `v` | schema version (1) |
| `seq` | 0, 1, 2, … with no gaps |
| `prev` | `hash` of the previous entry (64 zeros for entry 0) |
| `hash` | SHA-256 of this entry's canonical JSON with the `hash` field removed |
| `recorded_at` | UTC time the entry was written |
| `kind` | `genesis` (entry 0 only), `usage`, or `amend` |

`usage` and `amend` entries also have:

| Field | Meaning |
|---|---|
| `key` | dedupe key, e.g. `anthropic:msg_…`; each key has exactly one `usage` entry |
| `provider`, `model` | who served the request and the exact model id they reported |
| `occurred_at` | when the request happened, as reported by the source |
| `request_id`, `message_id` | provider identifiers, usable to reconcile with provider billing |
| `tokens` | normalized counts, see below |
| `raw_usage` | the provider's usage object, verbatim |
| `normalizer` | the rule (`anthropic`, `openai`, `generic`) that turned `raw_usage` into `tokens` |
| `source` | what made the request (`claude-code` + version, session id, subagent id; or a tool name) |
| `evidence` | for transcript entries: file (relative to `~/.claude/projects`), line number, and SHA-256 of that exact line |
| `amends` | (`amend` only) `seq` of the entry it supersedes; the newest entry per key is the one in force |
| `merged_from` | (only after a branch merge) `seq` and `hash` of the entry on the other branch it came from |

Normalized `tokens` fields, all non-negative integers:

- `input`: uncached input tokens
- `cache_creation_input`: input tokens written to a prompt cache
- `cache_read_input`: input tokens read from a prompt cache
- `output`: output tokens, *including* reasoning/thinking
- `reasoning`: reasoning/thinking tokens, a subset of `output` (never add it to the total)

Total tokens processed = `input + cache_creation_input + cache_read_input + output`.
Providers price these categories differently, so the report keeps them apart.

An `amend` is written only when a later read of the same request shows a larger
final count (e.g. the ledger was synced while a response was still streaming).
Nothing is ever edited or deleted in place.

## Verifying

With this project's tooling:

```bash
bin/tokenledger verify                 # chain, hashes, field rules, tokens vs raw_usage
bin/tokenledger verify --transcripts   # also: every transcript message on disk is in the ledger with the same count, and every evidence line still hashes to what was recorded
bin/tokenledger report                 # totals per provider/model; --by day|session|source, --format json|csv
```

Without it. The canonical JSON form is Python's
`json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=False)`
encoded as UTF-8. This script checks the chain:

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

Totals straight from Claude Code transcripts, without the ledger (to compare with `report`):

```bash
cat ~/.claude/projects/-Users-vidar-personal-jag-ar-en-tekanna/*.jsonl \
  | jq -s '[.[] | select(.type=="assistant" and .message.model!="<synthetic>" and .message.usage)]
           | group_by(.message.id) | map(max_by(.message.usage.output_tokens))
           | group_by(.message.model) | map({model: .[0].message.model, requests: length,
               output: (map(.message.usage.output_tokens)|add)})'
```

(Add `*/subagents/*.jsonl` to include subagents. Messages copied across files have the same id and are grouped together.)

## What this does and does not prove

- **Tamper-evident, not tamper-proof.** Editing, deleting or reordering any entry
  breaks the chain. Someone with write access could still rebuild the whole
  chain from scratch. What prevents that from going unnoticed is outside
  the file. The ledger is committed and pushed, so a rewrite shows up as a
  changed history (`git log -p audit/token-ledger.jsonl`). Any head hash given
  to a third party, e.g. in a report, pins everything before it.
- **Provider reconciliation.** `request_id` / `message_id` are the provider's own
  identifiers. Usage exports from the provider console can be matched against
  them independently of anything on this machine.
- **Evidence expires.** Claude Code deletes transcripts after `cleanupPeriodDays`
  (default 30). The ledger keeps the numbers and the hash of each source line,
  but `verify --transcripts` can only check lines whose files still exist.
  Raise `cleanupPeriodDays` in `~/.claude/settings.json` to keep evidence longer.
- **Coverage.** Recorded: Claude Code sessions whose working directory is this
  repo or a worktree inside it, and anything passed to `record`. Not recorded
  automatically: sessions started elsewhere (add them with
  `bin/tokenledger sync --include <dir>`), and other tools or API calls that
  don't report to the ledger.
- **Tokens, not cost.** Prices change; `raw_usage` keeps everything needed
  (cache TTLs, service tier, speed) to price the requests later.

## Branches and merges

Each branch's ledger is its own valid chain. `bin/tokenledger install` registers
a git merge driver for the ledger. It keeps our side's chain unchanged and
appends any request only the other side recorded, re-chained, with
`merged_from` pointing to the original entry. The original entries stay in that
branch's history.
