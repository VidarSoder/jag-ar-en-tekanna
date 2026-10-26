# Gameplan: mug from photo

Written 2026-10-26. Phases 0 and 1 have a first version (see the
[README](../README.md) for what works today); the rest is the plan.

## Goal

One photo of a mug in, a good 3D model out, built and kept in the browser.

- **Any mug**, of any shape: straight, tapered, bellied, flared, footed, with
  any handle or none. Arabia Moomin mugs are the first target and get their own
  test set, but nothing in the code is specific to them.
- **3D printable at a good size, whatever was uploaded.** Every model is one
  watertight solid at a real millimetre scale:
  - proportions come from the photo, and the print size is a target (80 mm on the
    longest side by default, about a real Moomin mug);
  - anything below the printing minimums is thickened;
  - 3MF and STL downloads.
- **Ships as a static site** (GitHub Pages or any static host): no build step,
  relative paths, pinned vendored libraries, and no threads that need special
  server headers.
- **Extremely fast:** under 300 ms from photo to model on a laptop (WebGPU),
  under 1.5 s on a mid-range phone (WASM), after the page has loaded once.
- **Extremely small:** the trained model at most 8 MB, and the whole page at
  most about 10 MB on first load (cached after that).
- **Nothing leaves the browser.** No server, no API calls when the tool runs,
  and so no runtime token use.

## The approach, in one picture

```
photo ─► upright + crop ─► tiny model (ONNX, in browser) ─► fit (code, ~ms) ─► mug/1 description ─► build (three.js) ─► model
                              │  is it a mug?                  │ camera from rim ellipse          │                       │
                              │  mask, keypoints               │ profile from mask edges          │                       │
                              │  rough description             │ handle from what's left          │                       └► IndexedDB, .glb
                              ▼                                ▼                                  ▼
                           "not a mug" exits             colours + print sampled by code    same photo, same result
```

Three decisions carry the plan.

### 1. A parametric mug, not templates and not a generic 3D network

Mugs vary too much for a template library. A generic image-to-3D network is the
wrong tool for them, too:

- What runs in a browser today is heavy and early: TripoSplat WebGPU is an alpha
  that outputs Gaussian splats, not a mesh.
- In ristad, TripoSR took 16–19 s and came out lumpy, and was dropped.

A mug, though, is almost always:

- a **surface of revolution** (a body profile turned around an axis),
- plus a **handle** (a path with a cross-section),
- plus a **surface** (glaze colours and a printed decal).

So the model is described as data, `mug/1`, and code builds the geometry from it.

| Part | Description | Notes |
|---|---|---|
| Proportions | height / rim diameter | absolute size is unknown from one photo; default 9 cm tall, editable |
| Body profile | outer radius at 16 fixed heights (base → rim), smoothed as a spline | covers straight, tapered, bellied, waisted, flared |
| Rim | lip shape (plain, rolled, flared), wall thickness | |
| Base | foot ring height and inset, base recess | |
| Handle | kind (C, D, ear, loop, square, none), top and bottom attach heights, a 6-point path in the handle plane, width and thickness | covers nearly every handle |
| Surface | colour slots (outside, inside, rim, handle) and a print texture | filled by code from the photo, never predicted |
| Later | body cross-section (round, faceted, square) | v2; v1 is round only |

This matches what worked in ristad. Models predict structure, code builds the
geometry, and colours are sampled from the photo where the fitted model lands.
The same photo always gives the same model.

### 2. A very small trained model does the reading; code does the exact fit

One small multi-task network. Its backbone is MobileNetV3- or
EfficientNet-Lite-class, about 3–5 M parameters, int8 in ONNX, run with
onnxruntime-web (WebGPU, falling back to WASM). It has four outputs:

1. **Gate:** mug, not a mug, or special (glass, several mugs, heavily covered,
   not round). Not-a-mug exits at once with a message; special is flagged.
2. **Mask** of the mug at 128×128, split into body, handle and inside.
3. **Keypoint heatmaps:**
   - the rim ellipse's left, right, front and back points;
   - the base's left and right corners;
   - the handle's top and bottom attach points and its outermost point.
4. **A rough `mug/1` description**, used as the starting point and as a fallback
   when the mask is unclear.

The fit then runs in code, in milliseconds:

- **The camera:** the rim ellipse's height-to-width ratio gives the camera's
  angle of view on the mug.
- **The body:** the mask's left and right edges, corrected for that view, give
  the profile.
