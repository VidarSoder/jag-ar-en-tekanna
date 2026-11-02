# Handoff: where the work stands (2026-11-02)

For whoever picks this up next (person or AI, any Claude account). Read `CLAUDE.md` (hard rules:
token ledger, Swedish UI, no layout shift, folder structure, time log, the about page stays
true) first. Everything below is on `main` and pushed; the live site deploys from `main`
(Cloudflare Pages project `kopp`, https://kopp-e2j.pages.dev, every branch gets a preview).

## Start here (2026-11-02)

**Koppkik-9 (reading-r9c) ships with a fit that reads steep views (2026-11-02 morning).** The fit
failed squat cups seen from 40-55 degrees for three reasons, each fixed in body-fit.js:
- *Rows corrected the wrong slice.* Seen from above the rim's ellipse draws most of the side, but
  `correctProfile` scaled the profile point at each row's own height, which drew nothing there, so
  the points below the rim grew to the cap (extra-cup-and-saucer-3 at 44 degrees: profile 0.79 to
  1.19, 6 % off). Now `drawOutline` can say which slice draws each row (`owner`), and each row's
  ratio corrects that slice. Only where the steps are damped (above ~31 degrees) and only for the
  free wall: on side views and straight walls it changed reads for no gain (a straight wall
  through per-slice points tapered the HKliving tumbler from 49 degrees to 0.43; tape 0.65).
- *The steps swung.* Base and rim rows follow the radii times sin, the height divides by cos, so
  at 50+ degrees each correction overshot and fits collapsed or jumped 1.3-3.9 % between tilts
  2 degrees apart. Radii now move DAMPING / tan(tilt) of the way (0.6) and the best of the last
  four steps is kept: on top-down-sun the error now falls steadily to 0.8 % at 58 degrees.
- *Eggs.* The outline alone can't tell an open cup from a rim pinched shut over a wide belly (an
  egg's top is an ellipse too): both photos read with rims at 0.04-0.25 of the belly. Where the
  cut-out model saw the opening, `openingFront` now also gives its half-width, and the
  corrections may not close the rim below 0.85 of the rim it implies (OPEN_FLOOR; not held to it
  exactly, the opening runs a few pixels over the lip). The opening is seen, not searched for
  around the guess, so the outline search uses its front edge at every tilt and the window's
  front search is skipped. `openingFront` takes only the largest piece of opening that starts in
  the mug's upper 40 % (stray specks near the base had set the front on white-on-white and
  extra-espresso-cup-6). FREE_TOP is 60.
Scores, Koppkik-9 with this fit against Koppkik-8 as live (`ship/steep-r9c` vs `ship/r8-pull`):
main 95.5 (95.7), YCB 96.9 (96.7), wide 89.5 (89.3), extra 70.4 (70.4), band 94.9 (95.2), refused
25 of 29 (24), measured 0.080/0.087 (0.079/0.089), none stops reading; references read 28 of 30
(27), tilt 4.4 degrees (5.1), IoU 88.3 (85.1), profile 7.4 % (7.4); on YCB the model alone: tilt
1.1 degrees (2.4), profile 4.8 % (7.3). top-down-sun now reads at ~56 degrees (was 27.5, the
opening says 57) and extra-cup-and-saucer-3 at ~41 as a cup, both with open rims. Two example
flags, both explained: leach-stoneware 12.7 degrees (reference 14.9, was 20.7) and
white-from-above 36.7 (reference 47.4, was 47). The old 47 came from a speck of "opening" at the
base; the rim's own ellipse in the photo measures about 39 degrees (288 x 180 px), so the
reference's perspective camera and the reader's tilt disagree there. Page read time is about the
same or faster (fewer fits fall through to the second and third tries). Next: the looks (colours,
print, handles), proposed as its own task: a "looks like the photo" score first, then a handle
fit to the handle mask, then a de-lighting model trained on renders.

**The learned tilt pulls the fit instead of fencing it (2026-11-02 night).** body-fit.js: with a
hint, every tilt of the free grid (0-52 every 4 degrees) and every 2 degrees across the window is
scored by its outline error times 1 + PULL·((tilt - hint)/sd)², sd half the window, PULL 0.5
(tuned on the examples and references: 0.25 gave 5.1 degrees off, 0.5 and 1 4.9). That search
leaves the rim row free, because the rim's front edge is only searched for inside the window and a
wrong guess put a false edge there that pulled the rim row at every tilt. The edge then settles
near-ties inside the window as before (FRONT_TRUST). It replaces the `caged`/`freeIfBetter`
second pass. One catch: an outline-only fit free to place the rim row can close the rim
(top-down-sun: a rim 0.09 under a 0.53 belly at 25 degrees fits almost perfectly), and the reader
then turns it away. So a hinted reading that finds no mug is read once more held to the window
(`heldTo`, `pull: Infinity`: exactly the shipped search, the edge placing the rim row in both
searches). Through the whole app against Koppkik-8 as shipped (`ship/r8-free` vs `ship/r8-pull`):
main 95.7 (95.5), YCB 96.7, wide 89.3 (89.5), extra 70.4 (70.6), band 95.2 (95.1), refused 24 of
29, measured 0.079/0.089 (0.090/0.116), references tilt 5.1 degrees (5.3), no example flagged
(one), none stops reading.

**Round 9: teaching the reading model tilt on real photos (not shipped).** `training/label-tilts.mjs`
reads every accepted real photo freely and pinned 8 degrees either side; `pick-tilts.py` keeps a
photo whose free fit is under 1.2 % and clearly sharper than the pinned ones (1.15x): 428 of
3,416 (`training/real-tilts.json`; most under 30 degrees, 24 over 40). On the references these
labels are about 4.5 degrees off. `train-reading.py --real-tilts` adds a tilt loss on them (value
and bins). Four runs on rented RTX 5060 Ti ($4): r9a (r8 fine-tuned 10k, lr 3e-4), r9b (+ real
tilt weight 3), r9d (+ real share 0.5), r9c (from scratch, 30k). Raw tilt on the references:
3.97 / 3.71 / 4.05 / 3.77 degrees against r8's 6.43, bias +1-1.5 against +5.7: the high-views-low
bias is mostly gone. None passes the ship rule: r9a and r9b each let one non-cup through, r9d
two (dinner-plate-3, candle-jar-1; refused 22 of 29); r9c refuses 25 of 29 and reads the
references best (tilt 4.4, IoU 88.3 against 85.1), but stops reading extra-cup-and-saucer-3.
That photo is taken from about 40 degrees and r9c says 41.9, the others 11-25. At 41 degrees the
fit misses the outline by 3.6 % (gate 2 %); it read before only at a wrong 8.6 degrees. Same for
top-down-sun (about 55 degrees: 3.3 % there). **So for steep views the body fit is now the
bottleneck, not the guess**: a better tilt model cannot ship until the fit matches a squat cup
seen from 40-55 degrees within the gate. Look there first (perspective of a close camera, the
inside of the rim in the silhouette), then ship r9c (or a cup-check-safe r9d). The trials are in
`runs/reading-r9{a,b,c,d}`.

**What is live:** the cut-out model **Koppsax-26** (`app/models/cutout`, run `v26-printed`,
RepViT-M0.9, 5.3 MB float16), the reading model **Koppkik-9** (`app/models/reading`, run
`reading-r9c`, from scratch with real-photo tilts; Koppkik-8 below), and the reader with the loose-wall retry. Koppsax-26 is the average of two fine-tunes of `repvit-night` on the printed-cup scenes
(`average-steps.py --runs printed-best:60000 printed-last:60000`): `printed-best` went on from
repvit-night's best checkpoint (step 161,250, `runs/repvit-night-best`, a copy), `printed-last`
from its last (step 300,000), each 60,000 steps at lr 0.0002 with half the synthetic draws from
seed 108000 on (hands and the printed cups) on a rented RTX 5060 Ti. Lineage: ImageNet ->
bb-repvit_m0_9 (40k) -> repvit-night (300k) -> the two fine-tunes (60k each) -> their average.

**Koppkik-8 (2026-11-01 evening).** `reading-r8`: RepViT-M0.9, 30,000 steps, batch 64, on
18,984 scenes with the tilt bins (5 degrees each), the from-above share and the cup check,
`--not-cups --more-cups --real-masks v26-printed-masks --steep-share 0.25` (a quarter of the
sample from 40-65 degree scenes), on a rented GPU (65 min). 5.4 MB float16, so the footer now
says under 10,5 MB (gzip total 10.3 MB). The page's gates: `ABOVE_SURE` 0.95, `CUP_SURE` 0.3
(photo-reader.js); the fit's window is the bins' spread, 2 sd clamped to 8-20 degrees.

