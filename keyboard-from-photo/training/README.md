# Training: the keyboard reader, and its data

The reader (`reader/`) looks at a photo and says which keyboard it is in keyboard/1 terms (layout,
legends' language, cap profile, build, colours) and where it lies (mask, the case top's corners);
`reader/read-photo.py` turns that into a description and builds it. It learns from synthetic
photos (`synth/`): seeded keyboard/1 descriptions built by the same builder the page uses, drawn
on desks in headless Chrome with exact masks and labels. The gold set (`eval/gold/`) is only
scored, never trained on.

    mug-from-photo/training/.venv/bin/python keyboard-from-photo/training/synth/describe.py --start 1000 --count 500 [--catalog-share 0.3]
    node keyboard-from-photo/training/synth/make-synth.mjs --views 3
    keyboard-from-photo/training/synth/make-many.sh 1000 8000          # both, in chunks
    mug-from-photo/training/.venv/bin/python keyboard-from-photo/training/reader/train-reader.py --name r1 --steps 40000 [--input 384] [--extra keyboard-from-photo/training/data/meshes]
    mug-from-photo/training/.venv/bin/python keyboard-from-photo/training/reader/read-photo.py r1 <photo>

Run training and rendering through `time-tracking/bin/timelog run`.

    node keyboard-from-photo/training/synth/make-synth.mjs --look v1 --out <folder> --keep-glb   # the old look, same boards
    mug-from-photo/training/.venv/bin/python keyboard-from-photo/training/synth/review-sheet.py <v1 folder> <v2 folder> --out sheet.jpg --wrap 2
    mug-from-photo/training/.venv/bin/python keyboard-from-photo/training/synth/realism.py <folder> [<folder> ...]

The second pass's photos (docs/pass-two-renders.md): boards from seed 200000 with every key labelled, drawn
at 2048 px from two views into data/keys (on the SSD), and a sheet of them straightened with every key's box:

    PURPOSE=keys keyboard-from-photo/training/synth/make-many.sh 200000 6000
    mug-from-photo/training/.venv/bin/python keyboard-from-photo/training/synth/key-sheet.py <photos folder> --out sheet.jpg

From seed 600000 a share carry a cap theme over many keys and odd cap shapes, for the key finder
(`finder_variety.py`; `keys/finder-variety.py <set>` counts what a set has); from 606000 printed icons
(`printed_icons.py`); from 620000 layouts by kind and harder scenes (`layout_mix.py`, scene.js `finder: 2`);
from 660000 the light people photograph boards in (scene.js `finder: 3`: a desk lamp, RGB backlight, a monitor's
glow, night, window light, the flash, shiny caps, at times two lights; `scene2.added` says which); from 681000 a
real desk (scene.js `finder: 4`: no pasted background photos, no capsule hands or balls; a mug, phone or notebook);
from 716000 knobs, dials, rollers, scroll wheels and buttons on the case (`case_controls.py`), their tops labelled.
From 1000000 15 % JIS boards; from 1001000 half the unnamed, non-Apple boards on one of QMK's community layouts the
vocab gained on 2026-11-10 (describe.py `COMMUNITY`, description/layouts/make-layouts.py). From 1300000 75 % of the
key reader's boards spell their keys as one of the families real boards print (`spelling_styles.py`: CTRL / ctrl,
⇧ ↵ ⇥ ⇪ alone or with the word, Apple's words, nav keys' spellings, arrows as triangles or carets, a media F-row). From
1306000 the numpad prints its second functions (Home, PgUp, End, ... small below the digit) on 56 % of numpads.
Many sets in a row, unattended (`keys-night-start.sh`, through timelog):

    time-tracking/bin/timelog run --activity "keyboard-from-photo: key finder night renders (Pro)" -- \
      keyboard-from-photo/training/synth/keys-night-start.sh pro keys-night /Volumes/SSD/seetangent/training-data/keys-night \
      keys-g4:620000:3000 keys-g5:623000:3000

From seed 220000 a share of them carry what people put on their own boards (`personalise.py`), and a
sheet of those keys as the key reader cuts them, with their labels:

    mug-from-photo/training/.venv/bin/python keyboard-from-photo/training/synth/personal-sheet.py <set folder> --out sheet.jpg

### Training on several GPUs

`train-reader.py` launched by `torchrun` trains with PyTorch's DistributedDataParallel, one process
per GPU (nccl on CUDA, gloo with `--device cpu` for a test). Without torchrun it is the one-GPU
trainer it always was: the same arguments and seed give the same weights, bit for bit.

- `--batch` is each GPU's batch: 4 GPUs with `--batch 16` train on 64 photos a step. To see as many
  photos as a one-GPU run, divide `--steps` and `--every` by the GPU count (warm-up stays 500 steps).
- `--lr-scale` lets the learning rate follow the global batch: `sqrt` multiplies `--lr` by the square
  root of the GPU count (the usual choice for AdamW), `linear` by the count; `none` (the default)
  keeps `--lr`. The rate used is printed and kept in metrics.json (`distributed`).
- Each rank draws its own share of the batches: shuffled through a `DistributedSampler`, or with
  `--balance`/`--share` through `DistributedWeightedSampler` (one weighted draw per epoch, seeded by
  the seed and the epoch, dealt out between the ranks without overlap: together they draw what one
  GPU would). A `--teacher` runs on every GPU for its own batch.
