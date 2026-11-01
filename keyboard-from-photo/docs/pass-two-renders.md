# The second pass's renders: 2048 px photos with every key labelled (plan, 2026-10-31)

A plan for `docs/gameplan.md` section 3 ("Pass 2 renders: 2048 px, straightened with the true
corners and with pass 1's typical corner error, every key labelled exactly by the builder"), to go
with [second-pass.md](second-pass.md). Run 0 and a first test batch are done (status below); set A
is not started.

## Status (2026-10-31, 23:40)

- **Run 0 is built:**
  - `describe.py --variety keys` (seeds 200000+, into `data/keys`) with per-key labels and cap tops;
  - pulled keys placed from the layout (an affine map from u to mm over the other keys);
  - `scene.js` purpose `"keys"`: the camera, effects grown with size, key tops projected, the ID pass;
  - `make-synth.mjs --purpose keys`, `make-many.sh PURPOSE=keys`;
  - `straighten.py` and `key-sheet.py`.
- **Test batch:** 60 boards × 2 views at 2048 px on the M3. Photos in
  `/Volumes/SSD/seetangent/keys-2048/test-60`, boards in `data/keys`. Sheet:
  `training/synth/review/keys-straightened.jpg`.
  - **Speed:** 120 photos in 135 s with Chrome's start, **~1.1 s a photo on the M3**. Building
    takes 7 s for 60 boards (4 jobs). Size: 0.5 MB a photo, 0.1 MB a mask.
  - **Labels land on their caps** on every photo checked by eye: overhead, 30–40°, sculpted and
    flat caps, wide keys, ISO. They move with the board when the corners are misplaced. Every key
    has a box except the empty slots (12 of 4,726).
  - **Visibility:**
    - 93 % of keys show whole, 1.8 % are hidden (under half), mostly under things on the desk;
    - pulled keys read a little lower (0.83–0.89 on average): at an angle, the cap in front hides
      part of the hole;
    - key tops measure 45/62/96 px wide (p10/50/90): ~95 px a key pitch at the median.
  - **Per-key variety over the 60 boards:** see the table below.
  - **Found and fixed:** straightened on the case top's plane, cap tops at 30–40° moved past the
    back edge (the back row fell off the board). `straighten.py` now leaves room round the case top
    (10 % of its depth at the sides and front, 35 % at the back).
- **Not done yet:**
  - run 2 (fitting the noise growth; `NOISE_GROWTH = 0.5` stands until then);
  - the corner-error tool (σ in `straighten.py`, from r4, typed in once);
  - the counting tool;
  - `capSwap` other-language is rare (1 in 60 boards): it needs a legend that differs between
    the two languages, and most positions do not. Raise its weight, or choose among the
    positions that differ.

Per-key variety over the 60 boards:

| trait | keys |
|---|---|
| worn | 63 |
| marks | 86 |
| pulled cap | 39 |
| pulled switch | 21 |
| empty slot | 12 |
| pressed | 22 |
| blank | 44 |
| moved | 15 |
| other colour | 40 |
| other language | 1 |
| knob | 7 |

The rest of this page is the plan as written before the test, with run 3's estimate updated.

## The idea: render once, straighten many times

The renderer draws a 2048 px photo and writes down where every key's cap top is in it, with the
camera that drew it. Straightening and the corner error are applied **afterwards, on the CPU**,
when crops are made (in the reader's data loader). So:

- **One photo serves every straightening:** true corners, any number of pass-1-like errors, the
  case-top plane or the key-top plane, 1536 or 2048 px, 96 or 128 px crops. Nothing is rendered
  twice for a trial.
- **The corner error stays current:** it is drawn from whatever pass 1 currently is (its
  `gold-scores.json`), not baked into old photos.
- **Labels stay exact:** a key's label is its projected cap top. Any homography moves the label
  with the pixels, so it stays right under any corner error.

## What exists already (checked)

- **Per-key truth:** the builder's `parts.keys` gives each key's footprint box and base height
  (mm), legend and cap colour. `builder.expand()` gives the full key array after the
  description's patches (legend main, shift, AltGr and front, role, state, marks, capSwap,
  kind). keyboard/1 has every trait pass 2 reads: `cap-missing`, `switch-missing`, `pressed`,
  `capSwap`, encoders, icons, blanks, worn legends, marks.
- **Cap tops, exactly:** `build(..., mesh=True)` tags every triangle with its key. The cap top is
  the key's up-facing triangles (normal z > 0.6) in its upper half, which also works for dished
  tops. Measured on three boards:

  | profile | cap top | above base | top size |
  |---|---|---|---|
  | chiclet | flat | 9.5 mm | 12.4 × 14.2 mm |
  | OEM | sculpted | 11.5 mm | 12.4 × 14.2 mm |
  | MT3 | dished | 15.8 mm | 13.0 × 13.0 mm |

  The triangle output costs no extra build time (0.61 s against 0.55 s for a 60 % board). **No
  builder change is needed.**
- **Legends are sharp enough:** the atlas gives a 1u cap top 151 × 173 px, so legends stay sharp at
  the ~80–100 px a key that 2048 px photos give (even 128 px crops).
- **The camera** (look v2: `scene.js`, `phone-camera.js`) already maps 3D points through its lens
  warp into the letterboxed square (the corners do it). Cap tops go through the same function.

## Measured: pass 1's corner error on gold

**Source:** r4's `gold-scores.json` (MobileNetV3, 384 px), the newest run scored on all 302 gold
photos. r5 is not scored there yet.

**How:** the error is expressed in the board's own frame:
- **u:** a share of the board's width, along the back edge;
- **v:** a share of its depth, from back to front.

| | p50 | p75 | p90 | p95 |
|---|---|---|---|---|
| u (width) | 0.007 | 0.020 | 0.054 | 0.111 |
| v (depth) | 0.026 | 0.093 | 0.296 | 0.431 |

- **Depth error dominates, and edges move as a whole.** The two back corners' v errors correlate
  0.52, the two front corners' 0.67. The likely cause: the front edge is read at the case's top or
  at its bottom, and the back edge at the top or at the back face.
- **The bulk:** 216 of 302 photos have every corner within a quarter board. Among them, σu = 0.018
  and σv = 0.061 (about a third of a key row on a 60 % board). Signed means are under 0.02.
- **The tail:** 31 photos have a corner off by more than half a board. That is not "slightly
  misplaced", and pass 2 cannot read through it (see doubts).

**The error model for crops:**
- each edge (back, front, left, right) gets a shared shift;
- each corner gets its own noise on top;
- σ is fitted on the bulk, separately for u and v.

It is refitted from the newest pass-1 run's `gold-scores.json` each cycle, by a small tool rather
than numbers typed in.

## Measured: what the scoreboard's photos are like

- **Gold photos** are at most 1920 px on the long side (p10 1024, median 1920; none ≥ 2048).
- **Downloaded real photos** are capped at 1600 px (a 400-photo sample; none ≥ 2048).
- **So a gold board spans at most ~1,800 px.** That is ~80–120 px a key on 60–100 % boards. 2048 px
  renders cover it, cropped tightly (below).

## The renders

### Boards: their own seed range and more per-key variety

**Seed range:** pass-2 boards use `describe.py` with a new `--variety keys`, from seed 200000 up.
That keeps them apart from pass 1's queue (50000+), and a seed still redraws the same. The variety
is recorded in `boards/<seed>.json`.

**What `--variety keys` changes from today:**
- **Used boards:** 60 % of boards (today 35 %), touching up to 25 keys (today 8).
- **New per-key traits:**
  - `capSwap`: a cap from another language or layout, e.g. a German Z on a Swedish board;
  - blank caps and icon caps;
  - single keys in an accent colour;
  - `switch-missing` and `empty`;
  - `pressed`;
  - a knob (encoder) where the layout has room.

  Each is used only where the builder draws it, which needs checking trait by trait first.
- **Languages:** drawn evenly, since language and cap profile move to pass 2 (gameplan section 1).
- **Profiles:** drawn evenly.
- **A third named boards:** as for pass 1 (`catalog/looks.json`).

**Balance check:** a counting tool reports each per-key class over a batch. Target: at least
2,000 examples per class per 12,000 photos. Rare classes (empty, swapped, knob) get their rates
raised until they reach it.

**What `boards/<seed>.json` gains:** a `keys` list. Each entry holds the expanded key's traits
(legends, role, colour, state, marks, swap, kind), its layout place (u), and its cap top in the
GLB's metres; from seed 220000 (`synth/personalise.py`) also what a person put on it: `custom` (the
glyphs printed on its top, text or icon, with pos, size and font), `font` (the legends' typeface when
not sans), `stickers` (each sticker's icon or text), `artisan` (its form) and `profile` (another set's):
- four corners at their own heights, since a sculpted top tilts;
- the top's height above the case top.

