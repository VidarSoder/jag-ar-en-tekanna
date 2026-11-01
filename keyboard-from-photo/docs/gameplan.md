# Game plan: the best keyboard reader our machines can carry, kept rolling

Set 2026-10-31 at the owner's request: "the absolute best we can handle for our setup, and that we
can keep rolling", "so we don't need to keep switching things all the time". The owner's bar: it
works flawlessly on every keyboard, the SweClockers study's boards first. The model comes before
the site: no deploy work until the owner asks.

**The goal, in the owner's words (2026-11-01): the 3D model must look like the real keyboard.** "The model is
secondary, since the important part is that it looks like the real thing." Naming the product is a shortcut to its
true shape, not the aim: a board that looks right without a name beats a named board that looks wrong. So the main
measure is visual: the built model drawn back through the photo's camera and compared with the photo (outline,
case and key colours, each key's size, place and legend, personal things); the name heads are helpers.

This page fixes the choices. A choice here changes only through an equal-terms trial (same data,
steps and seed; scored on gold), written up here with its numbers. Everything else is the loop.

## 1. The model: two passes, fixed

| | pass 1, the finder | pass 2, the key reader |
|---|---|---|
| sees | the whole photo, 512 px (~19 px a key) | the board cut from the **full-resolution** photo by pass 1's corners and straightened, 1536 px long side (~70 px a key), each key's crop ~96 px; 2048 px and 128 px crops tried on equal terms (legends per key on the references), the smallest that reaches the target kept |
| network | RepViT-M1.1 + our decoder and heads (`training/reader/model.py`), ImageNet start | a small RepViT (M0.9 or M1.1, by trial) on key crops, batched: one call per board |
| reads | mask, the case top's corners, layout ref, size, standard, build, colours | per key: legend (main, shift, AltGr, front), cap colour, state (complete, cap or switch missing), marks, swapped cap, knob |
| moves here from pass 1 | | **language** and **cap profile**: at 512 px they are a few pixels (Å Ä Ö, ISO Enter; a cap's side), so pass 1 reads them 69 % and 34 % right even on renders. Pass 1 keeps its guess as a prior; pass 2 decides |
| download | ~17 MB float16 | to be measured; budget ~10 MB |

The plan for pass 2 is [second-pass.md](second-pass.md). M1.1 against M0.9 is being settled on
equal terms (r5-m11 against its M0.9 twin, 2026-10-31/11-01); after that, the backbone is fixed.

## 2. The judges: offline teachers, never shipped

Big models label what our own data cannot. None ships; size does not matter, only how right they
are. One rule everywhere (the owner's): **a label is trained on only where two independent judges
agree**; where they differ, the case goes to a review sheet, never to training.

| what | main judge | second judge | status |
|---|---|---|---|
| masks (real photos) | the winner of the bake-off on gold (`eval/teachers/`): BiRefNet-lite, BEN2, BiRefNet_HR, scored at 512 px on the 112 hand-fixed gold photos and by eye | the runner-up | lite and BEN2 done on the Pro; HR on the 5070 at night (2048 px needs CUDA) |
| pass 1 names (real photos: layout, size, standard, build, colours) | Claude (claude-opus-5-5) through the API, given the photo and our vocab, every call's usage recorded in the token ledger (`tokenledger.record_usage`) | an open vision-language model run locally (4-bit on the 5070) | to build (`training/judges/`) |
| pass 2 keys (real crops: legends, state, colour) | Claude, reading the straightened board key by key against the layout | a local OCR model for legends; colour from pixels | after pass 2's straightening works |

The real photos then carry names and keys too, not only masks: today everything but the outline is
learned from renders alone, which is the reader's largest gap.

## 3. The renders: one factory, two sizes, always running

- **The factory** is `training/synth/` (the one builder, three.js in headless Chrome), with the
  realism upgrade (session `kb-synth-realism`: camera noise, defocus, white balance, lens, contact
  shadows, materials, low camera angles), adopted once its A/B fine-tune beats the old renders on
  gold.
- **Pass 1 renders:** 512 px, 3 views a board, a third of the boards named ones (`catalog/looks.json`).
- **Pass 2 renders:** 2048 px, straightened with the true corners and with pass 1's typical corner
  error, every key labelled exactly by the builder.
- **Photo-real share:** a path-traced share (Blender Cycles) only if `kb-synth-realism`'s plan shows
  it pays and fits the machines; until then, none.
- The factory never stops: the MacBook Pro renders in chunks from a queue (seeds counting up), so new
  data is always arriving.

## 4. Gold: what "flawless" is measured on

- **302 gold photos** (`eval/gold/`): pass 1's scoreboard.
- **3D references** (`eval/references/`), one for every named board with a photo (session
  `kb-references`): pass 2's scoreboard, every key read by eye.
- **Missing boards:** the 46 named boards without a photo are listed for the owner to photograph;
  each new photo goes into gold, never into training.

Targets (a model is "done" only when it meets them; until then it ships only if it beats the live one):

| | target |
|---|---|
| pass 1 mask IoU on gold | mean ≥ 0.92, no photo under 0.75 |
| pass 1 corners | mean error ≤ 0.03 of the photo |
| pass 1 layout ref, size, standard | ≥ 95 % each |
| pass 2 legends, per key, on the references | ≥ 99 % |
| pass 2 cap colour within one step, key state | ≥ 98 %, ≥ 99 % |
| every named board with gold | its reference's every key right |

## 5. The machines: a standing schedule

| machine | its job | shared with |
|---|---|---|
| RTX 5070 (`seekopp-gpu`, 12 GB) | training only, and GPU-only judging at night (HR masks, the local VLM) | cupman: agreed windows by message; nights are ours unless agreed |
| MacBook Pro (M1 Pro, 16 GB) | the render factory and MPS teachers (masks), from a queue | ours |
| M3 Air (this Mac) | coordination, references (CPU, one at a time), light checks | cupman's renders by day |
| vast.ai | bursts only: equal-terms trials, a backlog of judging; by total cost, checked, deleted when fetched | |
| Claude API | the names and keys judge; every call in the token ledger | |

Every long job is restartable: `train-reader.py` gets checkpoints and `--resume` (the 5070 rebooted
on 2026-10-31 and cost r5-synth 12,200 steps), renders and judges carry on where they stopped.

## 6. The loop, every cycle (about every two days)

1. New data in: renders since the last cycle, real photos newly labelled where judges agree.
2. Train the candidate from the last best with the fixed recipe (512 px stage; the 384 px stage
   only for a new backbone), on the 5070.
3. Score on gold (pass 1) and the references (pass 2). Write the numbers into the run's
   `gold-scores.json` and the history below.
4. Promote it only through the ratchet (section 7); else keep the
   best and look at the failures on review sheets: they say what data to make next.
5. The failures feed the factory and the judges (more of the boards, angles or light that fail).

## 7. Only ever better: the ratchet

The owner's first requirement for this plan: the more we work on it, the more accurate the keyboard
gets. Not usually: every time. So nothing reaches "best" without passing the ratchet:

- **One number for the whole chain, per board.** The end-to-end score reads a photo with pass 1 and
  pass 2, builds the description with the one builder and compares the result with the board's
  reference: every key (legend, colour, state, place), the layout, the size, and the built model's
  silhouette on the photo. This is what "a more accurate keyboard" means. The heads' own scores
  explain it but do not replace it.
- **The scoreboard only grows.** Gold photos and references are added, never removed or eased; a
  correction to gold is written down with its reason. Every result is kept per board and per model
  (`eval/scoreboard/`), so any two models can be compared on exactly the same boards.
- **Promotion is a ratchet.** A candidate becomes the best only if its end-to-end score beats the
  best's by more than the noise (measured: the gap between two seeds of the same recipe), and no
  board that read right before reads wrong now. **A board that passes stays passing**: a regression
  on any one named board blocks the promotion, however good the average.
- **The builder too.** A builder change must leave every reference at least as close to its photo
  (`check.json`) and every test passing; the end-to-end score is re-run with the best model.
- **Data only gets cleaner.** Labels are added where two judges agree; a wrong label found in review
  is fixed or dropped, never left; a render setting is adopted only after its A/B fine-tune wins.
- **Every failure becomes work.** After each cycle the worst boards and keys go on a review sheet,
  and each failure gets a cause (data, label, render, model, builder) and a fix in the next cycle,
  recorded in the history below.

So time spent can only move the best model forward or leave it where it is: never backwards.

## 8. Order from here

Updated 2026-11-01, 14:00. Done since the plan was set: the backbone (RepViT-M1.1, fixed by gold), the
render look v2 (adopted, merged), `--resume` and checkpoints, the render queue on the Pro, and pass 2's
start: 2048 px renders (sets A-C), the key reader (k1, k2), the aligner (a1) and the real-photo score on
the references (`training/keys/score-references.py`), with 65 references on main since the merge.

1. **Pass 2 reads real keys.** k3 on the renders with real legend layouts (set C), judged on the
   references' keys; then the aligner's fit on boards with badly misplaced corners, and the caps'
   shading in the renders.
2. **Pass 1's corner failures** (read upside down, warped quads) fixed, so r5d's line can pass the
   ratchet.
3. **The scoreboard and the one end-to-end number, visual first** (the built model drawn through the photo's camera against the photo: outline, colours, keys) (section 7: pass 1, pass 2 and the builder against
   each reference), the ratchet's measure. Not built yet; it decides every promotion after this.
4. **More real photos and labels:** the owner's 2026-11-01 list (863 new photos) through the judges;
   the list's keyboard kinds tried as a build label (88 % right on the gold photos it shares).
5. **More boards in the renders:** the catalogue's models (QMK layouts for 3,402 custom boards, sizes,
   layouts sold) as product layouts (session `catalogue-renders`).
6. **Gold for every SweClockers board:** the 35 private references, one agent at a time.
6b. **The backbone against the browser** (the owner, 2026-11-01: "will it still work fast in the browser, that's
   really important"). RepViT-M1.1 has never run in the page: it needs GELU, which the page's engine lacks, and at
   512 px it computes about 7.0 billion multiply-adds a photo, 11x the live model. MobileNetV4-Medium (ImageNet-12k,
   only convolutions and ReLU, 4.3 billion) is tried on equal terms after r6 (m4-synth then m4d, r5d's recipe
   and real set). Before any backbone ships, it is exported and timed in a real browser. **The bar (the owner,
   2026-11-01): under three seconds for a photo.** r5d-soup, exported: 1.03 s in a MacBook Air's browser (WebGPU), r3 0.17 s.
7. **A big teacher, then a student that copies it** (distillation, the owner's go on 2026-11-01): after r6,
   the biggest ConvNeXt that fits the 5070 at 512 px, preferably one trained from DINOv3 (Meta's 7B model, 1.7
   billion photos, distilled into ConvNeXt; free), trains on all the data for 150,000
   steps, as long as it takes (it resumes if stopped); it is never shipped. r7 is r6 taught by it, the
   browser-sized model the ratchet then judges.
7b. **Personal things in the final model** (the owner, 2026-11-01: "people can have their own things on the
   keyboard that need to be in the final render"; faked for now, no real photos yet). Two kinds: what can be
   named goes in the keyboard/1 JSON (own legend text, per-key colours, mixed sets, blank caps, knobs); what is
   one of a kind (artisan caps, icons, a sticker's picture, logos) is copied from the photo onto the model (the
   builder's photo print). The factory gets a personalise step: custom label text in many fonts, icons from free
   icon fonts, stickers and decals on keys and case, random per-key colours, artisan-style caps, all recorded in
   the JSON. The key reader gets a "custom" answer and a small text reader; pass 1 or 2 gets a special-area
   detector (where to copy pixels). Checked without hand labels: the built model drawn back through the photo's
   fitted camera and compared key by key and patch by patch with the photo.
8. **The names judge** (Claude plus a local VLM) on the clean real photos, when the owner says yes to
   its API use.
9. Then the loop (section 6), until every board passes.

Heavy token work runs one piece at a time (the owner, 2026-11-01); renders and training run all the
time on the machines.

## History

| date | what | gold numbers |
|---|---|---|
| 2026-10-31 | plan set; r3 live (MobileNetV3-Large, 384 px) | mask 0.816, layout 0.83, language 0.62, size 0.74, profile 0.22 |
| 2026-10-31 | r5-m11-synth (RepViT-M1.1, 384 px, synthetic and meshes, 40,000 steps) | gold mask 0.831 (r3 0.816); held-out synthetic: layout 0.96, language 0.74, profile 0.55 |
| 2026-10-31 | the mask teachers on gold: lite and BEN2 tie on the 112 hand-fixed photos (0.825) and fail in different places; lite stays, BEN2 is the second judge | |
| 2026-10-31 | render look v2 (kb-synth-realism) against v1: the same fine-tune from r5-m11-synth, 2,000 steps at 512 px on 3,000 photos each, seed 7 | gold mask v1 0.811 best / 0.808 last, v2 **0.851 / 0.849**: v2 adopted |
| 2026-10-31 | r5-m11 / r5-m09 at 512 px (look v2, real photos): gold mask 0.905 both, but layout 0.56 / 0.61, standard 0.61, size 0.64 / 0.68 against r3's 0.83 / 0.84 / 0.74: **not promoted** (the ratchet). Cause: describe.py labelled named boards on product layouts as size "other", standard "none"; gold names them by their generic layout. Fixed (`named_labels`), the 30,000 v2 renders relabelled (4,557 rows; every board reproduced from its seed). At 384 px M1.1 beat M0.9 on gold names (layout 0.871 / 0.822), so M1.1 stays | r5-m11-synth: mask 0.831, layout 0.871, standard 0.825, size 0.778 |
| 2026-11-01 | r5b-m11 (labels fixed once): mask 0.903, layout 0.755, standard 0.752, size 0.742, language 0.657, profile 0.339, build 0.510; still under r3 on layout and standard: **not promoted**. Named boards without a generic size or ISO version still said "none"; the rule now: ANSI/ISO from the product's ISO version, else ANSI for a common size, "none" only for odd layouts (split, ortho, Kinesis), as gold. Relabelled again (5,136 rows); r5c-m11 retrains | r3 rescored with ignore boxes: mask 0.817 |
| 2026-11-01 | r5c-m11 (labels fixed twice): mask 0.902, layout 0.761, standard 0.768, size 0.729, language 0.653, profile 0.365, build 0.500, corners 0.071: **not promoted**. The rest of the cause: boards *not* named but drawn on a product layout (3,819 rows) took the product's form from vocab.json `refForm`, where every product was standard "none" and nearly every one size "other" (Keychron K1 Pro, Logitech G815, even the Q1 Pro ISO). `refForm` now gives each product its form as gold counts it (ANSI/ISO from the catalogue name, a few by hand; size from the study, full-plus as 100, 96 % and split boards "other"; `vocab.py --forms`), and labels come from it alone. Relabelled (3,711 rows; all 30,000 reproduced with `describe(seed, before=True)`): "none" 20 % → 10 % of renders, "other" 18 % → 10 %. New renders draw ISO products with ISO legends. r5d-m11 retrains on equal terms | r3: layout 0.828, standard 0.838, size 0.738 |
| 2026-11-01 | r5d-m11 (products' form from the catalogue): mask 0.902, layout **0.828**, standard **0.838**, size 0.778, language 0.671, profile 0.339, build 0.510, colours 0.110, corners 0.063. The names are back to r3's level and size, language, profile, build, colours and mask beat it, but **not promoted**: layout and standard only tie (10 / 19 boards lost against as many won), named-layout photos 6 of 17 right (r3 8), and 31 boards' corners are worse by more than 0.02 (casio-pb-770 read upside down; Siemens, Apple II+, Atari XEGS degenerate quads, though their masks are far better). Next: the seed-2 twin (r5d-m11-s2) for the noise and a soup; corners fitted to the mask; the 4,511 unjudged real photos | r3: layout 0.828, standard 0.838, corners 0.061 |
| 2026-11-01 | corners fitted to the predicted mask (hull reduced to four vertices, oriented by the corner head), alone or only where the head's quad disagrees with the mask: worse on gold for both r3 (0.061 → 0.081 / 0.069) and r5d (0.063 → 0.098 / 0.080). The mask is the whole board (sides, a computer's case), not the case top, so the corner head stays | |
| 2026-11-01 | The noise, measured: r5d-m11-s2 (r5d's recipe, seed 2) mask 0.902, layout 0.853, standard 0.808, size 0.778, language 0.667, profile 0.283, build 0.485, corners 0.069. Between the two seeds: layout ±0.025, standard 0.030, profile 0.056, build 0.025, corners 0.006; they disagree on 185 (photo, name) answers, as many as either loses against r3 (~135). So on gold's names today, a single board's right or wrong between two runs is mostly the seed. r5d-soup (s1 and s2's last weights averaged, `reader/soup.py`): mask 0.904, corners **0.058** (the first run under r3's 0.061), layout 0.834, standard 0.821, size 0.778, language 0.662, profile 0.348, build 0.495: **not promoted** (standard under r3; 142 answers lost, 201 won). 104 answers r3 has right are wrong in both seeds: those are real losses (standard on vintage boards, profile), not noise | r3: layout 0.828, standard 0.838, corners 0.061 |
| 2026-11-01 | Pass 2 starts: set A (6,000 boards x 2 views, 2048 px, every key's cap top and labels; 2 h 20 min on the Pro) and the key reader (`training/keys/`: each key cut at 96 px through the straightening, half the photos through misplaced corners; RepViT-M0.9; legends main/shift/AltGr from 198 legends, state, kind, pressed, worn, marks, cap and legend colour). k1 trains on the 5070. Seen on the crop sheet: with r4's corner error a crop can sit half a key off its cap, so the reader will need the per-key box search second-pass.md names | |
| 2026-11-01 | The rest of the real photos judged (BEN2 on the 5070, the kind judge, check-real): **none of the 4,005 is good** (284 are gold photos again, 487 repeats; the rest are switches, undersides, several boards, desks, or the two mask teachers disagree). The real training set stays at 966. The losses both r5d seeds share follow the renders' shares against gold's: build MX 73 % (gold 27 %), rubber dome 13 % (25 %); standard "none" 10 % (25 %); German 6 % (14 %). Not fitted to gold (that would tune on the test set): `train-reader.py --balance standard/language,build` draws the renders so each head's classes come out tempered (count ** 0.5; languages within each standard, since every ANSI board is en-US): none 10 → 19 %, rubber dome 13 → 21 %. r5e-m11 = r5d's recipe with it | |
| 2026-11-01 | k1 (key reader, set A, 20,000 steps): held-out main legend 0.852, shift 0.914, state 0.999, not-complete keys found 0.94, marks found 0.66 (precision 0.92), cap colour 0.066. Split: **0.970 through true corners, 0.729 through misplaced ones**, and nearly every error is the key beside it (N/M, Y/U, 5/6): the reading works, the crops miss. So the aligner (`training/keys/aligner.py`): a network marks every cap top's centre on the straightened board, and the layout is fitted to the marks (FFT placing over scale along and across, the placing and its eight one-key neighbours each refined by a homography grown from the middle, the best kept by matches both ways, each key snapped to its mark). With the true centres as marks (jittered, 5 % missed, false ones added), 120 held-out photos: 99.6 % of keys within half a key, k1 reads **0.966**. Three fixes on the way, each measured: one scale for both directions (95.8 %), the one-key neighbours (98.3 %), growing from the middle (99.6 %). The aligner network a1 trains after r5e | |
| 2026-11-01 | r5e-m11 (r5d's recipe, `--balance standard/language,build`): mask 0.904, layout 0.847, standard 0.828, size 0.781, language 0.681, profile 0.317, build 0.470, corners 0.066: **not promoted** (192 answers won against r3, 138 lost; standard under r3). The balance did not reach the classes it aimed at: standard "none" 0.68 (r5d 0.66 / 0.58, r3 0.78), rubber dome 0.09 (r5d 0.19, r3 0.13), German 0.38 (r5d 0.40, r3 0.50), and British 0.03 in every r5 (r3 0.23). So these losses are not the renders' class shares but what a 512 px board shows: German, British and US boards differ by a few legends, rubber dome and MX by what is under the caps. Language moves to pass 2 (the legends read key by key, gameplan section 1); build stays on pass 1, with the key reader's crops as its next evidence | r3: standard 0.838, language 0.615, build 0.440 |
| 2026-11-01 | Pass 2 on real photos for the first time (`keys/score-references.py`: the 15 reference boards' keys, each cut where its hand fit puts it): k1 reads **42 %** of one-character main legends (letters alone on a cap 55 %, keys with two legends 16 %), against 97 % on renders. The crops sit on their caps; the renders were the gap: every key in sets A and B had the builder's default layout, one large legend centred, so k1 never saw a legend in a cap's corner or two on one cap (and was taught shifted signs the caps did not show). Fixed at both ends: labels are what the cap shows (`keycrops.legend_of`: not drawn or worn → blank), and from set C's seed 212750 each board prints its legends in one of the families the references show (`synth/legend_layouts.py`: centred with stacked digits, top left with Nordic-style digits, Apple, plain; the builder's own layouts, its own random stream so no other label moves). Pass 2's gold is now the references' keys: k2 (A+B, honest labels) and k3 (with the new looks) are measured on it | k1: 0.42 |
| 2026-11-01 | Both side branches merged into main on the owner's go: the render look v2 with pass 2's renders and `straighten.py` (`claude/wizardly-knuth-fdf4a3`), and the 3D references (`claude/kb-references-6040d4`: 65 boards, the builder's split and keyless bodies, 15 more gold photos). `describe.py` joined as the merged copy that drew sets A-C. All 73 JavaScript and 13 Python tests pass after the merge | |
| 2026-11-01 | Pass 1's crossed corners untangled at read time (the four points put back in convex order, or taken from the mask when one lies inside): worse for every r5 run on gold (r5d 0.0635 → 0.0654, soup 0.0579 → 0.0586; r3 unchanged at 0.0596). A crossed quad's points are misplaced, not only misordered, so the fix is left out; corners are r6's and r7's to fix. Gold grew to 317 photos with the merge, so every run is rescored on the same 317 before the ratchet compares them | r3: corners 0.0596 on 317 |
| 2026-11-01 | 7b's renders: the personalise step (`synth/personalise.py`, pass 2 from seed 220000, its own stream, 55 % of boards): custom legends (words, initials, numbers) in nine typefaces, icons and logos (Font Awesome Free), picture stickers on caps and the case's border, single caps and groups (a row, modifiers, WASD, arrows, F-keys) from other sets with their colours, typeface and profile, artisans (dome, block, cylinder, gem). keyboard/1 gained `fontFamily` (legend.font, glyph.font), sticker pictures (marks icon/text/ink/shape; decals icon/background) and `keys[].artisan`; the builder draws legend glyphs, per-key profiles and artisans. Key labels: `custom`, `font`, `stickers`, `artisan`, `profile`; main legend `<custom>` for a cap with its own print (`keycrops.legend_of`), its text in `keycrops.custom_of`. 24 test boards: `synth/review/personal-keys.jpg` | |
