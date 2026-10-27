# Hand-made reference mugs

Ten real mugs from photos we hold with known licences, each measured by hand from its photo
and built as a careful 3D model: the source of truth for what SeeMugg should produce. They are
used to

- score every stage of the app's reading against a known answer (tilt, profile, handle path,
  thickness and width, colours, silhouette): `scoring/score-app.mjs`;
- show what "good" looks like (real wall, rounded lip, foot, a handle with a flattened
  cross-section and fillets into the wall, glaze colours), so the reader and builder can be
  moved toward it.

## Layout

```
eval/handmade/
├── README.md               this file
├── make-mug.mjs            reference.json -> model.glb, mug1.json, overlay/compare/turntable PNGs, check.json
├── building/               mug-ref/1 -> the reference model
│   ├── reference.js            the mug-ref/1 format (documented at the top), interpolation, validation
│   ├── meridian.js             the body's cross-section: foot, outer wall, lip, inner wall, floor, real fillets
│   ├── handle.js               the handle sweep (varying superellipse section, fillets into the wall) and spurs
│   ├── model.js                revolve + sweep, joined into one watertight solid with manifold; glaze regions
│   ├── glb.js                  GLB writer: one primitive and PBR material per glaze region, real size
│   └── to-mug1.js              the closest mug/1, and the list of what mug/1 cannot hold
├── viewing/                seeing a reference through its photo's camera
│   ├── camera.js               the camera (tilt, handle turn, roll, distance, scale, position, principal point)
│   ├── raster.js               a small z-buffer renderer: silhouette, surfaces, edges, glossy shading
│   └── images.js               pictures in and out through ImageMagick
├── measuring/              the hand measurement tools
│   ├── grid.mjs                a photo crop with a labelled pixel grid (and the mask's outline) to read positions off
│   ├── colours.mjs             glaze colours from hand-picked spots (--show draws them on the photo)
│   ├── fit.mjs                 refines camera, profile, lip and handle against the verified mask; check picture
│   ├── nelder-mead.js          the optimiser fit.mjs uses
│   └── context.js              loading a reference with its photo and mask; IoU
├── scoring/
│   ├── score-app.mjs           the app's reading (read-mug.js, shipped cut-out model) against the references
│   └── baseline.json           the recorded baseline (score-app.mjs --record)
└── mugs/
    ├── mugs.json               the ten ids and why each was picked
    └── <id>/
        ├── reference.json      the measured description (mug-ref/1) with its camera, notes and doubts
        ├── mug1.json           the closest mug/1 and what was lost in it
        ├── model.glb           the reference model (watertight, ~40-50k triangles, < 1 MB)
        ├── overlay.png         the photo with our model's edges (magenta) and the verified mask's outline (green)
        ├── compare.png         photo | our model through the measured camera | silhouettes (grey both, magenta ours only, green photo only)
        ├── turntable.png       eight views of the model
        ├── check.json          IoU against the mask, triangles, GLB size
        └── mask.png            (moomin-grass-green only) the mask drawn for this reference
```

Commands (from the repository root; rendering is CPU only):

```bash
node mug-from-photo/eval/handmade/make-mug.mjs [ids...]            # rebuild outputs (~3 min a mug under load)
node mug-from-photo/eval/handmade/scoring/score-app.mjs [--record]  # score the app's reading
node mug-from-photo/eval/handmade/measuring/fit.mjs <id> [steps] [--write] [--check]
node mug-from-photo/eval/handmade/measuring/grid.mjs <photo> <out.png> x0 y0 x1 y1 --step 10 --zoom 3 --mask <mask>
node mug-from-photo/eval/handmade/measuring/colours.mjs <id> name:x,y,r ... --show <out.png>
```

Wrap long runs in `time-tracking/bin/timelog run --activity "mug-from-photo: handmade reference mugs" -- ...`.

## The ten mugs

