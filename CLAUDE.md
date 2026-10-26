# Hard rules

These rules apply to all work in this repository. They have no exceptions.
If one blocks you, stop and tell the user. Do not work around it.

## Folder structure

Every part of the project lives in its own folder, so it can be read and drilled
into on its own.

- The repository root holds only project-wide files (`README.md`, `CLAUDE.md`)
  and wiring that tools require at fixed paths (`.claude/`, `.githooks/`,
  `.github/`, `.gitattributes`, `.gitignore`). Nothing else goes at the root.
- Each part is a top-level folder named for what it does, in kebab-case
  (`token-accounting`, not `tokenAccounting`, `utils` or `misc`).
- Each part's folder has a `README.md` that says what the part is and maps its
  layout, so a reader knows where to go next. Keep that map current when you add,
  move or rename files.
- A part's code, data, docs and tests stay inside its folder. Wiring outside it
  is kept to thin entry points that call into the folder.
- Inside a part, group by responsibility (`sources/`, `enforcement/`, `docs/`,
  `records/`). Name files and folders for what they hold or do. No generic names
  like `helpers`, `misc`, `stuff`, `new` or `tmp`.

`.githooks/check-structure` enforces the root rules on every commit and in CI.

## Token accounting

The project's first requirement is an exact, auditable record of every token
spent and which model spent it. Full rules:
[token-accounting/docs/rules.md](token-accounting/docs/rules.md).

Never:
- edit, truncate, rewrite, reorder or delete `token-accounting/records/token-ledger.jsonl`.
  It is written only by `token-accounting/bin/tokenledger`, and corrections are
  `amend` entries. Moving it with `git mv` is the only other change allowed.
- skip git hooks (`--no-verify`, `commit -n`) or change `core.hooksPath`.
- rebase, cherry-pick, squash-rewrite, filter or force-push commits. Integrate with `git merge`.
- remove or weaken the monitoring setup: `token-accounting/policy.json`,
  `.githooks/*`, the hooks in `.claude/settings.json`, the merge driver in `.gitattributes`.
- estimate, round or invent token counts, or ask a model to count tokens.
  Counts come only from the usage the provider returned for that request.

Always:
- Any code in this project that calls a model (any provider) passes the response's
  usage to `tokenledger.record_usage(...)` right after the call, with the exact
  model id the provider returned (`response.model`, not the requested alias) and
  the provider's request/response id.
- Before reporting work as done, run `token-accounting/bin/tokenledger verify`,
  plus `verify-history` if you committed. A failure blocks the work.
- Commit only through the normal hooks. They check structure, sync and verify
  the ledger, and add the `Token-*` trailers.