It needed a reader fix to ship: r8's tilt is wrong by more than its window on some real photos
(white-tall-wood guessed 18.5 for 28, white-from-above 22.6 for 42), and the polish, held near the
guess, settled at 10.5 degrees with five times the free search's error. Now a hinted reading that
passes with a so-so fit (over 1 %) is searched again freely (with and without the opening), and
the free one wins at 1.2x lower error (`caged` / `freeIfBetter`, both readers;
tests/reading.test.mjs checks the page's async reader gives the same). Through the whole app
against r1 on the old reader (`ship/app-now` vs `ship/r8-free`): main 95.5 (95.1), YCB 96.7
(96.7), wide 89.5 and 24 of 25 (85.8, 23), extra 70.6 and 19 of 23 (64.5, 18), band 95.1 (94.8),
refused 24 of 29 (14), measured 0.090/0.116 (0.089/0.115); four photos newly read at 80 % or
better and none stops reading. References with the learned tilt: IoU 85.1 (85.0), profile 7.5 %
(7.5), tilt 5.3 degrees (4.2): the free search trades tilt for outline on a few (white-signature,
own-swedish-grace, vannelle-horeca read 4-7 degrees off where the hint was closer, with an equal
or better profile). Examples: one flag, the green tumbler (18.6 -> 36.4 degrees, taper 0.30 ->
0.68), which is the better reading: r1's taper 0.30 pinched the base into a small foot, the photo
shows a base about two thirds of the rim. Every model since r6 guesses it at 27-29 degrees. The
free search costs time only where the hinted fit is so-so: the page read white-tall-wood in 0.7 s.
r1 with the new reader alone passes too (no example flagged, references IoU 85.1, tilt 4.9).

**Why it shipped** (the ship rule, through the whole app, `score-ship.sh` / `compare-ship.py`,
files in `/Users/vidar/seekopp-night/ship/`): against Koppsax-5 it reads main 95.1 % (94.7), YCB
96.7 % (94.1), wide 85.8 % and 23 of 25 (67.4 %, 20), extra 64.5 % and 18 of 23 (43.1 %, 15), band
94.8 % (93.2), refusals 14 of 29 (14); 15 photos newly read at 80 % or better and **none that reads
today stops reading** (the daffodil teacup `extra-cup-and-saucer-10` now reads at 81 %). On the 30
hand-made references: the first fifteen all read (profile 7.6 % against 7.9 %, IoU 95.0 against
94.4, tilt 4.3 against 3.4 degrees), the new fifteen 12 read against 8 (tilt 4.1 against 6.8
degrees, profile 7.5 % against 19.8 %, IoU 75 % against 42 %). The one number that got worse is
the measured cups (rim/height 0.089 against 0.068): it is the Moomin photo IMG_8052, where the
tape measure hides the base. Koppsax-5's mask has a notch there and RepViT's is whole, and the fit
then reads the clean outline at a 6 degree tilt (every RepViT candidate does). That is the fit's
problem with a hidden base, not a worse cut-out.

**What was tried on the way** (all scored the same way, 2026-10-31):
- printed-best as the run picked it (main-set best checkpoint): worse than repvit-night (YCB 94.3,
  measured 0.106/0.271); the pick was a poor checkpoint. Its last step was better on masks.
- printed-best's last step; printed-best's steps 50k-60k averaged; printed-last; printed-last's
  steps 50k-60k averaged: each turns away one to three photos that read today, a different one
  each time (the reads flip on small mask changes; scoring the shipped model twice gives the same
  result, so it is the models, not the harness). Averaging the two runs kept what both read.
- Backbone round 2 (`training/backbone-trial.md`): no larger RepViT beats M0.9 by more than two
  seeds of M0.9 differ. M0.9 stays.

**The night of 2026-10-31/11-01 (nothing shipped):** the RTX 5070 trained `printed2-s7` and
`printed2-s8` (`/Users/vidar/seekopp-night/gpu-round2.sh`): fine-tunes of Koppsax-26 with every
printed scene (124000-163999), 60,000 steps each at lr 0.0002, `--data-on-host --max-synth 3000`,
seeds 7 and 8, beside the keyboard part. Three averages, scored against Koppsax-26
(`ship/<name>-vs-v26.txt`; Koppsax-26's own scores are the label `printed-pair-avg`):

| | main | YCB | wide | extra | refused | stops reading |
|---|---|---|---|---|---|---|
| Koppsax-26 | 95.1 | 96.7 | 85.8 (23) | 64.5 (18) | 14/29 | - |
| `p2-avg` (s7 + s8 at 60k) | 94.9 | 96.8 | 79.1 (22) | 63.3 (17) | 19/29 | 4 |
| `p2-avg4` (s7, s8 at 50k + 60k) | 95.0 | 96.7 | 75.5 (21) | 67.1 (18) | 18/29 | 4 |
| `p2-soup4` (printed-best, printed-last, s7, s8 at 60k) | 95.0 | 96.7 | 81.2 (22) | 67.8 (18) | 17/29 | 3 |

None passes: each loses `glazed-dark-steam` and `glass-footed-cafe` in the wide set (the dark glaze
and the glass), and the wide set falls 4-10 points. What a second round on printed cups does buy:
3-5 more non-cups turned away, a better measured fit (base/rim 0.074-0.103 against 0.115) and
three or four extra photos newly read. So more of the same scenes tips the model towards printed
cups and away from the wide set's odd ones (glass, dark glaze, facets). A next round should mix
in more of the older varied scenes (a lower `--recent-share`) instead of more printed ones, or
take the not-a-cup gain from Koppkik instead.

The MacBook Pro rendered printed-cup scenes 164000-193999. Its disk filled at 172329 (460 GB, of
which the mug part is 11 GB); `/Users/vidar/seekopp-night/pro-drain.sh` now moves each new scene
to the M3's SSD as it is made. All are in `training/data/synth` with their `scenes.jsonl` lines
appended once. The Pro is the keyboard part's again from 2026-11-01 06:40.

**Next:** Koppkik on RepViT with a tilt confidence and a not-a-cup output (the measured cups,
the from-above calls and the 12 non-cups that pass are where the app loses most); the fit with a
hidden base (IMG_8052); a cut-out round that keeps the wide set (see the table above).

## Start here (2026-10-31, morning)

**What is live:** the cut-out model Koppsax-5 (`app/models/cutout`, run v5-occlude,
MobileNetV3-Small, 0.8 MB), the reading model reading-r1, and the reader with the loose-wall
retry (a reading that just misses the fit gate is tried once more with a looser wall:
`photo-reader.js` LOOSE_SMOOTHING; it reads the handmade goblet).

**The candidate that should ship next: `repvit-night`** (RepViT-M0.9, 300,000 steps on the RTX
5070 from the backbone trial's run; best checkpoint at step 161,250; weights in
`training/runs/repvit-night/`, not in git). Through the whole app it beats the live model on every
set (main 94.7 -> 95.5, YCB 94.1 -> 96.8, wide 67.4 -> 82.7 and 20 -> 23 read, extra 43.1 -> 67.7
and 15 -> 18 read, band 93.2 -> 95.4, refusals 14 -> 17 of 29) and reads 18 photos it did not,
but fails the strict ship rule on:
- `extra-cup-and-saucer-10` (a daffodil-printed teacup, 81.8 % today) turned away: the cut-out
  tears holes in the print beside the handle. Synthetic cups never had a print there (the
  "picture" decoration sat opposite the handle), hence the new scenes below.
- the measured cups slightly worse (rim/height error 0.081 against 0.068; the Moomin photos).
- example `white-tall-wood` reads a straighter wall (taper 0.82 -> 0.97; can't tell which is
  right). `black-glossy-ladc` also changes, and that one is better (it follows the straight sides).
- smaller losses: `hand-enamel-tea` 95 -> 83 (fingers on the handle taken for cup), two
  refusals let through (a teapot whose spout is lost, a cocktail shaker's tumbler).

Every photo, both models side by side: the comparison page (an Artifact the owner has;
generator in `/Users/vidar/seekopp-night/compare/make-site.py`). The averaged version
(`repvit-night-avg`, steps 200,000-300,000) is worse (YCB 90.7); don't use it.

**Next, in order:**
1. **Render the printed-cup scenes.** From seed 124000, `synth/scene.js` gives two thirds of
   the cups decals (flowers, sprigs, lettering, emblems, soft photo patches) anywhere round the
   cup, beside the handle too, or an all-over print, mostly on white porcelain, sometimes with
   gold lines (`render.js` printed()). 29 trial scenes looked right. Render ~20,000 (about 6 h at
   55 a minute on the M3; check the keyboard part isn't using the GPU):
   `time-tracking/bin/timelog run --activity "mug-from-photo: printed-cup scenes" -- python3 mug-from-photo/training/supervise.py --log mug-from-photo/training/data/synth-124000.log --stall 5 --tries 30 --resume-flag "" --progress '(\d+)/\d+  ' -- node mug-from-photo/training/synth/make-synth.mjs --start 124000 --count 20000`
2. **Fine-tune repvit-night on them** (and the hands from 108000) on the RTX 5070, about
   40,000-60,000 steps at --lr 0.0002, --recent-from 108000, with `--data-on-host --max-synth 3000`
   while anything else uses the card (12 GB; it is shared with the keyboard part: ask that
   session first). Recipe and driver: `/Users/vidar/seekopp-night/gpu-repvit.sh` (send, train,
   average, export, score). Fetch, export `--half`, check `node /Users/vidar/seekopp-night/check-js.mjs <dir>`.
3. **Score it under the ship rule:** `bash mug-from-photo/eval/score-ship.sh <label> <export dir>`
   for the candidate and `... shipped` for the live model, then
   `python3 mug-from-photo/eval/compare-ship.py shipped <label>`.
4. **Ship when it passes:** copy the export into `app/models/cutout`, regenerate the about page
   (`node mug-from-photo/publishing/make-about.mjs`), `node --test mug-from-photo/tests/*.test.mjs`.
   With float16 weights the long run's logits differ from PyTorch's by up to 0.08 (no pixel
   changes side); `tests/cutout-net.test.mjs` allows 0.05 for float16, so raise that bound (or
   ship float32, 10.6 MB) with that reason. Then Lighthouse once (CLS 0), commit, push.
5. **Then:** Koppkik (the reading model) on RepViT (the measured cups and tilts are where the
   app now loses most); the teapot (a reader gate on a spout or a lidded top); backbone round 2
   on equal terms (`training/backbone-trial.md`, "Round 2"): RepViT-M1.0, M1.1, M1.5 and a second
   seed of M0.9, on rented vast.ai cards (owner's call 2026-10-31: after the fine-tune, not before).
   **What a new Koppkik can win** (checked 2026-10-31: repvit-night through the app with and
   without the learned tilt, `run-gold.mjs --app` vs `--app --learned`): the learned tilt saves 5
   photos the fit's own search turns away (brass-lug-handle, spur-handle-footed, squat-teacup,
   extra-cup-of-coffee-11, extra-espresso-cup-8; wide 75.4 -> 82.7, extra 61.5 -> 67.7). But its
   "from above" call (tilt over 65°) turns away 2 cups the fit reads (top-down-sun 96.0 %,
   extra-tea-cup-10 86.9 %); the same call rightly refuses 4 refusal-set photos and YCB's 3 top
   views, so it needs a confidence, not a higher bar: nothing today tells them apart (learned
   tilt 71-74° for the two cups, 69-78° for the top views and bowls; the free fit reads all of
   them as cups at 7-52°, under 1.4 % error). The worker now runs the reading model in
   JavaScript when there is no WebGPU (~55 ms on the M3), with the JavaScript cut-out made first,
   so phones without WebGPU get the learned tilt and the fit pool too. The two gate misses (extra-tea-cup-3,
   extra-porcelain-cup-3) and the wrong shapes (extra-cup-of-coffee-7, -white-background-7,
   teal-tulip-cafe) fail with either start: not a tilt problem. The 12 non-cups that get through
   (2 teapots, a bowl, a vase, 4 jugs, 3 jars, a cocktail shaker) all fit as cups: only a learned
   cup check refuses them.

**Shared machines, agreed with the keyboard part on 2026-10-31** (its side is in
`keyboard-from-photo/docs/handoff.md`, "Pick up here"): the M3's GPU is the cup's from about 10:45
(the keyboard's photo masking ends then), so step 1's render goes there; the MacBook Pro is the
keyboard's for a 512 px re-render (3-4 hours); the RTX 5070 is the keyboard's for r5-synth and r5
and the cup's again from about 16:00, for step 2. Message the keyboard session before using a
machine outside these times.

**Speed on the web** (M3, WebGPU): photo to 3D about 1.1-1.3 s with the live model, 1.5-1.8 s
with RepViT (the cut-out's two passes 190-400 ms against 50-230 ms; most of the time is the
fit). Without WebGPU RepViT is about ten times slower in JavaScript. Download 5.3 MB (float16).

**Machines:** the friend's RTX 5070 is `seekopp-gpu` on Tailscale (user vidar, `~/seemugg-gpu`;
WSL, 12 GB, 15 GB RAM; `gpu-box/` scripts; shared with the keyboard part, coordinate with it).
The MacBook Pro (`vidarsoderquist@vidars-macbook-pro`, `~/seemugg`) needs `--contiguous`, and its
Hugging Face cache lives on the SSD, now on the M3: fine-tune there with `--init` (no download).
Big data sits on `/Volumes/SSD` behind links in `training/data/` (synth, lvis, openimages, ...):
with the SSD unplugged, photos go missing silently. vast.ai (rented GPUs) works too: scripts in
`/Users/vidar/seekopp-night/` (`trial-one.sh` checks and deletes bad machines, `vast-watch.sh`
watches cost); pick by total cost including the per-GB upload price, and keep the M3 online.

**Reference:** the backbone trial (RepViT won on equal terms), the one-model try (not ready) and
their tables: `training/backbone-trial.md`. Any backbone's cut-out on every set:
`training/score-cutout-sets.py`. The ship rule: better on average, no set more than about a point
worse, and no photo read at 80 % or better today that stops reading.

## The plan from here (2026-10-28, evening)

The goal: one ordinary phone photo, even a quick one in a cluttered kitchen, gives a 3D cup
with the right shape, handle and colours. In order:

1. **Better real labels, then more of them.** v13 = Koppsax-5 tuned on the two-teacher masks
   with the fixed opening rule (`combine-teachers.py`: width and height, not the mask's middle),
   then v14 with the 6825 Open Images and COCO photos the Pro is labelling (`relabel2`): combine,
   `shape-check.mjs`, `merge-teachers.py`, train on the Pro with `--contiguous` (pause the
   teachers meanwhile). Ship only if gold, band, YCB, the references, the green Moomin and the
   examples gate (`eval/run-photos.mjs`, no flags it cannot explain) all agree.
2. **Messy backgrounds** (the owner's Le Creuset shots): the cut-out is right, the fit is not.
   (a) the hinted polish lands in a local minimum: search a grid inside the window first;
   (b) a piece of a neighbouring cup stuck to the rim stretches the rim: cut pieces joined by a
   thin neck before fitting; (c) Koppkik guesses about 14° for any close shot: train it on close,
   cluttered scenes (synthetic shelves with other cups, phone-close cameras).
3. **Camera data** (`capture/exif.js`, off in `worker.js READ_WITH_CAMERA`): switch on once the
   owner's tape measurements of four cups (rim, base, height) show it helps; the error reports
   carry the camera data meanwhile.
4. **Handles**: thickness reads about 12 % thick on the references; tilted views read the
   handle's top as thickness. Check every example's 3D handle (render beside the photo).
5. **Koppkik**: tilt bins with a confidence, so the fit widens its search when unsure.
6. **Look at the error reports** (`reporting/download.mjs`) often: every failure is a test case.
7. **Gallery**: shares are kept (`galleri/` in KV); a gallery page comes after the owner has
   looked through them.

## Morning of 2026-10-30: the night's results on the RTX 5070 (nothing shipped)

Three runs, all through the whole app (`/Users/vidar/seekopp-night/trials/<run>-scores.txt`):
v21-huge (256 px, 300,000 steps from v17hL-saucers), v22-shade (320 px, from v21-huge, 100,000
steps, --shade 0.3, double handle weight, scenes from 90000), v23-final (320 px, from v22-shade,
100,000 steps at 0.0003, with the strong-reflection scenes 100000-107999). Averages of late steps
by `training/average-steps.py`.

| set | shipped v5-occlude | v21-huge | v22-shade | v23-final | v23-final average |
|---|---|---|---|---|---|
| main | 94.7 | 94.5 | 94.1 | 94.9 | 95.4 |
| YCB | 94.1 | 93.9 | 90.1 | 88.2 (15/16) | 92.5 |
| wide | 67.2 (20/25) | 69.8 | 78.7 (22/25) | 80.7 (22/25) | 73.5 |
| band | 93.1 | 90.6 (24/25) | 93.6 | 94.1 | 95.2 |
| extra | 42.8 (15/23) | 55.4 | 61.5 (19/23) | 50.0 | 60.1 |
| refuse | 14/29 | 16/29 | 16/29 | 14/29 | 12/29 |
| measured base/rim | 0.064 | 0.028 | 0.081 | 0.105 | 0.187 |

- **None passes the ship rule** (better on average, no set > 1 point worse, no photo stops reading):
  YCB stays 1.6-6 points down for every 320 px model and the averages; v21-huge loses a band photo.
  The large models win clearly on wide (+3 to +14) and extra (+8 to +19).
- **YCB:** the glass turntable's mirror image of the cup is taken for cup (ycb-n1-000/180/315 with
  v21-huge step 90,000). The strong-reflection scenes (from 100000) did not cure it in v23.
- **Handle (held-out synthetic, the page's two passes, handles at least 6 % of the cup):** v21-huge
  90.3 % (median 92.9 %), v23-final at 320 px 89.7 % (median 93.8 %). 320 px and double weight did
  not move it; the misses are a tail of bad cases. Next: a handle loss that weighs its edges
  (boundary), real-photo handle labels (none today: the handle is learnt from synthetic scenes
  only), or a third, handle-only crop pass.
- **The M3 ran out of memory near 00:30** (swap 38 of 38.4 GB): its render of 90000-99999 stopped
  at 6,651 scenes; the keyboard session moved its heavy jobs to the Pro.

## Night of 2026-10-29/30: a friend's RTX 5070 (seekopp-gpu)

- **The machine:** Michael's Windows PC (Ryzen 5 7600, 31 GB, RTX 5070 12 GB), Ubuntu 24.04 in WSL2
  (15 GB) on our own tailnet as `seekopp-gpu`, user `vidar`, ssh with both Macs' keys. Data in
  `~/seemugg-gpu/mug-from-photo` (sent from the M3 by `training/gpu-box/send.sh`, 3.1 GB),
  venv `~/seemugg-gpu/venv` (torch 2.14.1+cu130). 0.03-0.05 s a step: 12x the MacBook Pro.
- **New in train-cutout.py:** `--amp` (bfloat16 on CUDA), `--data-on-host`, `--resample-every`
  (a new synthetic sample every N steps, so long runs see all 74,000), an in-place loader (peak
  8.1 GB, was 14.7), `--shade` (hard side light; mask kept).
- **v21-huge:** 300,000 steps from v17hL-saucers, final labels, resample every 10,000, kept steps every
  10,000. Started 21:32, about 7 min per 10,000 steps. Training-side gold: 96.7-96.9 % as the page
  reads, band 91-93.7 %. Through the whole app (step 30,000): real photos 95.5 % (= shipped), band
  91.9 %, YCB 96.0 %, but plain studio photos 85.7 %, one turned away.
- **Why plain photos lose:** the large cut-outs drop a cup's own shaded parts (mustard-tall's handle
  underside in shadow, diner-dark's base); the gold masks are right. Plus the 2 % fit gate
  (pink-floral: shipped 1.997 %, large 2.6 %). Hence v22-shade: from v21-huge, 100,000 steps,
  `--shade 0.3`, queued by `/Users/vidar/seekopp-night/gpu-queue.sh`.
- **Watching and scoring (M3):** `/Users/vidar/seekopp-night/watch-gpu.sh <run>` (errors, restarts,
  silence, progress), `score-gpu.sh <run> <every> <avg from>` -> `trials/<run>-scores.txt` (main,
  ycb, wide, band, refuse, measured, examples; at the end the best, the average of the late steps,
  and the shipped model).

## Evening of 2026-10-29: the long run (v20-long) on fully reviewed labels

- **Labels:** every teacher label was looked at by Claude Sonnet reviewers, three passes:
  suspects A/B, all on one outline, then every accepted mask cropped to the cup
  (`review-candidates.py --zoom`). -> `training/labels-teachers-final.jsonl`: 3,493 accepted,
  969 rejected (mostly MugData photos that were not cups), 131 masks replaced by the model's
  outline (most often the drink or foam left out of the label).
- **Photo-like synthetic scenes** (scene.js from seed 70000: Poly Haven tables and rooms, room
  light): M3 seeds 70000-74429 (stopped after two renderer hangs; the rest is being rendered),
  Pro 82000-89999.
- **v20-long** on the Pro from 18:12 (`~/seemugg/night-queue11.sh`): V3-Large from v17hL-saucers,
  30,000 steps at about 0.43 s/step, page-like crops, handles and openings, a checkpoint every
  2,500 steps in `runs/v20-long/steps/`. Expected done about 22:00-22:30.
- **Scoring:** the M3 waits for it (`/Users/vidar/seekopp-night/score-v20.sh`): exports the best
  and every step as trials and runs gold main/ycb/wide, band, measured and the examples gate
  against the shipped v5-occlude. Ship one only if it beats v5-occlude everywhere.
- The MobileNetV4 cut-outs (v19ho4 at 256 and 320) lost clearly (main 84.9 % and 88.4 %).
- **Why the large cut-outs lose points through the page (found on v20-long's steps):** not the
  cut-out (the masks are as good or better, with handle and opening) and not the reader's use of
  the handle or opening outputs (`run-gold.mjs --no-handle-output / --no-opening-output` change
  nothing). It is the reader's gate `MAX_FIT_RMS = 0.02` (`photo-reader.js`): a few cups sit right
  at it (white-signature: shipped 1.98 %, step 7,500 2.1 % -> turned away; diner-dark at step
  2,500: 3.7 %, its base ragged in the shadow). With the gate at 0.03 the shipped model's scores
  do not change at all, and step 7,500 goes from main 90.4 / wide 72.3 / band 89.5 % to
  93.8 / 76.6 / 93.4 % (all main and band photos read). Not changed yet: nothing measures what a
  looser gate lets through. **The refusal set** (`eval/gold/gold.json` `refuse`, 29 Commons photos
  of teapots, bowls, vases, jugs, jars, bottles, plates, cups from straight above; `run-gold.mjs
  --set refuse`) says no: at 2 % the shipped model refuses 14/29 and step 7,500 19/29; at 2.5 %
  13 and 15, at 3 % 13 and 14. The gate stays at 2 %. The reader's refusals are weak either way
  (half the teapots and bowls read as cups): a learned "is this one cup from the side" check is
  worth more than any gate. (The 969 rejected training labels were not used: the v20 line's
  earlier runs trained on them when they were still accepted.)
- **Ship rule (agreed 2026-10-29):** better on average across the sets, no set more than about 1
  point worse, and no photo that reads today stops reading. From 2026-10-30 "reads today" means
  read at 80 % IoU or better: a lower reading is a wrong cup (teal-tulip-cafe at 48.5 %, the saucer
  taken in), and turning it away is no loss.
- **Averaging:** `training/average-steps.py`; `/Users/vidar/seekopp-night/score-v20-avg.sh` averages
  steps 20,000-30,000 and 15,000-30,000 after the steps are scored. Results:
  `/Users/vidar/seekopp-night/trials/v20-scores.txt`.
- **NVIDIA:** `training/gpu-box/` (setup, send from the Pro, train over ssh); training picks CUDA first.

## Afternoon of 2026-10-29: v17hL-saucers and v18hoL scored, neither ships

Both V3-Large, scored exactly as the page reads (two-pass crop, learned tilt) against the shipped
v5-occlude (V3-Small). Exports in the scratchpad were trials; app/models is unchanged.

| set | v5-occlude (shipped) | v17hL-saucers | v18hoL (+opening) |
|---|---|---|---|
| main gold | 94.7 % | 94.3 % | 93.0 % (handle side 23/25) |
| band (occluded) | 93.1 % | 94.3 % | 89.5 % (24/25 read) |
| YCB | 94.1 % | 92.5 % | 96.8 % |
| wide | 67.2 % (20/25) | 81.0 % (23/25) | 70.8 % (20/25) |
| measured rim/height, base/rim | 0.068, 0.064 | 0.053, 0.139 | 0.047, 0.016 (4/5 read) |
| examples (run-photos) | baseline | 4 flagged | 4 flagged |

- During training both reached about 96 % on gold (the cut-out alone); through the page's
  two-pass reading they lose 2-3 points: the large models do not yet use the crop as well.
- v18hoL ran out of GPU memory at step ~1,750 (held-out scoring all at once with gradients); fixed
  in train-cutout.py gold_iou (batches of 16, no_grad), resumed by night-queue8.sh.
- The reading model on MobileNetV4 (reading-v4b) changes nothing on real photos (gold, YCB, wide
  and the measured cups identical): the fit lands in the same place from either tilt.
- Next: a cut-out on MobileNetV4-Conv-Small (not tried yet: model.py has mnv3s/mnv3l only; the
  old "cut-out v4" run was our fourth run, not MobileNetV4) at 256 and at 320 px, and finding
  why the large models lose in the two-pass read (score the crop pass alone).

## Morning of 2026-10-29: the M3 offline, the Pro carries on

The M3 went to work (offline, without the SSD). Its training (v17h-saucers, stopped at step 1100)
moved to the Pro: `~/seemugg/night-queue6.sh` resumes it once queue 5 is done (v16hL's last
steps, v16h, v17hL-saucers, v16L). Tonight's runs and the Toys4K walls are also backed up on the
SSD (`/Volumes/SSD/seekopp/backup-2026-10-29/`).

**Best so far, not shipped:** v16hL at step 5700 (large, handle output 72 % on held-out synthetic):
YCB 94.1 % (shipped 86.5 %), wide 75.9 % (66.8 %), band 93.8 % (93.1 %), one example flag (the
green Moomin, better), but main gold 93.9 % (94.4 %; mustard-tall's and brown-square-handle's dark
handles are lost) and measured IMG_8042 falls to the colour cut-out (the shadow under the foot).
Every model trained on the two-teacher labels takes in reflections and shadows under the cup:
clean those out of the labels and add dark handles to the scenes, then retrain from v16hL.

**Decided:** Toys4K is kept for training and never distributed (`training/data/profile-bank-local.json`,
git-ignored; the committed bank keeps the slots by id).

## The night of 2026-10-28/29

**Done tonight:** the axis whose body spills less onto the background wins either way round
(gold 94.4 %, band 93.1 %, YCB 86.5 %); every long run under `training/supervise.py`, which now
also catches a run that loops (`--progress`) or crawls (`--min-rate`); synthetic scenes draw the
handle's mask (`synth/handles/`), and `train-cutout.py --handles` learns it as a second output;
a **wide gold set** (`gold.json` `wide`, `run-gold.mjs --set wide`): 25 cups the main set lacks,
the app reads 20, mean IoU 66.8 %. Its lessons, in order: **cups on saucers** (46-69 %, the
saucer cut out with the cup: new scenes from seed 44000 have saucers in 60 %), glass (28-75 %),
a top-down photo, a squat teacup, a double handle and a knob handle are turned away.

**Running on their own** (scripts outside the repo, logs say where they are):
- The Pro, `~/seemugg/night-queue4.sh` (log `night-queue.log`): v14L (large, the 4462 two-teacher
  labels) -> v15h / v15hL (handle output, half the synthetic sample from seed 36000) -> v16hL /
  v16h (6000 steps, all handle masks) -> v17hL-saucers (on the M3's new saucer scenes) -> v16L
  (8000 steps, no handle output). v14 (small) finished at gold + band 92.8 %, below Koppsax-5's
  93.0 %: not shipped.
- The M3, `~/seekopp-night/m3-night2.sh` (log `m3-night.log`): the handle-mask pass over seeds
  4000-43999 (every second one; old seeds whose mask no longer redraws the same get none), pushed
  to the Pro every 15 minutes; then new scenes 44000-47999 rendered and sent over.
- v13L stopped at step 3750 on the M3 (swapping); its best model (step 3000: gold 97.0 %, band
  93.2 %) is `runs/v13L-teachers/model.pt`, without metrics.json (export with `--backbone mnv3l`).

**In the morning:** score every finished run (gold, band, YCB, wide, references, measured cups,
examples gate) and ship only what wins everywhere; then make the reader use the handle output
(body = cut-out minus handle: both sides of the body fit, the axis from the body alone, the
handle fitted to its own pixels).

**For the owner:**
- Toys4K, one source of `profile-bank.json`'s walls, asks that its data not be distributed and
  states no licence. Keep the derived profiles, drop them, or ask the authors?
- The M3's internal disk was full: large data now lives on `/Volumes/SSD` behind symlinks
  (`training/data/{lvis,mugdata,3d,openimages,...}`, the Hugging Face model store). Training
  needs the SSD mounted.
- Data sources found (licences checked): OmniObject3D (CC BY, real-scale scans and iPhone video
  of 80+ cups), Objectron cups (2204 videos with metric boxes), PACO (real photos with handle
  part masks), PartNet / OakInk / Objaverse mugs with separate handles.

## Now (2026-10-28)

**Shipped today:** the about page in three parts with a reading rail and rolling numbers;
glazed-ceramic shading (`viewer.js`); handle tubes that stay out of the cup (`solid.js`
`handleTube`: square ends sunk to mid-wall, ends clear of rim and base, ends moved off a stepped
wall with the handle following, 8-point paths); a smooth fitted heel on the straight-wall shape
instead of a stepped foot (`body-fit.js` `straightProfile`; gold 94.2 %, band 92.8 %, YCB 85.7 %,
references 94.2 %, tilt 4.09°, profile 8.2 %); error reports to Cloudflare (below); strict
security headers.

**Error reports** (`reporting/`, own README): a failed reading sends a report without the photo
(reason, app commit, model runs, the reading's numbers, timings, browser); the error card offers
to send the photo. Stored in Workers KV `seekopp-fel` (bound as `REPORTS`), both deleted after
90 days. Hardened: same-site only, whitelisted fields, 16 kB cap, real-JPEG check, one-time token
per photo within 30 min, 20 reports / 4 photos per sender and hour (salted hash, secret
`RATE_SALT` on the project), 25 photos a day for the site, nothing can be read back. Download:
`node mug-from-photo/reporting/download.mjs` (into `reporting/inbox/`, git-ignored). R2 is not
enabled on the account (it needs the dashboard), which is why KV is used.

**The browser pane** cannot start the app's workers on a new local origin (reading stalls at
21 %): test the built site on `python3 mug-from-photo/dev-server.py 4816 --dist` (works) or on
the branch preview over https. It is not the security headers.

**Masks from two teachers** (`training/labeling/combine-teachers.py`, `shape-check.mjs`,
`merge-teachers.py`): BiRefNet-lite's edge inside SAM 3's cup, the cup's opening filled, the
handle gap kept; flagged when lite misses part of SAM 3's cup; each mask run through the app's
reader, and what it turns away (from above, wrong object, cut off) left out. -> 2218 training
photos in `training/labels-teachers.jsonl`. The DeepSeek reviewer's weekly quota is used up
(shared with another project) until about 2026-11-01.

**MacBook Pro** (`ssh -o BatchMode=yes vidarsoderquist@vidars-macbook-pro`, project in
`~/seemugg/mug-from-photo`, venv `~/seemugg/venv`): trains at 0.29 s/step, but only with
`train-cutout.py --contiguous` (MPS on macOS 14 gets the channels-last backward pass wrong and
the run collapses). Leave the owner's julhus jobs alone. Running now: both teachers on 6825 more
Open Images and COCO photos (`~/seemugg/relabel2-queue.sh`; then combine here, shape-check,
merge, and train). Pause the teachers (`kill -STOP`) while a training runs: sharing the GPU took
a training from 0.4 to 20 s a step.

**Cut-outs tried today, not shipped:** v10-scenes (new saucer/coffee/hand scenes): gold 89.9 %,
worse except YCB 87.8 %; v11-control (the same without them) and v12-teachers (the new labels)
were being scored at the time of writing (`training/data/<run>-scores/`). v10 read the green
Moomin's shape much better (profile 15 % vs 25 %): keep that cup as a check.

**Next:**
1. Score v11 and v12; ship v12 if it beats the shipped v5-occlude on gold, band, YCB and the
   references without losing the green Moomin.
2. Messy backgrounds (the owner's Le Creuset photos, kept in the session scratchpad, not in
   git): the cut-out is right, the fit fails. In a photo from above a white piece of the cup
   behind sticks to the rim and the fit stretches the rim up to it (clean the mask of pieces
   joined by a thin neck); at rim level the hinted golden search lands on a local minimum
   (20° where 12° fits best: search a grid within the window first). Koppkik guesses about 14°
   for both: it needs close phone shots in cluttered cupboards in its training.
3. Handles: thickness is about 12 % too thick on the references; tilted views read the
   handle's top surface as thickness.
4. Reading model with tilt bins and confidence; material types (enamel rim, metal) for the shader.

---

# Earlier: where the work stood (2026-10-26, evening)

For whoever picks this up next (person or AI). Read `CLAUDE.md` (hard rules: token
ledger, Swedish UI, no layout shift, folder structure, time log) and `docs/gameplan.md`
first. Everything below is committed on `main` (not pushed).

## The app (SeeMugg)

- Static site in `app/`; build for shipping with `node mug-from-photo/publishing/build.mjs`
  (-> `dist/`). Serve locally: `python3 mug-from-photo/dev-server.py 4817` (`--dist` for the build).
- Lighthouse on the build: desktop 100/100/100/100, mobile performance 70–99 depending on
  machine load, CLS 0 (a hard rule). Check with `npx -y lighthouse@12.8.2` against the
  `--dist` server, mobile and `--preset=desktop`.
- Screenshots at exact sizes: `node mug-from-photo/publishing/capture.mjs <url> <out.png> <w> <h> [scale]`
  (`SCHEME=light|dark`, `THEN="<js>"`).
- Two pages share the header (logo links home) and a footer band: `index.html` and
  `hur-funkar-det.html`. The second is generated: `node mug-from-photo/publishing/make-about.mjs`
  after any change to the model, data, labels, results or shipped files (a hard rule;
  `tests/about.test.mjs` fails otherwise). Note `training/synth-made.json` changes when a
  synthetic batch finishes, so regenerate then.

## Speed (in progress)

Measured per stage (machine under heavy load, so absolute numbers are high): cut-out
1.2–2 s, body fit 2.5–2.9 s, solid build 1–1.4 s, occlusion bake 0.7–2.4 s, render mesh
0.2–0.8 s, print 0.2 s. Learned:
- Cheaper fit searches (thinned outline, fewer correction steps, looser tolerance) picked
  worse tilts: gold-cutout read 17–19/25 instead of 24/25. Only exact speedups are safe.
- Done (exact, harness unchanged at 24/25, 91.3% with `--gold-cutout`): no per-call
  closure in `drawOutline`, insertion-sort `median`, allocation-free handle cost.
- Next, all exact: build the solid once instead of twice (`buildSolid` rebuilds to fix the
  scale; scale the result instead), run the 14 tilt candidates of the fit in parallel
  workers, start the reveal before the occlusion bake finishes (stream it in), and a
  smaller cut-out model (below). Always check with `node mug-from-photo/eval/run-gold.mjs --gold-cutout`
  and `--app`; `/private/tmp/.../stages.mjs`-style timing per stage helps.

## Training data and labels

- `training/labels.jsonl`: one record per real photo with status. At handoff: real 129
  accepted / 114 rejected / 4 needs-look / ~6 unreviewed; LVIS 85 accepted / 12 rejected.
  Rebuild with `training/labeling/build-labels.py`.
- DeepSeek v4.1 flash (opencode go, agent `label-review`, no tools) reviews every mask:
  `training/labeling/review.py --source real|lvis`. Verified by eye: 12/12 rejects and
  12/12 accepts right. Every call goes into the token ledger (`deepseek.py`; run
  `python3 mug-from-photo/training/labeling/deepseek.py` to reconcile anything missed).
  Costs about 0.0017 USD per photo; most output tokens are reasoning (could be turned down).
- Teacher labelling (`training/label-teacher.py`, BiRefNet-lite on CPU) was at 255 of 627
  photos; rerun it to continue, then `review.py --source real` and `build-labels.py`.
- Many rejects are salvageable (e.g. keep only the mug piece of a mug + croissant mask,
  then review again).
- LVIS: `training/collect-lvis.py` (97 usable mugs with a permissive licence).
- Synthetic: 4000 photos in `training/data/synth` (`training/synth/make-synth.mjs`), seeds
  2000+ include top-down views. Backgrounds: `collect-photos.py --set backgrounds` (541).
- Data folders are not in git; manifests are, and everything can be fetched again.

## Models

- Shipped: v1-pipeline (`app/models/cutout`), app path 24/25 read, 86.6% mean IoU.
- v2a-synth (real teacher masks before the review + 2000 synthetic) was at step 2750/3000:
  gold IoU 93.6%, held-out synthetic 96.5%. Not yet scored end to end. To score:
  `training/predict-gold.py v2a-synth`, then `eval/run-gold.mjs --cutout-dir ...`; export
  with `training/export-js.py v2a-synth` only if it beats v1 on the harness (`--app` after export).
- Next: v2b on accepted labels only (training now reads `labels.jsonl`) + all 4000
  synthetic. Then a smaller student model for speed.
- Known reader weakness: top-down views are not refused (0/3 on YCB). Plan: learn tilt
  from the synthetic truth (`scenes.jsonl` has mug/1 and camera per photo).

## Update, 2026-10-26 late evening

- Printing is no longer the focus: no print files or checks in the page; the headline is
  the seconds from photo to 3D, with one "Ladda ner 3D" (GLB).
- Architecture review in `docs/gameplan.md`. Step 1 done: `app/src/building/mesh.js`
  builds the render mesh directly (no manifold in the page), 3–6x faster.
- Step 2 in progress: the learned reading model, `training/train-reading.py`, trained on
  exact synthetic targets (`training/synth/targets.mjs`). Run `reading-r1` was started;
  its metrics land in `training/runs/reading-r1/metrics.json`. Next: score it on the YCB
  rig photos (true tilt and profile) and the gold set, then wire it into the app instead
  of `fitBody` (keep the colour sampling from the reader).
- DeepSeek scouting: `labeling/suggest-queries.py` (80 queries in `photo-queries.json`),
  `collect-openverse.py` (licences from Openverse), `labeling/screen.py` (first look).
  Next: screen the Openverse photos, mask the usable ones (teacher), review, build labels.
- Cut-out v2b (reviewed labels + synthetic) was training; score it with `predict-gold.py`
  and `eval/run-gold.mjs --cutout-dir`, export only if it beats the shipped model.

## The night of 2026-10-26/27

- `training/overnight.sh` runs the night (started 00:32, log `training/data/night.log`,
  CPU side `training/data/night-cpu.log`). It adopts and commits nothing; each result is
  scored for a look in the morning.
- The evening's runs were stopped at midnight: the teacher labeller had grown to 12 GB and
  with two trainings beside it the Mac was 27 GB into swap and stalled. The teacher now
  runs in a fresh process per 25 photos; trainings take an even sample of the synthetic
  photos (`--max-scenes 10000`, `--max-synth 8000`). Run one GPU training at a time.
- reading-r1 (best checkpoint before the stop, input 224, no side classes) on the YCB rig
  photos: tilt ±3.1° (hand-written fit ±9.2°), profile 9.5% (9.3%), views from above seen
  as such 3/3 (0/3). Trained on synthetic photos only. This is the case for wiring the
  learned reading into the app.
- v2b-reviewed was stopped at its best checkpoint (step 1500, gold IoU 93.9%); the night
  scores it end to end.
- Order tonight: 12000 synthetic photos with the new mug families (seeds 6000–17999),
  their targets, reading-r2 (12000 steps), scored on YCB; beside it the teacher and
  DeepSeek review on the 295 screened Openverse photos; then cut-out v3-night on every
  accepted label; then the 345 real photos still without a mask.
- Morning: compare r1/r2 (`runs/*/ycb.json`) and v2b/v3 (`eval/history.jsonl`); export the
  best cut-out (`export-js.py`) only if it beats the shipped one; wire the reading model in
  place of `fitBody`; run `publishing/make-about.mjs` (the script does) and commit.

### What the night actually did, and the restart (2026-10-27 08:02)

- Done: reading-r2 (12000 steps, 4 h) — on YCB tilt ±3.6°, profile 16.7%: worse than
  r1 (±3.1°, 9.5%). It saw only 384 photos of the new mug families, because the renders
  stopped on a handle the builder refuses; such seeds are now skipped. v2b-reviewed scored
  21/25 at 77.2% (shipped: 86.6%): not adopted.
- Not done: the teacher on the CPU needed ~12 GB a photo and swapped (~3 min a photo), so
  only 130 of the 295 Openverse photos got masks, and the GPU waited 2.7 h for them. The
  teacher now runs on MPS (~7 s a photo, 0.5 GB).
- Restarted 08:02 (`training/data/night3.log`), GPU jobs one at a time: teacher on the
  rest of Openverse and the real photos (~1 h), DeepSeek reviews beside it, cut-out v3,
  synthetic photos 6736–17999, reading r3. Expect it done in the afternoon.

## 2026-10-27 afternoon: where it stands

Running unattended (each detached in its own session, logs in `training/data/`):
- `v4.log`: cut-out v4 on the 411 cleaned labels (4000 steps; slow, the Mac swaps). It scores
  itself on the gold set at the end (`eval/run-gold.mjs --cutout-dir ... --record`). Adopt it
  (`export-js.py v4`) only if it beats v1 on the harness, then check `--app`.
- `synth-v3.log`: 6000 synthetic photos drawn as the catalog's kinds (seeds 18000-23999), then
  `synth/targets.mjs`.
- `reading-r3.log`: waits for both, then trains reading r3 (kind output, real photos for kind
  and handle side) and scores it on YCB (`eval-reading.py`).

Next, in order:
1. When r3 is done: export it (`export-reading.py reading-r3`), check its profile on the ten
   reference mugs (the Moomin first: the learned model read it at 0.79/0.89/0.94 of the rim where
   the real mug is 0.84/0.87/0.93, while the fit reads 0.51; but r1 was badly wrong on
   white-signature), and if reliable let its profile shape straight-walled mugs in the reader,
   checked on gold (`run-gold.mjs --app --learned`), YCB and `eval/handmade/scoring/score-app.mjs --learned`.
2. Measure the speed of the fit pool (five fits side by side) once the GPU is free.
3. Re-run Lighthouse once (the user wants it at most daily, or before shipping).

Done today (all pushed; live at https://kopp-e2j.pages.dev via Cloudflare Pages, project
"kopp", building on every push to main): WebGPU cut-out and reading model, print in the
shader, shading after the mug appears, learned tilt as the fit's start, straight walls with a
heel, pinhole perspective, parallel fits, the page's new header/menu/footer and download menu,
the catalog (64 types, 24 makers, 73 sourced products), labels re-reviewed with types (372
accepted), ten hand-made reference mugs (the Moomins at Teema's real size, with lens distortion).

## 2026-10-27 evening: own cups, kopp, occlusion

- The page says "kopp" (a cup with or without a handle is a kopp); the name stays SeeMugg. An
  iPhone HEIC that the browser cannot decode (Chrome, Firefox) gets a Swedish message saying
  how to get a JPEG; Safari decodes HEIC itself. A real decoder (libheif, LGPL, ~350 KB
  gzipped, loaded only for HEIC) was not added: it needs the owner's go-ahead.
- Phones: the background no longer repeats on pages taller than the screen (html takes the
  page's height, the glow is no-repeat).
- New training source "own" (`training/own-manifest.json`): 14 iPhone photos of the owner's
  cups, metadata stripped, in `data/own/` (not in git). 8007-8011 are side views; 8012-8020
  have a tape measure across the cup (mostly from above) and are there for the reference
  measurements. The teacher joined the cups to the kitchen tap behind them;
  `label-teacher.py` now keeps the cup's piece for this source (`main_piece`).
- The review names the kind against references (`labeling/kind_references.py`): the catalog's
  kinds with shape ranges, handles, sizes and real products, and the outline's measured
  handle hole and side bulge. Trial 1 (with a measured rim/base ratio) turned straight mugs
  conical; the ratio is left out now. Trials go to a separate file (`review.py --out`).
- Occlusion: `eval/run-gold.mjs --occlude` paints a tape-like band in front of each gold mug.
  Before the fix the fit read 7/25 (the rows under the band broke the outline). The reader
  now marks rows whose edge jumps from the median of the rows around it as hidden
  (`photo-reader.js hiddenRows`) and the fit leaves them out.
- Synthetic v3 targets were rebuilt (`synth/targets.mjs` skips the 19 mugs the builder
  refuses): 12639 photos with targets. reading r3 still waits for cut-out v4, which crawls
  (the Mac swaps: 750 of 4000 steps in 2.7 h).

### Late evening: training that keeps going, and a cut-out that sees past things in front

- Cut-out v4 was stopped at 20:37: it had been swapping since 15:30 (75 min of CPU in 8 h).
  Its best checkpoint (step 500, gold IoU 92.4%) is in `training/runs/v4/`, not scored yet.
- One training on the GPU at a time, and nothing else on it: even a small test beside reading
  r3 pushed the Mac back into swap (16 GB RAM; MPS memory is wired).
- `train-cutout.py` saves its whole state every 100 steps (`runs/<name>/checkpoint.pt`, not in
  git) and `--resume` carries on; a heartbeat every 50 steps gives s/step and memory.
  `training/supervise.py` restarts a run from its checkpoint when it crashes or its log stalls.
- `train-cutout.py --occlude 0.35` paints a tape, rod, fingers or a patch in front of the mug
  and takes those pixels out of the target; it also scores gold with the harness's band.
  `--init <run>` fine-tunes. `export-js.py <run> --out <dir>` exports a trial without touching
  the shipped model; `run-gold.mjs --app --cutout-model <dir>` scores it.
- Queued after r3 (`training/data/occlude-queue.log`): a crash test of `--resume`, then
  v5-occlude (v1-pipeline fine-tuned with things in front, 1500 steps), its trial export, and
  the app path scored with and without the band. Adopt it (`export-js.py v5-occlude`) only if
  it is better with the band and no worse without.

## The night of 2026-10-27/28: results

Adopted and pushed (each strictly better by the harness rule, all tests passing):
- Light look only (no dark palette).
- Bottom notches (photo-reader.js hiddenColumns): app path 25/25, 90.3% (from 24/25, 86.7%).
- Wide low cups allowed after a learned side view (MAX_WIDTH_SIDE_VIEW): gold unchanged.
- Cut-out v5-occlude (v1 fine-tuned with things in front): gold 25/25 93.5%, with a band
  92.8% (shipped: 81.4%), YCB 15/16 85.5%, all 15 references read at 93.2%.

Tried and not adopted (the numbers said no):
- Reading r3: gold 86.8% vs r1's 90.3%; its learned tilt on the references is worse than r1's
  (the green Moomin 62° where the truth is 1°).
- The rim kept at 75% of the widest (fixes the aubergine cup, but gold 88.7%, YCB 12/16); at
  60% it changes nothing measurable.
- Smoothing the photo shrink in the browser (imageSmoothingQuality "high"): the green Moomin then
  reads from the model's mask, with its handle, but folds into a jar; unmeasurable in node
  (the harness decodes with ImageMagick), so not shipped.
- Typing kinds with DeepSeek against catalog references: not better on real photos.
- Cut-out v6-occlude (v5 trained 3000 more steps, own photos added) and v7-openimages (v5 with
  1439 Open Images photos, 1815 real): gold 89.2% / 93.4%, band 87.6% / 88.6% (v5: 93.5%,
  92.8%). Photo by photo they match v5; each loses on one refused photo (v6 white-signature,
  v7 blue-floral, "not a cup"), which costs about 4 points of the mean. Without it v7's band is
  92.3%, still not better. More real photos with drawn masks did not move the clean gold set.
  (The v7 commit message guesses the occluded share fell; it did not: it is set per batch.)
- Reading r4 (r1 fine-tuned 4000 steps, 30 % close phone shots): gold 25/25 93.5% and YCB 15/16
  85.5%, the same as r1 to the decimal; reference tilt error 4.2° (r1 3.8°). In node, r1 already
  reads the green Moomin at 3° (truth 1°), though its profile is still 25 % off (taper 1.04 vs
  0.84). So its 33° is most likely the browser's photo decoding, not missing close shots (not
  yet proven: problem 2 below would show it), and problem 2 comes first.
- Reading r5 (r1 fine-tuned 4000 steps; 25 % scenes whose cup wall comes from the profile bank,
  302 real wall profiles from open-licence meshes, used by half the scenes from seed 28000, and
  25 % close shots), scored with the new shrink against r1: gold 25/25 93.5% vs 93.4%, YCB 15/16
  85.2% both, references 93.0% vs 92.9%, but reference tilt error 5.6° vs 5.4°. The gold gain is
  one photo (pink-ruler) where r5's hint is rejected and the fit's own tilt wins; the gold mean
  stays under the best recorded (93.5%), and the green Moomin is unchanged (fit 3.1°, profile
  25 % off). Not adopted. Held-out synthetic tilt did improve (±2.8° vs r4's ±3.0°), so the bank
  scenes teach the synthetic task but not the real photos yet.

Adopted at 05:00: the page shrinks the photo as the training photos were shrunk (PIL's bilinear,
app/src/capture/shrink.js) instead of with the canvas, and the harnesses shrink it the same way
(eval/browser-decode.mjs; --browser-decode runs the page's own code in headless Chrome, and
gives the very same pixels). What the page really did before, measured that way: gold 25/25
91.0%, band 92.7%, YCB 14/16 81.4%, reference tilt error 5.9°; now 93.4%, 92.9%, 15/16 85.2%,
5.4° (reference profile error 12.1%, was 10.8%). The harness's older numbers (93.5%, 85.5%) were
for ImageMagick's shrink, which the page never used. The green Moomin now gets its handle in
the browser, but the learned tilt still says 33° there (the fit corrects it to 3°).

Known problems, in order:
1. The learned tilt is badly off for close, nearly level photos: the green Moomin reads 33°
   (truth 1.1°), so its fit falls back and it shows without a handle (browser) or as a jar.
   More synthetic photos from close and level cameras for the next reading model.
2. (Fixed: the page and the harness shrink photos the same way now.)
3. Profile error on the references rose with v5 (11.5% from 9.9%).
4. The owner's cups: measurements asked for (heights first); own-beige's cut-out spills.

MugData (/Volumes/SSD/MugData), gone through again: in use are the LVIS masks on COCO photos with a
usable licence (collect-lvis.py), Open Images masks (v7, not adopted), and the CC BY / MIT meshes
(Objaverse CC BY, Toys4K, GSO) for the profile bank. Left out: ShapeNetPart and IKEA
(non-commercial only), mug-grasp-renders (no licence), share-alike and NC Objaverse meshes. The
photo-only sets (ABO, CommonCatalog CC BY, Megalith, PD12M) have no masks; they would need masks
drawn (by the teacher, then reviewed) before they can train the cut-out, and v7 suggests more real
photos alone do not move the gold set.

## 2026-10-28 morning: the profile on the references, cup by cup

The reference scorer had a bug: it read a photo at its own rounded size (diner-shadow 340×511)
while telling the reader the work size (340×512), so the reader saw one row of garbage; diner-
shadow's profile error was 19.9% from that alone (now 3.5%). Fixed (context.js loadPhoto takes the
exact size); the corrected baseline is profile error 11.0%, tilt error 5.0°. score-app.mjs now also
records the fitted camera per cup and draws outlines with --overlays (eval/out/references/).

What is left, by cause (the app's and the reference's outlines both match the mask on most):
- own-beige, own-blue-band, own-aubergine-a (14-20%): the outline cannot tell height from width;
  the fit's height is 14% short with the same outline. The references know better from the rim's
  front edge (the lip seen against the inside), which the reader never looks at. Reading that
  edge is the next real step: it fixes the rim ellipse, so the tilt and the height.
- brown-square-handle (37%): the square handle's straight bar is taken as the body's wall; the
  body reaches under the handle and fills its hole.
- moomin-grass-green (25%): the cup touches the top of the frame; the learned tilt (33°, truth 1°)
  fails, and the full search runs.
- own-swedish-grace (15%): the learned tilt is right (26°, truth 31°), but that fit misses the
  outline by 2.2%, over the gate; the full search then finds 1.4° with a pinched rim that passes.
- ibm (10%): about right in shape; r/h 1.1× (tilt 6° vs 2°).

Tried, not kept: perspective (closeness 0.15-0.45) in the free fit: no better outline and no
better profiles (some collapse to a pinched rim). The learned profile as a prior on tilt and rim
row: 11.0% -> 10.5% at its strongest, but ibm 10 -> 20% and mustard 4.5 -> 9%: the learned
profile alone is 14.0% off (good on the cups the fit gets wrong, bad on tall cylinders).

## 2026-10-28 morning: the rim's front edge, shipped

app/src/reading/rim-edge.js finds the rim's front edge (the lip against the inside) inside the
outline: the lower half of the rim ellipse whose back is the outline's top, searched over its
half-height b for the strongest colour step, only within the learned tilt's ±8° window (over
every tilt it found the signature on white-signature and IBM's logo). body-fit.js adds
0.2·(predicted inner-lip row − found row)² to the search score (not to the error the gates
read). Found b against the references' measured one: within ~10% on 10 of 15.

Scores (shipped before -> now): YCB with exact 3D truth: tilt error 4.8° -> 3.75°, profile
11.4% -> 9.7%, width/height 13.5% -> 11.8%, IoU 85.15% -> 85.73%; references: profile 11.0% ->
10.2%, tilt 5.0° -> 4.1°, IoU 92.9% -> 93.05%; gold IoU 93.42% -> 93.39%, band 92.87% -> 92.64%.
Shipped although gold IoU dipped (the owner's call: the 3D shape counts for more than the
outline's last tenth of a point). Weight 0.5 helped the references more (9.96%) but cost gold
more (93.3%).

Still open: brown-square-handle (25%: the square handle's bar is read as wall), green Moomin
(25%: cut off at the top, learned tilt 33°), own-aubergine-a (14%: the edge is found, but the fit
does not move), Swedish Grace's fallback (a hinted fit just over the gate falls back to a full
search that finds 1.4° with a pinched rim).


## 2026-10-28 morning: the axis from the handle's hole, shipped

The axis was the middle of the rows near the rim and the base; a handle that reaches those rows
(brown-square-handle's square one) pulled it toward the handle, and the body swallowed the hole.
photo-reader.js now reads the photo once per axis (AXES: "ends", and "hole": the middle of the
body's run in rows that cross the handle's hole, holeAxis), skipping the second when there is no
hole or it agrees within 0.5% of the height. byAxis keeps the hole reading when the ends one
spills more than 2% of its body onto background and the hole one under half that; otherwise
choose() picks by the outline's error as before. In the page both readings' fit jobs go to the
pool together. (Using the hole axis alone broke pink-ruler and diner-dark: both then just missed
the fit gate.)

Scores (rim edge -> now): gold 93.39% -> 93.98% (brown-square 86 -> 93, white-high-angle 93 -> 96.5,
blue-high-angle 91 -> 94.7), band 92.64% -> 92.61%, YCB 85.73% -> 85.72% (truth: tilt 3.75° ->
3.77°, profile 9.7% -> 9.8%), references IoU 93.05% -> 94.05%, profile 10.2% -> 8.8%, tilt 4.1° ->
4.45°. Read time in node up ~40% when both axes run; in the page the metal mug read in 533 ms.

## 2026-10-28 midday: examples, the left-handle view, shadows for the cut-out

The page has 14 examples now: the 8 before plus 6 harder ones from the gold set (white on white,
a print on a dark background, a hard cast shadow, seen from above, a tall white mug on dark wood,
a handle on the left against a blurred dark background), each read as the page reads it and
checked by eye with the fitted outline drawn on it, then clicked through in the built page (all
read as a cup). diner-dark was left out: its fit sits at 1.98% against the 2% gate. Phones show
the examples in two rows of seven; the stage is 40 px taller there so the model keeps its room.

The viewer turned every new mug the same way after showing the photo's angle, which hid a
left-hand handle behind the body (the blue enamel and the new left-handle example looked
handle-less). It now turns toward the handle's side. (The reading and the mesh had the handle all
along; the WebGPU and JavaScript cut-outs give identical masks.)

Green Moomin: its cut-out includes a black band above the white lip (a shadow behind it) and the
grey reflection below the base, so the cup reads a third too tall. The synthetic scenes from seed
32000 add both (render.js: the mug's dark outline on a wall behind and its mirror image in the
table, drawn aside and laid over the photo; never in the mask), and train-cutout.py's
--recent-share puts them in the sample. Cut-out v8-shadows (v5-occlude + 35% of these) is
training; scores go to training/data/v8-scores/. Tried in the reader and not kept: trimming the
band above the lip line (18% profile error, fit worse) and drawing a rim seen from below as an
ellipse (right geometry, but the close straight fits then won with wrong proportions on IBM and
brown-square).

## 2026-10-28 late morning: false accepts, cut-off cups, v8 not adopted

Photos with no cup (training/data/backgrounds, 120 of them) were read as a cup in 32 cases: 20
through the reader's own colour and edge cut-outs, which ran whenever the trained cut-out's
reading failed. They now run only when the trained cut-out found at least 5% of the photo
(MIN_CUTOUT_FOR_OWN; on real cups the fallback rescues, the model's part is 16-67% but for
one), and a fit whose base is over 2.2 times the rim is turned away (MAX_TAPER). 19 of 120
false accepts remain. Rows where the mug's plain side runs out of the photo, and bottom columns
at the photo's bottom edge, are left out of the fit. Gold, band, YCB and the references are
unchanged (94.0%, 92.6%, 85.7%, 94.05%).

Cut-out v8-shadows (v5-occlude + 35% wall-shadow and table-reflection scenes, 1500 steps): the
green Moomin's profile error 24.7% -> 16.0%, but gold 94.0% -> 92.5% (diner-dark 95 -> 87,
pink-ruler's handle on the wrong side), band 92.6% -> 92.3%, references 8.8% -> 11.4%. Not
adopted. Next: a smaller share of those scenes, or a fresh training with them mixed evenly.

A handle gate (reach >= 0.12, span >= 0.25) removed the false handles on the owner's tumblers
(IMG_8023-8026) but also real YCB handles seen end-on (YCB 85.7 -> 85.2); not kept.

The owner's six new photos (IMG_8023-8028, three cups from odd angles and straight): the
orange cup from steeply above (8027) is turned away; the learned tilt says 68.7°, as for a YCB
photo from 79°, and the fit misses its outline by 7% when let through.

Odd angles in Open Images (672 screened): of the 191 with a good cut-out, 51 are turned away;
27 miss the fit gate by 2.2-3.3% (a looser gate would also pass more cup-free photos), 17 are
"from above", others are cut off by the frame or held in a hand.

The MacBook Pro (vidarsoderquist@vidars-macbook-pro over Tailscale, M1 Pro 16 GB) has a
PyTorch environment for this project at ~/seemugg/venv (torch, torchvision, timm for
MobileNetV4); the owner's julhus jobs run there until about 11:00 and are not ours.

train-reading.py --backbone mnv4s builds the reading model on timm's MobileNetV4-Conv-Small
(Apache-2.0); export-reading.py folds its blocks into the browser's format (convolutions, ReLU,
skips: no new browser code). An exported untrained net matches PyTorch in reading-net.js to
2e-5; the file is 3.05 MB (V3-Small: 2.16 MB). On the Pro, reading-v3c (V3-Small) and reading-v4
(V4) train with the same recipe (224 px, 6000 steps, 20 % close shots, 20 % real cup walls) to
compare the backbone alone; trials go to training/data/trial-models/ there. Meanwhile this Mac
trains cut-out v9-shadows (v5 + 15 % shadow scenes, lr 0.0005, 1000 steps).
