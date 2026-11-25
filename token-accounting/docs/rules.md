# Hard rules

These rules are normative. "Must" means a violation makes the record invalid,
and the tooling fails loudly rather than working around it. Agents get the same
rules, in short form, from the repository's [CLAUDE.md](../../CLAUDE.md).

## Counting rules

| # | Rule | Enforced by |
|---|---|---|
| R1 | One model request is one ledger key: provider + the provider's own response or request id. It is counted exactly once, however many times or places it appears. | dedupe on `key`; `verify` rejects a second `usage` entry for a key |
| R2 | Token counts must be the numbers the provider reported for that request. They are never estimated, rounded, tokenized locally, or produced by a model. | `raw_usage` stored verbatim; `verify` re-derives `tokens` from it |
| R3 | The final count is used: for streamed responses, the last report. An earlier partial count is superseded by an `amend` entry, never edited. | `sync`; amends only ever raise a count |
| R4 | The model is the exact model id the provider reported in the response (e.g. `claude-opus-5-5`), not an alias or the model that was requested. | taken from the response (`message.model`); `verify` rejects entries without one |
| R5 | Usage is attributed to the model that served it. Subagents, advisors and helpers count under their own model, never their parent's. | one entry per response, each with its own `model` |
| R6 | Categories are kept apart: `input`, `cache_creation_input`, `cache_read_input`, `output`, and `reasoning`, which is a subset of `output` and never added to totals. Total = input + cache_creation_input + cache_read_input + output. | `providers.py`; `verify` rejects reasoning > output |
| R7 | Records that involved no model call (Claude Code's `<synthetic>` messages) are not usage. | `sources/claude_code.py` |
| R8 | Every model call made by this project, through any tool or provider, must be recorded. Claude Code is recorded automatically; project code must call `tokenledger.record_usage(...)` with each response; anything else uses `tokenledger record`. | Claude Code hooks; `verify --transcripts` reports anything missing; CLAUDE.md for agents |
| R9 | The ledger is append-only. Nothing in it is changed or removed; corrections are new `amend` entries. Moving the file with `git mv` is allowed, because the bytes are unchanged and C4 compares content across paths. | hash chain; `verify`; C4 below |

## Commit rules

From the first commit that contains the policy file
([`token-accounting/policy.json`](../policy.json), or `audit/policy.json` before
everything moved into this folder), every commit on every branch must satisfy
these. `tokenledger verify-history` checks the whole history, and CI runs it on
every push and pull request.

| # | Rule |
|---|---|
| C1 | The commit keeps the policy file. Once in force, the policy cannot be switched off by deleting it. |
| C2 | The commit contains the full monitoring setup: the ledger, the CLI, `.githooks/pre-commit` and `.githooks/commit-msg`, the `SessionStart`, `PreToolUse`, `Stop`, `SubagentStop` and `SessionEnd` hooks in `.claude/settings.json`, and the ledger merge driver in `.gitattributes`. |
| C3 | The ledger in the commit passes `verify`. |
| C4 | The ledger in the commit is its first parent's ledger plus appended lines, byte for byte, wherever either commit keeps it. A merge keeps every request recorded on every parent. |
| C5 | The commit message ends with trailers matching the ledger in that commit, written by the `commit-msg` hook: |

```
Token-Ledger-Head: <hash of the last ledger entry>
Token-Ledger-Entries: <number of entries>
Token-Usage: <provider>/<model> requests=… input=… output=… cache_creation_input=… cache_read_input=… reasoning=…
```

There is one `Token-Usage` line per provider/model, with cumulative totals as of
that commit. The difference between two commits' trailers is the usage between them.

When the files are reorganized, `enforcement/commit_rules.py` keeps every
earlier layout in `LAYOUTS`, so each commit is checked against the layout it
actually had.

### What follows from C4 and C5

- Integrate branches with `git merge`, run locally where the hooks and the merge
  driver run. Rebasing, cherry-picking or squashing creates commits whose
  trailers no longer match their ledger.
- GitHub's merge, squash and rebase buttons also create commits without the
  hooks. Merge pull requests locally, then push.
- git calls the ledger merge driver only when both sides changed the ledger since
  their merge base. When only the other side did, git takes its ledger as it is,
  in its own order, which breaks C4. `tokenledger merge-check` (in `pre-commit`
  and `pre-merge-commit`) rebuilds such a ledger onto HEAD's chain.
- git (2.37, 2.39) commits a merge's tree from before `pre-merge-commit` ran, while
  `commit-msg` reads the index after it. So whenever that hook's checks change the
  staged ledger (a merge-check rebuild, or new usage `sync` records), it stops the
  merge, and `git commit --no-edit` finishes it with the ledger as staged.
  Otherwise the merge commit would leave those lines out while its trailers count
  them (C5), as `f0d047cfa9` (2026-11-16) did: its trailers count 4 requests
  that its ledger lacks; its child `ac06dbc895` carries them.
- That merge is let through C5's trailer test by name, with the owner's go on
  2026-11-17 (`C5_EXCEPTIONS` in `enforcement/commit_rules.py`, which names the
  ledger head its trailers count). It is held to this: its trailers are exactly
  those of a child's ledger cut at that head, and that child's ledger starts
  with its own byte for byte. So the trailers count only requests the next
  commit carries. No other commit may be added there.
- One merge from before the check existed is let through C4's append-only test by
  name (`C4_EXCEPTIONS` in `enforcement/commit_rules.py`): `8029fa4e58`, the
  2026-11-16 merge of the Air into the Pro. Its ledger is exactly its second
  parent's, and it keeps every request recorded on both parents; it is held to
  both of those. No other commit may be added there.
- One commit made where the `commit-msg` hook did not run is let through C5's
  trailer test by name, with the owner's go on 2026-11-25 (`C5_UNTRAILERED` in
  `enforcement/commit_rules.py`): `836ba55bff`, three time-log lines committed by
  Claude in the Mac Studio's checkout and merged into the Air and the Pro before
  `verify-history` ran. It is held to this: no Token-* trailers, one parent, and
  that parent's ledger byte for byte (it recorded no usage, so its children's
  trailers count everything). Commits are not made in that checkout any more.
  No other commit may be added there.

### Branch protection

Branch protection on `main` is **off**. This repository is private on a free
GitHub plan, and GitHub only offers branch protection and rulesets for private
repositories on paid plans. CI still runs on every push and pull request, and a
failing check is visible, but it cannot block a push.

To turn it on later (GitHub Pro, or a public repository), require the status
check named **`token-accounting`**, which is the CI job's name, and disallow
force pushes and branch deletion.

## Agent guard

Agents working in this repo run under a `PreToolUse` guard
([`enforcement/agent_guard.py`](../tokenledger/enforcement/agent_guard.py)). It
refuses, before they happen:

- edits to the ledger and shell commands that could write to it;
- skipping git hooks, or changing the hooks path;
- force pushes;
- rebases, cherry-picks and other history rewrites.

It is a backstop for agents. The rules above hold for everyone, and `verify`
and `verify-history` catch violations after the fact.
