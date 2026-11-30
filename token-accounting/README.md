# Token accounting

Records every model request made on this project (exact token counts per
category, the exact model id, and the provider's request id) in an
append-only, hash-chained ledger that a third party can verify.

## Start here

| I want to… | Read |
|---|---|
| know the rules every commit and every agent must follow | [docs/rules.md](docs/rules.md) |
| understand an entry in the ledger | [docs/ledger-format.md](docs/ledger-format.md) |
| check the ledger without trusting this code | [docs/third-party-verification.md](docs/third-party-verification.md) |
| see how usage gets recorded | [How recording works](#how-recording-works), below |

## Layout

```
token-accounting/
├── README.md                  this file
├── LICENSE                    MIT, for the code (scope: the main README)
├── policy.json                switches the commit rules on (removing it is itself a violation)
├── records/
│   ├── token-ledger-NNN.jsonl immutable sealed 50 MiB shards of the ledger (concatenated in order before token-ledger.jsonl)
│   ├── token-ledger.jsonl     the active tail of the ledger: one hash-chained JSON entry per line
│   └── session-parts.jsonl    which part each session works on (`tag`), for reports; appended only
├── bin/
│   └── tokenledger            command-line entry point
├── tokenledger/               the Python package (standard library only)
│   ├── cli.py                 commands: sync, record, report, verify, verify-history, doctor, …
│   ├── ledger.py              the hash chain: append, parse, verify
│   ├── providers.py           maps each provider's usage object to the common token fields
│   ├── parts.py               the part a usage belongs to: its session's tag, or `source.part`
│   ├── layout.py              where every file lives
│   ├── sources/
│   │   └── claude_code.py     reads usage from Claude Code session transcripts
│   └── enforcement/
│       ├── commit_rules.py    per-commit rules C1–C5, commit trailers, verify-history
│       └── agent_guard.py     blocks agent tool calls that would bypass the ledger
├── docs/                      rules, ledger format, third-party verification
└── tests/
```

Wiring outside this folder, kept at the locations the tools require:

| File | Does |
|---|---|
| `.claude/settings.json` | Claude Code hooks: record usage after every turn and subagent, run the agent guard, check setup at session start |
| `.githooks/pre-commit` | rebuild a merge's ledger that took the other side's order (`merge-check`), sync and verify the ledger, stage it |
| `.githooks/pre-merge-commit` | the same for merges git commits by itself; stops such a merge whenever its checks change the staged ledger, so `git commit --no-edit` finishes it |
| `.githooks/commit-msg` | add the `Token-*` trailers |
| `.gitattributes` | merge driver for the ledger |
| `.github/workflows/checks.yml` | CI: `verify`, `verify-history`, tests |

## Commands

```bash
token-accounting/bin/tokenledger report                 # tokens per provider/model
token-accounting/bin/tokenledger report --by day        # or: session, source, part; --format json|csv
token-accounting/bin/tokenledger report --part keyboard # only one part's usage (- for untagged)
token-accounting/bin/tokenledger tag keyboard           # this Claude Code session (and its subagents) counts towards keyboard
token-accounting/bin/tokenledger verify --transcripts   # integrity, and completeness vs transcripts on disk
token-accounting/bin/tokenledger verify-history         # every commit follows the rules
token-accounting/bin/tokenledger doctor --fix           # repair this clone's git setup
python3 -m unittest discover -s token-accounting/tests -t token-accounting
```

## How recording works

| Source | How it gets in | When |
|---|---|---|
| Claude Code sessions in this repo (main agent and subagents, any model) | hooks in `.claude/settings.json` run `tokenledger hook` | after every turn (`Stop`), every subagent (`SubagentStop`), and at `SessionEnd` |
| Same, as a backstop | `.githooks/pre-commit` runs `sync` + `verify` | every commit |
| Code in this project that calls a model | `tokenledger.record_usage(provider, model, usage, request_id=...)` | right after each call |
| Anything else | `tokenledger record --provider … --model … --usage-json '…'` | when the call is made |

## Parts

All usage goes into the one ledger and one total. To tell parts of the project apart later
(e.g. the keyboard work from the mug work), a session is tagged once with
`tokenledger tag <part>` (it reads `CLAUDE_CODE_SESSION_ID`; `--session` for another one).
Tags live in `records/session-parts.jsonl`, not in the ledger, because the ledger's entries
cannot change: a tag also covers what the session recorded before it was tagged, and the
session's subagents, which carry its session id. Project code passes `part=` to
`record_usage(...)` (or `--part` to `record`), stored as `source.part`. `report --by part`
groups by it; usage with no tag is `-`.

Claude Code transcripts are read from `~/.claude/projects/<encoded repo path>*/`,
which covers sessions started in this repo and in worktrees inside it. Two
quirks of those transcripts are handled explicitly:

- One API response is written as several lines sharing one message id, and only
  the last carries the final output count. The ledger keeps the final count.
- Resumed or forked sessions copy earlier messages into new files. A message id
  is counted once, however many files it appears in.

Lines with model `<synthetic>` are made locally by Claude Code without a model
call, and are not usage.
