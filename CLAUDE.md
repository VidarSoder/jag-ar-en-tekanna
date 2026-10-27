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

## Language

- All UI is in Swedish, always: every text a user can see on a page (headings,
  labels, buttons, progress, messages, errors, check results, example names,
  alt texts and aria labels). Numbers are formatted the Swedish way (decimal comma,
  `toLocaleString("sv-SE")`).
- The repository's main `README.md` is written in Swedish.
- Code, comments, the parts' own docs and commit messages stay in English.
- Technical details that aren't Swedish (e.g. a validator's field path) never reach
  the UI; log them to the console instead.

## Frontend: no layout shift

- Nothing on a page ever moves because something loaded, appeared or changed. Every
  box has its final size and place in the HTML and CSS before any script runs; content
  that comes later fills a space already reserved for it, or is positioned over the
  layout (absolute or fixed) so it cannot push anything.
- Animations change only `transform` and `opacity`.
- Lighthouse's Cumulative Layout Shift is 0 on every screen size we design for (wide,
  tall, phone). A change that makes it anything else is not done.

## The "Hur funkar det" page stays true

- `mug-from-photo/app/hur-funkar-det.html` explains how the app works and states its
  numbers: what the shipped model was trained on, steps, passes, the data pool, reviews,
  results, sizes, and the tokens spent per model and task (from the token ledger). The numbers are never typed by hand: `mug-from-photo/publishing/make-about.mjs`
  computes them from the records (model, training run, labels, reviews, harness history,
  shipped files) and writes the page.
- The page may lag the records by at most twelve hours, so it is not remade on every commit
  while work goes on: regenerate it when it is older than that and the shipped model, the
  training data or labels, the harness results or the shipped files' sizes have changed.
  A change of technique (model, training, reading, building, viewing) updates the page's
  text too.
- `mug-from-photo/tests/about.test.mjs` fails when the page is more than twelve hours old
  (its `data-made` stamp) and its numbers differ from the records. A commit with that
  test failing is not done.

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

## Time tracking

Where the time goes is tracked in `time-tracking/records/time-log.jsonl`
([time-tracking/README.md](time-tracking/README.md)).
- Claude turns are timed automatically by hooks.
- Set the activity when the work changes: `time-tracking/bin/timelog activity "<part>: <what>"`.
- Every training, rendering or evaluation run goes through
  `time-tracking/bin/timelog run --activity "<part>: <what>" -- <command>`, so its
  wall time is logged even if it fails.
- Never edit or delete entries in the time log.
