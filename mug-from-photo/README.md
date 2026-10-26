# Mug from photo

One side-on photo of a mug in, a 3D model out that can be **3D printed** at a good
size. It is built, shown and kept entirely in the browser, as a static site with no
server and no network calls.

Status: **first version.**
- The photo is read without machine learning (the baseline the trained model must beat).
- Every model is built as one watertight, printable solid, and shown as a glazed mug on
  a table: baked ambient occlusion, soft shadows, the photo's print wrapped around.
- Generating is shown step by step: the photo appears, is scanned and traced, and the
  mug prints up out of it.
- Downloads: 3MF, STL and GLB.
- The UI is Swedish (a hard rule, see the repository's CLAUDE.md).

The plan is in [docs/gameplan.md](docs/gameplan.md).

## Try it

```bash
python3 -m http.server 8765 --bind 127.0.0.1 --directory mug-from-photo/app
```

Then open <http://127.0.0.1:8765>. Pick an example photo, upload your own, or drop one
anywhere on the page. The `app/` folder is the whole site, so it can be published as
it is (GitHub Pages or any static host).

## Layout

```
mug-from-photo/
├── README.md
├── docs/
│   ├── gameplan.md             approach, phases, budgets, how we'll know it works
│   └── muminmamma.png          a render
├── app/                        the static site: open index.html through any web server
│   ├── index.html
│   ├── examples/               example photos (Wikimedia Commons, credited in manifest.json)
│   ├── vendor/                 pinned three.js 0.186.1 and manifold-3d 3.5.4, with SHA256SUMS
│   └── src/
│       ├── main.js             the page: a click starts a generation, shown step by step
│       ├── style.css
│       ├── description/        mug/1: the schema, validation, and 8 example shapes
│       ├── capture/            photo in, upright (EXIF), at reading and texture sizes
│       ├── pipeline/           the background worker (read, build, shade) and its client
│       ├── reading/            photo → mug/1
│       │   ├── photo-reader.js     cut the mug out, find axis and handle side, read colours, the gates
│       │   ├── body-fit.js         fit profile and camera tilt to the outline (analysis by synthesis)
│       │   └── handle-fit.js       fit a smooth parametric handle to the handle's pixels
│       └── building/           mug/1 → printable solid and what you see
│           ├── solid.js            revolve the body, sweep the handle, union (manifold), print scale
│           ├── printability.js     the print checks: walls, floor, handle, overhangs, finger gap, bed
│           ├── export.js           3MF and STL, byte-for-byte reproducible
│           ├── occlusion.js        ambient occlusion baked per vertex from the exact shape
│           ├── print-texture.js    the photo projected back onto the mug, back mirrored (display only)
│           └── viewer.js           three.js scene: glaze, shadows, the print-up reveal
├── eval/run-photos.mjs         read every example photo and report (and draw overlays)
└── tests/                      node --test: building and reading
```

## How it works

1. **Reading.** The mug is cut out of the photo two ways:
   - by colour, against the background's colours learned from the border;
   - by edges, flooding the background in from the border.

   Each cut-out is read in full: the axis, which side the handle is on, then the body.
   The body is fitted by drawing the outline that a guessed profile and camera tilt
   would make (a union of ellipses), and correcting the guess until the drawing
   matches the photo, with a smoothness prior so ragged cut-outs don't make the wall
   zigzag. The handle is fitted the same way: a smooth parametric handle (attachment
   heights, reach, C or D shape, lean, thickness) drawn into the image and adjusted
   until it covers what sticks out beyond the fitted body.

   The cut-out whose fitted mug explains its outline best wins. The photo is turned
   away if none fits well, or if the body is too wide and flat to be a side view.
2. **Building.** The profile is revolved into a body with real wall thickness, a
   rounded rim and an inner floor fillet. The handle is swept as a tube with its ends
   sunk into the wall. Both are unioned with manifold, so the result is always one
   watertight solid.
3. **Printing.** The solid is scaled so its longest side is the chosen size (80 mm by
   default). Anything below the printing minimums is thickened, and the report says what changed:
   - wall 1.6 mm;
   - floor 2 mm;
   - handle 4 × 5 mm.

   Overhangs, a too-small finger gap, a narrow base or an oversized print come with a warning.

## Precision, today

| | Result |
|---|---|
| Drawn test mugs (8 shapes, tilts 0–25°, handle either side) | profile within 0.1–1.3% of the rim radius on average, tilt within 1.5°, handle attachments within 0.1 of the height |
| Example photos | 6 of 9 single-mug side views read: both Moomin mugs and four metal or enamel mugs, 5 of them with their handle (the sixth runs off the frame). Several mugs and a top view are turned away |
| Not yet | white on white, folded wire handles, perspective (the model assumes a distant camera) |
| Speed (M3) | reading 0.4–0.8 s, building 0.15 s, shading 0.1 s, all in a background worker; about 4 s from click to finished mug including the animations |

## Commands

```bash
node --test mug-from-photo/tests/*.test.mjs   # building and reading tests
node mug-from-photo/eval/run-photos.mjs    # read the example photos (needs ImageMagick); --candidates, --overlays <dir>
```
