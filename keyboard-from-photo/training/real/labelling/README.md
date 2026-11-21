# Labelling real photos: several witnesses, every value with its sources

The owner's ask (2026-11-02): label the real photos with the big teacher, and "a way better way of labeling".
A label is trained on only when witnesses that fail in different ways agree on it; everything else is left
out or goes to review. Every value keeps its sources and a status: **confirmed** (trained on), **uncertain**
(left out), **rejected** (a witness contradicts the others: review), and for a legend also **disputed**
(waiting for the independent reader).

## The witnesses

| witness | what it says | where it runs |
|---|---|---|
| t1-large-dinov3 (the teacher, ConvNeXt-L) | step 1: corners, layout, size, standard, split, colours ... | the RTX 5070 (`../read-step1.py`; 3 photos a second) |
| r6-m11 (the shipped-size reader) | the same, a second opinion; the language (t1 is weaker there) | the 5070, with t1 |
| the catalogue | facts about the product in the photo (`catalog-labels.jsonl`, joined through `fetched.jsonl`) | |
| a1 (the aligner) | where the caps are: does the layout's geometry fit them? (agreement, eval/end-to-end) | the MacBook Pro (`../pseudo-labels.py judge`) |
| k3 (the key reader) | each cap's legends; which language the caps print | the Pro, with a1 |
| an independent reader (a general vision-language model) | a disputed cap's legends, read from scratch | the 5070 (`bench-readers.py read`) |
| Claude (Sonnet and Opus, the top rung) | the hard keys: what the rungs below left uncertain | Claude Code subagents reading sheets (`claude-reads.py`) |

## The rules

Board fields (`fields.py`), measured on the 65 public reference photos:

| field | confirmed when | right there |
|---|---|---|
| ref, size, standard | t1 = r6, both 90 % sure or more, and a1's marks fit the layout (agreement 0.8 or more) | 0.83, 0.95, 0.92 (most of ref's misses name a generic layout of the same shape) |
| split | t1 = r6, both 90 % sure | 1.00 |
| language | t1 = r6, both 97 % sure; or the caps' legends pick it | 1.00 |
| build, exposure, profile, model | only the catalogue: both readers share confident mistakes (build 0.71-0.80, exposure 0.71-0.79, profile 0.22-0.60) | |
| colours | t1's and r6's within 0.08 | |
| corners | t1's and r6's within 0.02 of the photo, every heat map's peak holding half its mass or more | t1's worst corner 0.024 off |

The catalogue against two readers that agree rejects (review); with one reader it confirms; alone it
confirms only build, exposure, profile and model.

Legends (`legends.py`), the ladder:

1. The layout and the language give the expected legend (only where the language is confirmed, or every
   candidate language prints the same on that key).
2. k3 reads the expected legend, at least 50 % sure: confirmed.
3. Otherwise disputed: the independent reader reads the cap. It reads the expected legend: confirmed (k3 was
   wrong; it calls printed caps blank too often). It reads what k3 read: confirmed as **what is on the cap**
   (a changed cap: another set, an artisan, a blank, a moved cap, a custom legend). Neither: uncertain.
   Nothing read proves nothing: where the independent reader sees no legend the legend is uncertain (both
   readers miss small shift legends), except the empty shift of a cap it confirmed as the layout's own.