### Scenes: look v2, with a camera for reading keys

`scene.js` gets a `purpose` option. `"keys"` changes look v2's camera draw only. Everything else
(lens, sensor, light, surfaces, desk, effects streams) stays as it is.

- **Framing:** cropped round the board 85 % of the time (so the board spans ~1,800–1,900 px of
  the 2048), whole-photo the rest. Every corner stays inside the photo.
- **Elevation:**
  - mostly overhead: 55–90°, about 70 %;
  - angled: 30–55°, 30 %;
  - nothing below 30°: key tops at 6–30° are too foreshortened to read, and those views stay pass
    1's job, for outline and profile.
- **Occlusion:** a cable and desk things as today. A hand-sized lump lies on the board in 10 %,
  so some keys are hidden and labelled as hidden.
- **Effects re-based to the render size (needed):** look v2's blur lengths, DoF aperture,
  sharpening radius and noise are in output pixels, tuned at 512 px. At 2048 px the same numbers
  make a photo 4× sharper and cleaner relative to the keys than the same phone shot. Two changes:
  - the pixel lengths scale by `size / 512`;
  - the noise scales by `(size / 512)^a`, with `a` fitted in run 2 against gold measured at its
    own resolution (a `realism.py --native` that measures sharpness and noise inside the mask
    without shrinking).

  At 512 px nothing changes, so pass 1's renders are untouched.

