# A path-traced share of the synthetic photos (plan only, 2026-10-31)

Not started: the GPU machines are shared, so this is a plan with a cost estimate for the keyboard
session to schedule, never something to run on its own.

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
