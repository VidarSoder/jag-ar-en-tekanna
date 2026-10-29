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