4. The top rung, Claude (`claude-reads.py`; the owner's go, 2026-11-02, on one condition: "no errors on
   these ones"): two readers, Sonnet and Opus, each see the key and its row with the key outlined, never
   each other's answer, the truth or the layout. A key is labelled where both give the same legends and
   both are sure; where that is not what the layout expects (a changed cap, or no expectation), a third
   read by Opus with the whole board in view must say the same, and also says what the cap is (custom
   text, icon, artisan, blank, another set or language, a sticker) and its colours. Legends are open text
   (new ones go to `new-legends.jsonl`, for the key reader's vocabulary and the fake-photo factory) and
   are compared as sets in one spelling (`legend_set`: glyph variants, icons named or drawn, where on the
   cap a legend sits; but Bild ↑ is not Bild ↓).

A key that fails the check is read, never filled in from the layout. The language itself: where at least 4 of
the keys that tell the candidate languages apart (k3 at least 90 % sure, not blank) pick one language, 75 % of
them, and 3 more than the next, the caps decide.

## Layout

| file | what |
|---|---|
| `fields.py` | the board fields settled: `settle`, the reading the chain runs with (`chain_reading`), the catalogue's facts (`Catalogue`), a letterboxed reading put back on its photo (`unletterboxed`) |
| `legends.py` | the legend ladder (`ladder`) and the language from the caps (`language_evidence`) |
| `bench-readers.py` | which independent reader: every key of the public 3D references cut at its own shape and read by vision-language models (Florence-2, Qwen2.5-VL, Qwen3-VL), scored like training/keys/score-references.py |
| `catch-rate.py` | does the ladder catch changed caps? Fake sets C, D and F (every changed cap labelled) through the ladder |
| `claude-reads.py` | the top rung: items (key, row and board views), the sheets, the readers' prompt, the rule (`settle`: labels.jsonl with key-reader fields, third.txt, new-legends.jsonl), and the score against the references |
| `photo-review.py` | reviews by eye (below): every training photo looked at by Claude in a Claude Code session, researched, and given board labels with evidence; `pull`, `next N` (sheets; it claims them in `claims.jsonl`, so Claude Code and Codex can run at once and never get the same photo), `show`, `zoom`, `sample`, `add` (validates and appends), `stats`, `mirror`; each sheet has a render hint (flat backdrop, no sensor grain: a hint, the eye decides) and the source catalogue board's QMK key rows |
| `pro-labeller-cursor.md`, `record-cursor-usage.py` | the review run through Cursor's CLI (`ENGINE=cursor` in `run-on-pro.sh`): what differs from the brief, and the run's exact usage put in the token ledger |
| `pro-labeller-codex.md`, `record-codex-usage.py`, `run-codex-on-pro.sh` | the review run through Codex CLI on the owner's ChatGPT plan, the only labeller since 2026-11-15 (the owner: "just use the codex one"); since 2026-11-16 it runs beside `run-on-pro.sh` when the Claude account has room (the photo claims keep them apart): what differs from the brief (`reviewer` names the model, no commits), each response's exact usage put in the token ledger from Codex's own session file (normalizer `codex`), and the runner, which takes its model from `real-review/codex-settings` (default `gpt-6-astra`, high effort), runs any exam waiting in `real-review/codex-exams/` first, and starts no batch while a Claude batch runs or after `UNTIL` |
| `keep-labeller.sh`, `install-labeller-agents.sh` | both runners kept going on the Pro by launchd (since 2026-11-18, the owner: "can you run these things instead? to make sure you can properly restart"): two login agents (`com.seetangent.labeller-claude`, `-codex`) open a keeper in Terminal (launchd's own jobs may not read ~/Desktop) once the owner is logged in after a restart, which starts a runner, watch one started by hand, start it again 30 min after it gives up, and stop on `PAUSE` or `DONE`; log `real-review/keeper.log` |
| `codex-exam.py`, `pro-labeller-exam.md` | the labeller's exam: six photos Claude already reviewed (three hard masks, nine confirmed fields, a cut-out, a duplicate), reviewed again by the model under test on an exam folder of APFS clones with no trace of those reviews, scored against Claude's (keep, fields agree/wrong/extra/missed, mask IoU and edge error, tokens and the plan's limits used); `table` puts the exams side by side |
| `audit-reviews.py` | machine checks over every latest review (mask pieces, holes, size, edges, distance from the auto mask; confirmed values both readers read otherwise; near duplicates), with flags and a list to look at by eye; the ones a look confirms go to `real-review/audit/recheck.txt`, which the labeller does before new photos |
| `make-reviewed-set.py` | a training set from the reviews by eye: kept photos only, their checked masks in the 512 px letterbox, confirmed values only (an `--extra` for `train-reader.py`, with `report.json`); `--leave-out` the gold pictures `../gold-leak.py` finds |
| `mask-fix.py` | a real photo's mask made exact: SAM 3 (local, mlx_vlm) on a crop round the board, its masks taken and cut (`--take`, `--minus`, `--cut`/`--add` boxes, `--add-poly` for a thin edge part SAM leaves out, `--cut-poly` for a slanted sliver such as a cast shadow, `--add-sam` for a small part SAM finds only in a tight crop of its own, `--hole-poly` for an object lying on the board inside its outline (taken out after the holes are filled), `--white-backdrop` to set the outline by brightness where the sweep is clipped white (fins and steps SAM cuts through), `--detail` crops for more pixels on an edge (and on a wire: inside a `--detail` crop the `--minus-last` strands come from the tighter crop too), `--minus-last` for thin wires lying across the board: the `--minus` masks taken away again after the polygons and the fill, with `--strand-level` only their pixels darker than a grey, since SAM's mask of a thin wire is wider than the wire), written to `real-review/masks-fixed/<id>.png` at the original's size with its recipe; `sam` (the candidates, numbered), `make`, `look` (one box at up to x6; `--auto` for mask-auto.py's mask before `accept`, `--trained` for the trained one), `edges` (zooms covering the whole outline, 8 a page, to check edge by edge) |
| `mask-auto.py` | exact masks without a reviewer on every photo: SAM 3 makes the mask as `mask-fix.py` starts one (keyboard, minus cables and hands, holes filled) and BiRefNet and BEN2 are measured against its outline along the whole edge (`run` writes `real-review/masks-auto/` and `auto.jsonl`); `calibrate` checks it against the masks fixed by eye and shows which agreement rule gives only exact masks; `sheet <id>` shows an auto mask to judge edge by edge and `accept <id>` makes it the fixed mask, with `--cut-poly`/`--add-poly` for a small edit the eye found on an otherwise exact auto mask (a spur, a tab) or many small added quads along a measured edge (pinholes between them are filled) and `--cut-backdrop x0 y0 x1 y1` for the backdrop's colour seen through gaps between caps that the auto mask bridged (only pixels of that colour that reach the outside are cut, and the specks of the backdrop's texture the cut leaves inside the box go too; `--backdrop-chroma` cuts only pixels with the backdrop's tint as well, for a coloured cloth beside black or grey caps lit to a like brightness), and `--set-dark x0 y0 x1 y1` for a dark part against a light backdrop that the auto mask cut through (a laptop module's metal mounting tabs on a white sweep: inside a tight box the mask is set by Otsu's brightness threshold, holes of 20 px or more stay out), and `--drop-piece x y` for a second device the auto mask kept as a separate piece (a macropad or knob box beside the board: the whole piece at that point is taken out), and `--grow n x0 y0 x1 y1` for a thin rim the auto mask stops a few px short of along a whole edge (a clear acrylic plate under the case: the mask grown n px inside the box) (the labeller starts every mask from it: exact 87 % of the time on the first calibration, but no agreement rule proved exactness without an eye) |
| `pro-labeller.md` | the brief for one run of the labeller on the MacBook Pro (Claude Code, headless): a batch of 12 photos reviewed as above, and each mask made exact (SAM 3 there, checked edge by edge: good / fixed / unfixable) |
| `run-on-pro.sh` | runs that brief on the Pro again and again (`claude -p`, in the Pro's checkout so the hooks record its tokens) until `real-review/DONE`, or until `real-review/PAUSE` exists; waits out usage limits and backs off on failures (up to an hour at a time) but never gives up on its own, so it runs with nobody watching |

The driver is `../pseudo-labels.py` (judge, then sets); step 1 comes from `../read-step1.py`.
`eval/end-to-end/score.py --step1 <file> --reader consensus` scores the readings these rules run the chain
with on the references.

## Results

### Which independent reader (`bench-readers.py`, 2026-11-02)

The 5,415 keys of the public references, each cut at its own shape; strict scoring (characters exact,
words through matching.word):

| reader | main, characters | main, words | shift | blank answers | s a key (RTX 5070) |
|---|---|---|---|---|---|
| Florence-2-large | 0.520 | 0.684 | 0.066 | 0.0 | 0.146 |
| Qwen2.5-VL-3B | 0.483 | 0.810 | 0.157 | 0.033 | |
| Qwen3-VL-2B | 0.496 | 0.849 | 0.107 | 0.949 | 0.07 |
| **Qwen3-VL-4B** | **0.575** | 0.842 | **0.295** | 0.386 | 0.154 (0.097 batched) |
| k3 (its own crops) | 0.554 | 0.413 | | | |

Scaling the crops up did not help (Qwen3-VL-2B at 384 px: 0.481). Claude read 1,200 of these keys as a
probe in the handoff session (lenient scoring): Sonnet 85.1 %, Opus 87.9 %, Qwen3-VL-4B 66.0 %, Florence-2
54.2 %. Where Sonnet and Opus agree and are both sure (74 % of the keys) they are right 94.8 % of the time.
Qwen3-VL-4B is the local reader; Claude as the top rung for a few thousand real keys waits for the owner's go.

### Does the ladder catch changed caps? (`catch-rate.py`)

Fake sets C, D and F, 80 boards each with a changed cap: 2,644 legends checked, k3 as the key reader,
Qwen3-VL-4B as the independent reader. "Caught": the label is not the layout's legend; "read right": it is
what the cap shows; "kept": an unchanged legend confirmed; "wrong": a label the cap does not show.

| change | legends | caught | read right |
|---|---|---|---|
| blank (main) | 280 | 0.989 | 0 (left out: nothing read proves nothing) |
| moved (main / shift) | 198 / 63 | 0.980 / 1.000 | 0.556 / 0.032 |
| another set (main / shift) | 121 / 39 | 0.983 / 1.000 | 0 |
| artisan (main / shift) | 23 / 6 | 1.000 / 1.000 | 0 |
| another language (main / shift) | 14 / 13 | 1.000 / 1.000 | 0.500 / 0.077 |

Unchanged caps (1,323 keys): main kept 0.903, left out 0.094, wrong 0.002; shift kept 0.888, left out 0.112,
wrong 0.000. 8 % of the unchanged keys go to the independent reader. Before the "nothing read proves
nothing" rule, both readers agreeing on an empty legend confirmed it: moved shifts were caught only 54 % of
the time and 3.4 % of the unchanged mains were labelled wrong (blank).

### Claude, the top rung: the acceptance test (`claude-reads.py`, 2026-11-02)

The 1,200 public reference keys of the first probe, through the whole rule (row view for both readers,
the board view for the changed keys). The key-reader's training data must get no wrong labels:

| | keys | right as sets |
|---|---|---|
| Sonnet alone (row view) | 1,200 | 0.873 (sure on 808) |
| Opus alone (row view) | 1,200 | 0.904 (sure on 884) |
| Opus with the board in view (the changed keys) | 283 | 0.993 |
| **the rule** | **758 labelled (63 %)** | **0 wrong** |

Where the rest went: a reader unsure 422, the readers disagree 3, a changed key the board view does not
confirm 17. Of the 758, 492 are what the layout expects and 266 are confirmed with the board in view.

What it took: 16 reference keys were wrong, not the readers (Apple's Command keys print the Apple logo
beside ⌘; eval/references fixed). Where each reader goes wrong alone: small second legends (the dot on a
numpad Del, a laptop's numpad digit on a letter, Bild's arrow), Apple's italic I read as /, Razer's
S and W read as 5 and E; the second reader and the board view catch them. The spelling rules
(`canon`, `legend_set`) were set while looking at these keys, so a fresh sample is the blind check.

Cost, from the subagents' own counts: Sonnet 367 tokens a key, Opus 335 (row view, 20 keys a sheet), Opus
with the board 1,340 (6 a sheet); about 1,000-1,500 tokens a hard key in all.

### `--style`: how the board spells a key (2026-11-21)

The end-to-end score compares a one-character legend exactly (← is not ⟵, ⇧ is not "⇧ Shift") and takes an
Apple-style media F-row's icon as the key's main legend. `prompt --style` adds STYLE_EXTRA (copy every legend
character for character, the arrow styles told apart, the media icons as the key vocab's characters, as main);
`settle --style` also needs both readers (and the board view) to spell main and shift alike by
`matching.same_legend`, and keeps the vocab's icons as legends; `score --style` counts a label spelt otherwise as
wrong. Gold check (100 public styled keys, 40 of them icons; never trained on): 46 confirmed, none misread (one
disagreement on which of two legends is main). In practice about 800 tokens a key for each row-view reader and
3,400 for the board view.


### The first real photos settled (`../pseudo-labels.py settled`, 2026-11-02)

The 960 photos of real/train as of the morning (judged from t1-large-dinov3 and r6-m11 read on the 5070,
a1 and k3 on the Pro, the disputes read by Qwen3-VL-4B; 947 judged, 5 too like a gold photo, 8 failed),
in `/Volumes/SSD/seetangent/real-photos/pseudo-t1+r6+a1+k3/labels-settled.jsonl`:

| | final |
|---|---|
| board fields | split 935, colours 904, language 514, corners 492, standard 379, size 366, ref 241; all seven on 136 photos |
| legends | 54,338 final, 59,966 open (most of them shifts the independent reader saw nothing on) |
| placed keys | 21,899 of 57,152 with both legends final (38 %) |
| complete photos | 0; none with 90 % of its keys settled (the best: 89.8 %) |

The open legends wait for a later round: k4 trained on the settled keys, or Claude (the owner decides;
about 35,000 hard keys at 1,000-1,500 tokens each). The real set has since grown to 2,269 photos: step 1
and the judge have not run on the new ones.

## Reviews by eye (`photo-review.py`, from 2026-11-06)

The owner's ask (2026-11-06): every real training photo looked at, researched and labelled clean. The bar is
**zero wrong confirmed values**: a value the photo does not show, and no reliable product source states, is
uncertain, never guessed. Claude (in a Claude Code session, its usage recorded by the hooks) looks at each
photo's sheet itself; no photo leaves the machines (web research is text only).

Data (git-ignored, private): `training/data/real-review/` holds a copy of real/train and the witnesses
(`pull`), the full-size originals of the photos under review, the sheets (`sheets/<id>/`: overview.jpg with the
mask and the t1/r6 corners drawn, crop-*.jpg at full size, neighbours.jpg with the nearest training and gold
photos, summary.txt with every witness, the source and its catalogue row), and `reviews.jsonl`, mirrored to the
SSD at `real-photos/claude-review/`. `progress.log` there has one line per batch; a file `PAUSE` there stops the
work after the record in hand.

`reviews.jsonl`: one line per review, never rewritten. A correction is a new line for the same id (its
`supersedes` names the earlier line's `at`); the latest line counts. A line:

| key | what |
|---|---|
| `id`, `format`, `at`, `reviewer`, `supersedes` | the photo (train/scenes.jsonl), the record format (1), when, who, which earlier line it replaces |
| `usable` | `verdict` keep or drop, `why` (render, keycaps alone, duplicate, like a gold photo ...), `quality` {blur, crop, occlusion, boards, notes} |
| `mask` | `verdict` good (as trained), fixed (a checked mask in `masks-fixed/`, `file`) or unfixable, `what` was wrong; only good and fixed masks train. The Air's first reviews used small-error / bad; each is superseded as its mask is fixed |
| `board` | `identified` confirmed, uncertain or unknown; `make`, `model`, `evidence` (URLs and what the photo shows) |
| `fields` | every vocab name (ref, language, standard, size, profile, build, exposure, split, model): {value (a vocab class or null), status confirmed/uncertain/rejected, sources, why}; a board or name the vocab lacks goes in `text`, status uncertain, and in `vocabMissing` |
| `colours`, `accent` | the five colours and whether there are accent caps; accentCap confirmed null on a board with none. Since 2026-11-13 each confirmed colour names its `class` by eye (`vocab.py` COLOUR_CLASSES: black, dark-grey, mid-grey, light-grey, white, beige, cream, coloured) and a neutral class's value is its anchor (COLOUR_ANCHORS), as gold's colours are the plastic's own colour, not the lit pixel; a coloured part keeps hue and chroma from `sample` with its lightness by eye. `make-reviewed-set.py` passes the classes on as `colourClasses` |
| `corners` | a verdict on the t1 and r6 corner readings (fits, small-error, off, no-reading), overall and per reader; never coordinates |
| `caps` | `kinds` (stock, custom-set, artisan, blank, other-language, stickers, worn, missing-caps, mixed, novelty) and notes; keys are a later pass |
| `disagreements` | every field where a witness (t1, r6, the settled label, the scene's trained label, the catalogue) says otherwise: theirs, ours, why |

`add` refuses a record that breaks the rules: a confirmed value not in vocab.json, a confirmed value whose
sources are neither the photo nor a URL, a confirmed size or standard that contradicts a confirmed ref's form, a
dropped photo that confirms anything, coordinates in `corners`, or a trained (scene or settled) label it differs
from without a `disagreements` entry.

The conventions the reviews follow (gold's, `eval/gold/README.md`, and vocab.py's): ref is the vocab layout the
board is key for key (a near layout is uncertain, with the board in `text`); standard none and size other for
split, ergonomic, ortholinear and odd vintage layouts; build mx-plate-pcb for discrete mechanical switches; a
render (vendor hero shots, keycap-set renders, shop graphics) is dropped, and so is a picture not certainly a photo.
