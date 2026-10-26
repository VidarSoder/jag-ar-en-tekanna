# Hard rules: token accounting

This project's first requirement is an exact, auditable record of every token
spent and which model spent it. The rules below are not optional and have no
exceptions. Full definitions are in [AUDIT.md](AUDIT.md#hard-rules).

## Never

- Never edit, truncate, rewrite, reorder or delete `audit/token-ledger.jsonl`.
  It is written only by `bin/tokenledger`. Corrections are `amend` entries.
- Never skip git hooks (`--no-verify`, `commit -n`) or change `core.hooksPath`.
- Never rebase, cherry-pick, squash-rewrite, filter or force-push commits that
  have already been pushed or that contain ledger changes. Integrate branches with `git merge`.
- Never remove or weaken the monitoring setup: `audit/policy.json`, `.githooks/*`,
  the hooks in `.claude/settings.json`, the merge driver line in `.gitattributes`.
  `verify-history` fails every commit that does.
- Never estimate, round or invent token counts, and never ask a model to count
  tokens. Counts come only from the usage the provider returned for that request.

## Always

- Any code in this project that calls a model (any provider) must pass the
  provider's response usage to `tokenledger.record_usage(...)` right after the
  call, with the exact model id the provider returned (`response.model`, not the
  alias that was requested) and the provider's request/response id.
- Before you report work as done, run `bin/tokenledger verify` (and
  `bin/tokenledger verify-history` if you committed). A failure blocks the work.
- If anything blocks or breaks the ledger, stop and tell the user. Do not work around it.
- Commit only through the normal hooks. They sync the ledger, verify it, and
  add the `Token-*` trailers that tie each commit to its ledger state.

## Commands

```bash
bin/tokenledger report                 # tokens per provider/model
bin/tokenledger verify --transcripts   # ledger integrity + completeness vs Claude Code transcripts
bin/tokenledger verify-history         # every commit follows the rules
bin/tokenledger doctor --fix           # repair this clone's git setup
python3 -m unittest discover tests
```
