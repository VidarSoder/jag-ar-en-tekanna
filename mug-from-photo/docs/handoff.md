# Handoff: where the work stands (2026-10-26, evening)

For whoever picks this up next (person or AI). Read `CLAUDE.md` (hard rules: token
ledger, Swedish UI, no layout shift, folder structure, time log) and `docs/gameplan.md`
first. Everything below is committed on `main` (not pushed).

## The app (SeeMugg)

- Static site in `app/`; build for shipping with `node mug-from-photo/publishing/build.mjs`
  (-> `dist/`). Serve locally: `python3 mug-from-photo/dev-server.py 8765` (`--dist` for the build).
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