- **The handle:** what the body doesn't explain is the handle.

The network only has to be roughly right, and the geometry stays exact.

### 3. Training data: mostly generated, checked against real photos

The main failure in ristad was the **gap between renders and real photos**.
Trained on renders, its corner detector found 80–100% of corners on renders,
but 0–11 on real photos. The plan attacks that from the start:

- **A synthetic generator** samples random `mug/1` descriptions from realistic
  ranges, builds them with the *same* builder the app uses, and renders them
  with exact labels (mask, keypoints, visibility, description). Everything is
  varied:
  - prints (random line art, patterns and text; no real Moomin art);
  - glaze, gloss, lighting and backgrounds (tables, kitchens, hands);
  - camera angle and focal length;
  - phone faults: blur, noise, JPEG artefacts, tilt and tight crops.
  - Renders come from three.js in a headless browser first (fast, and the same
    code as the app), then Blender Cycles for realism.
- **Real photos, labelled automatically** by large models run offline as
  teachers (SAM 2.1 for masks, SigLIP 2 for the gate). Only the tiny student
  ships.
- **A real gold set** for judging (below). It is never trained on.

## Phases

Each phase ends with something visible, and with numbers from the results harness.

| # | Phase | Done when |
|---|---|---|
| 0 | **Description and builder.** `mug/1` schema and validator; the builder (revolved body with wall thickness, swept handle, union into one manifold solid); printability checks; 3MF/STL export; a viewer page; 8 hand-written examples | **done:** all examples build watertight and in one piece, at exactly the print size, and the 3MF and STL are byte-for-byte the same on every build |
| 1 | **Baseline without ML.** Photo in (EXIF upright); two cut-outs (colour, edges); the outline fit; the gate; the results harness and gold set v0 (20 Moomin + 20 other mugs) | **first version:** the full path runs in the browser; drawn mugs read within 0.1–1.3%; 6 of 9 example photos read; smooth handle fit; Swedish UI with step-by-step progress. Still to do: the gold set, perspective in the fit, white on white |
| 2 | **Synthetic data engine.** Sampler, renderer, labels, and a held-out synthetic test set | 50k labelled renders; spot-checked by eye; deterministic from a seed |
| 3 | **Tiny model v1.** Train on synthetic data plus teacher-labelled real photos; export int8 ONNX; run in the browser | beats the phase 1 baseline on the **real** gold set; within the size and speed budgets |
| 4 | **The print.** Unwrap the visible print onto the body using the fitted profile and camera; an optional second photo of the back to complete 360°; glaze and print separated | print lines up within 2% of the circumference on gold photos |
| 5 | **Moomin polish.** Tune on the Moomin gold set: rim roll, handle shape, the print's wrap seam | Moomin gold set scores at the top of every metric |
| 6 | **Keep and share.** IndexedDB gallery, `.glb` export, a share link that carries the description, not the mesh (a few hundred bytes) | a reloaded page shows every saved mug, and an exported `.glb` opens in other viewers |

Phases 0 and 1 need no training and give a working tool on plain backgrounds
quickly. Phase 2 can start in parallel with phase 1.

## Next steps, in order (from 2026-10-26)

Where things stand: phases 0 and 1 have a working first version. The reader is
precise on clean photos (0.1–1.3% on drawn mugs) and reads 6 of 9 example photos. It
fails where cutting the mug out fails. So the order below goes for the cut-out first,
because every later number depends on it.

1. **Gold set v0 and the harness.** About 40 real photos (20 Moomin, 20 others), each
   with a hand-measured `mug/1`, reviewed by someone who didn't make it.
   `eval/run-photos.mjs` grows into the harness: metrics per photo, the adoption rule,
   `eval/history.jsonl`, and both determinism and speed reported. Nothing else moves
   until this exists, because without it "better" is a guess.
2. **Synthetic data engine** (phase 2). A sampler over `mug/1`, rendered with the app's
   own builder in a headless browser: random prints (no Moomin art), glazes, tables,
   walls, light, camera tilt and perspective, phone blur and noise, hands. Labels: the
   mask, the parts (body, handle, inside), keypoints, and the description. Starts at
   10k images at 192 px, deterministic from a seed, held-out split.
3. **The cut-out model first** (phase 3a). The smallest model that pays off at once:
   a mask plus parts segmenter, about 1–2 MB int8. It replaces the colour and edge
   cut-outs, and the existing fit stays. That fixes white on white, busy backgrounds
   and table leaks.
   - Training here on the M3 (MPS), each run through `timelog run`.
   - Frozen-backbone heads first (minutes per run), then quantization-aware training.
   - Adopted only if it beats the baseline on the gold set.
