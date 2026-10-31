# Hand-made reference mugs

Ten real mugs from photos we hold with known licences, five of the owner's own cups with
tape-measured sizes, and fifteen real, identifiable cups sized to their published measurements
(maker or museum record, 2026-10-31; below): thirty in all, each measured by hand from its photo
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
│   ├── seed.mjs                a first reference read off the mask (tilt, axis, scale from the published size, profile, handle)
│   ├── make-masks.py           masks for photos/: the teacher (BiRefNet-lite, CPU) plus the hand edits in masks/edits.json
│   ├── nelder-mead.js          the optimiser fit.mjs uses
│   └── context.js              loading a reference with its photo and mask; IoU
├── scoring/
│   ├── score-app.mjs           the app's reading (read-mug.js, shipped cut-out model) against the references
│   └── baseline.json           the recorded baseline (score-app.mjs --record)
├── photos/                 the fifteen published-size cups' photos not in eval/gold (1600 px, metadata stripped)
├── masks/                  their masks (make-masks.py) and edits.json: each photo's hand edits and why
├── own/                    the owner's own cups (photographed at home, 900 px, metadata stripped)
│   ├── photos/                 the side views IMG_8007-8011 (the tape photos are not in git)
│   └── masks/                  their silhouettes, made here (cut-out model, refined by colour, hand cuts at the base)
└── mugs/
    ├── mugs.json               every id and why each was picked (ten from photos, five own-* cups, fifteen published-size cups)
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
node mug-from-photo/eval/handmade/scoring/score-app.mjs --learned --overlays [ids...]  # + outlines: mask green, reference cyan, app magenta -> eval/out/references/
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
held then; white-on-white was the nearest shape. Two espresso-size cups (vb-bouquet-mocha,
driehoek-laren) are among the fifteen added on 2026-10-31.

## The owner's own cups (own-*, 2026-10-27)

The first references with real measured sizes: the owner's cups, photographed at home, with a
tape measure on top-down photos (cm scale read; inch scale as a cross-check). No photo shows
a height: it is derived from the fitted body (rim diameter / height) and the measured rim.
The side views' masks were made here (own/masks): the shipped cut-out model's mask, refined
by colour at double resolution, opened, and cut by hand where it ran into the dish rack or the
cutting board, and along the base in the shadow (checked on gridded crops).

| id | photo | tape (cm scale) | derived | IoU | camera |
|---|---|---|---|---|---|
| own-beige | IMG_8011 | rim 120 mm (±2, IMG_8012); foot ring 74 mm (±3, IMG_8013); handle end 28 mm beyond the rim (IMG_8015), 33 mm beyond the wall at the handle root (IMG_8014) | height 88.6 mm | 97.1 % | tilt 23, 9.3 heights |
| own-blue-band | IMG_8009 | rim 93 mm (±2, IMG_8016); foot 51 mm (±3, IMG_8018); lower body ~69 mm (IMG_8017, parallax) | height 74.3 mm | 96.9 % | tilt 26, 5.9 heights |
| own-aubergine-a | IMG_8008 | rim 113 mm (±3, IMG_8019); foot 65 mm (±3, IMG_8020) | height 96.3 mm | 96.0 % | tilt 24, 5.6 heights |
| own-aubergine-b | IMG_8010 | same cup, same body | | 96.1 % | tilt 25, 7.1 heights |
| own-swedish-grace | IMG_8007 | none; catalog (Rörstrand Swedish Grace 30 cl: 90 mm high, 90 mm long) | rim 92.7 mm | 98.9 % | tilt 31, 2.6 heights |