### What each photo writes (scenes.jsonl, as today plus)

- **`keys`:** for every key, by index:
  - its cap top's four corners in the square, as shares and through the lens warp, like `corners`
    today;
  - its footprint at the base (for the "small search" box);
  - how much of its top is visible (0–1);
  - its width in px.
- **How visibility is found:** an ID pass at 512 px draws the cap tops' quads in key-ID colours
  over the scene's depth. It counts each key's visible pixels against its whole quad. This
  catches desk things, the lump, the cable and the photo's edge.
- **`camera`:** gains the view and projection matrices (with the lens shift) and k1, k2. Then the
  straightener can also work on the key-top plane through the pose, not only the case-top plane
  through the corners.

**Why both planes matter:** the four corners lie on the case top, while cap tops sit 10–16 mm
above it. Straightened on the case-top plane, a cap top moves by about h / tan(elevation):

| view | shift | in keys (pitch 19.05 mm) |
|---|---|---|
| 45° | ~12 mm | ~0.6 of a key |
| 70° | ~4 mm | ~0.2 |
| overhead, phone 45 cm up, board's end | ~5 mm | ~0.25 |

The labels carry this exactly. Which plane the real straightener uses is the key reader's design
choice, and the photos support both.

### Straightening and crops (CPU, in the loader: the keyboard session's `training/reader/`)

1. **Pick corners:** about 30 % true corners, 70 % drawn from the error model. A tenth of those
   use 3× the σ, for photos where pass 1 is poorer.
2. **Straighten:** a homography to the case top's own W × D proportions, long side 1536 (or 2048
   in the size trial). This takes ~5 ms a board.
