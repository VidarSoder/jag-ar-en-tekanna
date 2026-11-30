# keyboard/1: the description of a keyboard

What the reader will output, the gold set is annotated in, and the builder will make a 3D
keyboard from. Why it is shaped this way, with sources: [../docs/taxonomy.md](../docs/taxonomy.md)
(section 13: the revision that made it hold every keyboard in the corpus).
Draft, revised 2026-10-29: it changes as the gold set and the reader show what it is missing.

## Layout

```
description/
├── README.md
├── keyboard-1.schema.json   the JSON Schema (draft 2020-12)
├── keycap-profiles.json     the builder's keycap profile table: height and tilt per row, each with basis and source
├── mechanisms.json          the builder's table of how each mechanism is built (25: MX and clones, hall-effect,
│                            optical, low profile, Choc, Alps, Topre, IBM, rubber dome, scissor, butterfly):
│                            parts, z-stack, cap-off and switch-out looks, stabilizers, sockets, plates, and the
│                            default chain and builds; every number with basis and source, unknowns null
├── mechanisms.schema.json   the shape of mechanisms.json
├── layouts/                 the layout library a description can name instead of listing keys (layout.ref):
│   ├── make-layouts.py      writes the two files below; NAMES_BY_LANGUAGE holds a language's own key names (German
│   │                        DIN: ⇧ ↵ alone, Strg, Entf, Pos 1; the numpad's "." in English), APPLE_F_ICONS the icons
│   │                        Apple's F1, F2 and F7-F12 print over the F number
│   ├── layouts.json         57 key arrays: the standard ones (QMK community layout names: fullsize, tkl, 75, 65, 60,
│   │                        hhkb, ortho 4x12; ANSI and ISO; full size and TKL also without Windows keys, the classic
│   │                        101/102-key boards) and Apple's (catalog:apple-magic-keyboard-ansi/-iso,
│   │                        catalog:apple-macbook-ansi/-iso: the 14.5 u boards since 2021, measured on a gold photo;
│   │                        catalog:apple-{magic-keyboard,aluminium,white}-numpad-ansi/-iso: the full-size ones, which
│   │                        the reader has no name for and pass 2 tells by the caps' places),
│   │                        each key with its ISO/IEC 9995 position or id; a key's own legend (Apple's modifiers)
│   │                        stands where the language tables have none; JIS full size and TKL (2026-11-10); and 27 of
│   │                        QMK's community layouts (`community`: tsangan, winkeyless, split Backspace, arrow and F13
│   │                        variants, TKL without F-row, 96 %, Alice, split_3x5_3, planck_mit, ortho_5x15, numpads),
│   │                        each the array most catalogue boards on it share (from catalog-layouts.json)
│   ├── legends.json         the legends each language prints at each position (US, UK, Swedish/Finnish,
│                            Norwegian, Danish, German) and the names on the other keys
│   ├── make-products.py     writes products.json from sources/; MEDIA_ROWS puts the media icons Keychron's K and Q
│   │                        caps print on F1-F12 (the F number small, as extra)
│   ├── products.json        product layouts: the keys of boards outside the standard layouts (split,
│   │                        column-stagger, contoured, vintage, gaming, steno, and every SweClockers-study
│   │                        board whose keys differ from a standard layout; 130 layouts), keyed by the
│   │                        layout.ref descriptions use, each with its legends, pitch, sources and confidence;
│   │                        a knob in a key's place is a key of kind encoder, knobs, rollers and dials on the
│   │                        case are the entry's controls (centre in u, diameterMm, source). Its order is kept
│   │                        and new layouts go at the end: the reader's layout names index it
│   ├── make-catalog-layouts.py  writes catalog-layouts.json from the owner's catalogue (training/sources/
│   │                        keyboard-catalog-2026-11-01.csv, its QMK folders) and QMK's keyboard data at a pinned commit
│   │                        (a sparse clone on the SSD, not in the repository)
│   ├── catalog-layouts.json the catalogue's 2,751 distinct QMK key arrays (3,333 boards), each key with its ISO/IEC 9995
│   │                        place or name from the default keymap, so legends follow the language as on layouts.json;
│   │                        each layout's form from its keys (ANSI/ISO by the key shapes), its size checked against the catalogue's form_factor. For the
│   │                        synthetic photos only (building/cli.mjs loads it beside layouts.json; the page never does)
│   └── sources/             what products.json is made from: qmk/ (QMK's info.json or keyboard.json and default
│                            keymap per board, GPL-2.0; newer ones fetched raw at a pinned commit of
│                            qmk/qmk_firmware or Keychron's fork, recorded in make-products.py QMK_PINNED),
│                            research/ (layouts from makers' firmware forks, VIA/Vial, manuals, spec sheets and
│                            measured product photos, each listing its sources), kle/ (keyboard-layout-editor
│                            samples, MIT)
├── standard/                standard-keyboard.json: SeeTangent's standard keyboard (a Swedish ISO TKL), built
│                            for a photo of a keyboard the reader cannot read yet (publishing/make-standard.py)
├── validate.py              checks the schema, examples/, corpus/, standard/, invalid/, keycap-profiles.json and
│                            mechanisms.json, and runs every valid instance through the default chain
├── examples/                eight full instances (as a reader or annotator would write them): Keychron Q1 ISO
│                            (Swedish; with internals), HHKB, Logitech G915 TKL (Nordic), Corne, IBM Model M
│                            (barrel plate), Logitech K120 (Nordic; membrane stack), a Swedish 60 % with caps
│                            pulled, a switch out and swapped caps, a 75 % with internals unknown
├── corpus/                  184 real keyboards (53 Apple), one structure-only instance each, chosen to stress the schema;
│                            its README lists each with what it stresses and what the draft could not say
└── invalid/                 24 instances that must be rejected, each saying why in its notes
```

