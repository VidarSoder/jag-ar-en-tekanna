# keyboard-from-photo

One photo of a keyboard in, a 3D keyboard out, in the browser. A new part, built on the same
principles as [mug-from-photo](../mug-from-photo/README.md): a hand-checked gold set first, then
every change scored against it and kept only when the numbers get better.

The site will be called **SeeTangent** (SeeKopp's sibling; the owner's choice, 2026-10-29), on its
own Cloudflare Pages project and pages.dev address until a shared domain is bought, sharing the
cup site's setup (being coordinated with the mug session).

Status: the gold set (photos, checked masks) and the first 3D reference keyboards; no app yet.
Start with [docs/goal.md](docs/goal.md) and [docs/approach.md](docs/approach.md).

## Layout

```
keyboard-from-photo/
├── README.md              this map
├── docs/
│   ├── goal.md            what the gold set must hold before anything is built; the named boards
│   ├── sweclockers-study.md  the owner's study of what Swedish keyboard owners use: the priorities
│   ├── taxonomy.md        how keyboards are categorised (form, layout, keys, keycaps, switches, case), with sources
│   └── approach.md        how this part works and which of the project's tools it uses
├── description/           keyboard/1: the JSON Schema, examples and their check (own README)
├── training/              what training needs: openly licensed 3D models of keycaps, cases and keyboards
│                          (sources/models3d.json, every licence; the files in data/, git-ignored) (own README)
├── catalog/               sourced specs of the named models (boards.json), every number with its source (own README)
└── eval/
    ├── gold/              the gold set: openly licensed keyboard photos with checked answers (own README:
    │                      photos/, teacher/, masks/, gold.json, make-masks.py, review-sheet.py, make-gallery.py)
    └── references/        the 3D gold: our own model of each gold keyboard, measured from its photo and
                           scored against it (own README)
```

Add folders as the work needs them, grouped by responsibility as in mug-from-photo (`app/`,
`training/`, `publishing/`, `tests/`), and keep this map current.

## Project-wide rules that apply here too

From the repository's [CLAUDE.md](../CLAUDE.md): every model call's usage goes to the token
ledger, tagged `keyboard` (a session working here runs `token-accounting/bin/tokenledger tag
keyboard` once; code passes `part="keyboard"`), so the part's share can be told apart; training, rendering and evaluation runs go through `time-tracking/bin/timelog run`;
all UI is in Swedish; nothing on a page shifts as it loads.
