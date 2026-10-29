# The keyboard catalogue

Sourced specs of the keyboard models the gold set names ([../docs/goal.md](../docs/goal.md)): size,
heights, typing angle, weight, case, mount, keycaps, switches, extras, colours, and whether a
Nordic ISO version is sold. A gold entry whose model is identified takes that model's numbers from
here, so a 3D board can be built at the right size; nothing in a gold answer is guessed from the
model name.

## Layout

```
catalog/
├── README.md     this page
└── boards.json   the models: `about` (conventions) and `models` (one entry per model, with its sources)
```

## An entry in boards.json

```json
{
  "id": "keychron-q1",
  "priority": 1,
  "brand": "Keychron",
  "model": "Q1",
  "variant": "the version the numbers are for",
  "releaseYear": null,
  "formFactor": "75",
  "layouts": ["ANSI", "ISO"],
  "nordicIso": {"value": true, "note": "what the source says", "source": "https://..."},
  "keyCount": null,
  "dimensionsMm": {"width": 327.5, "depth": 145, "heightFront": 20.7, "heightBack": 31.8, "height": null},
  "typingAngleDeg": 5.2,
  "weightG": 1724,
  "caseMaterial": "...", "mount": "...",
  "keycaps": {"profile": "...", "material": "...", "legends": "..."},
  "switches": [], "extras": [], "connectivity": [], "colours": [],
  "sources": [{"url": "https://...", "what": "which numbers this page gave"}],
  "notes": "conflicts between sources, what is with or without keycaps, versions not covered"
}
```

`dimensionsMm.width` is the long (left-right) side, `depth` front to back; `heightFront` and
`heightBack` are case heights, and `notes` says whether keycaps are included. A model sold in
several sizes keeps one block per size inside `dimensionsMm` (e.g. `"tkl": {...}`), and `variants`
where the source lists them. `priority` follows the named boards' order in the goal.

## The sources rule

Every number cites a source in the entry's `sources` (the manufacturer's page first, then reviews
and retailers), and `notes` records where sources disagree. A value no fetched source states is
`null`: never estimated, never filled in from a photo or a similar model. Unit conversions are
exact (1 in = 25.4 mm, 1 lb = 453.59237 g), rounded to 0.1. A value read from a search snippet of
the cited page, because the page itself could not be fetched, is flagged in `notes`.

The first version was gathered on 2026-10-29 from the pages listed in each entry.
