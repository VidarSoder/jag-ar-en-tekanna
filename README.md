# Jag är en tekanna

## Token usage ledger

Every model request made on this project is recorded (token counts per
category, exact model id, provider request id) in
[`audit/token-ledger.jsonl`](audit/token-ledger.jsonl), an append-only,
hash-chained log. See [AUDIT.md](AUDIT.md) for the format and how a third party
can verify it.

Setup, once per clone:

```bash
bin/tokenledger install
```

Day to day:

```bash
bin/tokenledger report               # tokens per model
bin/tokenledger report --by day      # or: session, source; --format json|csv
bin/tokenledger verify --transcripts # check integrity and completeness
```

Claude Code sessions are recorded automatically via the hooks in
`.claude/settings.json`. For any other model or provider:

```bash
bin/tokenledger record --provider openai --model gpt-5 --request-id <id> --usage-json '<usage object>'
```

or from Python: `tokenledger.record_usage(provider, model, usage, request_id=...)`.

Only the Python 3 standard library is used. Tests: `python3 -m unittest discover tests`.