3. **Box each key:** its cap-top quad through the same homography gives its exact box, plus a 25 %
   margin. The crop is 96 px (or 128 px).
4. **Leave out hidden keys** (visible < 0.5), or train them as "not readable".
5. **Draw fresh corners every epoch**, so the jitter never repeats.

## Runs, in order

| run | what | where | photos | time (estimate until run 1) | data |
|---|---|---|---|---|---|
| 0 | `describe.py --variety keys` and per-key cap tops; the counting tool; scene.js `purpose: "keys"`; the ID pass | code, CPU here | 20 boards built | an afternoon | |
| 1 | timed trial: 20 boards × 2 views at 2048 and 3072 px; a review sheet with every key's quad drawn (on its cap?) and the ID pass's hidden keys | the Pro, after its queue, with the keyboard session's go-ahead | 80 | ~5 min | 60 MB |
| 2 | the effects' scale: 300 photos at 2048, `realism.py --native` against gold; `a` chosen | the Pro; measuring on CPU here | 300 | ~10 min | 150 MB |
| 3 | **pass-2 set A:** 6,000 boards × 2 views, 2048 px, seeds 200000–205999 | the Pro's queue (`make-many-pro.sh`, `PURPOSE=keys`) | 12,000 | **~3.5–4 h** (measured 1.1 s a photo on the M3; the Pro's GPU is no slower) | ~7 GB |
| 4 | the factory: pass-2 chunks alternate with pass 1's in the Pro's queue (2:1 by time while the key reader is new) | the Pro | ~4,000 a day | | ~2 GB a day |
| (5) | the crop-size trial set: 1,000 boards × 2 views at 3072 px, for 2048 against 1536 straightening | the Pro | 2,000 | ~2–4 h | ~2.5 GB |

**Basis for the run 3 estimate:**
- At 512 px, look v2 took 0.25 s a photo on the M3, shared with another render (1,710 s for
  6,000 photos plus 1,000 boards).
- At 2048 px, each pass touches 16× the pixels (4096² at 2× supersampling), and Chrome encodes a
  2048² JPEG and PNG.
- 1–2 s is a guess that run 1 replaces.
- Building costs 0.6–1.6 s a board on the CPU, in parallel with drawing.
- Each photo is about 0.5 MB (photo 450 KB, mask 90 KB at 2048).

**Run 5 waits** for full-resolution photos to score it on (see doubts). Until then the factory
stays at 2048.

**Order:** runs 0–2 first, then set A, in time for the key reader's first training. The path-traced
share (`path-traced-photos.md`) is not needed for any of this and stays unscheduled.

## Doubts

- **Gold can't decide 2048 against 1536 straightening.** No gold photo reaches 2048 px, so on
  today's references the 2048 arm would be upsampled. The gameplan's crop-size trial needs
  full-resolution photos: the owner's own photos of the 46 missing boards, taken at the phone's
  full size, would do. Run 5 waits for them.
- **The corner error is r4's, not r5's.** Refit it from r5's gold scores before set A's crops are
  made. The tool makes that a rerun, not a retyping.
- **The tail (31 of 302 photos, a corner off by more than half a board) is a pass-1 problem, not
  a render one.** It is worth a look first: some may be corner-convention mismatches in the
  answers (a turned board, the case's bottom edge) rather than reader errors. A crop that misses
  half the board cannot be read key by key. A refinement step (pass 1 again on a crop round its
  own first box) would be the fix, and it belongs to the reader.
- **The noise exponent `a`** is fitted on gold at ≤ 1920 px, so it matches the scoreboard, not a
  phone's full 4000 px photo. That is right for now, and should be revisited when full-resolution
  photos arrive.
- **Mipmapping:** three.js mipmaps the legend atlas. At steep views a legend blurs along the
  depth, as in a real photo, but a little more. If run 1's sheet shows mushy legends at 30–45°,
  turn on anisotropic filtering (`texture.anisotropy`); it is a one-line change in scene.js.