## In short

- **Form** in four axes read from a photo: `size` (full-plus, 100 … 30, numpad, macropad),
  `arrangement` (row-stagger, alice, ortholinear, column-stagger, contoured, finger-cluster,
  freeform), `split` (unibody, split, modular), `height` (standard, high, low-profile, chiclet,
  flat). Optional detail for unusual boards: `blocks`, `integration`, `hands`, `entry`.
- **Layout** apart from legends: `layout.standard` (ansi, iso, jis, …) from key shapes;
  `keycaps.legends.language` (a BCP 47 tag, or nordic, blank …) from glyphs. ISO-Nordic is
  `iso` + a Nordic language.
- **Keys** named by ISO/IEC 9995 position; `layout.ref` names a known layout (`qmk:75_iso`,
  `kle:preset/…`), `keys[]` holds every key's place and size in units (1u = 19.05 mm), or, with
  `keysMode: patch`, only the keys that differ from the ref. Keys may have shapes (ISO / big-ass
  Enter by name, stepped, round, polygon), kinds (multiway, button, touch, encoder), displays,
  sensors and per-key profile, switch and colours.
- **3D**: `bodies[]` (halves, numpad, palm rests, lid, stand …, each with placement, tent, tilt,
  shell and how it is attached), `clusters[]` (key wells and thumb clusters with a surface and a
  pose) and a per-key `pose`. A plain board needs none of them.
- **Keys as they are**: `keys[].state` (complete, cap-missing, switch-missing, empty, unknown) and
  the cap actually on each key (legend, colour, profile; `capSwap` says where a moved, foreign or
  blank cap came from). `layout.ref` and the legend tables are defaults only, marked `assumed`.
- **Internals** (optional): `internals.mechanism` (a key of mechanisms.json), the layer `stack`,
  `plate`, `pcb`, `stabilizers`; switches add stem and housing colours and their LED. Without
  internals, or with `unknown`, the builder walks `mechanisms.json` `defaults.chain` (catalogue,
  description, visible cues, form, global) to a complete build and marks what it filled `assumed`.
- **Provenance** beside the values: a map from JSON Pointer to `seen | measured | spec | inferred |
  assumed` with confidence and reference. Gold entries add `checks[]`. `detail: full` (default)
  requires the photo-readable core (keycap profile, alpha colour, case colour); `detail: structure`
  is for catalogue and corpus records.
- **Still lossy** (`approximations`): freeform surfaces without a geometry file, artisan caps,
  printed artwork, flexible shapes, internals beyond `internals` (wiring, parts on the PCB), cables, wear.

The examples' spec numbers cite their sources; their colours and "seen" values are illustrative
and marked so. They are not gold. The corpus states structure from general knowledge; numbers in
it are cited or null. Taxonomy section 14 explains the internals, the default chain and its open gaps.

    mug-from-photo/training/.venv/bin/python keyboard-from-photo/description/validate.py
