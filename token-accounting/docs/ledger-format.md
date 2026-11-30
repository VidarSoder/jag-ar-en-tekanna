# Ledger format (schema v1)

[`records/token-ledger.jsonl`](../records/token-ledger.jsonl) has one JSON object
per line. Entries are never changed; new ones are only appended.

## Fields on every entry

| Field | Meaning |
|---|---|
| `v` | schema version (1) |
| `seq` | 0, 1, 2, … with no gaps |
| `prev` | `hash` of the previous entry (64 zeros for entry 0) |
| `hash` | SHA-256 of this entry's canonical JSON with the `hash` field removed |
| `recorded_at` | UTC time the entry was written |
| `kind` | `genesis` (entry 0 only), `usage`, or `amend` |

The genesis entry's `note` points to `AUDIT.md`, which is where these documents
were before they moved into `token-accounting/docs/`. The entry can't change,
so the note stays.

## Fields on `usage` and `amend` entries

| Field | Meaning |
|---|---|
| `key` | dedupe key, e.g. `anthropic:msg_…`; each key has exactly one `usage` entry |
| `provider`, `model` | who served the request, and the exact model id they reported |
| `occurred_at` | when the request happened, as reported by the source |
| `request_id`, `message_id` | provider identifiers, usable to reconcile with provider billing |
| `tokens` | normalized counts, see below |
| `raw_usage` | the provider's usage object, verbatim |
| `normalizer` | the rule in `providers.py` (`anthropic`, `openai`, `opencode`, `codex`, `generic`) that turned `raw_usage` into `tokens` |
| `source` | what made the request: `claude-code` with version, session id and subagent id; or a tool name, and optionally `part`, the project part that made it (see the README's Parts) |
| `evidence` | for transcript entries: file (relative to `~/.claude/projects`), line number, and SHA-256 of that exact line |
| `amends` | (`amend` only) `seq` of the entry it supersedes; the newest entry per key is the one in force |
| `merged_from` | (only after a branch merge) `seq` and `hash` of the entry on the other branch it came from |

## Token fields

All are non-negative integers.

| Field | Counts |
|---|---|
| `input` | uncached input tokens |
| `cache_creation_input` | input tokens written to a prompt cache |
| `cache_read_input` | input tokens read from a prompt cache |
| `output` | output tokens, *including* reasoning/thinking |
| `reasoning` | reasoning/thinking tokens, a subset of `output`; never add it to a total |

Total tokens processed = `input + cache_creation_input + cache_read_input + output`.
Providers price these categories differently, so reports keep them apart.

An `amend` is written only when a later read of the same request shows a larger
final count (e.g. the ledger was synced while a response was still streaming).

## Branches and merges

Each branch's ledger is its own valid chain. The merge driver (registered by
`tokenledger install`) keeps our side's chain unchanged and appends any request
only the other side recorded, re-chained, with `merged_from` pointing to the
original entry. The original entries stay in that branch's history.
git gives the driver each side's active file alone, so it reads a side that starts after
entry 0 behind the sealed shards in HEAD. A side whose file does not continue them (it
sealed shards of its own) stops the merge with the message "does not continue the sealed
shards"; nothing is changed. The merge driver that runs is the checked-out branch's own.

## Calls made through opencode (e.g. DeepSeek)

opencode reports each model request as a step: a `step-finish` part with `tokens`
(`input`, `output`, `reasoning`, `cache.read`, `cache.write`) and a `cost`. One step is
one model request, so its part id is the `request_id` (key `<provider>:<part id>`), and
`provider` / `model` are opencode's provider and model ids for it (e.g. `opencode-go` /
`deepseek-v4.1-flash`, as stored with the assistant message in opencode's database).
opencode does not keep the gateway's own response model id, so this is the closest record
there is. Its `input` excludes the cache and its `output` excludes the reasoning, which is
billed on top; the `opencode` rule adds the reasoning into `output`, checked against the
recorded cost. `source.tool` says what the call was for, and `source.note` (when recorded
by hand) the session and message ids and the cost.
