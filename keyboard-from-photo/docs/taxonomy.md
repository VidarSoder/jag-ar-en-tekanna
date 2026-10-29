# Keyboard taxonomy for keyboard-from-photo (draft, 2026-10-29)

How to describe and categorise a physical keyboard so that (a) gold photos can be annotated with
checked answers, (b) a reader (segmentation + parametric fit) can output a description, and
(c) a builder can make a convincing 3D keyboard from it. The schema is `keyboard-1.schema.json`;
six example instances are in `examples/`.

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
| `contoured` | Keys in 3D wells | Kinesis Advantage, Dactyl | concave key wells; built flat with `approximations: [contoured-key-wells]` |

### 2.3 `form.split`

`unibody` (one case, including Alice and Kinesis Advantage) or `split` (two halves; then the
`split` block holds `mirrored`, `gapMm`, `splayDeg`, `tentDeg`, `connected`). Gap/splay are
placement in the photo, not product properties. Both halves share one u coordinate system (as KLE
draws the Ergodox) and each key has `half`.

### 2.4 `form.height`

| Value | Definition | Examples | Photo cue |
|---|---|---|---|
| `standard` | MX-height switch + cap (and Topre, Alps, buckling spring) | Keychron Q, HHKB, Model M | tall caps, deep shadow under them |
| `low-profile` | low mechanical switches + low caps: Kailh Choc v1/v2, Logitech GL, Gateron LP | Logitech G915 ("low-profile mechanical switches", [Logitech](https://www.logitechg.com/en-us/products/gaming-keyboards/g915-tkl-wireless.html)), NuPhy Air, Lofree Flow *(the last two: general knowledge, not verified)* | thin board, caps a few mm high, switch housings often visible from the side |
| `chiclet` | scissor/butterfly, flat caps separated by a frame | Logitech MX Keys, Apple Magic Keyboard, laptops | flat square caps in holes in a top plate |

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

ANSI vs ISO is the single most valuable layout call for this user base (Nordic ISO is mentioned
3x more than ANSI in the SweClockers study). It is visible in nearly every top or angled photo:
**Enter shape + the key between left Shift and Z.** Gold should check it on every photo.

### 3.2 Variants (each its own enum in the schema)

| Field | Values | Notes |
|---|---|---|
| `enter` | ansi, iso, big-ass, 1u, none | ISO Enter in KLE: w 1.25, h 2, x2 -0.25, w2 1.5, h2 1 |
| `leftShift` | ansi (2.25u), iso (1.25u + B00), split (ANSI 1.25u + 1u), other, none | |
| `rightShift` | 2.75u, split, 1.75u (beside an up arrow), short-with-arrow, other, none | |
| `backspace` | 2u, split (2 x 1u), 1.5u-hhkb, 1u, other | |
| `bottomRow` | 6.25u, 7u-tsangan (1.5/1/1.5 + 7u), 7u-wkl (1.5/gap/1.5 + 7u), hhkb (1.5u gap + 1u + 1.5u + 7u + 1.5u + 1u, from QMK `60_hhkb`), 6u, split-space, grid, thumb-cluster, other | Model M's 101-key row has no Win keys, the row later called WKL *(to check on a photo)* |
| `functionRow` | gapped, flush, none | Q1's F-row sits 0.25u above the number row (QMK `y` 0 vs 1.25) |
| `arrows` | inverted-t, inverted-t-dropped (75/65: Q1's up arrow at y 4.5, rest at 5.5), in-row, layer | |
| `navCluster` | full (6 keys + PrtSc row), column (75/65), none | |
| `numpad` | separate, integrated, left, none | |

---

## 4. Legends and ISO-Nordic

`keycaps.legends.language` is what is **printed**; the OS keymap is never visible and is not
described. Values: sv-SE, fi-FI, nb-NO, da-DK, nordic (combined), is-IS, en-US, en-GB, de-DE,
de-CH, fr-FR, es-ES, it-IT, pt-BR, ja-JP, ko-KR, us-intl, blank, other, unknown.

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
  function / nav / numpad, drives colourway), `legend` (main / shift / altgr / front / extra),
  `profileRow` (the set's own row label), `homing` (bar / dot / deep-dish), `stepped`, `half`,
  `kind` (key / encoder / blank / decal), per-key `colour`.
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

The builder needs a sourced row table per profile; KeyV2 is the default, overridden per set via
`keycaps.rowHeightsMm` when a measured or manufacturer value exists. **Open**: none of
Signature Plastics', GMK's or Cherry's own pages with row heights could be reached in this
research.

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

---

## 8. Case (`case`) and features (`features`)

| Field | Values / unit | Photo? | Notes |
|---|---|---|---|
| `material` | aluminium, plastic, polycarbonate, acrylic, wood, steel, copper, brass, zinc-alloy, titanium, mixed | often inferable (anodised sheen, plastic texture, clear PC) | render option; aluminium most common, copper rising (SweClockers). `bottomMaterial` for two-piece cases (G915: "5052 aluminum alloy top case joins a steel-reinforced base", [Logitech](https://www.logitechg.com/en-us/products/gaming-keyboards/g915-tkl-wireless.html)) |
| `finish` | anodised, e-coated, cerakote, powder-coated, painted, polished, brushed, bead-blasted, raw, matte, glossy, frosted, clear, textured | yes | drives PBR roughness/metalness/transmission |
| `colour`, `bottomColour` | #rrggbb | yes | white-balanced |
| `keyExposure` | recessed, flush, floating | yes, from any angled photo | one of the biggest visual differences: Keychron Q / Zoom75 (recessed) vs G915 / Ducky One (floating) |
| `outline` | rounded-rectangle, wedge, halves, contoured, custom (+ `outlineMm` polygon) | yes | |
| `footprintMm` | width, depth (mm) | measured (key pitch is a built-in scale) or spec | G915 TKL 368 x 150 mm; Model M 492 x 210 mm; K120 450 x 155 mm (sources in examples) |
| `heightMm` | front, back, withCaps | side views only; else spec | spec sheets often give one height without saying where (G915 22 mm, Model M 30 mm / 58 mm with feet) |
| `typingAngleDeg` | deg | side views; else spec | Q1 Max: feet 2.4 mm and 5.2 degrees (Keychron, via search summary) |
| `bezelMm` | top, bottom, left, right | measured from a top-down photo | rarely published; or derived = footprint - key area |
| `cornerRadiusMm` | mm | measured | |
| `mount` | tray, top, bottom, sandwich, gasket, leaf-spring, o-ring, plateless, integrated-plate | **never** | definitions agree only loosely across vendor blogs ([MonsGeek guide](https://www.monsgeek.com/kx2v), [Akko](https://akkogear.eu/blogs/news/keyboard-mounting-style)); spec-only |
| `weightG` | g | never | spec-only |
| `features.controls` | knob, roller, button, slider, touch-bar, trackpoint, trackball, touchpad at (x, y) u | yes | a knob in a key slot is a key with `kind: encoder` (VIA's `e0`) |
| `features.screen` | rect in u | yes | Corne OLED, LCD 75% boards |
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
| switches.* | no | no | floating boards only | spec | no |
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
3. **Contoured and tented boards** (Kinesis Advantage, Dactyl, tented splits): keyboard/1 has no
   per-key z or key-well model; recorded in `approximations`. A keyboard/2 might add per-key
   `z`/tilt.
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