- Only rank 0 scores, prints and writes the run folder; the other ranks wait at the next gradient
  while it scores. The weights are saved without DDP's `module.` prefix, so `--resume` carries a run
  on with one GPU or several, either way (it keeps the checkpoint's learning rate).
- Every head gets a gradient at every step, even from a batch with no known names, colours or
  corners (`tests/test_reader_ddp.py`), so DDP runs without `find_unused_parameters`.
- The printed losses are rank 0's own batches; the scores are the whole held-out and gold sets.

On a rented machine with 4 GPUs, the data rsynced as for the 5070 (`reader/train-on-gpu.sh`), e.g. a
ConvNeXt-Large teacher as t1-large-dinov3 was trained (batch 16 on one GPU, 150,000 steps), seeing as
many photos:

    torchrun --nproc_per_node=4 keyboard-from-photo/training/reader/train-reader.py --name t2-large \
      --backbone convnext_large_dinov3 --heads keyboard --input 512 --amp --resume \
      --batch 16 --lr 3e-4 --lr-scale sqrt --steps 37500 --every 1250 --workers 8 \
      --synth keyboard-from-photo/training/data/synth512v2 --extra keyboard-from-photo/training/data/meshes ...

`--workers` is per GPU too (4 x 8 data workers here: keep it under the machine's cores). torchrun
sets OMP_NUM_THREADS=1 for each process.

### On a Mac (Apple GPU, `--device mps`)

`--amp` is bfloat16 on CUDA and float16 with a GradScaler on an Apple GPU (a step whose gradients overflow is
skipped and the scale lowered; the scale is kept in the checkpoint, so `--resume` carries it on). On an M3, one
ConvNeXt-Large stage's training step took 146 ms in fp32, 100 ms in float16 and 116 ms in bfloat16, so float16 it
is. A whole run gains less at small batches: ConvNeXt-Small (untrained, the t2 heads, batch 2 at 512 px and key
batch 1 at 768 px, checkpointing, 2 workers) took 1.76 s/step in fp32 and 1.53 with `--amp` over 150 steps on the
M3 (1.15x), every loss within about 1 % of fp32's, so float16 trains as fp32 does. ConvNeXt's 7x7 depthwise convolutions are slow on Apple GPUs (as long as the block's MLP, with about 1/30 of its
arithmetic). A Mac with much memory (e.g. 128-256 GB) should leave out `--checkpointing`: the recompute only saves
memory.

**The Mac Studio (M5 Ultra, 64-core GPU, 256 GB), 2026-11-05.** t2's settings, 150 steps each from t1-large-dinov3
(s/step over steps 50-150, beside Darkbloom, which keeps that GPU about 30 % busy; scene batch 32 at 512 px, no
checkpointing, 12 workers):

| key batch (1024 px) | settings | s/step | GPU memory peak |
|---|---|---|---|
| 8 | float16 (GradScaler) | 2.45 | 58 GB |
| 8 | `--amp-dtype bfloat16` (the M5 has it natively; no scaler) | 2.03 | 70 GB |
| 8 | bfloat16, `--channels-last` | 3.12 | 57 GB |
| 8 | bfloat16, `--freeze-stages 2` | 1.59 | 43 GB |
| 16 | bfloat16 | 2.92 | 107 GB |
| 16 | bfloat16, torch 2.15.0 instead of 2.14.1 | 4.84 | 110 GB |
| 16 | bfloat16, `--compile` (recompiles between the 512 and 1024 px batches) | 4.28 | 88 GB |
| 16 | bfloat16, `--freeze-stages 2` | 2.27 | 84 GB |

So: bfloat16, key batch 16 (per key photo the cheapest), torch 2.14.1, no channels-last, no compile. Freezing the
stem and the first two stages (2.5 % of the weights, at the two highest resolutions; Detectron2's default freezes
as much) saves 22 %. A batch of 64 + 32 without checkpointing needs more than 256 GB, and two trainers at once
(each capped at 180 GB) took nearly all of it: on the Studio every run caps the GPU's memory
(`PYTORCH_MPS_HIGH_WATERMARK_RATIO`) and starts only when no other trainer runs. Since 2026-11-06 the owner's budget
beside Darkbloom's Sandbox jobs is about 107 GB (a GPU cap of 85-90 GB, about 8 loaders): t2 runs at cap 0.36 (86 GB),
4 loaders per batch and `--checkpointing`, which peaked at 83 GB for the whole run at 3.35 s/step (key batch 8 without
checkpointing: 68 GB, 2.02 s/step, but half the key photos per step).
The RTX 5070 (12 GB) runs t2 with checkpointing at batch 16 + key batch 4 at about 18 s/step: its memory is full
(11.9 GB) and Windows spills into system memory, so t2 is not for that card.

`reader/reader-studio.sh [t2]` runs it there (the Studio's layout: `~/Desktop/develop/jag-ar-en-tekanna`, this
repository pushed from the Air, and `~/Desktop/develop/keyboard-training`: uv, Python, the venv, data/ and logs/):
pushes the code, copies what is missing (the labelled real photos from the Pro, the rest from the SSD, which is on the
Studio since 2026-11-17), starts the run under caffeinate, watches it every 10 minutes
(a heartbeat and a copy on the SSD), resumes a run that ended with an error from its checkpoint (3 times at most),
and at the end fetches and scores it. As much training as the rented plan: 70,000 steps of 32 + 16 photos.
`MEM=large|medium|small|tiny` picks how much of the Studio a run takes against how fast it goes, the learning the same
(each update sees 32 + 16 photos; `train-reader.py --accum N` draws them in N parts and adds the gradients): large is
t8's fastest setting (about 117 GB, 2.04 s a step), medium (the default since t9 ran out of memory at large) halves the activations at the same 2.0 s a step, small quarters them, tiny also
recomputes them (1.45x slower). The sizes and their estimated caps are in the script's header.
When the Air will be off, `reader/studio-copy-on-pro.sh NAME` on the Pro keeps the copy on the SSD current in its place.
The SSD is the data's home; the Studio's data/ holds only what a run is working with. When a set leaves the recipe,
`reader/studio-data.sh park [keep patterns]` on the Studio removes the local copies no running process names, each
only after its SSD copy is checked file by file; the next launch brings back every set it names (KEYSETS, SCENES, EXTRA,
MASKS, REAL).
On the Studio `reader/studio-memory-guard.sh` runs beside the run (the runner starts it), so the run keeps going
while the Air sleeps: Darkbloom's sandbox VMs squeezed t2 into compressed memory on the night of 2026-11-05 (3.06 to
3.7 s/step until a restart). Under 10 GB available with over 40 GB compressed for 5 minutes, it stops the run at a
checkpoint (`logs/NAME.hold`) and starts it again from `logs/NAME.cmd` once 115 GB have been available for 15
minutes (20 at least); an hour 25 % slower than the best one gets a clean restart (at most every 3 hours); a run that
ended with an error is started again (3 times). It never touches Darkbloom. Its log: `logs/NAME.guard.log`.

### One model that knows it all (t2)

`train-reader.py --keys <pass-2 sets>` gives the reader the key finder's head on the same backbone (`model.py`
KeyHead) and trains both: in `--key-share` of the steps (alike on every rank) a key batch at `--key-input` px (1024:
keys need the pixels) teaches the key head and, from the same view, the first pass's heads (the set's masks,
corners, names and colours); the other steps are the usual scene batches at `--input`. `--from-run t1-large-dinov3`
starts from the big teacher, the key head fresh; `--checkpointing` keeps ConvNeXt-Large at 1024 px in memory; real
key boxes join with `--key-real`. Scored on both (the key head as `keys/score-finder.py` scores a finder, which
also takes such a run). `reader/compare-heads.py` sets it head by head against t1 and a separate finder.

