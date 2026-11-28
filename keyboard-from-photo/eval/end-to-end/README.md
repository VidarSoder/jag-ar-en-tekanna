# The end-to-end check: does the built keyboard look like the one in the photo?

The owner's rule (2026-11-02): every photo's result is checked. When someone sends a photo, the 3D keyboard
must look like the real one, and nothing may be made up: no key that is not there, no legend the cap does not
show. The gold scores of each network (training/reader/score-gold.py, training/keys/score-references.py)
check one step at a time; this checks the whole chain, as the page runs it, against the 3D reference boards
(eval/references), where every real key has been fitted to its photo by hand.

## How a photo is checked

1. **The chain** (`chain.py`): step 1 (the reader, any run) reads the corners and the names; the builder's
   `describe()` makes keyboard/1; the builder builds it. Optionally pass 2: the board straightened through
   the corners, the aligner's cap-top marks (a1), the layout's keys fitted to them, and the key reader (k3)
   per key; a legend k3 reads with 0.9 confidence or more is written into the description and marked seen
   in its provenance (and a legend it reads the same as the layout's is marked seen too); everything else
   stays the layout's, marked assumed. k3 never blanks a legend: on real caps it calls printed keys blank
   at 0.99 too often (on the K2, "1", "3", "5", "A", "S", "L" all read blank).
   **The grown case** (`grown_case`, since 2026-11-15): when the aligner's marks fill clearly less of the
   corners' case than the layout's keys do (under 0.88 of their extent on an axis), the case's bezels grow
   until the keys take the marks' share of it, the board is built, straightened and fitted again, and the grown
   case is kept if keys and marks agree at least 0.05 better. Since t10 the reader puts a laptop's corners on its
   whole top case (palm rest and all) and a home computer's on the whole computer, as the gold masks draw them,
   while the layout library's case is the keyboard's alone; without it pass 2 straightened a squashed board.
   On t10: the 2006 MacBook 0.35 -> 0.86, the iBook G4 0.50 -> 0.82, the MacBook Air 11" 0.53 -> 0.69, the
   Apple II+ 0.27 -> 0.93; t7's corners sit round the keys and never grow it on the public boards.
   **Split boards** (since 2026-11-15; the eight split boards 0.699 -> 0.763 on t10, all boards 0.870 -> 0.877):
   - *the fit by halves* (`fit_halves`): a layout that falls in two halves (groups of keys at least 1 u apart, or
     on a board step 1 calls split, cut at its widest gap across) is laid on the aligner's marks half by half, each
     half on its own group of marks at the turn (every 10 degrees, -90 to 90) where keys and marks find each other
     most, kept where it agrees better than the one homography (in pass 2, and in the free placing's refit). A fit by
     halves that agrees at least 0.7 stands where the key head found under 0.45 of the layout's keys, even when step
     1's corners failed the mask check. Ergodox 0.45 -> 0.77 (the head found 31 of its 76 keys);
   - *bodies from the found keys* (`free_keys.apart_groups`, `body_outline`): found keys in groups at least 1 u
     apart, each with at least a fifth of them, are bodies of their own in the free description (`bodies[]`, each a
     shell 5 mm round the convex hull of its keys), so the built model is two halves, not one tray over the gap:
     Corne 0.59 -> 0.68, Lily58 0.82 -> 0.87;
   - *sizes against the photo's own 1 u keys* (`free_keys.one_u_top`): a free key is 1 u plus its top's excess
     over the 30 % quantile of the found tops' widths, in pitches. On tall sculpted caps the key head takes in the
     caps' sides, and the fixed gap made 1 u keys 1.25 to 2 u: Apple II 0.43 -> 0.53 (sizes right 0.09 -> 0.46).
     The Lisa lost (0.62 -> 0.57: sizes 0.24 -> 0.56, but fewer keys matched).
   Not yet: the Voyager (its halves lie too close to tell apart), the Moonlander (0.70), a Kinesis whose fit by
   halves (0.67) loses to its free keys (0.58) in auto.
   **The case shaped by step 1's mask** (`mask_case.py`, since 2026-11-16): the outline was where the product lost
   most after the legends (t11: modelIoU 0.84, step 1's own mask 0.94 on gold), as the library's case is a rounded
   rectangle round the keys. The mask, laid on the case top's plane, becomes the case's polygon, and is kept where the
   built outline agrees with the mask better. On 12 boards with the worst outlines (t11, the Pro): none worse, 10
   better, 0.693 -> 0.722 (cherry-g80-german 0.79 -> 0.85, outline 0.74 -> 0.99; ducky-shine-3 0.78 -> 0.85).
   Since 2026-11-24 the mask's raw edge is not
   built as it is (looked at beside the photos, it left the case with 3-6 mm teeth and bites): each outline is tried as a rounded rectangle and as the raster smoothed 3 mm, and the
   simplest within 0.015 of the best agreement is kept (`CASE_SIMPLER`; the whole check: 0.9098 -> 0.9105, every group up, no board's outline 0.01 worse; at 0.03 the whole check lost, outline 0.9238 -> 0.9227) (`CASE_KINDS=raw`: the raw raster as before; `CASE_KINDS=rect,smooth,raw` draws all three).
   Every try is scored on gold too (`caseShaped.goldIoU`, in the order of `kinds`), so the choice can be replayed.
2. **Drawn back on the photo**: a camera is recovered from the four corners (a pinhole through the photo's
   centre; its focal from the corners' homography, held between 0.5 and 4 times the photo's long side, as a
   photo from straight above cannot tell it), so each built cap top lands where the chain puts it, at its
   height above the case top (seen from 40 degrees up, a cap top stands most of a key behind the case top's
   plane). With pass 2 the fitted keys are placed too.
3. **Matched with the real keys**: each real key's cap top from its hand fit (`keys.json`), with its own
   axes (photo px per key unit), so distances are in key units wherever the key is. One-to-one matching
   (Hungarian) of key centres within half a key.

Per board and per placing (`camera`: step 1 alone; `fit`: where pass 2 puts the keys; `aligned`: the camera
placing moved by the homography that lays it best on the real keys, what the layout gets right whatever the
corners did, a diagnosis only; with `--free`, `free`: the free key array, the keys the step-1 run's key head finds
built as their own board (`free_keys.py`, [docs/free-shapes.md](../../docs/free-shapes.md) stage A), and `auto`:
the layout's fit where it explains the found keys, else free), `matching.compare` reports:

| number | what |
|---|---|
| recall | real keys found |
| precision, madeUp | chain keys on a real key; the number on none: **made-up keys** |
| sizeRight, sizeErrU | matched keys whose width and height agree within 1/8 u; the mean differences |
| legends | per real key that shows one, main and shift, "characters" (one printed character, exact) and "words" (without case, the signs printed beside them, and in one spelling: Ctrl = control, ⇧ Shift = shift); a missed key counts as wrong |
| legendsInvented | legends the chain prints on a matched key whose cap shows no such legend anywhere (main, shift or the small extras: K2's F1 beside its icon is printed, so not invented) |
| capColourErr | the built cap colour against the reference's (mean of RGB, 0-1); readCapColourErr: k3's own reading |
| modelIoU, quadIoU | the built model rendered through the recovered camera, and the corners' quad, against the gold mask (ignore boxes left out) |
| e2e | the headline: the mean of keys (F1), sizes right and legends right (both per real key) and modelIoU, each 0-1 |
| looks | how the built board looks (since 2026-11-16), beside e2e: the mean of the profile step 1 read being right (where the reference's profile is one of step 1's names; cherry is oem), 1 - the case colour's error (step 1's reading), 1 - capColourErr and modelIoU; the summary also has profileRight and caseColourErr |
| readMaskIoU | step 1's own case mask against the gold mask: what a built outline drawn from it could reach |
| summary groups | all, public, private, **nordic** (boards whose reference prints Swedish, Finnish, Norwegian or Danish legends: Swedish boards first, 2026-11-16) and **study** (the SweClockers study's 40 most-discussed models, `study-boards.json`: the owner wants them flawless) |
| keyRows | per reference key on the auto placing (`score.KEY_ROW`): what the cap shows, what the chain drew, the layout's legend, the key reader's reading and how sure it was, and (`styleP`, since 2026-11-21) its probability for each style spelling (arrow, media-icon, sign-or-word, F-key and role variants, `chain.STYLE_LEGENDS`) at 0.002 or more, and (since 2026-11-24) the cap's colour on the reference, as built and as read (`refCap`, `cap`, `readCap`): for tuning what the chain writes in (moved caps, blanks, a person's own print) offline. Boards placed freely keep their readings too |
| lettersSay, languageFromLetters | the language the key reader's letters name (`chain.language_from_letters`, since 2026-11-22: Ø left of Æ Norwegian, Æ left of Ø Danish, Å with Ä or Ö Swedish, Ü with Ä or Ö or ß German; Å beside Ü or ß names nothing, since 2026-11-28), recorded on every run; unless `LETTER_LANGUAGE=0` (passed to the host by check-run.sh; on by default since 2026-11-23) the board is built again in that language where step 1 read another, and languageFromLetters says from what to what |
| caseShaped | boards whose case `mask_case.py` shaped (`caseShaped` and `freeCaseShaped` per board: the outlines' IoU with step 1's mask, library case first, `kinds`, and `goldIoU` each try's on gold) |
| agreement | without the reference: the share of fitted keys with an aligner mark within 0.3 of a key, and of marks with a key, averaged (what the pseudo-labels use) |

A board whose reading the builder cannot take (describe() makes something that is not keyboard/1) counts as
failed: every number 0, as the page would show its standard keyboard instead.

**Several teachers** (`chain.Teachers`, `run_best`; since 2026-11-18): `--reader t11,t15,t17,t14` reads each photo with
each step-1 run, lays its keys with the same aligner and key reader, and keeps the reading whose pass 2 lays the most
keys on the marks (secondPass share; the first run wins ties). The runs since t11 trade boards, each 10-20 points
better or worse on some, so none ships alone, but the chain can tell which reading fits the photo. End to end
(t11+a1+k7+free on the 5070 0.8990): **t11,t15,t14 0.9059** (public +1.08, private +0.19, nordic 0.00, study +0.99;
t11 kept on 71 boards, t15 on 25, t14 on 21), as the replay on the three runs' results had said (+0.64). It costs
three readings a photo: it is the teacher's chain (and what a student learns from), not the page's. Since
2026-11-19 **t11,t15,t17,t14 0.9102** (public +0.70, private +0.11, nordic 0.00, study +0.04 against the three; no board
that read 0.80 falls below): t17 (t14 + real-reviewed-8 at 768 px) loses alone (0.8945) but errs differently from
t11, and the replay on the four single results said 0.9103. Four readings a photo.

## Running it

After training, `check-run.sh reader|aligner|keys <run>` does all of the below for that run (the companions r3,
a1, k3 unless READER, ALIGNER, KEYS say otherwise; `FREE=1` adds the free key array, label `+free`, written to
`training/runs/<run>/end-to-end-free.json`); `training/reader/train-on-gpu.sh` and
`training/keys/train-on-gpu.sh` call it themselves when a run ends well. To check many photos without references
(a new batch of real photos, a user's pictures):

    mug-from-photo/training/.venv/bin/python keyboard-from-photo/eval/end-to-end/check-photos.py <folder> --reader r6-m11 --out <folder>

By hand:

    mug-from-photo/training/.venv/bin/python keyboard-from-photo/eval/end-to-end/score.py --reader r6-m11 --aligner a1 --keys k3 [--set public|private] [--boards id ...]
    mug-from-photo/training/.venv/bin/python keyboard-from-photo/eval/end-to-end/score.py --merge <public part> <private part>

Since 2026-11-13 `check-run.sh` scores every board, the 52 private ones too, on the RTX 5070 (`seekopp-gpu`: a
copy of the code and the gold in `~/seetangent-gpu/e2e`, the private gold synced to it each run; the owner trusts
the box with it). The networks run on CUDA in full fp32 (`score.py --device`, default cuda where there is one):
about 7 s a board, 65 public boards in 7.5 minutes against 30 on the Pro, and the Pro's memory stays the
labeller's. `E2E_HOST=pro` scores the public boards on the MacBook Pro as before (`~/seetangent/e2e`, on the CPU)
and, with `PRIVATE=1`, the private ones on the Air (whose own copy is `eval/gold/private`, the only original).
t7 on both: free and auto the same to 0.0001; camera, fit and aligned differ on 5 boards, by up to 0.14 on
apple-adjustable, whose pass-2 fit flips (share 1.0 on the Pro, 0.20 on the 5070) on float noise. So compare runs
scored on the same machine. Their sheets are drawn without the photo
and nothing of theirs is committed. Run it through `time-tracking/bin/timelog run`.

## Layout

| file | what |
|---|---|
| `chain.py` | the chain on one photo: reading, description, build, the camera from the corners, cap tops and outline on the photo, pass 2 (marks, fit, key reader, the patched description), and `agreement` |
| `free_keys.py` | the free key array: the key head's cap tops laid on the board (through the frame `frames.py` picks), sized from the pitch measured on the keys, matched to the layout's keys for their rows and legends (each found cap top read by the key reader itself, `legend_for`: its reading over the layout's at 0.9, or at 0.5 where the layout does not explain the board), written as keyboard/1 (`keysMode: complete`) |
| `mask_case.py` | the case shaped by step 1's own case mask (since 2026-11-16): the mask laid on the case top's plane through the camera, the keys' footprints added, built as `case.outlineMm`, corrected once for the walls' and caps' overshoot, each outline tried as a rounded rectangle and smoothed (the simplest within 0.015 kept; since 2026-11-24), kept where its outline agrees with the mask at least 0.02 better than the library's case (no gold); one-body boards only, for the layout's fit and the free key array alike (`MASK_CASE=0` turns it off) |
| `accent_colours.py` | accent caps from the key reader's per-key colours (2026-11-24; on since the 117-board check, cap colour error down in every group; `ACCENTS=0` turns it off): keys plainly another colour than the board's usual read (coloured, far, another hue), in groups of two or more and at most 40 % of the keys, written in as `key.colour.cap` at their median read moved by the shading's offset; for the layout's fit and the free key array alike. Also `CASE_HEIGHTS=1` (chain.py): the case at the references' median height for its profile and exposure |
| `frames.py` | the frame the free key array is laid in: step 1's corners when they hold (a quad its case mask allows, most keys laid sanely, a plausible pitch), else the best of step 1's, the peak-decoded corners, the mask's quad and a frame from the keys, chosen by the keys laid sanely, the mask and the pitch's evenness across the board; step 1's corners swapped for a candidate that passes the mask check, and no layout fit kept through corners that fail it; clusters of found keys outside step 1's quad (another keyboard beside it) are left out |
| `legend_rules.py` | when the key reader's main legend replaces the layout's (since 2026-11-17), for the layout's fit and the free key array alike: over 0.9 as before; the same key in the cap's own style (⇧ for "⇧ Shift", ⌥ or "option" for Alt) from 0.2; look-alike characters (O 0, I 1 / |) only at 0.995; never a numpad digit's second print (End, PgUp) |
| `media_row.py` | media function rows (2026-11-25, `MEDIA_ROW=0` turns it off): where the key reader gives icons on at least two F-keys, each F-key's icon becomes its main legend and the F-number an extra print below it (legend layout `fkey`), for the layout's fit and the free key array alike |
| `split_place.py` | a split board's halves placed where the fit by halves lays them (2026-11-25, `SPLIT_PLACE=0` turns it off): per half the rigid turn and shift that lay its cap tops on its fitted centres, written as `bodies[]` placements and drawn again; kept where the outline agrees with step 1's mask at least 0.02 better (no gold) |
| `matching.py` | keys matched one to one in key units; the numbers above |
| `score.py` | the check on every reference board: `results/<label>.json` and `sheets/<label>/<id>.jpg`; sizes against a board's `key-units.json` where its reference draws the caps as seen (the Kinesis's wells) |
| `study-boards.json` | the SweClockers study's top 40 models and the reference boards that are one of them (score.py's `study` group) |
| `check-photos.py` | the chain on any photos nobody labelled (a folder of them): per photo the agreement of the aligner's marks with the layout's keys, a verdict (agrees, review, failed) and a sheet (keys a mark confirmed green, keys none did magenta, marks no key took orange) |
| `check-run.sh` | a finished run checked end to end: every board on the 5070 (`E2E_HOST=pro`: public ones on the Pro, private ones on the Air; `E2E_HOST=pro-all`: every board on the Pro's CPU; `E2E_HOST=studio`: every board on the Mac Studio's CPU, beside its training), merged, copied to `training/runs/<run>/end-to-end.json` (`TAG` keeps a second result beside it); the `train-on-gpu.sh` scripts and `reader-studio.sh` (since 2026-11-16) call it when a run ends (`E2E=0` skips it) |
| `replays/` | offline replays of a chain rule on a saved result, before any live check: `style-pool.py` (board-level spelling styles from the key reader's pooled `styleP`; per family fixed and broken, threshold chosen on one id-hash half and scored on the other) |
| `results/` | one summary per run (label: reader+aligner+key reader): totals over all, public and private boards, and every board's numbers |
| `sheets/` | not in git: per board, the photo with the real keys (green found, orange missed), the made-up keys (magenta), wrong legends (the chain's, red), the corners and the built model's outline (cyan) |

The same chain labels real photos for training: `training/real/pseudo-labels.py` (training/README.md).

## Results

2026-11-02, both readers with a1 and k3 and pass 2 (`results/r3+a1+k3.json`, `results/r6-m11+a1+k3.json`; "e2e
fit" is the chain as the page runs it, "e2e camera" step 1 alone; legends right in brackets: the layout's own,
without k3):

| run | boards | e2e fit | e2e camera | recall | precision | made-up keys | size right | legends right (layout's own) | legends invented | cap colour err | modelIoU | agreement |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| r3+a1+k3 | public (65, 3 failed) | 0.709 | 0.569 | 0.789 | 0.808 | 383 | 0.731 | 0.623 (0.627) | 1294 of 5332 | 0.112 | 0.700 | 0.821 |
| r3+a1+k3 | private (52, 3 failed) | 0.800 | 0.696 | 0.852 | 0.850 | 205 | 0.842 | 0.718 (0.755) | 793 of 4513 | 0.117 | 0.787 | 0.885 |
| r3+a1+k3 | all (117, 6 failed) | 0.749 | 0.625 | 0.817 | 0.827 | 588 | 0.780 | 0.665 (0.683) | 2087 of 9845 | 0.114 | 0.738 | 0.849 |
| r6-m11+a1+k3 | public (65, 1 failed) | 0.687 | 0.591 | 0.750 | 0.763 | 429 | 0.692 | 0.592 (0.573) | 1208 of 5122 | 0.090 | 0.721 | 0.755 |
| r6-m11+a1+k3 | private (52, 4 failed) | 0.832 | 0.739 | 0.886 | 0.875 | 189 | 0.874 | 0.755 (0.790) | 772 of 4735 | 0.116 | 0.831 | 0.930 |
| r6-m11+a1+k3 | all (117, 5 failed) | 0.751 | 0.657 | 0.811 | 0.813 | 618 | 0.773 | 0.665 (0.667) | 1980 of 9857 | 0.102 | 0.770 | 0.830 |

- **The two readers tie over all boards** (0.751 and 0.749): r6-m11 is better on the private boards (0.832 vs
  0.800) and on colour, and worse on the public ones (0.687 vs 0.709), all of it from its corners. On 9 public
  boards (the Razer BlackWidow on its box, the MacBook Air 11, both Apple II, the Lisa 2, ...) one corner lands
  far from the keyboard, the camera from the corners is nonsense, the straightened board shows no keys, a1
  finds no marks, and pass 2 has nothing (agreement 0, e2e near 0) where r3 scores 0.7-0.9 with the same layout.
- **Why the corners miss**: the reader's corner is the soft-argmax of its heat map, the mean over the whole map.
  Where a corner is hidden or at the photo's edge, the map has two peaks and the mean falls between them (the
  Razer's front-left corner: the map's peak is right, but holds 23 % of the mass; the mean sits near the
  back-left). All 9 collapses have a corner more than 0.1 of the photo from its peak (r6-m11: 7 boards over
  0.15, r3: 3). Different, rarer: a confident wrong corner (r6-m11 puts the MacBook's front-right on the lid's
  top corner, 97 % of the mass), which needs laptops in training. The decode around the peak, tried below,
  rescues the split maps; the confident wrong corners stay.
- **Made-up keys**: about 600 of about 9,800 the chain builds (precision 0.81-0.83); half of them on ten boards,
  mostly vintage, Apple and split boards read as another layout (an Apple IIc read as a TKL, a Voyager as a 4x12). Step 1 alone makes up four times as many
  (2,420): pass 2's fit is what puts keys where the keys are.
- **Legends**: k3's patching does not help yet; on the private boards it costs 3.5 points against the layout's
  own legends (0.718 vs 0.755 for r3). It stays at 0.9 confidence and never blanks; a better k3 on real caps
  (training/real/pseudo-labels.py) is the way up. About a fifth of the legends the chain prints (2,000 of 9,850) are
  not on the cap: mostly the layout's legends on boards whose language or layout is wrong.
- **Agreement predicts the score without a reference**: over the public boards, the agreement of a1's marks with
  the fitted keys and the true F1 correlate 0.98 (r3) and 0.98 (r6-m11); boards at 0.8 or more have F1 0.97.
  This is what lets the pseudo-labels trust a real photo, and check-photos.py judge any photo.

### Step 1 from t3 (2026-11-10)

t3 (the one-model teacher, `training/runs/t3`) read step 1 on all 117 reference photos on the Air (`read-step1.py
--readers t3`, 47 s on MPS; the private photos never left the Air), then `score.py --step1 ... --reader t3` with a1 and k3,
everything scored on the Air (`results/t3-step1+a1+k3.json`, `results/t3-step1@peak+a1+k3.json`). Fit e2e:

| step 1 | all (117) | public (65) | private (52) | legendRight | made-up keys | size right | collapses (<0.3) |
|---|---|---|---|---|---|---|---|
| r3 | 0.749 | 0.709 | 0.800 | 0.665 | 588 | 0.842 | 15 |
| r6-m11 | 0.751 | 0.687 | 0.832 | 0.665 | 618 | 0.831 | 16 |
| **t3** | **0.803** | **0.770** | **0.845** | 0.708 | 629 | 0.896 | 7 |
| t3@peak | 0.800 | 0.768 | 0.839 | 0.696 | 633 | 0.897 | |

- **Five points over the best small reader**, most on the public photos (+8): the wrong-object collapses are gone (the
  Apple II, IIc, Lisa 2, MacBook Air 11, the Razer on its box, the Raspberry Pi board all from about 0 to 0.5-0.9).
- **Every collapse left is a split board** (Corne, ErgoDox, Kinesis Advantage, Lily58, Sofle, Moonlander, Voyager): one
  quad cannot hold two halves; step 1 for splits is the next structural gap.
- 16 boards lose more than 0.02 against r6-m11, 11 more than 0.05; the largest: ducky-shine-3-yellow-desk 0.96 -> 0.55,
  filco-majestouch-105-top 0.90 -> 0.70, ibook-g3-clamshell-blue 0.54 -> 0.33. t3 is a judge (never shipped), so the ratchet
  does not apply to it; these boards are what a small model taught by t3 must not lose.
- The peak decode does not help t3 (as for t1).

### Step 1 from the teacher, and the corners decoded round the peak (2026-11-02)

`score.py --step1` runs the chain from readings made elsewhere (training/real/read-step1.py on the RTX 5070),
so the big teacher t1-large-dinov3 (too slow for the page) and the decodes can be scored without changing a
run. `@peak` takes each corner as the mean of a small window round its heat map's peak in place of the
soft-argmax; `@mask` takes the peak's corners only where their quad covers the reader's own mask better
(labelling/fields.py `best_corners`). "Collapses": boards under 0.3. With a1 and k3, pass 2, e2e fit:

| step 1 | public (65) | collapses | quad IoU | private (52) |
|---|---|---|---|---|
| r6-m11 | 0.687 | 12 | 0.789 | 0.832 |
| r6-m11@peak | **0.721** | 8 | 0.830 | **0.835** |
| r6-m11@mask | 0.706 | 9 | 0.831 | 0.833 |
| t1-large-dinov3 | **0.737** | 7 | 0.839 | |
| t1-large-dinov3@peak | 0.722 | 8 | 0.833 | |
| t1-large-dinov3@mask | 0.732 | 7 | 0.841 | |
| consensus (labelling/fields.py) | 0.737 | | | |

- **The peak decode is worth 3.4 points to r6-m11 on the public boards and costs nothing on the private
  ones**: it rescues the split heat maps (the Razer on its box 0.00 to 0.88, the Asus ROG 0.13 to 0.94, the Raspberry
  Pi keyboard 0.01 to 0.46, the Apple IIc 0.15 to 0.35). Over all 117 boards r6-m11@peak comes to about 0.77, against 0.75 for r3 and for
  r6-m11 as it decodes now. No retraining: it is a change to how the corners are read off the maps.
- **The teacher does not need it**: its maps are rarely split, and where the peak moves a good corner it costs
  a little (0.737 to 0.722). The mask-picked decode sits between for both.
- **What is left are wrong objects**: r6-m11's other collapses (both Apple II, the Lisa 2, the MacBook Air 11,
  the iPad Pro's Magic Keyboard) are confident outlines of the wrong thing (the computer's case, the lid) with
  most of the mass at the peak. The teacher outlines the laptops right; built-in keyboards in the training
  data (the real photos, the pseudo-labels) are the way to fix the small reader.

