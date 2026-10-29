# keyboard-from-photo

One photo of a keyboard in, a 3D keyboard out, in the browser. A new part, built on the same
principles as [mug-from-photo](../mug-from-photo/README.md): a hand-checked gold set first, then
every change scored against it and kept only when the numbers get better.

Status: set up, nothing built yet. Start with [docs/approach.md](docs/approach.md).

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
└── eval/
    └── gold/              the gold set: openly licensed keyboard photos with checked answers
        ├── README.md      what a gold entry holds (gold.json) and how one is made and reviewed
        ├── gold.json      the entries: source, licence, credit, review, the checked answers
        ├── photos/        the photos (EXIF stripped, longest side at most 1920 px; made with the first)
        └── masks/         the keyboard's silhouette per photo (white = keyboard), checked by eye
```

Add folders as the work needs them, grouped by responsibility as in mug-from-photo (`app/`,
`training/`, `publishing/`, `tests/`), and keep this map current.

## Project-wide rules that apply here too

From the repository's [CLAUDE.md](../CLAUDE.md): every model call's usage goes to the token
ledger, tagged `keyboard` (a session working here runs `token-accounting/bin/tokenledger tag
keyboard` once; code passes `part="keyboard"`), so the part's share can be told apart; training, rendering and evaluation runs go through `time-tracking/bin/timelog run`;
all UI is in Swedish; nothing on a page shifts as it loads.
