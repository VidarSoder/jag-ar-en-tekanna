# A path-traced share of the synthetic photos

Planned 2026-10-31; built and trialled 2026-11-02 (see "Built" and "The trial" at the end). The
plan below is kept as it was written.

## Why

The synthetic photos are drawn by three.js (`training/synth/scene.js`, look v2): image-based room
light, one shadow-mapped sun, screen-space contact shadows, and a phone camera laid on afterwards.
What rasterising cannot give: light bouncing between caps and onto the case (a light board glows
into its own gaps; a dark one does not), soft shadows from the whole room rather than one light,
the plastic's subsurface glow (thin light caps, shine-through legends), real glossy reflections of
the room in a glossy case or ABS caps, and caustics from metal. These matter most for the second
pass's 1536 px crops (`docs/second-pass.md`), where a cap is 70 px across. A share of photos drawn
by a path tracer (Blender Cycles, headless) teaches the reader that light, while three.js keeps the
volume.

## How

- **Same boards, same labels:** `describe.py` already writes each board's GLB and labels. Blender
  imports the GLB (`bpy.ops.import_scene.gltf`), so the builder stays the only builder.
- **Same scene choices:** a Python port of scene.js's seeded draws (room panorama and rotation,
  table texture or background photo, sun, things, camera, aspect, framing) writing the same
  `scenes.jsonl` fields, with `look: "cycles"`. The phone camera (`phone-camera.js`) is applied to
  Cycles' linear EXR output by the same passes (run in headless Chrome over the EXR, or ported to
  numpy), so both renderers share one camera model.
- **Materials:** the GLB's metallic-roughness materials map to the Principled BSDF as they are;
  caps get subsurface weight 0.05–0.2 (thin plastic) and the grain from `surfaces.js` as a bump
  texture; the case's glossy finish a coat layer.
- **Mask:** a second render of the same frame with the keyboard as an emission holdout (1 sample,
  under a second), or Cycles' cryptomatte. Corners as now, projected through the camera.
- **Settings:** 512 px (1536 for second-pass crops), 64–128 samples, OptiX denoiser, light paths
  capped at 6 bounces (glossy 4, transmission 4), adaptive sampling on.

## Cost estimate

Per photo, a keyboard of ~150–300 k triangles at 512 px, 128 samples, denoised:

| machine | per photo (render + share of the board's import) | 10,000 photos |
|---|---|---|
| RTX 5070 (seekopp-gpu, OptiX) | ~1.5–2.5 s | ~4–7 hours |
| MacBook Pro (Metal) | ~10–20 s | ~30–55 hours: not worth it |
| rented RTX 4090 (vast.ai, ~$0.30–0.45/h) | ~1–1.5 s | ~3–4 hours, ~$1.5–2 plus inbound data |

These are estimates from Cycles' published benchmark scores for these GPUs and a scene of this
size, not measurements: the first step is a timed trial of 20 boards. Three views per board share
one import, so the import (1–2 s) costs a third per photo. The 1536 px second-pass crops cost about
9 times as much per photo, so they should be a small share (a few thousand).

Disk: ~60 KB per 512 px JPEG and mask, so 10,000 photos are ~0.6 GB; GLBs are built where they are
drawn (describe.py from their seeds), so nothing large travels.

## Order

1. A timed trial on the 5070 when the keyboard session frees it: 20 boards × 3 views, the review
   sheet beside look v2 (`training/synth/review-sheet.py`), and `training/synth/realism.py` on both.
2. If it closes the gap to gold further than look v2 (Fréchet distance and AUC), render ~10,000
   (about a fifth of a training set) overnight, and fine-tune on look v2 plus the Cycles share
   against look v2 alone, scored on gold as the A/B check for v2 was.

## Built (2026-11-02)

`training/synth/cycles/`, aimed at the key finder (`purpose: "keys"`), look `"cycles"`:

- `draw.py`: scene.js's seeded draws in Python: the same three streams (scene, camera, effects) from the
  same seeds, in the same order, and three.js's camera (lookAt, roll, the shifted lens). What three.js
  fakes and Cycles draws for real is still drawn, so the streams stay in step, then left unused: the
  contact patch, the screen-space contact shadows, the shadow map's blur (it becomes the sun's angular size,
  1.4° per texel of blur). Cycles' own choices (caps' subsurface glow 0.05–0.2 over 0.5–2 mm, a glossy
  case's coat) come from a fourth stream.
- `render.py` (Blender 5.2, `blender -b -P`): imports describe.py's GLB once per board, then per view the
  room (lighting at its intensity; the camera sees the room, a plain colour, or nothing for a background
  photo), the desk (table texture, plain sheet with relief, or a shadow catcher), the cable, the sun, the
  things; caps and case get the drawn roughness, metalness, a fine object-space bump (grain, bead blast,
  brushed streaks), subsurface glow and coat. 128 samples, adaptive (0.02), OpenImageDenoise, 6 bounces
  (glossy and transmission 4), no caustics. Writes the linear passes (RGB, alpha, depth, object index: 1
  the board, 2 what can stand in front of it, the shadow catcher) to `work/`, and checks Blender's camera
  against the plan's projection (`render.cameraCheckPx`: under 0.5 px on every trial photo).
