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
│   ├── fit.mjs                 refines camera, profile (or a straight wall: cylinder/cone), lip and handle against the mask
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
| moomin-stripes-a | the app's first example; Arabia Moomin 0.3 l on Iittala's Teema shape (81 mm tall, 83 mm rim, 70 mm base, 110-112 mm with handle); ear-shaped flattened white handle | gold | right | 96.6 % |
| moomin-grass-green | the app's other Moomin example; same Arabia blank and the same catalog-size body, close camera at mid-height | app example, mask drawn here | right | 97.5 % |
| ibm | tall straight body, angular D handle, level camera | gold | right | 97.1 % |
| white-signature | strongly flared (conical) body, close camera | gold | left | 98.2 % |
| mustard-tall | bellied egg body on a narrow round base, strap handle | gold | left | 98.1 % |
| diner-shadow | diner mug: waisted, thick wall and lip, chunky D handle, heavy fillets | gold | right | 98.2 % |
| enamel-blue-rim | enamel camping mug: sheet wall, rolled blue bead rim, strip handle, off-centre shot | gold | left | 98.7 % |
| brown-square-handle | square handle: slab arm, bar, thick block and a tail below it | gold | right | 96.8 % |
| blue-high-angle | high camera (36 degrees), handle turned 33 degrees toward the camera | gold | right | 96.9 % |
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

Real size: only the Moomin mugs' is known (Teema 0.3 l, catalog/products.json and 1stdibs: 81 mm
tall, 83 mm rim, 70 mm base, 110-112 mm with the handle); the Moomin bodies are built to it. The other GLBs
are scaled to 100 mm tall.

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

## Straight walls: the two Moomins and blue-high-angle (redone after review, 2026-10-27)

Review of the 3D models: a Moomin cup "doesn't bend in", it is Teema's straight shape, and
blue-high-angle is probably a cylinder made odd by the high camera. The first models had a
free profile (13 and 7 points) that curved in toward the base. `fit.mjs cylinder` now fits a
straight-walled body (one radius, base edge rounding, lip) together with the camera, so the
camera's distance and tilt have to explain the outline; `--cone` lets the straight wall slope.

