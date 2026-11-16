# Free shapes: reading any keyboard's geometry, not choosing from a list

The owner (2026-11-13): "make the model also more like a 3d model where it can actually create new shapes in a good
manner ... to really fix all kind of keyboards". A plan; nothing below is built yet unless it says so.

## What limits us today

- **The reader names, it does not measure.** Step 1 picks `layout.ref` from the vocab's 181 layouts and a size and
  standard from short lists; `describe()` turns the names into keyboard/1, and the builder takes the keys from the
  layout library. A board the library lacks (a custom, an odd vintage board, a new product) can only come out as the
  nearest known one.
- **Pass 2 fits a known layout to the keys it finds.** The aligner marks every cap top (`training/keys/aligner.py`
  `peaks`), then `fit` lays the chosen layout's key centres on the marks with one homography and `snap` nudges each key.
  Keys the photo shows but the layout lacks are lost; keys the layout has but the photo lacks are made up (702 for t7
  on the public references).
- **One quad per photo.** Step 1 gives one mask and the case top's four corners, so a split board (two halves), a
  board with a separate numpad, or a Kinesis-like bowl cannot be held. Every collapse t3 left end to end is a split
  board; corne-split-oled-wood fails outright when the reader says "split" (the description it builds breaks the
  schema).
- **A flat case.** The builder makes a rounded-rectangle case (bezels, corner radius, a front-to-back wedge); curved key
  wells and odd shells are not built.

## What already exists (and makes this smaller than it sounds)

- **The description language can already say almost any keyboard.** keyboard/1 has `keys[]` with every key's place,
  size and rotation in u (`keysMode: complete` wins over `layout.ref`); `bodies[]` (halves, numpad, palm rest, lid),
  each with a placement, tent, tilt and a shell with an outline polygon (`shell.outlineMm`), heights, side profile and
  corner radius; `clusters[]` (Kinesis wells, Dactyl thumb clusters) with a `pose` and a `keySurface` (column and row
  curvature, depth, steps); a per-key `pose` (height, yaw, pitch, roll); `split` (gap, splay, tent).
- **The builder already builds** free key arrays with rotation, several bodies with their own outline polygons,
  heights and placements (`from-description.js`). It does not yet build `clusters`, per-key `pose` or `keySurface`.
