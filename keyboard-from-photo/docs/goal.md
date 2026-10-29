# Goal: the keyboard gold set

Set 2026-10-29. The first thing this part builds, before any model: the gold keyboards that every
later change is measured against.

## What "done" means

1. **A schema, `keyboard/1`,** that describes a physical keyboard well enough to build it in 3D:
   form factor, physical layout (ANSI, ISO, JIS, ISO-Nordic first-class), every key's place and
   size in units (1u = 19.05 mm), keycap profile, material and colours, switch family, case
   (material, angle, size, colour) and extras (knob, screen). Every field says where its value
   came from: seen in the photo, from a sourced spec, or assumed. Based on research into how
   keyboards are categorised (keyboard-layout-editor, QMK, VIA, ISO/IEC 9995, SS 66 22 41), not
   invented here.
2. **A main set of gold keyboards** (`eval/gold/gold.json` `keyboards`), at least 25 in this first
   round and growing after it, covering what people own and talk about
   ([sweclockers-study.md](sweclockers-study.md), the owner's study, which decides the priorities):
   75%, TKL, 100% and 65% first, then 96%, 60%, low-profile and split. At least six are ISO-Nordic
   (Å Ä Ö visible). **The named boards must be in it**, each with at least one gold photo, so
   they can be made to come out great:
   - *Tier 1, first:* Keychron Q1, K2, Q6, Q5, K8, V1; Glorious GMMK Pro and GMMK 3;
     Logitech G915 / G915 TKL; Wooting 60HE and 80HE; ASUS ROG Azoth; Meletrix Zoom75;
     MonsGeek M1; Qwertykeys Neo65 / Neo75.
   - *Tier 2, next:* every other model in the study with 10 or more posts since 2023: Filco
     Majestouch, HHKB, Ducky Shine / One 2 / One 3, DZ60, Varmilo VA87 and minilo, GMMK 1/2,
     Cooler Master CK/SK, Logitech G815 and MX Keys / MX Mechanical, Planck, IBM Model M,
     KBD67/75, Keychron Q2 / Q3 / K3, Corsair K70, Anne Pro 2, Tofu60/65, Cherry G80, Zoom65 and
     Zoom98, Razer BlackWidow / Huntsman, Kinesis Advantage, Qwertykeys QK65/75/80, SteelSeries
     Apex Pro, ASUS ROG Strix Scope, Lofree Flow, Corne, Epomaker TH80, ZSA Moonlander / Voyager,
     Lily58, Wobkey Crush80.
   - *Apple, all of it (the owner's addition, 2026-10-29):* every distinct Apple keyboard design,
     desktop and laptop, from the Apple II and the first Macintosh keyboards through the Extended,
     Adjustable, Pro, aluminium and Magic Keyboards, PowerBook, iBook, MacBook, MacBook Air and
     MacBook Pro, to the iPad keyboards; Swedish (ISO) Apple layouts wherever a photo exists.
   Where no openly licensed photo of a named board exists, the owner is asked for one (below);
   it is never left out quietly. A coverage list shows which named boards have gold and which
   are still missing.
3. **A wide set of at least 15** (`wide`): the hard cases, scored apart. Vintage and terminal
   boards, contoured ergonomic, laptops, RGB in the dark, steep angles, cluttered desks, hands on
   the keys, two keyboards in one photo.
4. **Each entry is complete and checked:**
   - an openly licensed photo with source, licence and credit;
   - a silhouette mask from a teacher, checked by eye on a review sheet, fixes recorded;
   - the four corners of the case's top face, for the camera fit;
   - a full `keyboard/1` description that validates: the key array matches the photo (keys
     counted in the photo, not copied from a spec), colours picked from the photo;
   - the identified model, if any, with its specs from a sourced catalogue entry (manufacturer
     pages first), never estimated;
   - a `review` line: what was checked, by whom, when.
5. **Each one looks great on a gold gallery page** (Swedish, no layout shift): the photo with the
   mask's outline, the layout drawn from the key array in the photo's colours, and the data.
   Checking an entry means checking the page: the drawn layout must match the photo key for key.

## Order

Schema and taxonomy research, then the priority boards' specs and photos, then masks and review,
then annotation, then the gallery. The goal is reached when every check above holds and
`token-accounting/bin/tokenledger verify` passes on the commit.

## Fallback

Openly licensed photos of the newest boards (Keychron Q-series, Azoth, Zoom75) may be scarce.
Where none exists, ask the owner for photos of their own boards (as mug-from-photo's
`eval/measured/` did) rather than using shop or press photos.
