# How keyboard-from-photo works (the plan)

The same principles as mug-from-photo, which got there by trial and error. Read
`mug-from-photo/docs/handoff.md` for the history behind each.

## Principles

1. **Gold first.** Before any model: openly licensed photos with answers checked by eye
   (`eval/gold/`). A main set of ordinary photos, and later a wide set of the hard cases, scored
   apart so the main set's history stays comparable (mug-from-photo `gold.json` `wide`).
2. **A harness that decides.** One command scores the whole pipeline against the gold set and
   appends the result to a history file; a change is kept only when it is strictly better, on
   every set (mug-from-photo `eval/run-gold.mjs --record --note`).
3. **Small and fast in the browser.** A small segmentation model (MobileNetV3 encoder, own
   decoder, exported to plain JSON + weights and run in JavaScript or WebGPU), then a fit of a
   parametric model to what it sees (analysis by synthesis). Cut out in two passes: the whole
   photo, then a crop round the object at the model's full input.
4. **Labels from teachers, checked.** Masks for training photos from two large teachers (SAM 3,
   BiRefNet), kept only where they agree and the reader accepts them; never trained on gold.
5. **Synthetic data with exact answers.** Rendered scenes (headless Chrome, WebGL) where every
   pixel's answer is known, including parts (mug-from-photo draws the handle's mask too).
6. **Licences.** Credit everything; non-commercial licences are fine (the app is free); data whose
   terms say "do not distribute" is used for training only and never committed.

## Tools to use (paths in this repository)

| What | Where | How |
|---|---|---|
| Keep a long run alive: restart on a crash, a stall, a loop or a crawl | `mug-from-photo/training/supervise.py` | `python3 mug-from-photo/training/supervise.py --log <log> --progress '<regex>' [--min-rate N] [--resume-flag ""] -- <command>` |
| Time every run | `time-tracking/bin/timelog` | `time-tracking/bin/timelog run --activity "keyboard-from-photo: <what>" -- <command>` |
| Record every model call's tokens, tagged keyboard | `token-accounting/` | a session working here runs `token-accounting/bin/tokenledger tag keyboard` once; code calls `tokenledger.record_usage(..., part="keyboard")` right after each call; `tokenledger report --part keyboard` (see its README, Parts) |
| Label the time | `time-tracking/bin/timelog activity "keyboard-from-photo: <what>"` | per session, so it never relabels the mug session's turns |
| Teacher masks for gold and training photos | `mug-from-photo/eval/gold/make-masks.py` (BiRefNet-lite), `sam3_masks.py` on the MacBook Pro | copy the pattern: teacher mask, then fixes recorded per photo in gold.json |
| Review sheets: photo with the mask's outline, many per page | `mug-from-photo/eval/gold/review-sheet.py` | the same layout for keyboards |
| Synthetic scenes with exact masks | `mug-from-photo/training/synth/` (`render.js`, `make-synth.mjs`) | headless Chrome rendering; seeds deterministic; hung or broken batches are skipped |
| Segmentation model, training and export | `mug-from-photo/training/model.py`, `train-cutout.py`, `export-js.py`; `app/src/reading/cutout-net.js` | the same encoder-decoder; `--handles` shows how to add a part output |
| The MacBook Pro for heavy runs | see `mug-from-photo/training/README.md` | `ssh vidarsoderquist@vidars-macbook-pro`, train with `--contiguous` (an MPS bug on macOS 14) |

When this part needs to change one of these tools rather than call it, move the tool into a
shared part of its own (named for what it does) instead of copying it.

## The training recipe to start from (the mug session, 2026-10-29)

Measured on the mug part (`mug-from-photo/training/runs/*/metrics.json`):

- **Backbone: start on MobileNetV3-Small** (`mnv3s`): the only one that works end to end today
  (training, export, the browser on CPU and WebGPU). Shipped mug models: cut-out v5-occlude (V3-Small,
  256 px), reading r1 (V3-Small, 224 px). V3-Large helps hard photos (v18hoL 96.3 % gold against
  94.7 %). MobileNetV4-Conv-Small beat V3-Small on the mug reading model's held-out synthetic scenes
  (tilt 2.64° vs 3.08°, profile 0.060 vs 0.072; 1.54 M parameters, 3.05 MB vs 1.10 M, 2.16 MB) but is
  not yet measured on real photos, and the cut-out's browser runtime knows only V3 blocks (V4 would
  need its blocks folded as export-reading.py does). Try V3-Large or V4 only against a baseline.
- **Resolution before backbone**: key tops and seams are fine detail; try 320 px input before a
  bigger encoder.
- **Two-pass cut-out** (cutout-net.js cropFor/merged): the whole photo, then a crop round the object
  with a 1/6 margin (skipped when it fills 70 % of the frame).
- **Part outputs** for key tops and seams (model.py `parts`, train-cutout.py as `--handles` and
  `--openings`): a channel per part; the part loss only on synthetic rows (exact masks); a head
  grown from a model with fewer outputs is padded with zeros and bias -4; the checkpoint score adds
  0.1 x each part's IoU (else an early checkpoint with part IoU 0 wins); keep model-last.pt.
- **Scoring during training**: copy `gold_iou` from train-cutout.py at 80f7bb1 or later: it scores the
  held-out scenes in batches of 16 under `no_grad` (all at once with gradients ran a V3-Large run out
  of GPU memory at step ~1750).
- **Flags**: `--synth-share 0.5 --max-synth 4000 --occlude 0.35`, and `--recent-from/--recent-share`
  to weight the newest synthetic scenes.
- **Synthetic part masks**: each part drawn in its own flat colour in a second pass (synth/render.js);
  make-synth's stuck.json skip list (2 min limit, builder refusals, masks that don't redraw within
  0.5 %), `--parts-only` to add part masks to scenes already made.
- **Labels**: two teachers (BiRefNet-lite inside SAM 3's object, holes filled; training/labeling/),
  each mask checked by the part's own reader. Never let a gold photo into training: check ids and file
  names before every run.
- **On the MacBook Pro**: `--contiguous` always; every run under supervise.py
  `--progress 'step +(\d+)' --min-rate 40`; pause teacher labelling while training; the mug session
  owns the queue (~/seemugg/night-queue*.sh): send it the exact command to add, don't edit the queue.
  The owner's julhus jobs run there until about 11:00; leave them alone.
- **Shipping**: only a model that wins on every set (gold, wide, the 3D references) and changes no
  example's reading without a reason.