| mug | free profile (before) | true cylinder, best | straight sloped wall (now) | camera now |
|---|---|---|---|---|
| moomin-stripes-a | 98.6 % | 90.5 % (rim fixed at Teema's 83 mm; distance swept 1.2-20 heights; the fit pushed the base rounding to 0.2 to fake the narrowing) | 97.5 % | tilt 17.9, 5.7 heights away |
| moomin-grass-green | 97.8 % | 90.9 % | 98.3 % (the same body) | tilt -2.0, 2.5 heights away, principal point free (a crop) |
| blue-high-angle | 96.8 % | 94.0 % (free camera chose 20 heights; 93.9 % or less held at 1.2-6) | 96.9 % | tilt 35.6, distant |

A true cylinder cannot fit any of the three, so they were not forced into one. Perspective
cannot make a cylinder look this tapered: in moomin-stripes-a the rim is 1.55 times as wide
as the base, which would need the rim about half a mug height from the lens (and a much
rounder rim ellipse than the photo's); in moomin-grass-green the camera sits level with the
mug's middle, so there is no up-down perspective at all, and the edges still lean the same
way. So the bodies are now straight but sloped: no bend anywhere, a rounded base edge
(Moomin 0.086, 7 mm), a slightly rounded lip (Moomin 2.2 mm at the rim from the inner-rim
mark, 3.4 mm lower down from Teema's 254 g). Moomin: 60 mm across at the base, 83 mm at the
rim; blue-high-angle: base/rim 0.76. By eye, the rim's inner and outer ellipses and the base
contour sit on the photo in all three (check pictures in eval/out/handmade/). If the real
mugs are cylinders after all, the photos carry a distortion this camera model doesn't have
(e.g. a wide-angle lens's own distortion); that is the remaining doubt.

**Catalog size tried as well (second review).** A seller lists the Moomin mug as 8 cm high,
8 cm across the top and 7 cm across the bottom (base/rim about 0.84-0.875, against 0.72 in
our straight sloped wall). The body was fixed to that (81 mm tall, 83 or 80 mm rim, 70 mm
base, straight wall; only the base rounding free) and the camera fitted freely (distance,
tilt, focal length, roll, position; the optical axis off centre for the crop), from several
starting distances (1.3-3.5 heights):

| mug | now (straight sloped wall) | catalog-size body, best | its camera | base rounding it needs |
|---|---|---|---|---|
| moomin-stripes-a | 97.5 % | 95.4-95.8 % (rim 83, 80 or free) | 2.0-3.9 heights, tilt 20-27 | 0.16-0.19 (13-15 mm) |
| moomin-grass-green | 98.3 % | 97.3 % | 2.3 heights, tilt 1 | 0.10 (8 mm) |

For stripes-a the catalog body fits clearly worse, and only by rounding the base over the
lowest fifth of the mug: the photo's straight left edge leans in more than a 70 mm base seen
from 2-4 heights away allows. For grass-green it is close (97.3 % with a plausible 8 mm
rounding and a phone-like 19 cm camera).

**Adopted (user's decision): the catalog body for both Moomins, with lens distortion.** The
reference camera now has radial lens distortion (Brown: a point at normalised distance r from
the optical axis lands at r (1 + k1 r² + k2 r⁴); `viewing/camera.js`, `fit.mjs --distortion`,
|k| <= 0.3; 0 for every other mug, whose scores are unchanged). Both Moomins share one body:
81 mm tall, 83 mm rim, 70 mm base, straight wall, 8 mm base rounding (0.10, a Teema's),
2.4 mm lip, 3.4 mm wall. Sources: 1stdibs (Arabia Moomin Snorkmaiden mug, "form-design by Kaj
Franck ... from his Teema series", 8 cm high, 8 cm top, 7 cm bottom); Iittala Teema 0.3 l and
Finnish Design Shop / Finmug (8.1 cm high, 8.3 cm across, 11-11.2 cm with the handle).

| mug | IoU | camera | k1 / k2 |
|---|---|---|---|
| moomin-stripes-a | 96.6 % (free profile was 98.6 %) | 3.6 heights (29 cm), tilt 19.8, optical axis 300 px below the photo's centre | 0.235 / -0.099 |
| moomin-grass-green | 97.5 % | 2.3 heights (19 cm), tilt 1.1, optical axis free (a crop) | 0.015 / 0.023 |

By eye: the rim's inner and outer ellipses and the handle sit right on both. On the striped
photo the lower left edge is still 10-15 px (1.2-1.8 % of the height) inside our outline and
its bottom-left corner less round: the photo looks more tapered than a 70 mm base allows even
with distortion, and the camera bends to fit (strong pincushion, an off-centre axis in what
looks like an uncropped photo), so that camera is less certain than the body.

## Baseline: the app against the references (2026-10-27, `scoring/baseline.json`)

The page's own reading (read-mug.js, shipped cut-out model, the reader's working size, and the
learned tilt as the fit's start as the page now does: `score-app.mjs --learned --record`):

| id | read | tilt app / ref | profile err | taper (base/rim) app / ref | handle path err | thick x | width x | ΔE out / in / handle | IoU vs mask (ref's) |
|---|---|---|---|---|---|---|---|---|---|
| moomin-stripes-a | yes | 16.0 / 19.8 | 10.2 % | 0.51 / 0.84 | 0.031 | 1.17 | 0.90 | 29 / 1 / 1 | 95.4 % (96.7) |
| moomin-grass-green | yes, no handle | 17.8 / 1.1 | 9.0 % | 0.81 / 0.84 | - | - | - | 4 / 91 / 45 | 83.5 % (97.5) |
| ibm | refused | - | - | - | - | - | - | - | 0 (97.2) |
| white-signature | yes | 1.4 / 4.5 | 4.9 % | 0.63 / 0.78 | 0.062 | 0.87 | 1.02 | 0 / 4 / 18 | 94.2 % (98.2) |
| mustard-tall | yes | 14.4 / 18.2 | 4.4 % | 0.52 / 0.52 | 0.018 | 1.30 | 1.29 | 2 / 1 / 32 | 95.3 % (98.0) |
| diner-shadow | yes | 8.5 / 20.1 | 20.4 % | 0.41 / 0.88 | 0.086 | 0.95 | 1.04 | 32 / 3 / 32 | 94.0 % (98.2) |
| enamel-blue-rim | yes | 29.6 / 28.2 | 5.0 % | 1.07 / 0.95 | 0.058 | 1.26 | 5.79 | 4 / 0 / 3 | 95.0 % (98.7) |
| brown-square-handle | yes | 13.7 / 4.6 | 32.7 % | 1.09 / 0.67 | 0.092 | 1.22 | 1.49 | 9 / 4 / 8 | 92.3 % (96.9) |
| blue-high-angle | yes | 41.5 / 35.6 | 4.0 % | 0.91 / 0.76 | 0.160 | 1.28 | 0.77 | 1 / 87 / 1 | 92.4 % (96.9) |
| white-on-white | yes | 30.1 / 27.4 | 2.5 % | 0.64 / 0.59 | 0.103 | 1.22 | 1.11 | 1 / 13 / 2 | 88.6 % (97.6) |

Means over the 9 read: tilt error 6.5 degrees, profile error 10.3 % of the rim radius, handle
path 0.076 of the height, thickness x1.16, width x1.68, ΔE outside 9 / inside 23 / rim 30 /
handle 16; silhouette IoU 83.1 % over all ten (the references: 97.6 %), app vs reference
silhouette 91.6 %. Profile error and taper compare the shapes in the mug's own units, so a
wrong tilt that the outline hides (diner, brown) shows up here even when the IoU looks fine.

## Residual doubts (per mug in each reference's `doubts`)

- Handle width across its plane is assumed in level views (ibm, white-signature, mustard,
  diner, brown); fitted from the top face in the high views.
- The two Moomin fits share one body but disagree on the handle's in-plane thickness by ~15 %.
- ibm's base is hidden in bubble wrap (height up to ~3 % short).
- Floor, foot ring and recess are never visible: typical values.
- Colours are the photo's lit glaze, not white-balanced; dim or warm photos (diner) read darker
  than the real glaze.