The measured foot was held fixed (with a 0.09 base rounding) and the camera and the rest of
the profile fitted around it. For the beige cup that fits better than the outline alone
(97.1 % against 95.8 %: the outline fit had put the foot at 60 mm). For the blue-band and
aubergine cups the side view wants the lower body narrower than the measured foot: the
models pinch in just above the foot (a foot that steps out). This is the one open conflict
between tape and photo. The inner front edge of each rim was marked by hand (photo.marks);
without it the camera's tilt came out 5-10 degrees too low. Lens distortion was not fitted
(iPhone photos are corrected; a free k1 ran to its bound and only absorbed shape errors).
Colours: the photos are dim and warm; the glazes were read where lit and white-balanced
against the lit counter, or from the better-lit top views, or by eye (Swedish Grace), so the
app's colour scores against these five mostly measure the light, not the reader.

Open questions for the owner (each would make a reference exact):
- every cup: the height, table to rim;
- beige: the handle's outer end to the rim's outer edge again, straight out from the side (28 or 33 mm?), and the handle's thickness and width;
- blue-band and aubergine: the diameter just above the foot (does the foot step out?), and the widest diameter of the belly;
- aubergine: the rim again with the hook hooked over the rim (the hook overhung by ~3 mm);
- Swedish Grace: rim diameter and height, and whether it is the Rörstrand Swedish Grace mug (the catalog lists width 115 mm);
- handles: thickness and width at the middle.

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

Real size: of the first fifteen only the Moomin mugs' is known (Teema 0.3 l, catalog/products.json and 1stdibs: 81 mm
tall, 83 mm rim, 70 mm base, 110-112 mm with the handle); the Moomin bodies are built to it. The other GLBs
of the first fifteen are scaled to 100 mm tall (the own-* cups and the fifteen published-size cups are at their real height).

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

## Fifteen cups sized to published measurements (2026-10-31)

Real, identifiable products whose sizes are published, picked for where the app is weak: a
print next to the handle, teacups on saucers, a footed cup, a glass cup, espresso-size cups,
squat wide cups, a tall latte-style mug, strongly tapered cups, unusual handles, dark glazes,
a busy setting and a view from above. None of the photos is in the training data: each was
checked against `training/real-manifest.json`, `labels.jsonl`, `own-manifest.json` and the
Open Images, LVIS, Openverse and MugData sources (same file or URL). No maker or shop
photos: every photo is from Wikimedia Commons under CC BY-SA.

Sizes: three are the maker's own product pages (Denby, Iittala, Marimekko). Makers rarely
publish sizes for cups they no longer sell, so the other twelve use Museum Rotterdam's
collection records, which give the measured height, width (with the handle) and diameter of
the very object in the photo (`realSize.sources` in each reference has the URL and what it
says). One is by an unrecorded maker (the footed goblet). Every body is built to its
published rim diameter / height (`seed.mjs`, then `fit.mjs --keep-rim`); the camera, the wall
below the rim and the handle were fitted to the photo. The wall at the rim is a typical value
for the material (the inner-rim marks sit too close to the outer ones to measure it). The GLBs
are at the published height. Colours: `measuring/colours.mjs`; prints are not modelled.