On a rented box, `reader/reader-cloud.sh <vast id> [t2] [hours 5.5]` does all of it (it never rents; the id comes
from the owner's go): checks the box (GPUs, 120 GB free, upload speed), sends the code and the public gold from
this Mac and lets the MacBook Pro send t1's weights, the scene sets (synth512v2, synth512e, meshes, real-train) and
every key set under `keys-1024`, `keys-night-1024`, `keys-day-1024`, `keys-desk-1024` and `keys-ctl-1024` whose copy is
finished (its key-labels.jsonl written; `KEYSETS` overrides the folders), probes `--key-batch` 8/6/4 on one GPU,
runs 150 steps under torchrun on every GPU (again with NCCL_P2P_DISABLE=1 if that fails), sets the steps from that
speed (`STEPS` overrides), trains, copies the run to the SSD every 10 minutes, and at the end fetches it, deletes
the box, scores gold and the references and runs compare-heads.py against t1 and f1. `DRY=1` checks the sets on
the Pro and prints the sizes without touching a box.

### The synthetic photos' look (v2, 2026-10-31)

Synthetic photos are drawn as a phone takes them (`synth/scene.js`, `phone-camera.js`,
`surfaces.js`). The look before (v1) is kept in `scene-v1.js` and drawn with `--look v1`. Every
choice is seeded by the board's seed and view number, in three streams (scene, camera, effects),
and written to `scenes.jsonl` (`camera`, `ground`, `cable`, `surface`, `effects`), so a photo redraws
the same. What each part does, in the order the light goes through it:

- **Framing and photo shape:** either a phone's whole photo (4:3, 16:9, either way up) or, as most
  gold photos are, a crop round the board: the board spans ~92 % of the width and the photo's shape
  follows the board's (up to 3.4:1). The board is placed off centre by shifting the lens (a crop,
  not a turn). The photo is letterboxed into the square with the reader's grey (128), as the reader
  pads every real photo; the mask is black and the corners are shares of the square there.
- **Views:** mostly overhead and straight on, as gold is (yaw within ±3° for half the boards), plus
  angled, low (16–31°) and side-on (6–16°, a tenth) views so cap profiles show.
