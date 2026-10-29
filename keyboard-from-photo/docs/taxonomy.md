# Keyboard taxonomy for keyboard-from-photo (draft, 2026-10-29)

How to describe and categorise a physical keyboard so that (a) gold photos can be annotated with
checked answers, (b) a reader (segmentation + parametric fit) can output a description, and
(c) a builder can make a convincing 3D keyboard from it. The schema is
`description/keyboard-1.schema.json`; eight example instances are in `description/examples/`, and a
stress-test corpus of 184 real keyboards (53 of them Apple) is in `description/corpus/`.

**Revised 2026-10-29** after the owner asked that the schema hold every keyboard that exists: the
draft was tried against the corpus, and what it could not say was added (section 13). Sections 0-12
are the draft's research, updated where the revision changed a decision. Section 14 adds the
internals (how each mechanism is really built, `description/mechanisms.json`), the default chain
that always gives the builder a complete build, and keys described as they are (pulled, swapped,
missing).

Numbers in this file come from the source given next to them. Anything marked *(guess)* or
*(general knowledge, not verified)* has no source yet and must not go into the catalogue as is.

---

## 0. Decisions in short

1. **Four independent coarse axes** that one photo can almost always answer:
   `form.size` (100 / 96 / tkl / 75 / 65 / 60 / 40 / numpad / macropad / other),
   `form.arrangement` (row-stagger / alice / ortholinear / column-stagger / contoured),
   `form.split` (unibody / split), `form.height` (standard / low-profile / chiclet).
   Edge cases are *combinations* of these axes, not new size names (HHKB = 60 + row-stagger +
   `layout.bottomRow: hhkb`; Corne = other + column-stagger + split; Planck = 40 + ortholinear).
2. **The physical layout is separate from the legends.** `layout.standard` (ansi / iso / jis /
   abnt2 / ks / none) is read from key *shapes*; `keycaps.legends.language` (sv-SE, fi-FI,
   nb-NO, da-DK, nordic, en-US, ...) is read from *printed glyphs*. ISO-Nordic is
   `standard: iso` + `language: sv-SE | fi-FI | nb-NO | da-DK | nordic`, first-class from day one.
3. **Keys are identified by ISO/IEC 9995-1 position codes** (E00, D11, C10, C11, B00 ...), so
   per-language legends and colourways attach by position on any size.