| id | covers | sizes, mm (source) | photo, credit, licence | handle | IoU |
|---|---|---|---|---|---|
| denby-azure | tall stoneware beaker narrowing to its base, two-tone reactive glaze, big C handle left, close camera from above, real table and wall | H 105, rim 90, 120 with handle, 330 ml ([maker](https://www.denbypottery.com/product/Azure-Coffee-Beaker-Mug-123010018)) | [-2019-09-16 Denby ΄Azure΄ Coffee mug (1).JPG](https://commons.wikimedia.org/wiki/File:-2019-09-16_Denby_%CE%84Azure%CE%84_Coffee_mug_(1).JPG), Kolforn, CC BY-SA 4.0 | left | 94.9 % |
| teema-cup-yellow | squat, wide, straight-tapered cup, ring handle, yellow on yellow with the matching plate right behind it | H 61, rim 80, 105 with handle, 220 ml ([maker](https://www.iittala.com/en-gb/tableware/drinkware/mugs-and-cups/teema-cup-022l-white-1005482)) | [Teema Kaj Franck.jpg](https://commons.wikimedia.org/wiki/File:Teema_Kaj_Franck.jpg), Nasjonalmuseet, CC BY-SA 4.0 | right | 98.6 % |
| marimekko-oiva | print running up to the handle, D handle left, three mugs on a dark reflecting table (busy setting), nearly level | H 95, rim 80, 250 ml ([maker](https://www.finnishdesignshop.com/en-gb/product/oiva-mug-2-5-dl-white)) | [Marimekko Mukit.jpg](https://commons.wikimedia.org/wiki/File:Marimekko_Mukit.jpg), Grigur, CC BY-SA 4.0 | left | 95.5 % |
| vb-bouquet-mocha | espresso (mocha) size, tapered, flower print beside the handle, on a saucer | H 60, rim 67, 87 with handle, saucer 135 ([museum record](https://museumrotterdam.nl/collectie/item/90792-4.A-B)) | [Kop met schotel van Van Nelle, mokkaservies ‘Bouquet’, objectnr 90792-4.A-B.JPG](https://commons.wikimedia.org/wiki/File:Kop_met_schotel_van_Van_Nelle,_mokkaservies_‘Bouquet’,_objectnr_90792-4.A-B.JPG), Museum Rotterdam, CC BY-SA 3.0 | right | 97.9 % |
| kristalunie-glass | clear pressed glass, squat and wide, angular handle, on a glass saucer | H 51, rim 92, 110 with handle, saucer 150 ([museum record](https://museumrotterdam.nl/collectie/item/50534-A-B)) | [Bewerkte glazen kop en schotel “KRISTALUNIE MAASTRICHT”, objectnr 50534-A-B.JPG](https://commons.wikimedia.org/wiki/File:Bewerkte_glazen_kop_en_schotel_“KRISTALUNIE_MAASTRICHT”,_objectnr_50534-A-B.JPG), Museum Rotterdam, CC BY-SA 3.0 | right | 91.5 % |
| winterling-coffee-time | flared coffee cup with a tree print, on a saucer | H 70, rim 70, 90 with handle, saucer 140 ([museum record](https://museumrotterdam.nl/collectie/item/90843-2.A-B)) | [Hoge koffiekop (A) en schotel (B) van Van Nelle, afbeelding van blauwe bomen op kop en blauwe lijn op schotel, deel van vier kop en schotels ‘Coffee Time’, objectnr 90843-2.A-B.JPG](https://commons.wikimedia.org/wiki/File:Hoge_koffiekop_(A)_en_schotel_(B)_van_Van_Nelle,_afbeelding_van_blauwe_bomen_op_kop_en_blauwe_lijn_op_schotel,_deel_van_vier_kop_en_schotels_‘Coffee_Time’,_objectnr_90843-2.A-B.JPG), Museum Rotterdam, CC BY-SA 3.0 | right | 96.7 % |
| mitterteich-brasilia | dark (black) glaze outside, turquoise inside, wide bowl from 23 degrees, black on a black saucer | H 63, rim 75, 100 with handle, saucer 133 ([museum record](https://museumrotterdam.nl/collectie/item/90889-1.A-B)) | [Kop (A) en schotel (B) van Van Nelle, zwarte buitenkant en mintgroene binnenkant, deel van set van twee kop en schotels ‘Brasilia’, objectnr 90889-1.A-B(1).JPG](https://commons.wikimedia.org/wiki/File:Kop_(A)_en_schotel_(B)_van_Van_Nelle,_zwarte_buitenkant_en_mintgroene_binnenkant,_deel_van_set_van_twee_kop_en_schotels_‘Brasilia’,_objectnr_90889-1.A-B(1).JPG), Museum Rotterdam, CC BY-SA 3.0 | right | 94.6 % |
| driehoek-laren | espresso-size, narrow and tall, ridge below the rim, scrolled handle, one dark green glaze, on a saucer | H 72, rim 60, 76 with handle, saucer 131 ([museum record](https://museumrotterdam.nl/collectie/item/88106-1.A-B)) | [Felgroene kop (A) en schotel (B), model Laren, objectnr 88106-1.A-B(1).JPG](https://commons.wikimedia.org/wiki/File:Felgroene_kop_(A)_en_schotel_(B),_model_Laren,_objectnr_88106-1.A-B(1).JPG), Museum Rotterdam, CC BY-SA 3.0 | right | 97.5 % |
| kronester-swing | strongly tapered conical cup (a V), line print running to the handle, on a saucer | H 68, rim 85, 105 with handle, saucer 143 ([museum record](https://museumrotterdam.nl/collectie/item/90864-1.A-B)) | [Kop en schotel van Van Nelle met zwarte lijn en blauwe driehoek, deel van drie kop en schotels ‘Swing’, vanaf 1991 ‘Bologna’, objectnr 90864-1.A-B(1).JPG](https://commons.wikimedia.org/wiki/File:Kop_en_schotel_van_Van_Nelle_met_zwarte_lijn_en_blauwe_driehoek,_deel_van_drie_kop_en_schotels_‘Swing’,_vanaf_1991_‘Bologna’,_objectnr_90864-1.A-B(1).JPG), Museum Rotterdam, CC BY-SA 3.0 | right | 98.2 % |
| mitterteich-wigwam | squat, very wide breakfast bowl (rim 1.76 x the height), coloured band at the rim, on a saucer | H 50, rim 88, 115 with handle, saucer 145 ([museum record](https://museumrotterdam.nl/collectie/item/90890-1.A-B)) | [Kop (A) en schotel (B) van Van Nelle, wit porselein met kleurrijk decor, deel van twee identieke kop en schotels ‘Wigwam’, objectnr 90890-1.A-B(1).JPG](https://commons.wikimedia.org/wiki/File:Kop_(A)_en_schotel_(B)_van_Van_Nelle,_wit_porselein_met_kleurrijk_decor,_deel_van_twee_identieke_kop_en_schotels_‘Wigwam’,_objectnr_90890-1.A-B(1).JPG), Museum Rotterdam, CC BY-SA 3.0 | right | 94.3 % |
| brown-footed-goblet | footed goblet (stem and wide foot), tall latte/Irish-coffee shape, dark brown glaze with a cream band, high ring handle | H 130, rim 70, 98 with handle ([museum record](https://museumrotterdam.nl/collectie/item/82104-A)) | [Donkerbruine aardewerken beker op standvoet, objectnr 82104-A.JPG](https://commons.wikimedia.org/wiki/File:Donkerbruine_aardewerken_beker_op_standvoet,_objectnr_82104-A.JPG), Museum Rotterdam (the object's maker is not recorded), CC BY-SA 3.0 | right | 95.9 % |
| kronester-cafe-florian | straight mug with a busy printed scene all round, up to the handle | H 75, rim 72, 97 with handle ([museum record](https://museumrotterdam.nl/collectie/item/89525-1)) | [Beker van Van Nelle met afbeelding Café Florian, objectnr 89525-1.JPG](https://commons.wikimedia.org/wiki/File:Beker_van_Van_Nelle_met_afbeelding_Café_Florian,_objectnr_89525-1.JPG), Museum Rotterdam, CC BY-SA 3.0 | right | 97.4 % |
| grocier-prins-alexander | tulip cup with an angular, square-cornered handle, on a deep saucer | H 85, rim 87 (read, see doubts), 112 with handle, saucer 155 ([museum record](https://museumrotterdam.nl/collectie/item/91479-A-B)) | [Kop (A) en schotel (B) met blauw logo deelgemeente Prins Alexander, objectnr 91479-A-B.JPG](https://commons.wikimedia.org/wiki/File:Kop_(A)_en_schotel_(B)_met_blauw_logo_deelgemeente_Prins_Alexander,_objectnr_91479-A-B.JPG), Museum Rotterdam, CC BY-SA 3.0 | right | 97.0 % |
| royal-canterbury-satsuma | flared, footed bone-china teacup, gold rim, ornate scroll handle with a thumb spur, on a saucer | H 70, rim 80, 110 with handle, saucer 130 ([museum record](https://museumrotterdam.nl/collectie/item/90872-2.A-B)) | [Kop (A) en schotel (B) van Van Nelle met roze bloemen op kop en schotel, deel van twee identieke kop en schotels “Satsuma”, objectnr 90872-2.A-B.JPG](https://commons.wikimedia.org/wiki/File:Kop_(A)_en_schotel_(B)_van_Van_Nelle_met_roze_bloemen_op_kop_en_schotel,_deel_van_twee_identieke_kop_en_schotels_“Satsuma”,_objectnr_90872-2.A-B.JPG), Museum Rotterdam, CC BY-SA 3.0 | right | 95.0 % |
| vannelle-horeca | strongly tapered cup seen from 17 degrees, handle hidden behind it, foot visible in the saucer's well (saucer scored) | H 67, rim 77, 100 with handle, saucer 136 ([museum record](https://museumrotterdam.nl/collectie/item/88014-A-B)) | [Kop en schotel met zwarte opdruk Van Nelle´s koffie, objectnr 88014-A-B.JPG](https://commons.wikimedia.org/wiki/File:Kop_en_schotel_met_zwarte_opdruk_Van_Nelle%C2%B4s_koffie,_objectnr_88014-A-B.JPG), Museum Rotterdam, CC BY-SA 3.0 | hidden (behind) | 98.1 % |

**Masks.** Photos that are not in eval/gold went through `measuring/make-masks.py`: the
teacher (BiRefNet-lite, as for the gold set) and then the hand edits in `masks/edits.json`,
each with why. The Teema cup's matching plate stands behind it and was cut along the cup's
back rim and wall; the glass cup's handle opening, which the teacher filled, was cut.

**Saucers.** A saucer hides the foot of a cup seen from the side. For nine cups every row
from where the saucer's back rim meets the cup down is cleared in the mask and listed in
`photo.ignore`, so it is neither fitted nor scored; there the body's lower part follows the
published height and the slope above it, and the base was checked by eye on the check
picture. vannelle-horeca is seen from higher up and its foot stands visibly in the saucer's
well, so its cup was traced back in and nothing is ignored: there the saucer is scored as
background, which tests whether the app keeps the saucer out of the cup.

**Seeds.** `measuring/seed.mjs` reads a first reference off the mask, the way the first
fifteen were read by hand: tilt from the rim-front mark, the rim's ends and axis, the scale
from the published rim diameter / height, the profile at 12 heights, and the handle from rays
out of its hole. Where the handle reaches the rim's height the axis comes from the top rows,
or by hand (`--axis`, read off the rim's ends on a grid). Each rim-front mark was read on a
gridded crop and checked against the rim ellipse through the outline's free end (a printed
line on kronester-swing had first been taken for the rim).

**Where the photo and the record disagree** (also in each reference's `doubts`):
- see each reference's `doubts`: Denby, Marimekko, Wigwam, Brasilia and Satsuma show cups 4-10 % lower than the published height over rim; Prins Alexander's rim is read from its saucer; Kristalunie's rim is the record's depth.

**The app on these fifteen (2026-10-31, `score-app.mjs --learned`, not recorded: `baseline.json`
stays the 2026-10-27 run).** Per mug: tilt error (degrees) / profile error (share of the rim
radius) / silhouette IoU against the mask. "refused" counts as IoU 0.

| id | the app today (shipped cut-out) | candidate repvit-night (`--cutout-model`) |
|---|---|---|
| denby-azure | 13.6 / 17.3 % / 92.1 % | 12.1 / 16.0 % / 92.2 % |
| teema-cup-yellow | refused | 0.5 / 0.6 % / 96.0 % |
| marimekko-oiva | 0.6 / 6.0 % / 93.2 % | 0.7 / 7.3 % / 95.6 % |
| vb-bouquet-mocha | refused | 1.0 / 4.6 % / 96.5 % |
| kristalunie-glass | refused | 6.6 / 12.0 % / 90.6 % |
| winterling-coffee-time | refused | 6.2 / 2.9 % / 93.9 % |
| mitterteich-brasilia | 9.3 / 32.1 % / 53.3 % | 3.6 / 6.4 % / 92.2 % |
| driehoek-laren | refused | 1.0 / 3.7 % / 95.3 % |
| kronester-swing | refused | 12.2 / 12.4 % / 96.6 % |
| mitterteich-wigwam | 8.9 / 44.1 % / 53.2 % | 8.2 / 33.0 % / 90.1 % |
| brown-footed-goblet | 2.8 / 7.5 % / 89.2 % | 13.6 / 7.0 % / 84.9 % |
| kronester-cafe-florian | 6.2 / 6.3 % / 97.1 % | 12.9 / 17.1 % / 97.3 % |
| grocier-prins-alexander | refused | 5.9 / 14.4 % / 95.7 % |
| royal-canterbury-satsuma | 6.1 / 35.9 % / 56.9 % | refused |
| vannelle-horeca | 7.2 / 9.5 % / 95.6 % | 0.3 / 5.0 % / 94.6 % |
| **the first fifteen** | 15 read; tilt 3.4, profile 7.9 %, IoU 94.4 % | 15 read; tilt 4.8, profile 8.0 %, IoU 95.1 % |
| **these fifteen** | 8 read; tilt 6.8, profile 19.8 %, IoU 42.0 % | 14 read; tilt 6.1, profile 10.2 %, IoU 87.4 % |

The app today refuses seven of the new cups, six of them on saucers ("too wide and flat for a
side view", "doesn't look like a cup seen from the side"): its cut-out takes the saucer with
the cup. Where it does read a saucer cup (brasilia, wigwam, satsuma) the saucer becomes the
cup's lower half (IoU 53-57 %, profile 32-44 %). The candidate keeps the saucer out on all
but satsuma (refused) and wigwam (profile 33 %), and reads the glass cup. Both are weakest on
the close, high Denby shot (tilt 12-14 degrees off), and the candidate's tilt is worse than
today's on the goblet, Florian and Swing (12-14 degrees).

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
| own-beige | refused | - | - | - | - | - | - | - | 0 (97.2) |
| own-blue-band | yes | 8.0 / 25.9 | 11.6 % | 0.54 / 0.69 | 0.084 | 1.06 | 1.51 | 54 / 49 / 49 | 94.6 % (96.9) |
| own-aubergine-a | yes | 10.4 / 24.1 | 14.1 % | 2.31 / 0.70 | 0.081 | 1.01 | 1.19 | 9 / 40 / 9 | 94.9 % (96.0) |
| own-aubergine-b | yes | 25.3 / 25.0 | 3.1 % | 0.43 / 0.70 | 0.021 | 1.23 | 1.43 | 8 / 34 / 8 | 94.2 % (96.1) |
| own-swedish-grace | yes | 21.6 / 30.9 | 6.5 % | 0.48 / 0.48 | - | - | - | 50 / 59 / 50 | 97.4 % (98.9) |

Means over the 13 read (of 15): tilt error 7.7 degrees, profile error 9.9 % of the rim radius, handle
path 0.072 of the height, thickness x1.14, width x1.59, ΔE outside 16 / inside 30 / rim 34 /
handle 20; silhouette IoU 80.8 % over all 15 (the references: 97.4 %), app vs reference
silhouette 92.7 %. Profile error and taper compare the shapes in the mug's own units, so a
wrong tilt that the outline hides (diner, brown) shows up here even when the IoU looks fine.

## Residual doubts (per mug in each reference's `doubts`)

- Handle width across its plane is assumed in level views (ibm, white-signature, mustard,
  diner, brown); fitted from the top face in the high views.
- The two Moomin fits share one body but disagree on the handle's in-plane thickness by ~15 %.
- ibm's base is hidden in bubble wrap (height up to ~3 % short).
- Floor, foot ring and recess are never visible: typical values.
- Colours are the photo's lit glaze, not white-balanced; dim or warm photos (diner) read darker
  than the real glaze.
