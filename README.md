# Jag är en tekanna

## Parts

| Folder | What it is |
|---|---|
| [`token-accounting/`](token-accounting/README.md) | Exact, auditable record of every token spent on this project and which model spent it |

Each part has its own README with its layout and commands. The rules for how
the repository is organized and how tokens are accounted for are in
[CLAUDE.md](CLAUDE.md).

## Repository wiring

| Path | Does |
|---|---|
| `.claude/settings.json` | Claude Code hooks (token recording, agent guard, setup check) |
| `.githooks/` | git hooks: structure check, ledger sync and verify, commit trailers |
| `.github/workflows/checks.yml` | CI: structure check, token-accounting checks, tests |
| `.gitattributes` | merge driver for the token ledger |

## Setup, once per clone

```bash
token-accounting/bin/tokenledger install
```

Claude Code sessions do this automatically at session start.