4. **Both a layout reference and a key array.** `layout.ref` names a known layout
   (`qmk:75_iso`, `qmk:60_hhkb`, `qmk:keyboards/keychron/q1v2/iso_encoder:LAYOUT_iso_83`);
   `keys` is the resolved, stateless array (kle-serial's deserialized model = QMK info.json's
   model + KLE's second rectangle). A reader may output only `ref` + the variant fields; the
   builder expands. KLE raw is an import/export format, not the storage format.
5. **Provenance per value, outside the values.** A `provenance` map keyed by JSON Pointer with
   `source: seen | measured | spec | inferred | assumed`, `confidence`, `by`, `ref`. The
   description itself stays plain (like `mug/1`) so the builder ignores provenance.
   Gold annotation adds a `checks` list: who checked which pointer, how, and the verdict.
   `not-visible` / `unsure` verdicts are excluded from scoring.
6. **Spec-only fields are kept but never scored on photos** (mount, switch feel, weight,
   keycap material, legend method in most photos).
7. **Shorthand and resolved form side by side, everywhere** (revision): `layout.ref` + variants vs
   `keys[]`; the `split` block vs `bodies[]`; a cluster's `surface` parameters vs per-key `pose`;
   a profile name vs `profileGeometry`. A reader fills the shorthand from one photo; a catalogue
   entry or a careful annotation fills the resolved form; the resolved form wins.
8. **N bodies, clusters and 3D poses** (revision): a keyboard is a set of bodies (halves, numpad,
   palm rests, lid, stand, key guard) with their own placement, tent and tilt; keys can be grouped
   into clusters with their own surface (key wells) and pose (thumb clusters); any key can carry a
   full 3D pose. Contoured, tented and 3D-printed boards are described, not approximated.
9. **A board is described as it is, key by key** (section 14): each key's `state` says whether
   its cap and switch are there, and its legend, colour and profile are the cap actually on it,
   never the layout's default. `layout.ref` and the legend tables only fill what the photo cannot
   show, marked `assumed`.
10. **Internals, and a build that never fails** (section 14): `internals` names how the board is
   built (a mechanism in `description/mechanisms.json`, the stack, plate, PCB, stabilizers), so
   the builder can assemble it part by part as it is really made. It is optional; without it the
   builder walks a defaults chain to a complete typical build and shows the result as assumed.

---

## 1. Standards and formats: adopt, adapt or skip

| Standard / format | What it gives | Verdict |
|---|---|---|
| ISO/IEC 9995-1 key position grid | Row letter + 2-digit column for every key: A = space-bar row, E = number-row, rows above from K, below from Z; E01 = the "1" key; column 00 = left of 1; B00 extends/sits by left Shift on ISO; C12 or D13 extend Enter; the space bar covers at least A04-A06 ([Wikipedia: ISO/IEC 9995](https://en.wikipedia.org/wiki/ISO/IEC_9995)) | **Adopt as-is** for key identity (`keys[].iso`). Free, stable, language-neutral. |
| ISO/IEC 9995-2 (alphanumeric section) | At least 47 graphic keys incl. space, minimum per row (E >= 12, D >= 12, C >= 11, B >= 10 incl. B00) ([Wikipedia](https://en.wikipedia.org/wiki/ISO/IEC_9995)) | Use as a sanity check for readers (a reading with 40 alpha keys on a row-stagger board is wrong). Full text is paid ([iso.org](https://www.iso.org/standard/88611.html)). |
| SS 66 22 41 (Swedish layout), SFS 5966 (Finnish) | The Swedish layout; SS 662241/T1:2006 adds name-writing characters ([SIS](https://www.sis.se/en/produkter/information-technology-office-machines/it-terminal-and-other-peripheral-equipment/ss662241t12006/)); Finland's SFS 5966 since 2008 ([MonsGeek guide](https://monsgeek.eu/blogs/guide/what-is-the-nordic-keyboard-layout-everything-you-need-to-know)) | Paid standards, not read. Use the de-facto Windows layouts instead: [KBDSW](https://kbdlayout.info/kbdsw), [KBDNO](https://kbdlayout.info/kbdno), [KBDDA](https://kbdlayout.info/kbdda). They give the legends by position (table in section 4). |
| KLE raw JSON (keyboard-layout-editor.com) | Rows of strings and property objects; properties carry over between keys (x, y, w, h, x2, y2, w2, h2, r, rx, ry, a, f, f2, fa, p, c, t, n, l, d, g, sm, sb, st) ([kle-serial index.ts](https://github.com/ijprest/kle-serial/blob/master/index.ts)) | **Import/export only.** Stateful and order-dependent, legend positions depend on the alignment flag `a`: cannot be validated per key. |
| kle-serial deserialized `Key` | Absolute x, y, width, height, x2, y2, width2, height2, rotation_angle/x/y, labels[12], color, textColor, profile ("DCS R1"; known SA, DSA, DCS, OEM, CHICKLET, FLAT), nub, stepped, decal, ghost ([kle-serial README](https://github.com/ijprest/kle-serial)) | **Adopt the geometry model** for `keys[]`. Its `profile` list is too short; labels[12] are too renderer-specific (we use main/shift/altgr/front). |
| QMK `info.json` layouts | Stateless key objects: matrix, x, y, w (default 1), h (default 1), label, encoder, hand; `r/rx/ry` listed as not yet implemented; ISO Enter is a single 1.25u x 2u key ([QMK info.json reference](https://docs.qmk.fm/reference_info_json)). 106 community layouts under `layouts/default` (e.g. 60_iso, 60_hhkb, 65_iso_blocker, 75_iso, tkl_iso, 96_iso, fullsize_iso, alice, split_3x6_3, ortho_4x12, numpad_6x4) (GitHub API listing, 2026-10-29) | **Adopt the community layout ids** as `layout.ref = qmk:<id>` and use per-board definitions as spec sources for key positions. Fix ISO Enter (add x2 -0.25, w2 1.5, h2 1) and rotations (missing for Corne's thumbs). QMK has no physical dimensions. |
| VIA / Vial definitions | KLE JSON inside `layouts.keymap`; top-left legend = `row,col`, bottom-right legend = `option,choice` for layout options; encoders as `e0`, `e1` centre labels ([VIA docs](https://www.caniusevia.com/docs/layouts)) | Useful source of *layout options* (split backspace, ISO/ANSI, bottom rows) for many commercial boards (Keychron, MonsGeek, Qwertykeys). Import via KLE. |
| ZMK physical layouts | `<&key_physical_attrs w h x y r rx ry>` in centi-key-units and centi-degrees ([ZMK docs](https://zmk.dev/docs/development/hardware-integration/physical-layouts)) | Same model as ours; divide by 100. Source for wireless split boards. |
| ergogen | Units `U` = 19.05 mm (MX), `u` = 19 mm, `cx` = 18 mm, `cy` = 17 mm (Choc) ([ergogen units](https://docs.ergogen.xyz/units)); zones/columns with stagger, splay, rotation | Source for column-stagger boards; `layout.pitchMm` mirrors its units. |
| KeyV2 (OpenSCAD keycap library) | Parametric keycap profiles with per-row total depth and top tilt in mm/deg: Cherry, OEM, DCS, SA, DSA, MT3, ASA, ... ([KeyV2 key_profiles](https://github.com/rsheldiii/KeyV2/tree/master/src/key_profiles)) | **Best open starting point for the builder's profile table**, but these are the library author's approximations ("an imperfect attempt to clone the MT3 profile"; Cherry "based off GMK keycap set"), not manufacturer specs. |

Where the existing ones fall short for us:
- None of them describe the **case** (material, bezels, wedge, key exposure, footprint) or
  **colourways** beyond a per-key colour. keyboard/1 adds those.
- None separate **physical layout from legend language** cleanly; KLE mixes them into labels,
  QMK has neither. We split them and attach legends by ISO position.
- None record **provenance or checks**. We add the pointer-keyed `provenance` map and `checks`.
- Keycap **row numbering is inconsistent** across the community: GMK/Cherry sets go
  "R1, 1, 2, 3, 4, 4 or R1, 1, 2, 3, 4, 5 from esc row to bottom row"
  ([deskthority, GMK ThinkCaps thread](https://deskthority.net/viewtopic.php?p=464439)), KeyV2's
  SA and Cherry number top-down, but its OEM/DCS put row 5 at the number/function row
  ([KeyV2 README](https://github.com/rsheldiii/KeyV2)). So `keys[].profileRow` stores the
  set's own label and the builder keeps a per-profile row map.

---

## 2. Form: four coarse axes

### 2.1 `form.size`: which blocks exist

Classify by **blocks present**, not exact key count (counts vary by ANSI/ISO and variants).
Key counts below are typical, for orientation.

| Value | Blocks | Typical keys | How to tell in a photo | QMK ids |
|---|---|---|---|---|
| `100` | alphas + gapped F-row + 6-key nav + inverted-T arrows + separate numpad | 104 ANSI / 105 ISO | three separate blocks right of the alphas | fullsize_ansi, fullsize_iso, fullsize_jis |
| `96` | same blocks pushed together; numpad integrated (incl. 1800 / 98%) | ~96-100; deskthority lists 1800 at ~101-104 ([Category:Keyboard form factors](https://deskthority.net/wiki/Category:Keyboard_form_factors)) | numpad present but no gap before it; arrows dropped into the numpad area | 96_ansi, 96_iso |
| `tkl` | 100% without numpad (TKL, 80%, F13 variants) | 87 ANSI / 88 ISO; deskthority gives 87 ([search summary of deskthority tables](https://deskthority.net/wiki/Category:Keyboard_form_factors)) | full nav block + arrows, nothing right of them | tkl_ansi, tkl_iso, tkl_f13_*, tkl_nofrow_* |
| `75` | F-row + alphas + arrows + one nav column, blocks touching | deskthority: 84 in one table, 81-88 in another ([75%](https://deskthority.net/wiki/75%25)) | F-row present, no nav block, a single 1u column at the right edge | 75_ansi, 75_iso |
| `65` | no F-row; arrows + one nav column | ~66-68 (64/66/68 variants) | no F-row, arrow keys present | 65_*, 66_*, 68_*, 64_* |
| `60` | alphanumeric block only (incl. HHKB) | ~61-64; HHKB 60 ([HHKB Professional](https://deskthority.net/wiki/HHKB_Professional)) | no F-row, no dedicated arrows (or arrows squeezed into the shift row: still 60/64) | 60_ansi, 60_iso, 60_hhkb, 60_*_tsangan/wkl, 60_jis, 60_abnt2 |
| `40` | no number row | ~40-50 | three letter rows + bottom row | ortho_4x12, planck_mit (as ortho) |
| `numpad` | stand-alone numpad | 17-24 | numpad block only | numpad_* |
| `macropad` | small programmable grid, no typing block | <= ~25 *(guess)* | grid without QWERTY | ortho_3x3, ortho_4x4 ... |
| `other` | does not map: split ergos (Corne, Lily58, Sofle, Ergodox, Moonlander), Kinesis Advantage, beam-spring terminals, laptops | - | - | split_3x6_3, ergodox |

Rule for ortholinear boards: 4 rows = `40`, 5 rows with number row = `60`, others `other`.
Rule for Alice/Arisu: the size of their blocks (almost all are `65`) with
`arrangement: alice`. Rule for "80%" boards (e.g. Wooting 80HE): `tkl` if they keep an F-row
and a nav block, else `75` *(the 80HE's exact blocks not verified)*.

### 2.2 `form.arrangement`

| Value | Definition | Examples | Photo cue |
|---|---|---|---|
| `row-stagger` | Rows offset sideways (Tab 1.5u, Caps 1.75u, Shift 2.25u/1.25u) | almost all | key columns slant left-to-right going down |
| `alice` | Row-staggered alphas split into two clusters angled inwards in one case. Deskthority: the innermost four columns on each hand split, separated and angled inwards; named after the TGR Alice; Arisu reintroduced arrow keys ([Alice layout](https://deskthority.net/wiki/Alice_layout)). Sellers use the names interchangeably ([keebtalk](https://www.keebtalk.com/t/arisu-alice-layout-catchall/12440?page=8)) | TGR Alice, Keychron Q8/V8, Arisu clones | V-shaped gap in the middle, two (or split) space bars |
| `ortholinear` | Straight grid | Planck, Preonic | columns perfectly vertical |
| `column-stagger` | Columns offset vertically | Corne ("3x6 column staggered keys and 3 thumb keys", [crkbd](https://github.com/foostan/crkbd)), Lily58, Sofle, Ergodox, Moonlander | vertical columns at different heights |
| `contoured` | Keys in 3D wells | Kinesis Advantage, Dactyl, Glove80, Maltron | concave key wells: clusters with `surface.kind: well` (and Dactyl-style curvature) |
| `finger-cluster` | Each finger has its own small cluster of multi-way keys (revision) | DataHand, Svalboard, CharaChorder, Azeron | no rows; cups or posts under the fingertips |
| `freeform` | Keys placed with no row or column logic (revision) | Braille writers, chord keysets, one-key pads | - |

### 2.3 `form.split`

`unibody` (one case, including Alice and Kinesis Advantage), `split` (two halves; then the
`split` shorthand or `bodies` is required) or `modular` (three or more pieces: a separate numpad,
modules, palm rests, a laptop lid; then `bodies` is required). Gap/splay are placement in the
photo, not product properties. All keys share one u coordinate system (as KLE draws the Ergodox);
each key names its `body` (or `half`). A body's `placement` moves it from where the layout source
draws it; `tentDeg` and `tiltDeg` tilt it; `attachment` says how it joins another body (rigid,
hinged with `openDeg`, magnetic, clip, cable, wireless, separate, flexible).

### 2.4 `form.height`

| Value | Definition | Examples | Photo cue |
|---|---|---|---|
| `standard` | MX-height switch + cap (and Topre, Alps, buckling spring) | Keychron Q, HHKB, Model M | tall caps, deep shadow under them |
| `low-profile` | low mechanical switches + low caps: Kailh Choc v1/v2, Logitech GL, Gateron LP | Logitech G915 ("low-profile mechanical switches", [Logitech](https://www.logitechg.com/en-us/products/gaming-keyboards/g915-tkl-wireless.html)), NuPhy Air, Lofree Flow *(the last two: general knowledge, not verified)* | thin board, caps a few mm high, switch housings often visible from the side |
| `chiclet` | scissor/butterfly, flat caps separated by a frame | Logitech MX Keys, Apple Magic Keyboard, laptops | flat square caps in holes in a top plate |
| `high` (revision) | clearly taller than MX | IBM beam spring, typewriter-style caps | tall stems or caps |
| `flat` (revision) | no or almost no travel, no separate caps | ZX81 membrane, roll-up silicone, touch surfaces | printed or moulded keys flush with the surface |

Low-profile pitch: Choc v1 boards often use 18 x 17 mm instead of 19.05 x 19.05 mm
(ergogen `cx`/`cy` above; deskthority notes Choc v1 keycaps are distributed smaller,
[Kailh PG1350](https://deskthority.net/wiki/Kailh_PG1350_series)). Choc v2 has an MX-compatible
stem. `layout.pitchMm` records the pitch.

---

## 3. Physical layout (`layout`)

### 3.1 `layout.standard`

| Value | Shape cues (what the reader looks for) | Source |
|---|---|---|
| `ansi` | Wide horizontal Enter (2.25u); wide left Shift (2.25u); `\|` key above Enter (1.5u) | [Region-specific layouts](https://deskthority.net/wiki/Region-specific_layouts) |
| `iso` | Tall inverted-L Enter spanning rows D-C; short left Shift (1.25u) + extra key B00; one extra key C12 in the Enter's notch; AltGr instead of right Alt | same; [ISO/IEC 9995](https://en.wikipedia.org/wiki/ISO/IEC_9995) (B00, C12) |
| `jis` | ISO-style Enter and left Shift; Backspace and right Shift each shortened by one key; short space bar with extra keys | [Region-specific layouts](https://deskthority.net/wiki/Region-specific_layouts) |
| `abnt2` | ISO-like plus an extra key left of a shortened right Shift; numpad + often split into + and a thousands separator | same |
| `ks` | Korean: ANSI-like with Hangul/Hanja keys by the space bar *(general knowledge, not verified: deskthority's page does not cover Korean)* | - |
| `none` | Ortho/ergo where Enter/Shift are ordinary 1u keys | - |
| `other` (revision) | A layout of its own: terminals, Space Cadet, home computers, POS grids | - |

ANSI vs ISO is the single most valuable layout call for this user base (Nordic ISO is mentioned
3x more than ANSI in the SweClockers study). It is visible in nearly every top or angled photo:
**Enter shape + the key between left Shift and Z.** Gold should check it on every photo.

### 3.2 Variants (each its own enum in the schema)

| Field | Values | Notes |
|---|---|---|
| `enter` | ansi, iso, big-ass, 1u, vertical, other, none | ISO Enter in KLE: w 1.25, h 2, x2 -0.25, w2 1.5, h2 1; big-ass Enter in KLE's 'ANSI 104 (big-ass enter)' preset: w 1.5, h 2, w2 2.25, h2 1, x2 -0.75, y2 1 ([layouts.json](https://github.com/ijprest/keyboard-layout-editor/blob/master/layouts.json)) |
| `leftShift` | ansi (2.25u), iso (1.25u + B00), split (ANSI 1.25u + 1u), other, none | |
| `rightShift` | 2.75u, split, 1.75u (beside an up arrow), short-with-arrow, other, none | |
| `backspace` | 2u, split (2 x 1u), 1.5u-hhkb, 1u, other | |
| `bottomRow` | 6.25u, 7u-tsangan (1.5/1/1.5 + 7u), 7u-wkl (1.5/gap/1.5 + 7u), hhkb (1.5u gap + 1u + 1.5u + 7u + 1.5u + 1u, from QMK `60_hhkb`), 6u, split-space, grid, thumb-cluster, other | Model M's 101-key row has no Win keys, the row later called WKL *(to check on a photo)* |
| `functionRow` | gapped, flush, half-height, left-block, right-block, top-and-left, none | Q1's F-row sits 0.25u above the number row (QMK `y` 0 vs 1.25); left-block: IBM PC/XT and AT; right-block: Commodore 64; top-and-left: Model F 122 |
| `arrows` | inverted-t, inverted-t-dropped (75/65: Q1's up arrow at y 4.5, rest at 5.5), inverted-t-half-height (MacBook), in-row, split (Kinesis Advantage), cross, line, layer | |
| `navCluster` | full (6 keys + PrtSc row), column (75/65), left (Sun Type 5), other (DEC LK201), none | |
| `numpad` | separate, integrated, left, detached (own body: Sculpt, Claymore II), none | |
| `bottomRow` (added values) | jis, ks, none | JIS: short space with Muhenkan/Henkan/Kana; KS: Han/Yeong and Hanja beside the space |

`form` also gained optional detail for boards outside the common case: `blocks` (which key blocks
exist: function-left, function-extra, macro, media, thumb, steno ...), `integration` (standalone,
laptop, computer, tablet-cover, handheld, device), `hands` (two, left, right, either) and `entry`
(per-key, chorded, steno). `size` gained `full-plus` (more blocks than 100%) and `30`.

---

## 4. Legends and ISO-Nordic

`keycaps.legends.language` is what is **printed**; the OS keymap is never visible and is not
described. Values (revision): any BCP 47 tag (sv-SE, fi-FI, nb-NO, da-DK, de-CH, ja-JP, ru-RU,
he-IL, ar, th-TH, el-GR, zh-Hant-TW ...) or the special values nordic (combined), us-intl, blank,
other, unknown. `languages` lists every script printed (primary first); `printedLayouts` lists
the letter arrangements printed (qwerty, qwertz, azerty, dvorak, colemak, jcuken, kana-jis,
dubeolsik, zhuyin, cangjie, steno, abc ...). A legend's `glyphs[]` place any glyph at any of KLE's
12 positions or a multiway key's compass points, on any face of the cap or on the case beside it
(ZX Spectrum keywords), with its own language, colour, size or pictogram (`icon`).

The Nordic layouts differ on a handful of keys. Legends by ISO position (base / shift / AltGr)
from Microsoft's layouts at kbdlayout.info:

| Position | sv-SE / fi-FI ([KBDSW](https://kbdlayout.info/kbdsw)) | nb-NO ([KBDNO](https://kbdlayout.info/kbdno)) | da-DK ([KBDDA](https://kbdlayout.info/kbdda)) |
|---|---|---|---|
| E00 (left of 1) | § ½ | § (pairing unclear on the page) | § ½ |
| E02 / E03 / E04 | 2 " @ / 3 # £ / 4 ¤ $ | - | - |
| E11 | + ? \ | + ? | + ? |
| E12 | ´ ` (dead keys) | the two dead-key glyphs (order unclear) | ´ ` |
| D11 | Å | Å | Å |
| C10 | **Ö** | **Ø** | **Æ** |
| C11 | **Ä** | **Æ** | **Ø** |
| C12 | ' * | - | - |
| B00 | < > \| | - | - |
| B08-B10 | , ; / . : / - _ | - | - |

("-": not read in this research; the builder's legend tables must be filled from the same pages
before use.)

- **sv-SE vs fi-FI**: the same layout; Finland's multilingual layout adds characters
  ([Region-specific layouts](https://deskthority.net/wiki/Region-specific_layouts)). A photo
  cannot separate them; record `sv-SE` with `inferred`, or let the annotator choose.
- **nordic** (the combined "NR" set): four or five keys carry SE/FI, NO and DK legends together;
  placement "differs greatly from manufacturer to manufacturer"; SE/FI is often primary
  ([Region-specific layouts](https://deskthority.net/wiki/Region-specific_layouts)). Use
  `legend.extra` for the second and third glyphs.
- **How to tell in a photo**: zoom on C10/C11 (Ö Ä vs Ø Æ vs Æ Ø, or several glyphs = nordic)
  and E00 (§). This is the second most valuable legend check after ANSI/ISO, given "missing
  Nordic keycaps" is the top complaint.
- Legend **placement** (top-left, centered, top-center, front, mixed) and **os** (windows, mac,
  both) are separate, cheap visual calls.

---

## 5. Key geometry (`keys[]`)

- 1u = 19.05 mm (0.75 in) MX spacing; 19.00 mm and Choc 18 x 17 mm also occur (ergogen units).
  Deskthority quotes the 0.75 in unit for Cherry MX keycaps ([Keycap](https://deskthority.net/wiki/Keycap)).
- A key: rectangle (x, y, w, h) in u from the key area's top-left; optional second rectangle
  (x2, y2, w2, h2 relative to x, y) for ISO Enter, big-ass Enter, stepped Caps; rotation r
  (deg, clockwise as drawn) about (rx, ry). This is exactly kle-serial's deserialized Key and
  QMK's key object (QMK lacks the second rectangle), so converters are lossless for geometry.
- Extra per-key fields: `iso` (9995 position), `role` (alpha / modifier / accent / space /
  function / nav / numpad / macro / media / thumb / system, drives colourway), `legend`,
  `profileRow` (the set's own row label), `homing` (bar / dot / deep-dish), `stepped`, `half` /
  `body` / `cluster`, `kind`, per-key `colour` (cap, legend, light, translucent).
- **Shapes** (revision): `shape` rect (default), iso-enter and big-ass-enter by name (a reader need
  not give x2..h2), stepped, l-shape, round (Logitech K380, typewriter caps), oval, polygon (any
  outline, `polygon` in u).
- **Kinds** (revision): key, multiway (one cap or cup registering several directions: DataHand,
  Svalboard, CharaChorder; `ways` lists them), button (non-keycap buttons in the grid), touch (no
  travel: ZX81), encoder, blank, decal. `sensor: fingerprint` (Touch ID); `display` (Optimus
  Maximus, Stream Deck).
- **Per-key overrides** (revision): `profile`, `capHeightMm`, `material`, `construction`,
  `switch`, `geometryRef`.
- **3D** (revision): the layout frame is 2D in u; a body frame is that plane in mm with z up. A
  key's 3D place = its 2D place, wrapped by its cluster's (or body's) `keySurface` (well,
  column-curved, row-curved, arc, stepped, convex; Dactyl-style `columnCurvatureDeg` /
  `rowCurvatureDeg` / `pivot`), moved by the cluster's relative `pose`, then overridden by any
  component of the key's own `pose` (xMm, yMm, zMm, yawDeg, pitchDeg, rollDeg); the body's tilt,
  tent and placement put it on the desk. Clusters name their keys with `match` (side, role, region)
  when the key array comes from `layout.ref`.
- **Patch mode** (revision): `keysMode: patch` changes or adds keys of the expanded `layout.ref`
  by `iso` position or `at` [x, y] (`remove: true` deletes), so "qmk:fullsize_iso with a stepped
  Caps Lock" is one key, not 105.
- **Recommendation: both** a `layout.ref` and an optional `keys` array (schema requires at least
  one). The reader classifies (size, standard, variants) and can name a QMK community layout;
  fitting every key's position is only needed for boards outside the library. The builder owns a
  layout library generated from QMK community layouts and per-board QMK/VIA definitions (with
  the ISO Enter and rotation fixes) and expands `ref` + variant fields. The example
  `keychron-q1-iso-nordic.json` shows the resolved array (83 positions: 82 keys + knob) built
  from QMK's `LAYOUT_iso_83`.
- **Import/export**: KLE raw <-> keys[] via kle-serial semantics; QMK info.json <-> keys[]
  (drop matrix); VIA keymap (KLE inside; read `row,col` and `option,choice` labels); ZMK
  (divide by 100).

---

## 6. Keycaps (`keycaps`)

### 6.1 Profiles

Ordered by the SweClockers frequency (Cherry/GMK, OEM, SA, DSA, then XDA, MT3, KAT, Choc), then
the rest. Shape families from guides ([KeebsForAll guide](https://keebsforall.com/blogs/mechanical-keyboards-101/keycap-profiles-materials-buying-guide),
[mechanicalkeyboard.net](https://mechanicalkeyboard.net/keycap-profiles-explained/),
[Signature Plastics SA family](https://deskthority.net/wiki/Signature_Plastics_SA_family)).
Heights are KeyV2's `$total_depth` (mm) and `$top_tilt` (deg, KeyV2's sign) per its own row
numbers: **approximations by the KeyV2 author, not manufacturer specs**.

| Value | Sculpt / dish | KeyV2 row: height mm / tilt deg | Photo cue |
|---|---|---|---|
| `cherry` (incl. GMK) | sculpted / cylindrical | R1 9.8/0, R2 7.45/2.5, R3 6.55/5, R4+ 7.35/11.5 ([cherry.scad](https://github.com/rsheldiii/KeyV2/blob/master/src/key_profiles/cherry.scad)) | low, rows step down to the home row, cylindrical scoop |
| `oem` | sculpted / cylindrical | R1 9.45/1, R2 9.0/6, R3 9.25/9, R4 9.25/10, R5 11.2/-3 (R5 = top row in KeyV2's OEM) ([oem.scad](https://github.com/rsheldiii/KeyV2/blob/master/src/key_profiles/oem.scad)) | the stock shape of most prebuilt boards; taller than Cherry |
| `sa` | sculpted / spherical | R1 14.89/-13, R2 12.925/-7, R3 12.5/0, R4 12.925/7 ([sa.scad](https://github.com/rsheldiii/KeyV2/blob/master/src/key_profiles/sa.scad)); deskthority: rows 2 and 4 identical, space bars row 3 convex | tall, round bowls, retro look |
| `dsa` | uniform / spherical | KeyV2 base 8.1 mm; deskthority: 0.291 in (7.39 mm), same as OEM home row ([DSA family](https://deskthority.net/wiki/Signature_Plastics_DSA_family)). The two disagree: cite per use | low, all rows identical, bowls |
| `xda` | uniform / spherical, wide flat-ish top | not in KeyV2; guides ~9.1 mm *(unverified secondary sources)* | wider top surface than DSA |
| `mt3` | sculpted / squared-spherical, deep | R0 14.7/-12.5, R1 13.1/-6, R2 10.7/-6, R3 10.7/6, R4 11.6/12 ("an imperfect attempt to clone", [mt3.scad](https://github.com/rsheldiii/KeyV2/blob/master/src/key_profiles/mt3.scad)) | tall, deep square-ish dish, typewriter look |
| `kat` | sculpted / spherical | not in KeyV2; guides ~13.5 mm *(unverified)* | SA-like but lower and smoother |
| `kam` | uniform / spherical | - | uniform KAT |
| `mda` | uniform / spherical | - | - |
| `asa` | sculpted / spherical | R1 10.5/9.33, R2 9.95/4, R3 10.75/1.5, R4 12.55/0.43 ([asa.scad](https://github.com/rsheldiii/KeyV2/blob/master/src/key_profiles/asa.scad)) | Akko's mid-height profile |
| `osa`, `ksa`, `lsa` | sculpted / spherical | - | Keychron's own: Q1 ISO ships "OSA Profile ABS backlight shine-through keycaps", Q1 Max "KSA double-shot PBT" ([Q1 ISO](https://www.keychron.com/products/keychron-q1-qmk-custom-mechanical-keyboard-iso-layout-collection), [Q1 Max](https://www.keychron.com/products/keychron-q1-max-qmk-via-wireless-custom-mechanical-keyboard)) |
| `dcs`, `dss`, `g20` | DCS sculpted cylindrical (KeyV2 R5 11.5 ... R1 6, [dcs.scad](https://github.com/rsheldiii/KeyV2/blob/master/src/key_profiles/dcs.scad)); DSS / G20 uniform | - | Signature Plastics families |
| `ibm-cylindrical` | sculpted / cylindrical, two-piece on Model M | - | Model M ("a separate base (stem) and a detachable printed cover", [IBM Enhanced Keyboard](https://deskthority.net/wiki/IBM_Enhanced_Keyboard)) |
| `topre` | sculpted / cylindrical | - | HHKB, Realforce |
| `choc-mbk`, `choc-cs` | uniform (MBK) / sculpted (Chosfox CS) | - | Choc v1 low caps |
| `low-profile` | usually uniform, flat-ish | - | G915, NuPhy, Gateron LP caps |
| `chiclet` | flat | - | scissor caps |
| `flat`, `other`, `unknown` | | | |

The builder's sourced row table is now `description/keycap-profiles.json` (revision): per profile
the basis (manufacturer, measured, keyv2-approximation, secondary, unknown), the source URL, sculpt,
dish, dish depth, 1u bottom and top size, and per row the height and top tilt. KeyV2 numbers are
pinned to commit `19f0d2f` (cherry, oem, dcs, sa, mt3, asa, dss, g20, hipro, typewriter); DSA uses
deskthority's 7.39 mm and notes that KeyV2 disagrees; every other profile is `basis: unknown` with
null numbers. A description overrides the table with `keycaps.profileGeometry` (same shape) when
it has measured or manufacturer values; the draft's `rowHeightsMm` is replaced by it. Profiles added:
`hipro`, `typewriter`, `rubber`; `keycaps.profileName` holds a set's own name beyond the enum;
`keycaps.construction` says one-piece, two-piece-cover (IBM), relegendable (POS), display,
moulded-sheet (ZX Spectrum, roll-up), printed-surface, typewriter-rim. **Open**: none of Signature
Plastics', GMK's or Cherry's own pages with row heights could be reached; deskthority's SA page
gives only the angles (-13, -7, 0, 7, 0), which match KeyV2's.

### 6.2 Material, legends, colours

- **Material** (`abs`, `pbt`, `pom`, `pc`, `pmma`, `resin`, `metal`): ABS glossy finish and
  yellows under UV; PBT hard, does not yellow; POM slippery, unpigmented translucent white; PC
  optically clear, for transparent caps ([Keycap material](https://deskthority.net/wiki/Keycap_material)).
  Photo: texture and shine at best; normally `spec` or `assumed`.
- **Legend method** (`double-shot`, `dye-sublimation`, `laser`, `pad-print`, `uv-print`,
  `engraved-infill`, `none`) + `shineThrough` boolean. Cues from
  [Keycap printing](https://deskthority.net/wiki/Keycap_printing): pad print wears off; dye-sub
  must be darker than the cap (no white-on-black); laser charring gives grey-beige legends with
  lower contrast; laser foaming near-white on black, stains; double-shot high contrast and
  cannot wear; engraving sits in a visible recess. Only close-ups separate these: score only
  where a check says it was visible.
- **Colourway**: cap + legend colour per `role` (alpha, modifier, accent, space, function,
  nav, numpad), fallback chain function/nav/numpad -> modifier -> alpha, plus per-key overrides.
  This matches how sets are described (base kit with alphas, mods, accents) and is what the
  render needs. Colours are white-balanced sRGB.

---

## 7. Switches (`switches`)

Families: `mx` (and clones), `hall-effect`, `optical`, `topre`, `alps`, `buckling-spring`,
`beam-spring`, `choc-v1`, `choc-v2`, `gl`, `low-profile-mx`, `membrane`, `scissor`. Feel:
`linear`, `tactile`, `clicky`. Also `name`, `hotswap`, `travelMm`.

- **Visible in a photo: almost nothing.** Caps hide the switches. The family is *inferred* from
  the height class (low-profile -> choc/gl/lp), the product (HHKB -> topre, Model M ->
  buckling spring, "buckling spring over membrane", [IBM Model M](https://deskthority.net/wiki/IBM_Model_M)),
  or visible housings on floating boards. Feel is spec-only.
- **Hall effect** (fastest riser): magnetic switches with per-key adjustable actuation; e.g.
  Wooting 60HE+ Lekker L60, actuation adjustable 0.1-4.0 mm, ABS case, steel plate, tray mount,
  605 g (retail and review pages summarised by search; check against
  [wooting.io](https://wooting.io/product/lekker-switch-l60-v2) before cataloguing).
- Render impact is small (only visible on floating boards from the side), so switches are
  low priority for the reader and never scored on ordinary photos.
- **Revision (section 14):** a switch also names its `mechanism` (an entry in
  `description/mechanisms.json` with its dimensions) and carries what a photo shows when it is
  visible: `housingTopColour`, `housingBottomColour`, `stemColour` (the usual tell of a model when
  a cap is off) and `light` (north or south LED).

---

## 8. Case (`case`) and features (`features`)

| Field | Values / unit | Photo? | Notes |
|---|---|---|---|
| `material` | aluminium, plastic, polycarbonate, acrylic, wood, steel, copper, brass, zinc-alloy, titanium, mixed | often inferable (anodised sheen, plastic texture, clear PC) | render option; aluminium most common, copper rising (SweClockers). `bottomMaterial` for two-piece cases (G915: "5052 aluminum alloy top case joins a steel-reinforced base", [Logitech](https://www.logitechg.com/en-us/products/gaming-keyboards/g915-tkl-wireless.html)) |
| `finish` | anodised, e-coated, cerakote, powder-coated, painted, polished, brushed, bead-blasted, raw, matte, glossy, frosted, clear, textured | yes | drives PBR roughness/metalness/transmission |
| `colour`, `bottomColour` | #rrggbb | yes | white-balanced |
| `keyExposure` | recessed, flush, floating | yes, from any angled photo | one of the biggest visual differences: Keychron Q / Zoom75 (recessed) vs G915 / Ducky One (floating) |
| `outline` | rounded-rectangle, rectangle, halves, contoured, curved, polygon, custom (+ `outlineMm` polygon, up to 512 points) | yes | revision: `wedge` moved to `sideProfile` |
| `sideProfile` (revision) | flat, wedge, stepped, curved, bowl, dome, custom (+ `sideProfileMm` cross-section) | side and angled views | Model M and Zoom75 wedge, Kinesis bowl, CharaChorder dome |
| `rigidity` (revision) | rigid, foldable, flexible, rollable | yes | Surface Type Cover, roll-up silicone |
| `geometryRef` (revision) | URL + format (step, stl, scad, clojure, dxf, ergogen ...) | - | exact geometry from an open source (Dactyl generator) |
| `integrates` (revision) | computer, storage-drive, cartridge-slot, printer, card-reader ... | yes | home computers, POS |
| `footprintMm` | width, depth (mm) | measured (key pitch is a built-in scale) or spec | G915 TKL 368 x 150 mm; Model M 492 x 210 mm; K120 450 x 155 mm (sources in examples) |
| `heightMm` | front, back, withCaps | side views only; else spec | spec sheets often give one height without saying where (G915 22 mm, Model M 30 mm / 58 mm with feet) |
| `typingAngleDeg` | deg | side views; else spec | Q1 Max: feet 2.4 mm and 5.2 degrees (Keychron, via search summary) |
| `bezelMm` | top, bottom, left, right | measured from a top-down photo | rarely published; or derived = footprint - key area |
| `cornerRadiusMm` | mm | measured | |
| `mount` | tray, top, bottom, sandwich, gasket, leaf-spring, o-ring, plateless, integrated-plate | **never** | definitions agree only loosely across vendor blogs ([MonsGeek guide](https://www.monsgeek.com/kx2v), [Akko](https://akkogear.eu/blogs/news/keyboard-mounting-style)); spec-only |
| `weightG` | g | never | spec-only |
| `features.controls` | knob, roller, dial, button, slider, touch-bar, touch-strip, trackpoint, trackball, touchpad, joystick, thumbstick, dpad, scroll-wheel, fingerprint-reader, toggle-switch, lever, crank at (x, y, w, h, r) u or a pose, on any body, with `count` | yes | a knob in a key slot is a key with `kind: encoder` (VIA's `e0`) |
| `features.screens` | list; kind, rect in u or pose, body, place (inset, raised, under-cover, lid, fold-up) | yes | Corne OLEDs per half, a laptop's lid, Logitech G19's fold-up LCD; the draft's single `screen` is replaced |
| `features.badge` | position, colour | yes | |
| `features.lighting` | none / single-colour / rgb, `litInPhoto`, underglow, side-strip, logo, indicators | only when lit | render should match the photo's lit state |
| `features.connector` | usb-c, usb-micro, usb-mini, fixed-cable, sdl, ps2, din, wireless-only, trrs; edge; offset | cable exit often visible | Model M: SDL socket on older cases ([IBM Enhanced Keyboard](https://deskthority.net/wiki/IBM_Enhanced_Keyboard)) |
| `features.feet` | none, flip-out, multi-stage, magnetic, fixed; `deployed` | side views | deployed feet change the visible angle |

---

## 9. What one photo shows vs what only specs say

| Field | Top-down | Angled | Side | Otherwise | Score in gold? |
|---|---|---|---|---|---|
| form.size, arrangement, split | yes | yes | partly | - | yes |
| form.height | partly | yes | yes | - | yes |
| layout.standard (ANSI/ISO) | yes | yes | no | - | yes (top priority) |
| layout variants (enter, shifts, bottom row, arrows, nav, F-row) | yes | yes | no | - | yes |
| keys[] positions | yes | yes, after rectification | no | QMK/VIA | yes (via ref or fitted) |
| legends.language | zoom needed | zoom needed | no | - | yes when legible, else not-visible |
| legends.placement, os | yes | yes | no | - | yes |
| keycaps.profile | partly (dish highlights) | yes | yes | spec | yes, coarse (family) |
| keycaps.colourway | yes | yes | yes | - | yes (colour distance) |
| keycaps.material, legend method | rarely | rarely | no | spec | only with a zoomed check |
| keys[].state (cap or switch missing) | yes | yes | partly | - | yes, per key (not `unknown`) |
| keys[] legend and colour as on the cap (moved, recoloured, foreign caps) | zoom needed | zoom needed | no | - | yes, per key |
| switches.* | no | no | floating boards only | spec | no |
| switch stem / housing colours, light | caps off, floating boards | caps off, floating boards | floating boards | spec | only when seen |
| internals.mechanism | cues only | cues only | cues only | spec, defaults | no (coarse family later) |
| internals stack, plate, PCB, stabilizers | caps or switches off, clear cases | same | floating boards | spec, defaults | no |
| case.material, finish, colour | yes | yes | yes | spec | yes (material coarse) |
| case.keyExposure, outline | partly | yes | yes | - | yes |
| case.footprint ratio | yes (scale from pitch) | after rectification | no | spec | yes (ratio, mm when spec) |
| heights, typing angle | no | partly | yes | spec | only side views |
| bezels, corner radius | yes | after rectification | no | - | yes |
| mount, weight | no | no | no | spec | never |
| features (knob, screen, badge, lights, connector, feet) | mostly | mostly | partly | spec | yes when visible |

---

## 10. Provenance and gold annotation

- **Reader output**: every value it fills gets a provenance entry (or the default):
  `seen` (it points at it), `measured` (computed from pixels with the key pitch as scale),
  `inferred` (from other values, e.g. product match -> mount), `assumed` (catalogue type
  default). `spec` is set when the reader matched a catalogue product and copied a sourced value
  (`ref` = product id or URL).
- **Pointers** (RFC 6901) keep the description plain: `"/layout/standard"`,
  `"/keys/42/legend"`, `"/case/footprintMm"`. A parent pointer covers its children.
- **Gold entry**: the gold.json entry keeps its existing fields (source, licence, credit,
  fixes, review) and gains `answer`: a keyboard/1 document whose `checks` list records each
  check: `path`, `by`, `date`, `method` (by-eye, zoomed, measured-photo, spec-sheet, owner,
  second-annotator), `verdict` (confirmed, corrected + `was`, unsure, not-visible).
  Scoring uses only pointers with confirmed/corrected checks. This mirrors mug-from-photo's
  "teacher first, fixes recorded" practice: a reader or teacher pre-fills, a person checks.
- **Calibration**: reader `confidence` per field can be calibrated against the gold set
  (expected accuracy at each confidence bin), the same way the harness scores everything else.

---

## 11. Proposed catalogue (mirrors mug-from-photo/catalog)

`keyboard-from-photo/catalog/` with `schema/` (vocabulary, type, maker, product, layout),
`types.json` (size x arrangement x height combinations with typical ranges: pitch, bezels,
heights, materials, with `basis: source | products | estimate`), `products.json` (one entry
per product variant; every number with a source URL; unknown = null), `layouts/` (resolved
key arrays generated from QMK/VIA, with the ISO Enter fix) and `validate.mjs`. Readers use
types as priors (`assumed`), products as `spec`.

First products, from the SweClockers list, with axes *(general knowledge, not verified unless
cited)*:

| Board | size | arrangement / height | Notes |
|---|---|---|---|
| Keychron Q1 / Q1 Max | 75 | row / standard | ISO collection offers DE, UK, Nordic, FR, ES, Swiss ([Q1 ISO](https://www.keychron.com/products/keychron-q1-qmk-custom-mechanical-keyboard-iso-layout-collection)); QMK has ansi/iso/jis with and without encoder |
| Keychron Q/K/V other | 60-100, Alice (Q8/V8) | row / standard; K-series also low-profile | QMK `keyboards/keychron/*` lists q0-q12, q60, q65, v1-v10, ... |
| GMMK Pro | 75 | row / standard | |
| GMMK 3 | several sizes | row / standard | variants to check |
| Logitech G915 / G915 TKL | 100 / tkl | row / low-profile | 368 x 150 x 22 mm, 810 g (TKL, Logitech via search) |
| Wooting 60HE(+) / 80HE | 60 / tkl-class | row / standard, hall-effect | 60HE+ ~302 x 116 mm, 605 g (retailers, via search; verify) |
| ASUS ROG Azoth | 75 | row / standard, OLED | screen feature |
| Meletrix Zoom75 | 75 | row / standard, recessed, wedge | |
| MonsGeek M1 | 75 | row / standard | |
| Qwertykeys Neo65 / Neo75 | 65 / 75 | row / standard | |
| HHKB Professional | 60 (`60_hhkb`) | row / standard, topre | 60 keys, 530 g ([deskthority](https://deskthority.net/wiki/HHKB_Professional)) |
| Filco Majestouch, Ducky One, Varmilo | tkl / 100 / 65-75 | row / standard; Ducky floating | |
| IBM Model M | 100 | row / standard, buckling spring | 492 x 210 x 30 mm, 2.0-2.5 kg ([deskthority](https://deskthority.net/wiki/IBM_Enhanced_Keyboard)) |
| Planck | 40 | ortholinear | `planck_mit`, `ortho_4x12` |
| Ergodox, Corne | other | column-stagger, split | `ergodox`, `split_3x6_3` |

---

## 12. Open questions

1. **Row heights from manufacturers.** Only KeyV2 approximations and one deskthority figure
   (DSA 7.39 mm) were found; KeyV2 and deskthority disagree on DSA. Need SP/GMK/Cherry drawings
   or own measurements of physical caps before the builder claims accuracy.
2. **Row numbering per profile**: store the set's label (`profileRow`) and keep a per-profile
   default map; the map itself needs sources (GMK's R1, 1, 2, 3, 4, 4|5 is the only one found).
3. ~~Contoured and tented boards~~: resolved by the revision (bodies, clusters, key surfaces,
   per-key pose). Still open: the readers' ability to fill them from a photo, and sourced
   curvature numbers for commercial boards (only the Dactyl generator's are cited).
4. **Legend tables**: only Swedish was read in full; Norwegian/Danish positions beyond C10/C11/
   D11/E00 and the combined "NR" placement conventions per maker need a source pass.
5. **Should `size` stay coarse?** 64/66/68 all map to `65`, 1800/98 to `96`; the exact variant
   lives in `layout.ref`. Gold can score both (coarse class always, ref when legible).
6. **Spec heights**: most spec sheets give one height without saying where it is measured; the
   schema stores it as `back` with a provenance note. A clearer convention may be needed.
7. **Mount style** definitions come from vendor blogs that disagree in places; it is spec-only
   and never scored, so a loose vocabulary is acceptable for now.
8. **Colours**: whether gold colours are taken from a white-balanced photo or from the
   manufacturer's colour name needs deciding (the examples use illustrative hex values,
   marked `assumed`).

---

## 13. Revision of 2026-10-29: every keyboard

### How it was tested

`description/corpus/` holds 136 real keyboards, one minimal `keyboard/1` instance each (required
fields plus what stresses the schema, `detail: structure`): 28 sizes and form factors, 18 layout
standards and languages, 26 ergonomic, split and one-handed, 9 custom, 12 laptops, chiclet and
tablet keyboards, 20 vintage, terminal and home-computer boards, 17 gaming and pointing-device
boards, 6 special-purpose (steno, POS, roll-up, phone). `corpus/README.md` lists each with what it
stresses and gap codes for what the draft could not say. 102 of the 136 hit at least one gap; 34
are baselines that show the common case stayed small. Run against the draft schema with dummy
colours filled in, 110 of the 136 files are rejected (a few only for small additions such as a
control's label or a product's year); the others were expressible only lossily, through notes or
`approximations`.

### What the draft could not say, grouped

- **Pieces** (A): only two halves; no separate numpad, palm rest, lid, stand, key guard or skin;
  no hinges or magnets; tent only as a flagged approximation.
- **3D** (B): no key wells, per-key height or tilt, cluster poses, or keys on another face.
- **Shapes and ranges** (C): no round, oval or polygon keys; ISO / big-ass Enter only as numbers;
  200 keys, 12u width and 25 mm pitch limits.
- **Kinds and switches** (D): no multi-way keys, display keys, touch keys, sensor keys, per-key
  switches or analog flag.
- **Keycaps** (E): no per-key profile or height, no cap construction, no typewriter/rubber/HiPro.
- **Legends** (F): a closed language list, one script per cap, no printed arrangements, no fourth
  level or front-left/right positions, nothing on the case, no pictograms.
- **Layout vocabulary** (G): no size beyond 100% or below 40%, no block list, missing variant
  values (JIS/KS rows, left/right F-blocks, split and half-height arrows, detached numpad), no
  'other' standard, no way to patch a named layout.
- **Controls and screens** (H): few control kinds, one screen, no sizes, counts or bodies.
- **Case** (I): side profile mixed into the outline, few materials, no flexible bodies, nothing
  integrated, no external geometry.
- **Form** (J): no laptop/computer/handheld/device integration, one-handed, chorded or steno.
- Every structure-only record also had to invent colours and a keycap profile (now `detail`).

### What changed

Top level: `detail`, `bodies[]`, `clusters[]`, `keysMode`. `form`: sizes `full-plus`, `30`;
arrangements `finger-cluster`, `freeform`; split `modular`; heights `high`, `flat`; `blocks`,
`integration`, `hands`, `entry`; keyCount up to 512. `split`: nullable numbers, more join kinds.
`layout`: standard `other`, `zmk:` refs, the variant values above, pitch 5-80 mm. Keys: `shape`,
`polygon`, kinds, `ways`, `id`/`at`/`remove`, `body`, `cluster`, `pose`, per-key profile, height,
material, construction, switch, sensor, display, geometryRef, light colour; wider ranges. Legends:
`altgrShift`, `glyphs[]`. Keycaps: BCP 47 languages, `languages`, `printedLayouts`, `profileName`,
`profileGeometry` (replaces `rowHeightsMm`), `construction`, more materials, dishes and methods.
Switches: more families, `analog`, a shared `switch` definition used per key. Case: a `shell`
definition shared by the case and every body, with `sideProfile`, `sideProfileMm`, `rigidity`,
`geometryRef`, more materials, `keyExposure: framed`, nullable measurements, `integrates`.
Features: `controls[]` with sizes, counts, bodies and poses; `screens[]` replaces `screen`;
more feet, lighting and extras. Required colours moved under `detail: full` (the default), so a
reader's output is still checked for them. The six examples were updated: Model M's `wedge`
became `sideProfile` and its two-piece caps `keycaps.construction`; Corne's `screen` became
`screens[]` and its thumb-rotation approximation a provenance note.

`description/validate.py` now checks examples/, corpus/ (must pass), invalid/ (13 instances that
must be rejected: missing form, colours missing in a full description, a non-BCP 47 language, a
zero-width key, a polygon key without a polygon, a multi-way key without directions, a colour
name, a split board without halves, a patch without a ref, a key on an unknown body, a wrong key
count, a cluster with no keys, `wedge` as an outline) and keycap-profiles.json, plus cross-field
rules the schema cannot express (ids and references, key positions, patch matching, key count,
provenance pointers).

### What is still lossy, and why

`approximations` is kept only for what the schema cannot say even in principle from parameters:

- `freeform-surface`: sculpted case or cap surfaces beyond an outline polygon, a side profile and
  key surfaces (the exact bowl of a Kinesis Advantage, a Microsoft Natural's wave). Expressible
  only by a `geometryRef` to a real model; a photo does not give one.
- `artisan-keycaps`: sculpted one-off caps, same reason.
- `printed-artwork`: images on caps or case; colours per key are kept, pictures are not.
- `flexible-shape`: how a roll-up or fabric keyboard happens to lie.
- `visible-internals`: PCB, plate and switches through clear or open cases.
- `cable-routing` and `wear` (shine, worn legends, yellowing gradients).

### Apple pass (follow-up, same day)

The owner asked for every Apple keyboard design. 48 records were added (53 Apple records in all,
category `apple` in the corpus README): the Apple II/II+, IIe, IIe Platinum, IIc, IIgs, III and
Lisa; the Macintosh M0110 and M0120 keypad, M0110A, M0116, M0118 (ISO), M0115, M1242 Adjustable,
M2980, M2452, M7803, A1048, A1243, A1242, A1016, A1255, A1314, A1644, A1843 and A2449; the
PowerBook 100, 140/170, Duo, 500, G3, G4 Titanium and Aluminium, both iBooks, the polycarbonate
MacBook, the 2008 and 2010 MacBook Air, the unibody MacBook Pro, the 12-inch MacBook, the 16-inch
MacBook Pro 2019, the M1 and M2 MacBook Air; the Smart Keyboard, Smart Keyboard Folio, Magic
Keyboard for iPad Pro M4, Magic Keyboard Folio and the Newton keyboard. The 2024 USB-C Magic
Keyboards keep their designs (only the port changes) and are noted in the A1843 and A2449 records,
not recorded twice. Swedish ISO is recorded where it changes the keys (A1243, A1255, A1644, A2449,
unibody MacBook Pro, MacBook Air M2, M0118): § ° at E00, < > at B00 beside a short left Shift,
the narrow Return, all as patches on the catalogue layout, provenance `assumed` until a photo
checks them. One fact differs from the request: the full-height function row came with the 2022
M2 Air; the M1 Air is recorded with half-height F-keys (provenance note).

What Apple stressed, and what the first revision could not say (gap codes R1-R8, now added):

- **Ports** (R1): `features.connectors[]` lists every cable and port with a `role` (host,
  hub-port, pass-through) and a body; types `adb`, `lightning`, `usb-a`, `smart-connector`.
  ADB keyboards have two ports, the A1048 and A1243 have USB hub ports, the M0120 keypad passes
  the keyboard through. `features.connector` stays as the main one.
- **Narrow ISO Return** (R2): `layout.enter: iso-narrow`, Apple's ISO chiclet Return, narrower
  than the standard ISO Enter (sizes go in keys[] once sourced).
- **Apple bottom row** (R3): `layout.bottomRow: apple` (fn/globe, control, option, wider
  command, long space, command, option, arrows).
- **Detached function row** (R4): `layout.functionRow: detached` (Adjustable Keyboard keypad).
- **Arrows** (R5): `t-half-height-up-down` (full-height left/right, half-height up/down: 12-inch
  MacBook, 2016-2019 butterfly MacBook Pro, Magic Keyboard A1644); `inverted-t-half-height` now
  explicitly means all four half-height.
- **Fabric keys** (R6): `capMaterial: fabric`, `capConstruction: covered-sheet` (Smart Keyboard).
- **Case** (R7): `finish: translucent` (iMac G3 keyboard, clamshell iBook); `sideProfile:
  tube-back` (the Wireless Keyboard's battery tube).
- **Unknown pitch** (R8): `layout.pitchMm` x/y may be null when the pitch is known to differ from
  19.05 mm but no source gives it (PowerBook Duo, Newton keyboard; BigKeys and the BlackBerry
  record now use null instead of a placeholder).

Already expressible and used heavily: laptop lids and tablet covers as bodies, Touch ID keys
(`sensor`), pictogram legends (`icon`: open and solid Apple, command, globe, power triangle),
trackballs and trackpads as controls, the Lisa's slide-out reference card as a body with a
`slide` attachment, the IIc's layout switch as a toggle control, the clear and titanium cases.
`validate.py` also checks connector bodies; `invalid/` gained a connector on an unknown body (14
invalid instances in all).

Data gaps are not schema gaps: many corpus values are null (tent angles, curvature, pitches of
BigKeys and phone keyboards, control sizes) because no source was found; the fields exist.
Projected (laser) and on-screen keyboards are out of scope: they have no physical keys.

---

## 14. Internals: the keyboard as it is really built (revision of 2026-10-29)

The owner's words: the build animation must be anatomically correct, so that the parts "fall down
perfectly with all the technical parts", and so the model we train must carry them too. And a
photo shows the board as it is: keys may be pulled, swapped or missing, and must be drawn so.

### What was added

- **`description/mechanisms.json`** (shape: `mechanisms.schema.json`), the builder's table of how
  each mechanism is built, made like `keycap-profiles.json`: every number is an object with value,
  unit, `basis` and a source id (75 sources listed, each with URL and kind), usually with the
  quote it came from; unknowns are `null` with basis `unknown` and a `gap`. 25 mechanisms: Cherry
  MX; clones Gateron KS-9 and KS-3, Kailh BOX, Akko CS; hall-effect Gateron Magnetic Jade and
  Wooting Lekker; optical Gateron KS-15 and Razer analog; Cherry MX Low Profile and Ultra Low
  Profile; Kailh Choc v1 and v2; Logitech GL; Gateron low profile; Alps SKCL/SKCM; Topre; IBM
  Model M (with its barrel plate), Model F and beam spring; rubber dome over membrane; scissor
  (generic, Apple Magic Keyboard, MacBook Pro 16); Apple butterfly. Each has its parts (housing,
  stem, travel, plate cutout and thickness, PCB holes), its z-stack, what a key looks like with
  the cap off (`capOff`) and with the switch out (`switchOff`), and a `fallbackBuild`. Beside
  them: stabilizers (Cherry plate-mount, PCB clip-in and screw-in, Costar, Alps, Topre, the wire
  in a membrane board's frame; spacing per key width), hot-swap sockets (Kailh MX and Choc),
  plates, and the defaults. Of its numbers: 197 datasheet, 6 patent, 17 standard (swillkb,
  ai03 footprints), 26 measured by others, 38 secondary, 36 derived, 15 approximation, 38 unknown
  (`validate.py` prints the counts; shared numbers count each time they appear).
- **`internals`** in keyboard/1: `mechanism` (a key of mechanisms.json or `unknown`), `stack` (the
  layers per body from the bottom up: kind, material, colour, thickness, z), `plate` (material,
  colour, finish, thickness, cutout style, flex cuts, half plate), `pcb` (colour, thickness,
  soldered or hot-swap, socket, sensing), `stabilizers` (type, which keys, colours), and
  `resolution` (which default step answered). Switches gained `mechanism`, `housingTopColour`,
  `housingBottomColour`, `stemColour` and `light`, board-wide in `switches` and per key in
  `keys[].switch`.
- **Keys as they are**: `keys[].state` (`complete`, `cap-missing`, `switch-missing`, `empty`,
  `unknown`), `keys[].capSwap` (where a cap came from: moved, other set, other layout, other
  language, blank, artisan; with `fromIso`, `fromLanguage`, `fromStandard`, `set`) and
  `keys[].pressed`. A key with its cap missing carries no cap fields; one with its switch missing
  carries no switch (the schema rejects both).
- Examples: Keychron Q1 (gasket mount, steel plate, hot-swap PCB, Gateron KS-9, screw-in
  stabilizers, case foam), Logitech K120 (membrane stack from a teardown, no plate, wire
  stabilizers), IBM Model M (backplate, three Mylar sheets with the patent's thicknesses, the
  barrel plate), the Apple Magic Keyboard A1644 corpus record (iFixit's stack, the 1.6 mm
  scissor), a Swedish 60 % board with two caps pulled, one switch out, Q and W swapped, a red
  Esc from another set, an English cap on Ö and a blank, and a 75 % board whose internals are
  `unknown`. `invalid/` gained nine instances (23 in all).

### Each key is the cap that is on it

The description records what is physically there, never what the standard layout says should
be. A moved cap (Q and W swapped, WASD caps elsewhere) keeps its own legend on its new position;
a recoloured cap (an accent Esc, a mismatched set) its own colour; a blank, or a cap from another
layout or language (an ANSI cap on an ISO board, an English cap on a Swedish board), what it
shows. `capSwap` says where it came from when that is known; the cap's own legend, colour,
profile and material go in the key's ordinary per-key fields. `layout.ref` and the language's
legend table give defaults only: a value filled from them is `assumed` with a note, a value read
off the photo is `seen`. The reader makes an honest attempt to read every visible cap and falls
back to the default only where it truly cannot see; gold annotations are read cap by cap, never
copied from a template. Scoring compares per key, so a swapped or recoloured cap drawn as the
default is a miss.

Missing caps and switches are photo-readable and the reader should learn to detect them:
`cap-missing` shows a bare switch (an MX cross stem on its housing, a Topre slider, a scissor
and dome over the membrane, a spring in its barrel), `switch-missing` an empty plate cutout with
a socket or pads below (or a bare spot on a membrane board). `empty` is a position with nothing
(a blocker), `unknown` a key hidden by a hand or the frame: drawn complete, never scored. The
builder draws each from the mechanism's `capOff` and `switchOff`, and never fails on any
combination.

### What a photo can give, and how the reader treats each value

| Value | What a photo shows | The reader |
|---|---|---|
| `keys[].state` | almost always: a bare stem or an empty hole is plain to see | **predict** (seen) |
| key legend, colour, capSwap | the cap itself, zoomed | **predict** cap by cap; default only where unreadable (assumed) |
| `switches.stemColour`, housing colours, `light` | only with caps off, through clear housings, or on floating boards from the side | **predict** when visible, else leave out |
| `internals.mechanism` / switch family | cues: floating keys over a plate, a cross stem where a cap is off, chiclet caps in a frame, low caps, a rubber-dome office look, the brand | **predict** the family when a cue is clear (inferred), else `unknown` |
| switch model, feel, force, travel | never (the stem colour hints) | **look up** in the catalogue when the model is identified |
| plate colour, finish | floating boards, empty cutouts | **predict** when visible |
| plate material and thickness, PCB, sockets, foam, gaskets, mount, stabilizer type | never in an ordinary photo (an empty cutout may show a socket) | **look up** (catalogue spec), else **assume** the mechanism's typical build |
| stack, layer thicknesses, z | never | **assume**: mechanisms.json, not the reader |

The reader's training target is therefore the left half of the table: states, caps and the
visible switch parts, plus a coarse mechanism family. Everything else is filled after reading.

### The default chain: the app always builds something

Internals are optional, and `mechanism: "unknown"` is valid. The builder resolves what it needs
through `mechanisms.json` `defaults.chain`, in order:

1. **catalogue**: the identified model's spec (`product.productId`), provenance `spec`;
2. **description**: what the description itself says (seen or inferred), field by field;
3. **cues**: the visible cues and the brand that name a mechanism (floating keys with cross
   stems -> Cherry MX; twin prongs -> Choc v1; HHKB/Realforce -> Topre; IBM/Unicomp -> Model M;
   chiclet caps in a frame -> scissor; a cheap office look -> rubber dome; ...);
4. **form**: the typical mechanism for the board's form: laptop or chiclet -> `scissor-membrane`;
   low-profile -> `choc-v1-plate-pcb`; standard height with membrane switches ->
   `rubber-dome-membrane`; standard or high -> `mx-plate-pcb`;
5. **global**: anything else -> MX-style switches on a steel plate over a PCB with plate-mount
   Cherry stabilizers and standard heights.

Every mechanism names a `fallbackBuild`, and each build (`mx-plate-pcb`, `choc-v1-plate-pcb`,
`rubber-dome-membrane`, `scissor-membrane`, `global`) has a complete layer stack with a thickness
and z for every layer the builder needs, sourced where a source exists. Where none does, the
build holds a placeholder with basis `approximation` and a note saying how it was chosen (e.g. the
MX cap skirt at plate top + travel = 9.0 mm above the PCB, the lowest the sourced numbers allow);
those are never used outside the builds and are listed as gaps below. Values the builder fills
this way are written with provenance `assumed` and a note naming the step and build
(`defaults: form standard -> mx-plate-pcb`), and `internals.resolution` records it, so the page
can show assumed internals as such. The app always builds something; it never stalls on an
unidentified board. `validate.py` runs the chain on every example and corpus record (all 192
resolve: 43 by the description's mechanism or switch family, 149 by form).

### Open gaps

From the research (every gap is also in `mechanisms.json` `gaps`, 49 entries):

- **Cherry MX**: no Cherry stem drawing (the cross is 4.0; the often-quoted 1.31 mm arm appears
  in no source; Gateron's clone drawings give 1.10 and 1.30); no keycap seating height (the old
  catalogue's 0.43 in conflicts with the housing drawing); bottom housing and centre post are
  dimensioned only on clones; per-variant metric sheets beyond MX Red not opened.
- **Plates**: thickness by material (aluminium, brass, FR4, PC, POM, carbon) has no source; only
  steel options of 1, 1.5, 2, 3 mm (swillkb). Choc v1's 13.8 mm cutout and 1.2 mm plate are
  widely quoted but printed nowhere opened.
- **Low profile**: the Choc v2 drawing reading does not close by 0.2 mm; Cherry MX LP and ULP,
  Logitech GL and Gateron KS-27/33 have no drawings (Gateron's pages disagree on KS-33 travel).
- **Clones and sensing**: no drawings for Akko, Wooting Lekker or optical switches.
- **Alps**: the original actuation point (only Matias's 2.2 mm).
- **Topre**: no part dimensions at all beyond travel and force; no official actuation for
  non-APC boards; stabilizer spacing only from a forum and a CAD model.
- **IBM**: Model M spring, barrel, rivet pitch and production backplate thickness (the patent's
  0.050 in is an example value); Model F and beam spring parts only from forum measurements.
- **Membrane boards**: rubber dome height and sheet thickness, stem-guide (barrel) sizes, an
  official K120 travel; membrane film thickness from one deskthority sample only.
- **Scissor and butterfly**: Apple's key pitch, layer thicknesses and butterfly mechanism height
  are unpublished; Apple gives only relative figures.
- **Stabilizers**: Cherry's own table stops at 2-2.75u, 3u and 8u; 6u, 6.25u and 7u come from
  swillkb and ai03 (6u: 47.5 vs 47.625 mm); no housing or stem dimensions; wire diameter 1.6 mm
  only from vendors; Costar inserts and screw-in screw size not found.
- **Not covered yet**: Mill-Max sockets, case foams and gaskets (no sourced thickness), PCB
  colours per product (catalogue work), keycap seating heights per profile.
- **Placeholders** in `defaults.builds` (basis `approximation`): MX cap skirt height and PCB
  standoff; Choc plate thickness (the 1.30 clip gap), cap height and standoff; the rubber dome
  sheet, top frame and cap heights (bounded by Mitsumi's sourced 9.42 mm key height); the
  scissor base plate, dome and cap heights.

---

## Sources

- ISO/IEC 9995: https://en.wikipedia.org/wiki/ISO/IEC_9995 ; https://www.iso.org/standard/88611.html
- SIS SS 662241/T1:2006: https://www.sis.se/en/produkter/information-technology-office-machines/it-terminal-and-other-peripheral-equipment/ss662241t12006/
- Windows layouts: https://kbdlayout.info/kbdsw , https://kbdlayout.info/kbdno , https://kbdlayout.info/kbdda
- Deskthority: Region-specific layouts https://deskthority.net/wiki/Region-specific_layouts ;
  Keycap https://deskthority.net/wiki/Keycap ; Keycap printing https://deskthority.net/wiki/Keycap_printing ;
  Keycap material https://deskthority.net/wiki/Keycap_material ; SA family https://deskthority.net/wiki/Signature_Plastics_SA_family ;
  DSA family https://deskthority.net/wiki/Signature_Plastics_DSA_family ; Alice layout https://deskthority.net/wiki/Alice_layout ;
  form factors https://deskthority.net/wiki/Category:Keyboard_form_factors , https://deskthority.net/wiki/75%25 ;
  HHKB Professional https://deskthority.net/wiki/HHKB_Professional ; IBM Model M https://deskthority.net/wiki/IBM_Model_M ;
  IBM Enhanced Keyboard https://deskthority.net/wiki/IBM_Enhanced_Keyboard ; Kailh PG1350 https://deskthority.net/wiki/Kailh_PG1350_series ;
  Logitech K120 https://deskthority.net/wiki/Logitech_K120 ; GMK row thread https://deskthority.net/viewtopic.php?p=464439
- KLE / kle-serial: https://github.com/ijprest/kle-serial (README and index.ts)
- QMK: https://docs.qmk.fm/reference_info_json ; https://github.com/qmk/qmk_firmware/tree/master/layouts/default ;
  Keychron Q1 v2 ISO https://github.com/qmk/qmk_firmware/blob/master/keyboards/keychron/q1v2/iso_encoder/keyboard.json ;
  Corne https://github.com/qmk/qmk_firmware/blob/master/keyboards/crkbd/info.json
- VIA: https://www.caniusevia.com/docs/layouts ; ZMK: https://zmk.dev/docs/development/hardware-integration/physical-layouts ;
  ergogen: https://docs.ergogen.xyz/units
- KeyV2: https://github.com/rsheldiii/KeyV2 (src/key_profiles/*.scad, src/layouts/60_percent/default.scad)
- Corne: https://github.com/foostan/crkbd
- Keychron: https://www.keychron.com/products/keychron-q1-qmk-custom-mechanical-keyboard-iso-layout-collection ;
  https://www.keychron.com/products/keychron-q1-max-qmk-via-wireless-custom-mechanical-keyboard ; https://www.keychron.com/products/keychron-q1
- Logitech G915 TKL: https://www.logitechg.com/en-us/products/gaming-keyboards/g915-tkl-wireless.html ; https://www.logitechg.com/en-za/shop/p/g915-tkl-wireless
- HHKB: https://en.wikipedia.org/wiki/Happy_Hacking_Keyboard ; Type-S review https://gigazine.net/gsc_news/en/20260103-hhkb-professional-classic-type-s
- Keycap profile guides (secondary): https://keebsforall.com/blogs/mechanical-keyboards-101/keycap-profiles-materials-buying-guide ; https://mechanicalkeyboard.net/keycap-profiles-explained/
- Mounting styles (secondary): https://www.monsgeek.com/kx2v ; https://akkogear.eu/blogs/news/keyboard-mounting-style
- Nordic overview (secondary): https://monsgeek.eu/blogs/guide/what-is-the-nordic-keyboard-layout-everything-you-need-to-know
- Wooting: https://wooting.io/product/lekker-switch-l60-v2 ; Alice/Arisu naming: https://www.keebtalk.com/t/arisu-alice-layout-catchall/12440?page=8
- Internals sources: the 75 sources of `description/mechanisms.json` (`sources`, each with URL and
  kind), among them Cherry's MX catalogue and Keymodule MX stabilizer drawing, Gateron and Kailh
  datasheets, Alps' spec 5454-31, IBM patent US4528431, ai03's MX_Alps_Hybrid footprints and
  swillkb's plate builder code (pinned commits), deskthority's Topre, membrane, scissor and
  butterfly pages, iFixit teardowns, and Keychron's Q1 stabilizer and foam note
  https://keychron.com.au/blogs/archived/keychron-q1-comes-with-south-facing-rgb-screw-in-stabilizers-and-sound-absorbing-foams-1
- Revision sources: KLE presets and samples (big-ass Enter, Kinesis Advantage, ErgoDox, Atreus,
  Leopold FC660m, Symbolics Space-cadet) https://github.com/ijprest/keyboard-layout-editor/blob/master/layouts.json ;
  KeyV2 pinned https://github.com/rsheldiii/KeyV2/tree/19f0d2faadd4949634c93f38d1a66869d29e8f43/src/key_profiles ;
  Dactyl Manuform generator https://github.com/abstracthat/dactyl-manuform/blob/ed2da9d115eff3807134ab54372112e1ca8f9780/src/dactyl_keyboard/dactyl.clj ;
  CharaChorder One https://docs.charachorder.com/CharaChorder%20One.html ;
  Optimus Maximus https://en.wikipedia.org/wiki/Optimus_Maximus_keyboard ;
  stepped Caps Lock on Cherry boards (forum) https://deskthority.net/viewtopic.php?p=80480 ;
  QMK community layouts https://github.com/qmk/qmk_firmware/tree/master/layouts/default