4. **Perspective in the fit.** `drawOutline` already models it. What's missing is a
   search that finds it reliably and fast: an estimate of the base tilt from the base
   ellipse alone, then a 1D refinement. The three perspective cases in
   `tests/reading.test.mjs` have to pass.
5. **Keypoints and the rough description** (phase 3b). Added to the same small model
   as a starting point for the fit, which cuts reading time (target under 300 ms) and
   handles thin and folded handles.
6. **The print** (phase 4). An optional second photo of the back. Glaze separated from
   print. Region colours into the 3MF for multi-colour printers.
7. **Moomin polish** (phase 5) on the Moomin half of the gold set.
8. **Keep and share** (phase 6). Then publish the static site.

Running alongside: page speed (the reader in a worker is already off the main thread),
and every UI text in Swedish.

**Status, 2026-10-26 evening.**
- Done:
  - 1, the harness: 25 real gold mugs, plus 23 YCB rig photos with exact 3D truth.
  - 2, the synthetic engine, in `training/synth/`. It renders mugs among clutter and
    occluders, with exact masks and each scene's truth.
  - 3, a first cut-out model, adopted at 86.6% mean IoU on the gold set.
- In progress: cut-out v2, trained on real teacher masks plus synthetic photos.
- Found on the YCB set: the reader does not turn away views from (almost) straight
  above. It reads them as squat side views (0 of 3 refused, tilt off by 58–82°). A
  hand-made ellipse test does not separate them (the handle muddies it).
  - The fix is to learn the reading. Step 5 grows into a small model that predicts tilt
    and profile from the synthetic truth (`scenes.jsonl` has both), and refuses
    top-down views.
  - Synthetic scenes from seed 2000 on include views up to 83° for this.

## Architecture review, 2026-10-26: the right tool for each step

The focus is now a fast 3D mug that looks great in the browser, not printing. Every model
we use should be tuned to this one job. Stage by stage:

- **Cut-out.** A small student network is right. Its teacher is not: a generic
  salient-object model (BiRefNet-lite) whose masks were wrong about half the time on
  Commons photos.
  - Next: fine-tune the teacher on mugs: LVIS human masks, exact synthetic masks and the
    accepted labels.
  - Then relabel thousands of photos with it and distil the student from that.
- **Reading shape and camera.** The hand-written analysis-by-synthesis fit is too slow
  (2–3 s) and brittle: thin handles, top-down views, shadows.
  - Next: learn it. The same small network predicts mug/1 directly: profile, tilt, handle
    path and thickness, handle side, and mug or not mug.
  - It is trained on the synthetic scenes (`scenes.jsonl` has the exact truth), the YCB
    and GSO scans, and the real gold set.
  - The fit stays at most as an optional final polish.
- **Building.** manifold (529 kB of WebAssembly) exists to make a watertight solid for
  printing.
  - Next: generate the render mesh directly (lathe plus handle tube), in milliseconds,
    and drop manifold from the page.
- **Shading.** Per-vertex ray-marched occlusion takes 0.7–2.4 s.
  - Next: occlusion worked out from the lathe profile, or in the shader, in milliseconds.
- **Print, viewer, label review.** Right as they are: projection through the camera, our
  own WebGL viewer, and the DeepSeek review (verified by eye both ways).
- **Training stack.** PyTorch on MPS is slow for depthwise convolutions.
  - Benchmark MLX.
  - Use a rented GPU for the heavy teacher fine-tune.
- **Not chosen:** general image-to-3D models (TripoSR, Stable Fast 3D, TRELLIS). They are
  hundreds of MB, need a GPU and make generic meshes, so at most they are offline teachers.

Target: photo to 3D in under 0.3 s in the browser, about 1 MB in total.

Order:
1. Direct render mesh and fast occlusion (pure speed, no accuracy risk).
2. The learned reading on synthetic truth, judged on the YCB and GSO truth and the gold set.
3. A fine-tuned teacher, relabelling, and the student distilled from it.
4. Shrink and quantise.

## How we'll know it works

Following ristad's harness:

- **Gold set.** Real photos, each with a hand-measured `mug/1` description.
  Someone other than its maker reviews each one, because in ristad
  self-reviewed gold was the error source.