| id | why | photo | handle | IoU |
|---|---|---|---|---|
| moomin-stripes-a | the app's first example; Arabia Moomin 0.3 l (known 80 x 80 mm); ear-shaped flattened white handle | gold | right | 98.6 % |
| moomin-grass-green | the app's other Moomin example; same Arabia blank, close camera at rim height | app example, mask drawn here | right | 97.8 % |
| ibm | tall straight body, angular D handle, level camera | gold | right | 97.1 % |
| white-signature | strongly flared (conical) body, close camera | gold | left | 98.2 % |
| mustard-tall | bellied egg body on a narrow round base, strap handle | gold | left | 98.1 % |
| diner-shadow | diner mug: waisted, thick wall and lip, chunky D handle, heavy fillets | gold | right | 98.2 % |
| enamel-blue-rim | enamel camping mug: sheet wall, rolled blue bead rim, strip handle, off-centre shot | gold | left | 98.7 % |
| brown-square-handle | square handle: slab arm, bar, thick block and a tail below it | gold | right | 96.8 % |
| blue-high-angle | high camera (36 degrees), handle turned 33 degrees toward the camera | gold | right | 96.8 % |
| white-on-white | small tulip (espresso/cappuccino) cup, round fat C handle | gold | right | 97.5 % |

IoU: our model rendered through the measured camera at the photo's full size, against the
verified mask (check.json). The full reasons are in `mugs/mugs.json` and each reference's `why`.
No true espresso cup with a usable licence and a clean side view was among the photos we
hold (the accepted training photos with espresso cups are top views with saucers);
white-on-white is the nearest shape.

## How the measurements were made

1. **Seed by hand.** Each photo was read on gridded crops (`measuring/grid.mjs`): rim ellipse
   ends and depth (tilt from its minor/major ratio), base ellipse, body width at a dozen
   heights, the handle's joints, outer reach and band thickness. These give the first camera,
   profile (10-16 points), handle path (6-11 points) and section.
2. **Refine against the verified silhouette** (`measuring/fit.mjs`), always starting from the
   hand values and printing each change:
   - camera: Nelder-Mead on silhouette IoU (tilt, scale, position, roll; distance for
     perspective; the principal point for off-centre shots);
   - profile: through the camera, each row's outline edge on the side without the handle
     (and the handle side above and below it) gives the radius error at the surface point that
     makes that edge; corrections spread over the control points; rows where the outline runs
     flat (base and rim ellipses) are skipped;
   - lip: the wall at the rim from a hand mark on the rim's inner front edge (the outline
     cannot show it; the photo's rim band can);
   - handle: path points and thickness per section key (Nelder-Mead on IoU on the handle's
     side, with a penalty for a tube bent tighter than its half-thickness); with `--azimuth`
     the handle's turn toward the camera, with `--width` its width (only seen from above).
3. **Check by eye** on the check picture (eval/out/handmade/<id>.png, not in git) and on
   `overlay.png`: our rim ellipses on the photo's lip, the handle hole, the outline. Where
   the fit went wrong it was corrected by hand and refitted (e.g. false flares at the base,
   the square handle rebuilt as tube + block + tail).
4. **By hand only** (the photo cannot settle them, or only weakly): handle width across its
   plane in level views, the section's shape (exponents), fillet radii, floor, foot ring and
   recess, and the glaze colours (`measuring/colours.mjs`: the median of the 40-80 % brightness
   band in a disc picked on a lit, unspecular part of each surface; where a surface is only seen
   in shade and is visibly the same glaze as another, e.g. most handles, it takes that glaze).
   Every choice and its spot is in `surface.seen` and the reference's `notes` and `doubts`.

Real size: only the Arabia Moomin mug's is known (80 x 80 mm; we measure rim diameter /
height 1.03). The other GLBs are scaled to 100 mm tall.

## The mug-ref/1 format (superset of mug/1)