- **Ground:** a table texture, a plain surface (white paper, grey desk, dark mat, beige, a coloured
  sheet, with a fine cloth or paper relief), or a background photo; a cable from the board's back
  across the desk for about half the boards (left out of the mask, as gold's masks leave it out);
  desk things never stand through the board (a hand-sized lump may lie on it).
- **Contact shadows:** a soft dark patch under the board where room light cannot reach, and
  screen-space ambient occlusion from the depth buffer (keys into the case, the case onto the desk).
- **Surfaces:** caps are PBT (rough, fine grain) or ABS (smooth, shinier); cases are textured or
  matte plastic, glossy plastic or aluminium (bead-blasted, or brushed streaks). Only roughness,
  metalness and relief change: every colour stays the builder's, so the colour labels hold.
- **Lens:** drawn at twice the size and averaged down (as a phone's large photo is shrunk for the
  reader); radial distortion (a corrected main lens, or an ultrawide's barrel), applied to photo,
  mask and corners alike (the corners through the warp's inverse); lateral colour fringes;
  vignetting; depth of field from the depth buffer (mostly slight, sometimes a portrait mode's).
- **Hand:** slight motion blur (0.5–2.5 px) in about a third of the photos.
- **Sensor:** shot and read noise growing with ISO, luma per pixel and chroma in blotches, after
  the phone's denoising.
- **Processing:** auto exposure (centre-weighted, to mid grey, with the scene's or the user's
  bias), auto white balance (most of the room's colour cast removed), the ACES curve, the phone's
  contrast and a slightly lower saturation, unsharp-mask sharpening, JPEG at 60–97 %.

`realism.py` measures a folder against gold without training anything: framing, brightness,
contrast, saturation, warmth, sharpness and noise, and the domain gap on neutral ImageNet features
(the Fréchet distance, and the ROC AUC of a classifier telling synthetic from gold).

This folder also gathers openly licensed 3D models of keycaps, keyboard cases and whole keyboards,
and materials to render them with. They serve three purposes:

1. **Keycap geometry**: profiles and rows `description/keycap-profiles.json` has no numbers for,
   and ISO Enter caps, as references for the builder and for printable Nordic keycaps
   (`docs/sweclockers-study.md`, last section).
2. **Synthetic training data**: cases and whole keyboards rendered in headless Chrome with exact
   masks, as `mug-from-photo/training/synth/` does for mugs.
3. **Looks**: realistic materials and lighting (Poly Haven, CC0) for those renders.

## Layout

```
training/
├── README.md          this map
├── synth/             the synthetic photos
│   ├── describe.py    seeded keyboard/1 descriptions (layout, language, colourway, case, profile, build, wear)
│   │                  built to static GLBs (case, switches, caps) with the reader's labels and the case top's corners;
│   │                  --variety keys: the second pass's boards, with every key's labels and cap top; from
│   │                  seed 342000, 5 % Apple boards (Magic Keyboard, MacBook) in Apple's look; from seed 380000, 8 %
│   │                  classic 101/102-key boards (no Windows keys); every earlier seed draws as it was drawn
│   ├── legend_layouts.py how a board prints its legends (centred, top left, Apple, plain): a layout per key
│   ├── catalog_layouts.py the owner's catalogue's QMK layouts (description/layouts/catalog-layouts.json) as boards:
│   │                  a share of the unnamed boards when asked (describe.py --catalog-share, default 0), labelled
│   │                  with their standard, their size where two witnesses agree, a layout name only where gold has one
│   ├── check-catalog-layouts.py  every catalogue layout drawn once through describe() and the builder; drawn sizes
│   │                  against the catalogue's measured ones; --sheet N describes boards for a contact sheet
│   ├── catalog-layouts-sheet.py  those boards, once make-synth.mjs drew them, tiled with names and forms
│   ├── personalise.py what people put on their own boards (pass 2, from seed 220000): custom legends in other
│   │                  typefaces, icons, stickers on caps and case, other sets' caps, artisans
│   ├── finder_variety.py  for the key finder (pass 2, from seed 600000): a cap theme over many keys (custom prints,
│   │                  icons, blank, rainbow, artisans, stickers, heavy wear), stepped Caps, split space bars, knobs;
│   │                  its boards say `finder`, and scene.js then also draws whole phone photos with the board small,
│   │                  things lying on the keys and glossy caps under a hard light
│   ├── printed_icons.py  from seed 606000: icons where real boards print them (Windows and Menu keys, a laptop's
│   │                  F-row, multimedia keys) and retro pictures on a few caps, from the fonts' icons (icons.json)
│   ├── spelling_styles.py  from seed 1300000: how a key reader's board spells its keys (word case, ⇧ ↵ ⇥ ⇪ alone or
│   │                  with the word, Apple's words, nav keys, arrows, a media F-row), weighted as gold's references
│   ├── laptop_decks.py  from seed 1400000: laptop decks (palm rest, trackpad, grilles; MacBooks and others) and home
│   │                  computers (Apple II, IIc, III, C64, BBC Micro) as whole cases, leaned on in 1,400,000-1,499,999
│   ├── case_controls.py  from seed 716000: knobs, dials, rollers, scroll wheels and buttons on 55 % of boards' cases
│   │                  (top-right, a strip above the right end, top-left, a left column); describe.py control_labels
│   │                  writes their tops to the board file's `controls`, scene.js their visibility to the rows' `controls`
│   ├── language_stickers.py  from seed 620000: language stickers on 22 % of boards' letter keys (Cyrillic,
│   │                  Greek, Swedish, Norwegian, German), small in a corner on clear film or paper, or whole-cap
│   ├── layout_mix.py  from seed 620000: 45 % of unnamed boards on a layout drawn evenly by kind (60 %, 65 %, 75 %,
│   │                  TKL, full-size, split, ortholinear, Apple); those boards say `finder: 2`, and scene.js then
│   │                  also draws sun through blinds, coloured light, dim rooms, a flash on glossy caps, hands on the
│   │                  keys, close-ups, far and low shots (`scene2` in the photo's facts)
│   │                  (from seed 660000 `finder: 3`: lamp, RGB backlight, monitor, night, window light; scene.js)
│   │                  From seed 917000 (the path-traced set) 80 % of unnamed boards are odd shapes instead (split,
│   │                  bowls, Alice, numpads/macropads, 40 %, grids, Apple) and half the boards are named, not 70 %
│   │                  (from seed 681000 `finder: 4`: a real desk, no pasted photos, capsule hands or balls)
│   ├── render.html    the page headless Chrome draws in, with scene.js (look v2) or scene-v1.js (the look before)
│   ├── scene.js       desk or background photo, room light, a hard light and its shadow, contact shadows, things on
│   │                  the desk, a phone's framing and photo shapes; the exact mask; corners projected (look v2);
│   │                  purpose "keys": framed for reading keys, every key's top projected, an ID pass for what hides it
│   ├── phone-camera.js  what the phone does after the scene: lens, hand, sensor, auto exposure and white balance,
│   │                  tone curve, sharpening, the reader's letterbox; the same lens warps mask and corners
│   ├── surfaces.js    keycap plastic (PBT grain, ABS shine), textured or glossy plastic and aluminium cases; colours kept
│   ├── scene-v1.js    the scene up to 2026-10-31 (look v1), unchanged: old photos redraw the same, the A/B baseline
│   ├── make-synth.mjs drives Chrome over the built boards: photos/, masks/, scenes.jsonl (--look, --out, --boards;
│   │                  --purpose keys: 2048 px, two views, every key's cap top in the photo and how much shows)
│   ├── review-sheet.py  photos side by side per folder (e.g. both looks of the same boards), mask outline and corners
│   ├── straighten.py  the second pass's straightening: the case top's corners -> a rectangle of its proportions
│   │                  (with room for cap tops standing above it), key tops moved with it, corners misplaced as
│   │                  the first pass misplaces them (measured on gold)
│   ├── key-sheet.py   the second pass's photos straightened (true and misplaced corners) with every key's box
│   ├── personal-sheet.py  the personalised keys of a pass-2 set as the key reader cuts them, with their labels
│   ├── realism.py     a folder of synthetic photos measured against gold: framing, look, and the domain gap
│   │                  (Fréchet distance and a classifier's AUC on neutral ImageNet features)
│   ├── review/        the look v2 review sheets (the same boards in v1 and v2; v2 with mask and corners),
│   │                  realism.json, the measurements of both looks against gold, and keys-straightened.jpg
│   │                  (the second pass's first photos, straightened, every key's box); catalog-layouts.json (that
│   │                  check's numbers and failures) and catalog-layouts-sheet.jpg; personal-keys.jpg
│   │                  (personalise.py's first 24 boards' own keys, with their labels)
│   ├── make-many.sh   describe + draw in chunks, so the GLBs never pile up (PURPOSE=keys: the second pass's)
│   ├── make-many-pro.sh  make-many.sh on the MacBook Pro, in a fresh copy, after its masking
│   ├── make-many-studio.sh  make-many.sh on the Mac Studio (beside a t-run and Darkbloom, nice 10), in a fresh copy
│   │                  under keyboard-training/render/ (its node: the Pro's binary in keyboard-training/tools/);
│   │                  about 8 photos a second at 768 px
│   ├── make-many-copy.sh make-many.sh on this Mac into a fresh copy (another size, its own seeds)
│   ├── make-many-linux.sh  pass-2 sets on a Linux box with no display GPU (the 5070's WSL: Chrome on SwiftShader),
│   │                  several parts at once, each into data/<name>-<part>/
│   ├── keys-night.sh  sets one after another, unattended, on the machine itself: hung chunks stopped and skipped,
│   │                  a .done per set, a stop file (keys-night.stop) and a free-space floor
│   ├── keys-night-start.sh  keys-night.sh on the Pro or the 5070 from this checkout (a fresh copy), waited for
│   ├── relabel.py     new labels for photos already drawn, after a labelling fix in describe.py (same boards, checked)
│   ├── mesh-boards.py the branded Sketchfab models judged good, as boards for make-synth.mjs --meshes (mask and,
│   │                  where known, size only: which side is a mesh's back is not known)
│   ├── cycles/        the path-traced share (look "cycles", docs/path-traced-photos.md): the same boards and scenes
│   │   ├── draw.py    scene.js's seeded draws in Python (same streams, same order) and its camera's projection
│   │   ├── render.py  Blender Cycles: each board's GLB in its drawn scene; linear passes for develop.py
│   │   ├── develop.py the phone (phone-camera.js in torch) over Cycles' light; photo, mask, scenes.jsonl, key tops
│   │   ├── make-cycles.sh  continuous, in self-contained chunks of boards (each a keys-* set), resumable, backed up
│   │   ├── keep-cycles.sh  the 5070's cron keeper: starts make-cycles.sh again over 900000–999999 if it stopped
│   │   └── send-cycles.sh  run on the Pro: merges finished chunks into one key set, writes key labels, sends it to the Studio
│   └── vendor/three@0.169.0/  three.js (MIT) and the loaders render.html uses
├── real/              real photos for training (the owner's lists in sources/: 7,710 openly licensed, then 863 more)
│   ├── photo_lists.py the owner's lists and ours read as one (the later lists' repeats left out); fetch and check use it
│   ├── box-check.py   is each key's box on its key? SigLIP so400m against descriptions of a whole key and of a missed box
│   │                  (test: confirmed boxes against the same boxes moved half a key; run: every box in judged.jsonl)
│   ├── box-check-sam3.py  the same question from SAM 3's keycap outlines (MLX, on the Pro): AUC 0.913 on the
│   │                  40-photo test (SigLIP 0.84); the full run was started on 2026-11-02 and stopped, not finished
│   ├── find-dataset-photos.py  keyboard photos in public datasets (COCO, LVIS, Open Images, Openverse) with their
│   │                  keyboard boxes, written by Codex: the list sources/keyboard-photos-datasets-2026-11-02.csv
│   ├── fetch-real.py  downloads them politely onto the SSD (data/real), leaving out gold photos; retries failures
│   ├── fetch-odd-shapes.py  photos of the popular boards that are not a rectangle (sources/odd-shape-boards-*.csv:
│   │                  split, bowls, Alice, curved) from Shopify shops, Commons and Openverse, on the SSD
│   │                  (odd-shape-photo-search/); judged in their own folder (KB_REAL=real-photos-odd for judge-kind.py
│   │                  and check-real.py), so real/train is not rewritten
│   ├── import-owner-photos.py  the owner's own photo collection (7,031 photos with community tags, no pages or
│   │                  licences: private training only) made into a real-photo folder as fetch-real.py saves photos,
│   │                  repeats of the main set left out; judged in its own folder (real-photos-owner), then
│   ├── merge-real-folder.py  merges a folder judged on its own into the main real photos (photos, masks, the judges'
│   │                  rows, train/), so the labeller takes its photos without real/train being judged again;
│   │                  --review-all sends all its doubtful and bad photos to review-only/ (the odd shapes)
│   │                  --rejudged puts a judged-again copy's new good and doubtful photos in review-only/
│   ├── make-real-set.py  the one real set the trainer reads (REAL=<folder>): the reviewed set first (exact masks,
│   │                  confirmed values), then every photo the two mask judges passed in judged folders (check-real.py's
│   │                  train/), minus what the reviews dropped and repeats across folders; hard links, report.json
│   ├── gold-leak.py   is any training photo a gold picture (gold grows, so a photo judged before it joined gold got
│   │                  through)? hash, then pixel correlation; run on the Air over every set before training;
│   │                  --ids-out for make-reviewed-set.py --leave-out
│   ├── fetch-reference.py  the catalogue's 14,279 pictures onto the SSD (data/reference), fetched once: shop
│   │                  and forum pictures, trained on but kept private (the owner, 2026-11-01): never committed,
│   │                  shown on a page or used as test photos; fetch-real.py copies them into data/real from here
│   ├── mask-real.py   the gold set's teacher (BiRefNet-lite, PyTorch on MPS) and clean-up; --part i/n to share
│   │                  the work between the two Macs
│   ├── mask-both.sh   runs it on this Mac and the MacBook Pro at once, syncing photos out and masks back
│   ├── mask-second.py a second mask teacher (BEN2, from eval/teachers/) over them, on CUDA or MPS: masks-<name>/
│   ├── judge-kind.py  whether each photo shows one computer keyboard (SigLIP, zero-shot): data/real/kind.jsonl
│   ├── catalog-labels.py  conservative class labels from catalogue facts, with provenance for each head
│   ├── catalog-labels-run.md  its first run: labels per head, the check against the 3D references, the rules
│   ├── check-real.py  which masks are clean (share, pieces, solidity, frame edges, the teacher's certainty, and
│                      --second: the two teachers agree; the kind judge says keyboard), gold look-alikes left
│                      out; writes the training set data/real/train. --write-private-hashes / --private-hashes:
│                      the private gold photos' hashes made on the Air, so it can run where those photos never go
│   ├── hold-out-real.py  a reviewed real set split into a training set and a real hold-out (the public photos a
│   │                  later set added; train-reader.py --real-held scores it at every score), ja-JP on ANSI made en-US
│   ├── read-step1.py  step 1 by several readers at once (t1-large-dinov3 and r6-m11), on the RTX 5070
│   ├── pseudo-labels.py  real photos labelled by several witnesses (labelling/): the rest of the chain from
│   │                  read-step1.py's readings (eval/end-to-end/chain.py), every field and legend with its
│   │                  sources and a status; only what is confirmed becomes a label: reader/, keys/ and aligner/
│   │                  sets for the trainers' --share, a review list where the witnesses disagree, and every
│   │                  settled value kept for good (labels-settled.jsonl, complete.jsonl)
│   └── labelling/     how a field or a legend is settled (own README): fields.py, legends.py, the independent
│                      legend readers' benchmark (bench-readers.py), the changed caps' catch rate (catch-rate.py)
│                      and the top rung, Claude reading the hard keys (claude-reads.py)
├── reader/            the reader
│   ├── vocab.json     the names it reads, one list per head (append only: a trained model depends on the order),
│   │                  each layout's form size and standard, the build's mechanism: shared with the page and the builder
│   ├── vocab.py       reads vocab.json; --append adds new layouts, products and study boards at the end
│   ├── model.py       MobileNetV3 encoder, a decoder for the mask and corner heat maps, heads for names and colours;
│   │                  with keys=True the key finder's head too (KeyHead: every key's cap top, colours, sticker)
│   ├── compare-heads.py  the one model against the separate ones, head by head (gold, reference boards' keys)
│   ├── score-seen.py     a run scored per head on photos of a set it trained on (beside gold: memorising or under-trained)
│   ├── train-reader.py  training on the synthetic photos, scored on held-out boards and the gold masks
│   │                  (--accum N: each step's batches in N parts, the same learning in less memory;
│   │                  --ln-bf16: the ConvNeXt blocks' LayerNorm in bf16, 8 % faster blocks on the Studio;
│   │                  --shared-rows (on): the rows in one mapped file for every data worker, row_store.py;
│   │                  --teacher <run>: also learn to match a bigger run's answers, distillation;
│   │                  --share <extra folder>=<fraction>: draw that set a fixed share, so the real photos
│   │                  aren't drowned out when big render sets join; under torchrun, one process per GPU
│   │                  with DistributedDataParallel: see "Training on several GPUs" below)
│   ├── row_store.py   rows every data worker reads from one mapped file, not a copy each (spawned workers)
│   ├── fit-probe.py   which backbone and batch fit a GPU for training (the ConvNeXt teachers: never shipped)
│   ├── soup.py        several runs from one start averaged into a new run (a weight soup), scored like any run
│   ├── train-on-gpu.sh  train-reader.py on the RTX 5070; the run comes back and is checked end to end on the
│   │                  reference boards (eval/end-to-end/check-run.sh, E2E=0 skips it)
│   ├── reader-cloud.sh  the one model (t2) on a rented multi-GPU vast.ai box: send, probe, torchrun test, train,
│   │                  copy back, fetch, delete the box, score ("One model that knows it all" above)
│   ├── reader-cloud-continue.sh  t2 carried on from the Studio's checkpoint on a rented box, one box at a time:
│   │                  `trial` (a slice of the data, ~400 real steps, kept or deleted), `full` (the rest, to the end);
│   │                  the Studio's plan split over the GPUs, checkpoints every 100/500 steps, copied to the SSD and
│   │                  the Studio
│   ├── reader-studio.sh  the one model (t2) on the owner's Mac Studio: push, data from the Pro, a capped run
│   │                  beside Darkbloom, heartbeat, copy to the SSD, resume, fetch, score ("On a Mac" above)
│   ├── studio-memory-guard.sh  on the Studio beside the run: stops it when memory is squeezed, starts it
│   │                  again when there is room, restarts it when slow, resumes it after an error
│   ├── studio-copy-on-pro.sh  on the Pro while the Air is off: copies the Studio run to the SSD every 10 min
│   ├── studio-data.sh  on the Studio: parks the data sets no running process uses on the SSD (each checked by
│   │                  checksum first; `list` says what it would do); a launch brings a run's sets back from the SSD
│   │                  and once more at its end (no starting or stopping; the Air watcher scores it later)
│   ├── read-photo.py  a photo -> reading -> keyboard/1 description (the builder's describe()) -> model.glb
│   ├── export-js.py   a run -> app/models/reader/ (the page reads in the browser) and the JS tests' fixtures
│   └── serve-reading.py  the same over HTTP on this machine (localhost:4822); the page no longer uses it, it reads
│                      in the browser; launch.json "seetangent-reading"
├── speed/             training speed trials on Apple GPUs (block-bench.py: torch vs MLX, a ConvNeXt block's parts);
│                      findings and plan in ../docs/studio-speed.md
├── keys/              the key reader (pass 2): each key's crop from the straightened board -> its legends, state,
│                      marks and colours; and the key finder: every key's cap top found in the whole photo, with
│                      no layout from the library (own README)
├── runs/<name>/       a training run: metrics.json, model.pt (best), model-last.pt, readings/, end-to-end.json
│                      (the whole chain's score with this run in it, eval/end-to-end). The Air's untracked weights
│                      of older runs (all but t3) moved on 2026-11-10 to the SSD (then on the Pro) at
│                      /Volumes/SSD/jag-ar-en-tekanna-runs-archive/ under the same paths, checked by sha-256;
│                      the Studio runs are also in /Volumes/SSD/seetangent/runs-keyboard/. The SSD is on the Mac
│                      Studio since 2026-11-17 (the MacBook Pro before)
├── sources/
│   ├── real-photos.csv  the owner's list of real keyboard photos (2026-10-30), kept as given: link, licence,
│   │                  author, source, brand, kind, confidence; every licence used (ND too: the owner's call)
│   ├── keyboard-photos-2026-11-01.csv  the owner's photo list of 2026-11-01, kept as given: the same 7,710 and
│   │                  726 more from Open Images (Flickr, CC BY)
│   ├── keyboard-catalog-2026-11-01.csv  the owner's catalogue of 20,067 keyboard models and keycap sets (specs,
│   │                  sizes, layouts sold, a QMK folder for 3,402, one picture each: 225 free, the rest reference only)
│   ├── keyboard-dataset-2026-11-01.md  the README that came with those two
│   ├── keyboard-photos-datasets-2026-11-02.csv  our list from public datasets (find-dataset-photos.py), with each
│   │                  keyboard's box; photos where it covers under 4 % are not fetched. 5,717 photos: COCO 2,208,
│   │                  LVIS 643, Open Images (train, validation, test) 2,866; 3,805 at 4 % or more
│   ├── shop-photos-2026-11-02.csv  the shops' product pictures of catalogue models (retail.py), saved on the SSD;
│   │                  private like the catalogue's (only the links are here)
│   ├── catalogue-photo-finds-2026-11-02.csv  more pictures of catalogue models (Commons, product pages); links only
│   ├── owner-keyboard-dataset-2026-11-10.csv  the owner's collection (import-owner-photos.py): each photo's id, file
│   │                  name, the collection's own tags (hints, often wrong) and title; no photos, no licence (private)
│   ├── odd-shape-boards-2026-11-06.csv  the 35 popular non-rectangular boards fetch-odd-shapes.py searches for: kind,
│   │                  a shop-title pattern and search words
│   ├── odd-shape-photos-2026-11-06.csv  the 455 photos fetch-odd-shapes.py found (id, source, links, licence, author,
│   │                  board, kind, file, fetch status; shop pictures private, links only)
│   ├── backgrounds.json, scenery.json  the background photos, table surfaces and room panoramas behind the synthetic
│   │                  boards (copied from mug-from-photo's sets, each with its source, licence and credit)
│   ├── models3d.json  every downloaded 3D model and material: source, page, credit, licence, what it is
│   │                  (profile and rows, ISO Enter, layout), files with sizes and sha256, purposes;
│   │                  plus the models looked at and rejected, with the reason
│   ├── branded-models.md  the owner's list of 160 branded keyboards on Sketchfab (brand, model, licence, author)
│   └── sketchfab-keyboards.json  that list looked up: each model's uid, page, author, licence, Objaverse 1.0 path,
│                      file, size, sha256, faces, the Commons photo's licence, status (fetched, not in Objaverse,
│                      skipped and why) and what the model is like (whole board? keys separate? legends? scale,
│                      up axis). The GLBs are NOT in data/: they live on the SSD (on the Studio), in
│                      /Volumes/SSD/seetangent/models3d/sketchfab/ (fetched from Objaverse 1.0 on Hugging Face)
└── data/              git-ignored: the downloaded files themselves, never committed. Their home is the SSD,
                       /Volumes/SSD/seetangent (its README.md maps it; on the Mac Studio since 2026-11-17): every set has a copy there, so nothing is
                       downloaded or rendered twice; this folder links there or holds working copies
    ├── synth/         boards/ (descriptions and labels), glb/ (until drawn), photos/, masks/, scenes.jsonl
    ├── keys/          the same for the second pass (a link to the SSD): boards/ with per-key labels, glb/, photos/,
    │                  masks/, scenes.jsonl with every key's cap top (or a batch's own folder, --out: test-60/)
    ├── keys-a/, keys-b/, keys-c/  pass 2's sets A, B and C (links to the SSD), each as keys/ is (C from seed 212750
    │                  with legend_layouts.py); set G (keys-g, seeds 600000+) carries the key finder's cap themes
    │                  and odd shapes (synth/finder_variety.py)
    ├── meshes/        boards.json, photos/, masks/, scenes.jsonl: the branded models drawn (files/ links to them)
    ├── real/          a link to the labelled real photos (on the Pro: ~/seetangent/real-photos, their working copy
    │                  since 2026-11-17; a copy is on the SSD): photos/, teacher/, masks/, fetched.jsonl,
    │                  checks.jsonl, train/ (the good ones, letterboxed, with scenes.jsonl for --extra)
    ├── reference/     a link to ~/seetangent/reference on the Pro: the catalogue's pictures (photos/<id>.jpg,
    │                  fetched.jsonl), reference only
    ├── scenery/       backgrounds/, tables/, rooms/ (see sources/)
    └── models3d/
        ├── github/<model-id>/     files kept at their path in the source repository (pinned commit)
        └── polyhaven/<slug>/      glTF models, 2k texture maps and 2k HDRIs from api.polyhaven.com
```

`data/` is git-ignored (see the repository's `.gitignore`). Everything in it can be fetched again
from the commit and URLs recorded in `sources/models3d.json`, and checked against the sha256 there.

## Rules for adding a model

- The licence shown at the source is recorded per model. Accepted: CC0, public domain, CC BY,
  CC BY-SA, CC BY-NC, CC BY-NC-SA, GPL/LGPL/MIT, and other open licences that allow derivatives
  (Apache-2.0, CERN-OHL-P/-S, TAPR OHL; the reciprocal ones honoured like CC BY-SA). Source-available
  licences that forbid sharing modified files need the owner's word: Keychron's hardware repository is
  allowed for training only (owner, 2026-10-29), marked `trainingOnly` in the manifest; its files and
  anything made from them are never committed or shared.
  No-derivatives (ND) licences, Printables' Standard Digital File License, unlicensed repositories
  and re-uploads of someone else's work go in `rejected` with the reason.
- Credit every author as the licence asks, on the app's page and on GitHub.
- Be polite to the sites: official APIs first, one request per second, robots.txt and terms honoured.
  Printables (bot check) and Thingiverse (terms forbid automated requests) are not fetched by tools.