- **Metrics:**
  - silhouette IoU of the built model, rendered from the fitted camera, against
    the photo's mask;
  - profile error (mean radius difference along the height, relative to the
    rim radius);
  - height/diameter error;
  - handle attach and outer-point error;
  - gate accuracy, and wrong turn-aways;
  - speed, p50 and p95 on two named devices;
  - model and page size.
- **Determinism:** each photo is read twice, and the descriptions must hash the same.
- **The adoption rule:** a change is kept only if it is strictly better on the
  real gold set and no worse elsewhere. History is kept in `eval/history.jsonl`.
- **Synthetic vs real:** both are reported side by side, so the gap is always visible.

## Training on this Mac

Training runs here, on the M3 (16 GB). The demand is the most precise model for the
smallest size, as fast as this machine can train it:

- **Speed.**
  - PyTorch on MPS, one GPU job at a time (as in ristad: Metal stops a process
    that shares it across threads).
  - Rendered data is prepared once, at training resolution, as compact uint8
    arrays loaded into memory, so the GPU never waits on JPEG decoding.
  - Channels-last tensors and mixed precision where MPS supports it.
  - Batch size and throughput are measured on this machine, not assumed; the
    numbers are recorded in each run's manifest.
- **Small.**
  - The architecture is chosen for the size budget from the start (a
    MobileNet-class backbone, low input resolution: a mug needs about 192 px).
  - Distillation from offline teachers, then quantization-aware training, so the
    int8 model loses as little as possible.
  - The exported ONNX file is checked against the 8 MB budget on every run.
- **Precise.**
  - Fixed seeds, so a run can be repeated.
  - Every run is scored on the real gold set, and a change is kept only if it is
    strictly better (the adoption rule above).
- **Timed.** Every run goes through `time-tracking/bin/timelog run`, so its wall
  time is in the project's time log. The run's manifest keeps per-stage timings:
  data, each epoch, export.
- **Disk.** The Mac has about 18 GB free, so rendered data is capped (50k images at
  192 px as uint8 is about 5.5 GB).

## Budgets

| | Budget |
|---|---|
| Trained model | ≤ 8 MB (int8 ONNX) |
| Page on first load | ≤ 10 MB total; three.js and onnxruntime-web pinned versions |
| Photo → model | ≤ 300 ms laptop WebGPU, ≤ 1.5 s phone WASM |
| Mesh | about 35k triangles (raised from 30k: print smoothness wins) |
| Print texture | 2048 × 1024 |
| Runtime network calls | none |

## Rules that apply (from CLAUDE.md)

- **Folder structure.**
  - Everything for this lives in `mug-from-photo/`, with the layout in its
    README.
  - The `mug/1` description lives in `app/src/description/`. Training reaches
    it through the same app code, rendering with the app's own builder.
- **Token accounting.**
  - The tool itself makes no model calls with tokens, so it adds nothing to the
    ledger.
  - Any provider call during development must be recorded with
    `tokenledger.record_usage(...)` (R8). That includes an image model used for
    realism, or a VLM used to check labels.
- **Local vision models** (SAM, SigLIP, the student) have no token usage to
  record. Training and labelling runs instead keep a manifest: models, versions,
  data hashes, seeds and time. *Proposed*; it extends the rules to work that
  isn't token-metered, so confirm before it becomes a rule.

## Licences and rights

- **Models:** only permissive licences (Apache-2.0, MIT, BSD), as in ristad:
  - SAM 2.1, SigLIP 2, Grounding DINO and DINOv2 are fine;
  - Ultralytics (AGPL), SegFormer (non-commercial), Hunyuan3D (licence excludes
    the EU) are not.
- **Moomin.** Moomin artwork belongs to Moomin Characters, and Arabia is a
  Fiskars trademark.
  - The tool works on the user's own photos, which is fine.
  - Don't ship Moomin artwork in the app or in synthetic training data.
  - Keep real gold photos out of git (local folder, with a hashed manifest
    committed instead).
  - Any public product naming Moomin needs a licence.

## Open questions

1. **Devices:** which phone is the slow-device target?
2. **The back of the print:** is a second photo acceptable, or should the hidden
   side be filled (mirror the print, or glaze only)?
3. **The proposed manifest rule** for non-token model runs (above).

Decided:
- **Size:** every mug prints at a good size (80 mm on the longest side by default,
  adjustable).
- **Training compute:** this Mac.
- **Shipping:** a static site.
