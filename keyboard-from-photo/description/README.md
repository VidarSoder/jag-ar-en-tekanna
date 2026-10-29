# keyboard/1: the description of a keyboard

What the reader will output, the gold set is annotated in, and the builder will make a 3D
keyboard from. Why it is shaped this way, with sources: [../docs/taxonomy.md](../docs/taxonomy.md).
Draft, 2026-10-29: it changes as the gold set and the reader show what it is missing.

## Layout

```
description/
├── README.md
├── keyboard-1.schema.json   the JSON Schema (draft 2020-12)
├── validate.py              checks the schema and every example: valid, key count, provenance pointers
└── examples/                six instances: Keychron Q1 ISO (Swedish), HHKB, Logitech G915 TKL (Nordic),
                             Corne, IBM Model M, Logitech K120 (Nordic)
```

## In short

- **Form** in four axes read from a photo: `size` (100 … 40, numpad), `arrangement` (row-stagger,
  alice, ortholinear, column-stagger, contoured), `split`, `height` (standard, low-profile,
  chiclet). Edge cases are combinations, not new names.
- **Layout** apart from legends: `layout.standard` (ansi, iso, jis, …) from key shapes;
  `keycaps.legends.language` (sv-SE, nordic, …) from glyphs. ISO-Nordic is `iso` + a Nordic language.
- **Keys** named by ISO/IEC 9995 position (E00, D11, C10, B00 …); `layout.ref` names a QMK
  community layout (`qmk:75_iso`), `keys[]` holds every key's absolute place and size in units
  (1u = 19.05 mm), convertible to and from KLE and QMK.
- **Provenance** beside the values: a map from JSON path to `seen | measured | spec | inferred |
  assumed` with confidence and reference. Gold entries add `checks[]`: who checked what, how.
  Spec-only values (mount, switch feel, weight) are kept but never scored on photos.

The examples' spec numbers cite their sources; their colours and "seen" values are illustrative
and marked so. They are not gold.

    mug-from-photo/training/.venv/bin/python keyboard-from-photo/description/validate.py