- **The teacher already finds keys.** t7's key head gives every key's quad on the photo (keys found: 0.84 of the public
  references' keys, 0.98 of the private), and the aligner marks cap tops on the straightened board.
- **The render factory draws odd shapes** (`layout_mix.py`: split, bowl, Alice, pads, 40 %, grids, Apple) with exact
  labels, and the same builder makes every render, so whatever the builder can build, the factory can label.

## The idea

**The reader writes the board's geometry into the description directly, and the layout library becomes a prior, not
the answer.** The description is a program for the builder (as image-to-CAD work writes CAD programs: GenCAD, CADFit);
the keys are a set read straight off the photo (as set-prediction work reads floor plans as sets of polygons:
RoomFormer, and wireframes as sets of edges: WireframeDETR). A known layout is used when it explains the keys the
photo shows; otherwise the keys stand as read.

## The stages, most certain first

### A. Free key arrays on a flat board (no new training)

The keys the teacher finds become the board, in the chain (`eval/end-to-end/chain.py`) and then the page:
1. Straighten the board through the four corners (as pass 2 does), so every found key quad is in the case top's plane,
   in mm, then in u (1 u = 19.05 mm, the pitch measured from the keys themselves: the median spacing of neighbours).
2. Each quad becomes a key: centre, width and height in u, rotation. Snap to what keyboards are made of: sizes to
   0.25 u (1, 1.25, 1.5, 1.75, 2, 2.25, 2.75, 6.25 u ...), rows to common baselines, rotation to 0 unless clearly not
   (Alice, ergonomic halves); an ISO Enter is two quads joined.
3. Score every library layout against the snapped keys (the share of keys matched within 0.15 u, and the share of the
   layout's keys the photo has). When one explains at least 95 % both ways, use it (its legends and ISO names come
   free) and patch the rest; else the free keys go into `keys[]` (`keysMode: complete`), legends from the key reader,
   the language's legend table where a key's position is standard.
4. Missing keys (hidden by a hand or a cable) are filled from the matched layout, or from the row's pattern, and marked
   `assumed` in provenance, never silently.

**Built (2026-11-13)**: `eval/end-to-end/free_keys.py`, scored with `score.py --free` (placings `free` and `auto`). On
the 65 public references auto gives e2e 0.765 -> 0.803 and made-up keys 733 -> 264 (the handoff has the boards);
the layout is kept where it explains the photo or the key head plainly missed keys. On 2026-11-14 every found key's legend
came from the key reader on its own cap top (`legend_for`): all 117 boards, auto 0.858 -> 0.866. Left: one description from both
(the layout's keys the head missed kept, the found keys the layout lacks added), the page's chain in JavaScript.

Scored end to end on the references against today's chain (new label `+free`). The ratchet: no standard board may get
worse; the odd and custom ones should gain the most. This needs only code in the chain and `describe()`, and runs on
the Pro.

### B. Several bodies (one model change)

**Built in the chain first (2026-11-15, no training)**: the free description's found keys in groups standing apart
become `bodies[]` (each a shell round its keys' hull), and a split layout is fitted half by half on the aligner's
marks (`eval/end-to-end/README.md`, "Split boards"): the eight split boards 0.699 -> 0.763. Body slots in the teacher
are still the way to halves that lie close together (the Voyager) and to bodies without keys (palm rests).

- Fix the split description first (the chain bug above), so a reading of "split" builds.
- Step 1 grows **body slots**: up to 4 learned queries, each with presence, its own mask and four corners (a small
  DETR-style head on the backbone, matched to the truth by the Hungarian algorithm), so a split board, a board with a
  separate numpad, or a laptop's deck beside its lid are held one by one. Each body is straightened and read as in A.
- The body's outline polygon comes from its mask in the straightened view (`shell.outlineMm`), not a rounded
  rectangle; its height front and back, its tent and splay from the visible sides and the halves' poses.
- Data: the factory's split and pad boards already have exact bodies; real split photos from the review desk.

### C. Curved key wells and odd shells (builder first)

- The builder builds `clusters[]` with `pose` and `keySurface` (column and row curvature, depth, steps) and per-key
  `pose`, so a Kinesis Advantage, a Dactyl, a Glove80 and a Moonlander's thumb cluster are built as they are. Tested
  like every description: byte for byte, then in the page.
- The reader regresses per cluster its pose and curvature (and per key its height and tilt), from the keys' quads,
  which a curved well foreshortens row by row; a monocular depth model (MoGe or Depth Anything, as an extra input or
  a training target) may help, tried on gold first.
- For shells no outline can say (a home computer with its keyboard built in, a bowl's sculpted case), a generic
  image-to-3D model (TRELLIS.2, MIT) could draw the shell alone, the exact keys placed on it from the reading. Last,
  and only where the outline cannot do.

### D. Training that cannot memorise the list

- **Procedural layouts** in the factory: key arrays no library holds, drawn from rules (rows of random lengths and
  staggers, column stagger, splits with splay, thumb clusters, rotated blocks, gaps, odd widths, macro columns, knobs),
  each labelled exactly by construction. The step-1 names stay for what has a name; the geometry heads learn from
  everything.
- **A held-out family**: one procedural family never trained on, so "it reads boards it never saw" is measured, not
  hoped. The references and gold stay the final judges.
- Each stage's renders come after the builder can build them (C before curved renders).

## How it is judged

- End to end on the references (`eval/end-to-end/`), today's chain against `+free`: keys found and made up, sizes,
  legends, outline; per kind (standard, custom, split, ergonomic, laptop, vintage).
- A new render test set of procedural boards (the held-out family): key F1, sizes within 0.25 u, bodies counted
  right, outline IoU, height error.
- Gold for step 1 as now; the teacher must not get worse on the named heads while it learns geometry.

## Order and machines

1. A in the chain (the Air writes it; the Pro scores it end to end), with the split fix.
2. D's procedural layouts in `describe.py` (the 5070 renders them after synth512g).
3. B's body slots in the teacher (t9 or t10 on the Studio), with D's renders and the split reviews.
4. C's builder work, then curved renders, then the reader's cluster poses.
