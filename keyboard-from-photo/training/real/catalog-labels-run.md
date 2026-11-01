# Catalogue label run (2026-11-01)

Written by Codex (gpt-6-luna), which built `catalog-labels.py`; reviewed and tightened after (below).

Catalogue rows: 20,067. Output: `/Volumes/SSD/seetangent/catalog-labels.jsonl` (merged into the real training set by `check-real.py --labels`).

## Label coverage

- **size:** 4,842 rows; tkl 1,141, 65 1,071, 75 784, 60 677, 100 634, 40 536
- **standard:** 5,590 rows; ansi 3,749, iso 1,841
- **split:** 6,129 rows; unibody 4,843, split 1,286
- **model:** 32 rows; asus-rog-azoth 2, ibm-model-m 2, meletrix-zoom65 2, meletrix-zoom75 2, asus-rog-falchion 1, ducky-one-2 1, ducky-one-3 1, glorious-gmmk-pro 1, keychron-k8 1, keychron-q1 1, keychron-q1-he 1, keychron-q2 1, keychron-q3 1, keychron-q5 1, keychron-q6 1, logitech-mx-keys 1, logitech-mx-mechanical 1, razer-blackwidow 1, razer-huntsman 1, steelseries-apex-pro 1, wooting-60he 1, wooting-80he 1, meletrix-zoom98 1, ducky-shine 1, filco-majestouch 1, topre-realforce 1, vortex-pok3r 1, wooting-one 1
- **build:** 9 rows; scissor-membrane 9
- **profile:** 99 rows; cherry 77, oem 21, sa 1
- **ref:** 0 rows; none

## Agreement with reference boards

65 reference boards; 18 model-name matches across 16 catalogue rows. Agreement uses only labelled facts and comparable reference fields.

- **size:** 2/2 (100%); the Topre Realforce family size is withheld after its catalogue TKL fact conflicts with a 100% reference board.
- **standard:** 1/1 (100%); the Asus ROG Azoth family standard is withheld because its catalogue ISO-UK fact conflicts with an ANSI reference board.
- **split:** 3/3 (100%); no disagreements

## Rules and limits

- Size is emitted only for explicit 100%, TKL, 75%, 65%, 60% or 40% form factors; 96%, Alice, split and macro/numpad categories are left unknown.
- Standard is emitted only when layout facts contain one ISO or ANSI family. A model with catalogue rows in multiple sizes or standards loses that head across those rows; the reference conflicts found for Topre Realforce size and Asus ROG Azoth standard are also withheld for those families.
- Split status follows explicit split form factor; listed other keyboard form factors are unibody.
- Model requires exact normalized brand plus model equality with a vocab model. This yields few matches; grouped names and fuzzy aliases are deliberately omitted.
- Build is labelled only for pure scissor switches; profile uses exact known profile names and standard aliases. No ref or language labels are inferred: catalogue layout terms do not identify one unique ref, and legends are unknown.
- Residual uncertainty: catalogue form and layout fields can describe a product family or one SKU while pictures show another variant. Reference comparison is sparse and name-based, so it cannot validate all 65 boards or catalogue facts.

## After review

- The labels are keyed by the list's id (`catalog:<id>`) and the training rows by the photo's file: `check-real.py`
  maps one to the other through `fetched.jsonl` (the first version would have matched nothing).
- Standard is labelled only when every listed layout says the same: Europe's language layouts (FR, DE, ES, IT ...) are
  ISO boards, so "ANSI; FR" is either and gets none, and an unknown term (JIS, RU, INT ...) leaves it unknown.
  Standard then covers 5,886 rows (FR-only and the like now count as ISO).