- `develop.py` (torch, GPU when there is one): phone-camera.js's passes over the linear light: lens warp
  and lateral colour, depth of field from Cycles' depth, motion blur, vignetting, auto exposure and white
  balance, shot, read and chroma noise, ACES, contrast, saturation, sharpening, the reader's letterbox, the
  JPEG quality. A background photo goes in behind with the shadow catcher. Mask and labels as make-synth
  writes them: the case top's corners; every key's cap top (`keys[].top`), `seen` from an ID pass done in
  numpy (cap tops with a depth test among themselves, hidden where Cycles saw a mug, cable or hand first),
  `px`; `frame`, `matrices`. Each row also has `render` (device, samples, Blender, times per step).
- `make-cycles.sh`: continuous, in chunks of boards (`c<first seed>/`: photos/, masks/, scenes.jsonl,
  boards/, as the keys-* sets, so `train-finder.py --keys` reads a chunk, true cap colours and stickers
  included, as they come from boards/). A chunk is finished by a `done` file; a restart skips finished
  chunks and carries on in a half-drawn one; a chunk that hangs past `CHUNK_HOURS` is stopped, tried once
  more, then marked `skipped`; with `BACKUP=<host:path>` each finished chunk is rsynced there (no --delete).
- `check-port.py`: the same boards drawn by both renderers must agree in every scene choice and label.

## The trial (2026-11-02)

50 boards (seeds 900000–900049, describe.py --variety keys), two views each, 1024 px, in
`training/data/cycles-trial/` (v2/: look v2 by make-synth.mjs; cycles/: this renderer). Sheets:
`training/synth/review/look-v2-cycles.jpg` (the same scenes in both looks), `cycles-keys.jpg` (key-sheet.py
on Cycles photos).

**The port is exact.** check-port.py on the photos drawn so far (26): no scene choice differs from look v2's
(desk, cable, things, every camera number, surfaces, every phone effect), the case corners and every key's
cap top land within 0.00 px of look v2's, and `seen` differs by 0.0013 on average (no key by more than 0.1).
Blender's camera agrees with the plan's projection within 0.5 px. So the key boxes are look v2's boxes, and
cycles-keys.jpg shows them on their caps.

**The look.** Side by side, Cycles gives what rasterising cannot: light bouncing between caps and into the
gaps, darker gaps between keys, the room's soft shadows under the board and the things, a little glow in
light caps. The difference is visible but not large at 1024 px: the scenes, colours and phone are the same.
Not yet measured with realism.py against gold.

**Speed: not measured yet on the 5070.** The 5070 (seekopp-gpu) stopped answering SSH at 22:00 the same
evening, before the trial could run there. Blender 5.2.2 is installed there (`~/seetangent-gpu/tools/blender.sh`,
user space: libSM/libICE unpacked from Ubuntu's debs into tools/blender-libs/). OptiX does not work under
WSL there (the driver ships only a loader stub; NVIDIA's Linux libnvoptix fails to create a context), so
Cycles runs on CUDA with OpenImageDenoise on the GPU; an empty 512 px scene at 64 samples took 0.5 s. The
trial's Cycles side was drawn on the MacBook Air (Metal) instead: 4–16 s per 1024 px photo when it ran
undisturbed (median 13.6 s), but the Air stalled during the run (photos from 200 to 1,000 s, and the CPU-only
phone step once 424 s), so its times say nothing. Import is 0.1 s per board; develop.py about 1 s on the
Air's CPU.

## Next

1. When the 5070 answers: copy the part there (tracked files and scenery, as make-many-pro.sh does), draw
   the 50 trial boards with `--device CUDA` and record render times beside the key renders (CPU-bound,
   GPU ~13 %); if a clean number is needed, stop the key renders for at most 10 minutes (kill -STOP, then
   -CONT, check every part resumed).
2. Then start the continuous run, detached on the 5070 (setsid nohup), through timelog, backing up to the Pro:

       setsid nohup time-tracking/bin/timelog run --activity "keyboard-from-photo: Cycles key photos" -- \
         env PY="env PYTHONPATH=$HOME/seetangent-gpu/pylib $HOME/seemugg-gpu/venv/bin/python" \
         BLENDER=$HOME/seetangent-gpu/tools/blender.sh PATH=$HOME/seetangent-gpu/tools/node-v22.10.0-linux-x64/bin:$PATH \
         BACKUP=vidarsoderquist@vidars-macbook-pro:/Volumes/SSD/seetangent/training-data/keys-cycles \
         keyboard-from-photo/training/synth/cycles/make-cycles.sh $HOME/seetangent-gpu/keys-cycles/sets 900000 1000 100 \
         > $HOME/seetangent-gpu/keys-cycles/make.log 2>&1 < /dev/null &

   Seeds from 900000 (asked the key-finder session to confirm the range is free). Blender's process name
   contains "blender", so r7's watcher waits for it.
3. realism.py on both looks against gold; the A/B fine-tune of the key finder with and without the share.

Recommendation until the 5070's numbers are in: a Cycles share of about a fifth of the key-finder's fake
photos, at 1024 px (the finder's input, train-finder.py --input 1024; 2048 costs four times as much for detail
it does not keep), 128 samples, with the key renders keeping the volume.