Documented at the top of `building/reference.js`. Beyond mug/1 it holds: the outer profile
at any number of points (monotone cubic), wall thickness varying with height, the lip's shape
(superellipse cap or a rolled bead), the base (edge radius, foot ring width, recess), floor
height and fillet; the handle's centre line from the axis (any number of points), a
cross-section that changes along the handle (thickness in its plane, width across it, and how
flat the outer and inner faces are), fillet radii at both joints, free spurs (blocks, tails);
colour bands (stripes), an unglazed base colour, a finish; the camera (perspective, the
handle's turn, roll, principal point) and hand marks.

## What mug/1 cannot express (from `mug1.json` "lost", all ten)

- the profile's fine shape near base and rim (16 even radii miss a base rounding or a flared lip);
- wall thickness that changes with height (diner 0.07 -> 0.062; enamel 0.008 is below mug/1's minimum 0.01);
- a rolled bead rim (enamel), the base's edge radius, foot ring and recess as measured;
- the handle's cross-section shape (flattened ear, D-shaped, flat strip, square slab): mug/1 sweeps an ellipse;
- handle thickness and width that change along the handle (thick joints, thin middle);
- fillets where the handle meets the wall;
- handle pieces that are not one tube (the square handle's block and tail);
- more than 8 handle points (the square handle needs 11);
- colour bands (stripes) and an unglazed base;
- the camera: perspective (5 of 10 photos are close shots, 2.7-10 heights away), a handle
  turned toward the camera (3 of 10, by 21-33 degrees), an off-centre principal point.

## Baseline: the app against the references (2026-10-27, `scoring/baseline.json`)

The page's own reading (read-mug.js, shipped cut-out model, the reader's working size):

| id | read | tilt app / ref | profile err | taper (base/rim) app / ref | handle path err | thick x | width x | ΔE out / in / handle | IoU vs mask (ref's) |
|---|---|---|---|---|---|---|---|---|---|
| moomin-stripes-a | yes | 16.0 / 16.6 | 5.3 % | 0.51 / 0.64 | 0.026 | 1.07 | 0.91 | 29 / 1 / 1 | 95.4 % (98.6) |
| moomin-grass-green | yes, no handle | 17.4 / -3.5 | 6.1 % | 0.82 / 0.64 | - | - | - | 4 / 92 / 45 | 83.6 % (97.8) |
| ibm | refused | - | - | - | - | - | - | - | 0 (97.1) |
| white-signature | yes | 2.5 / 4.5 | 3.8 % | 0.62 / 0.78 | 0.057 | 0.87 | 1.02 | 0 / 6 / 6 | 94.4 % (98.2) |
| mustard-tall | yes | 15.1 / 18.2 | 4.8 % | 0.53 / 0.52 | 0.019 | 1.28 | 1.28 | 2 / 1 / 33 | 95.3 % (98.1) |
| diner-shadow | yes | 8.5 / 20.1 | 20.4 % | 0.41 / 0.88 | 0.086 | 0.95 | 1.04 | 32 / 3 / 32 | 94.0 % (98.2) |
| enamel-blue-rim | yes | 30.0 / 28.2 | 4.4 % | 0.92 / 0.95 | 0.036 | 1.17 | 5.36 | 4 / 1 / 3 | 95.3 % (98.7) |
| brown-square-handle | yes | 19.6 / 4.6 | 38.6 % | 1.02 / 0.67 | 0.115 | 1.39 | 1.69 | 9 / 22 / 8 | 89.1 % (96.8) |
| blue-high-angle | yes | 43.4 / 35.6 | 3.0 % | 0.79 / 0.79 | 0.141 | 1.24 | 0.74 | 1 / 90 / 1 | 92.3 % (96.8) |
| white-on-white | yes | 30.1 / 27.4 | 2.5 % | 0.64 / 0.59 | 0.102 | 1.25 | 1.14 | 1 / 13 / 2 | 88.5 % (97.5) |

Means over the 9 read: tilt error 7.3 degrees, profile error 9.9 % of the rim radius, handle
path 0.073 of the height, thickness x1.15, width x1.65, ΔE outside 9 / inside 26 / rim 33 /
handle 15; silhouette IoU 82.8 % over all ten (the references: 97.8 %), app vs reference
silhouette 91.5 %. Profile error and taper compare the shapes in the mug's own units, so a
wrong tilt that the outline hides (diner, brown) shows up here even when the IoU looks fine.

## Residual doubts (per mug in each reference's `doubts`)

- Handle width across its plane is assumed in level views (ibm, white-signature, mustard,
  diner, brown); fitted from the top face in the high views.
- The two Moomin fits share one body but disagree on the handle's in-plane thickness by ~15 %.
- ibm's base is hidden in bubble wrap (height up to ~3 % short).
- Floor, foot ring and recess are never visible: typical values.
- Colours are the photo's lit glaze, not white-balanced; dim or warm photos (diner) read darker
  than the real glaze.
