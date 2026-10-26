# Token usage audit

This project records every model request made while working on it (how many
tokens, and which model) in an append-only, hash-chained ledger:
[`audit/token-ledger.jsonl`](audit/token-ledger.jsonl). It is committed with
the code, so git history is also the history of the ledger.

This document is written so that someone who does not trust this project's
tooling can check the ledger on their own.

## Hard rules

These rules are normative. "Must" means a violation makes the record invalid,
and the tooling fails loudly rather than working around it.

### Counting rules

| # | Rule | Enforced by |
|---|---|---|
| R1 | One model request is one ledger key: provider + the provider's own response or request id. It is counted exactly once, however many times or places it appears. | dedupe on `key`; `verify` rejects a second `usage` entry for a key |
| R2 | Token counts must be the numbers the provider reported for that request. They are never estimated, rounded, tokenized locally, or produced by a model. | `raw_usage` stored verbatim; `verify` re-derives `tokens` from it |
| R3 | The final count is used: for streamed responses, the last report. An earlier partial count is superseded by an `amend` entry, never edited. | `sync`; amends only ever raise a count |
| R4 | The model is the exact model id the provider reported in the response (e.g. `claude-opus-5-5`), not an alias or the model that was requested. | taken from the response (`message.model`); `verify` rejects entries without one |
| R5 | Usage is attributed to the model that served it. Subagents, advisors and helpers count under their own model, never their parent's. | one entry per response, each with its own `model` |
| R6 | Categories are kept apart: `input`, `cache_creation_input`, `cache_read_input`, `output`, and `reasoning`, which is a subset of `output` and never added to totals. Total = input + cache_creation_input + cache_read_input + output. | normalizers; `verify` rejects reasoning > output |
| R7 | Records that involved no model call (Claude Code's `<synthetic>` messages) are not usage. | `claude_code.NON_API_MODELS` |
| R8 | Every model call made by this project, through any tool or provider, must be recorded. Claude Code is recorded automatically; project code must call `tokenledger.record_usage(...)` with each response; anything else uses `bin/tokenledger record`. | Claude Code hooks; `verify --transcripts` reports anything missing; CLAUDE.md for agents |
| R9 | The ledger is append-only. Nothing in it is changed or removed; corrections are new `amend` entries. | hash chain; `verify`; C4 below |

### Commit rules

From the first commit that contains [`audit/policy.json`](audit/policy.json),
every commit on every branch must satisfy these. `bin/tokenledger verify-history`
checks the whole history, and CI runs it on every push and pull request.

| # | Rule |
|---|---|
| C1 | The commit keeps `audit/policy.json`. Once in force, the policy cannot be switched off by deleting it. |
| C2 | The commit contains the full monitoring setup: the ledger, `.githooks/pre-commit` and `.githooks/commit-msg`, the `SessionStart`, `PreToolUse`, `Stop`, `SubagentStop` and `SessionEnd` hooks in `.claude/settings.json`, and the ledger merge driver in `.gitattributes`. |
| C3 | The ledger in the commit passes `verify`. |
| C4 | The ledger in the commit is its first parent's ledger plus appended lines, byte for byte. A merge keeps every request recorded on every parent. |
| C5 | The commit message ends with trailers matching the ledger in that commit, written by the `commit-msg` hook: |

```
Token-Ledger-Head: <hash of the last ledger entry>
Token-Ledger-Entries: <number of entries>
Token-Usage: <provider>/<model> requests=… input=… output=… cache_creation_input=… cache_read_input=… reasoning=…
```

There is one `Token-Usage` line per provider/model, with cumulative totals as of
that commit. The difference between two commits' trailers is the usage between them.

What follows from C4 and C5: commits are integrated with `git merge` (locally,
where the hooks and merge driver run), not rebased, cherry-picked or squashed.
Replayed commits keep trailers that no longer match their ledger. GitHub's
merge, squash and rebase buttons also create commits without the hooks, so
merge pull requests locally and push. Turn on branch protection for `main`
with the `token-ledger` check required, so a non-compliant push is visible
and blocked from protected branches.

Agents working in this repo also run under a `PreToolUse` guard
(`tokenledger/guard.py`). It refuses edits to the ledger, `--no-verify`,
hooks-path changes, force pushes and history rewrites before they happen.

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
