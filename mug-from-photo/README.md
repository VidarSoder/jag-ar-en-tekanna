# Mug from photo (SeeKopp)

The app is called **SeeKopp** (first SeeMugg): kopp eller inte kopp, in the spirit of a certain hot dog app. Its mark is a cup whose opening is an eye.

One side-on photo of a mug in, a 3D model out that can be **3D printed** at a good
size. It is built, shown and kept entirely in the browser, as a static site with no
server and no network calls.

Status: **working, being sharpened.** The focus is a fast 3D mug that looks great in the
browser (not 3D printing).
- A small trained model cuts the mug out; the reader fits its shape and camera.
- The mug is shown glazed on a table: baked ambient occlusion, soft shadows, the photo's
  print wrapped around. It can be downloaded as GLB.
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
anywhere on the page. The `app/` folder is the whole site and runs as it is; for shipping,
`publishing/build.mjs` bundles and minifies it into `dist/` (any static host: Cloudflare
Pages, GitHub Pages). `python3 dev-server.py` serves `app/` locally, `--dist` the build.

## Layout

```
mug-from-photo/
├── README.md
├── LICENSES.md                 every licence: what ships with the page, what training uses (non-commercial is fine: SeeKopp is free)
├── docs/
│   ├── gameplan.md             approach, phases, budgets, how we'll know it works
│   ├── handoff.md              where the work stands and what is next: start here when picking it up
│   └── muminmamma.png          a render
├── dev-server.py               local server: no caching, gzip; app/ or (--dist) the build
├── app/                        the static site: open index.html through any web server
│   ├── index.html              every text and box is here before any script runs
│   ├── hur-funkar-det.html     how it works, with the numbers (made by publishing/make-about.mjs; never by hand)
│   ├── licenser.html           privacy and every source's licence, from the footer (made by publishing/make-about.mjs)
│   ├── fonts/                  Instrument Serif (OFL), cut down (publishing/make-fonts.sh)
│   ├── icon.svg, favicon.ico, apple-touch-icon.png, icon-*.png, manifest.webmanifest
│   ├── og.jpg                  the share image, 1200×630 (made by publishing/make-icons.sh)
│   ├── examples/               example photos and thumbnails, WebP (Wikimedia Commons, credited in manifest.json)
│   ├── about/                  the Hur funkar det page's step pictures and their numbers (publishing/make-about-images.mjs)
│   ├── models/cutout/          the trained cut-out model (training/export-js.py)
│   ├── vendor/                 pinned manifold-3d 3.5.4, with SHA256SUMS
│   └── src/
│       ├── main.js             the page: a click starts a generation, shown step by step
│       ├── style.css               both pages: palette, header, footer, the stage
│       ├── about.css               the Hur funkar det page
│       ├── description/        mug/1: the schema, validation, and 8 example shapes
│       ├── capture/            photo in, upright (EXIF), at reading and texture sizes (in the worker);
│       │                       shrink.js shrinks it as the training photos were (PIL's bilinear)
│       ├── pipeline/           the background worker (read, build, shade, prepare drawing) and its client
│       ├── reading/            photo → mug/1
│       │   ├── read-mug.js         the app's read: the model's cut-out, then the reader's own as fallback
│       │   ├── photo-reader.js     cut the mug out, find axis and handle side, read colours, the gates
│       │   ├── cutout-net.js       the trained cut-out model, run in plain JavaScript
│       │   ├── cutout-gpu.js       the same model on the GPU (WebGPU compute shaders), used where the browser has it
│       │   ├── body-fit.js         fit profile and camera tilt to the outline (analysis by synthesis)
│       │   ├── rim-edge.js         the rim's front edge inside the outline (pins the tilt at the rim)
│       │   └── handle-fit.js       fit a smooth parametric handle to the handle's pixels
│       └── building/           mug/1 → 3D solid and what you see
│           ├── solid.js            revolve the body, sweep the handle, union (manifold), print scale
│           ├── printability.js     the print checks: walls, floor, handle, overhangs, finger gap, bed
│           ├── export.js           3MF and STL (byte-for-byte reproducible), GLB with the print
│           ├── occlusion.js        ambient occlusion baked per vertex from the exact shape
│           ├── print-texture.js    the photo projected back onto the mug, back mirrored (display only)
│           ├── render-mesh.js      what the viewer draws: creased normals, print coordinates, the table shadow
│           └── viewer.js           WebGL 2 directly: glaze, shadow, the print-up reveal, orbit
│       └── reporting/
│           ├── report.js           a failed reading's report, and its photo only when the person sends it
│           └── share.js            a cup shared to the gallery: smaller photo, 3D picture, description, date
├── publishing/
│   ├── build.mjs               app/ -> dist/: minified bundles, CSS inlined, the reports' _worker.js,
│   │                           cache and security headers (a strict content security policy)
│   ├── make-examples.py        example photos to WebP plus thumbnails
│   ├── make-icons.sh           favicon, app icons and the share image
│   ├── make-fonts.sh           the display font, cut down to the characters we use
│   ├── make-about.mjs          the Hur funkar det page from the records (tests/about.test.mjs keeps it true)
│   ├── make-about-images.mjs   one example read as the app reads it, pictured at each step -> app/about/
│   ├── share-card.html         the share image's layout, with a mug rendered by the app
│   └── capture.mjs             screenshot a page in headless Chrome when it is ready
├── eval/
│   ├── gold/                   the gold mugs: photos, verified masks, gold.json (sources, licences, review)
│   ├── gold3d/                 mugs with exact 3D truth (YCB, Google Scanned Objects): measured shapes, rig photos;
│   │                           refine-ycb-masks.py: teacher masks kept where the rig's mask agrees
│   ├── handmade/               ten hand-measured reference mugs (mug-ref/1, GLB, overlays) and the app scored
│   │                           against them: the source of truth for shape, handle and colour (own README)
│   ├── run-gold.mjs            the harness: our fitted mug over the photo, scored against the gold
│   ├── browser-decode.mjs      photos shrunk as the page does: in node (the harnesses' default) and,
│   │                           with --browser-decode, decoded by the page's own code in headless Chrome
│   ├── history.jsonl           every recorded harness run, for the adoption rule
│   ├── run-photos.mjs          the page's example photos read as the page does, against examples-baseline.json:
│   │                           a gate for new models (flags verdicts, handle sides, tapers, tilts that moved)
│   ├── examples-baseline.json  the shipped models' reading of the examples (run-photos.mjs --record)
│   └── measured/               the owner's cups measured with a tape, with iPhone photos of them (camera data kept):
│                               score.mjs reads them and compares the proportions, with and without --camera
├── catalog/                    kinds of mugs, makers and real products with sourced sizes, in a set format (own README)
├── training/                   the cut-out model: data, teacher labels, training on the Mac (own README)
├── reporting/                  what people send (Workers KV): failed readings (photos only when sent, deleted after
│                               90 days) and cups shared to the gallery; the server side and a download script (own README)
└── tests/                      node --test: building, reading, the JavaScript model; browser/: pages to open in each
                                browser (cutout-gpu.html: WebGPU against JavaScript, serve mug-from-photo/ on 8790)
```

## How it works

1. **Reading.** The mug is cut out of the photo two ways:
   - by colour, against the background's colours learned from the border;
   - by edges, flooding the background in from the border.

   Each cut-out is read in full: the axis, which side the handle is on, then the body.
   The body is fitted by drawing the outline that a guessed profile and camera tilt
   would make (a union of ellipses), and correcting the guess until the drawing
   matches the photo, with a smoothness prior so ragged cut-outs don't make the wall
   zigzag. The outline alone barely tells a tall mug seen level from a squat one seen
   from higher up, so the rim's front edge (the lip against the inside) is found inside the
   outline, within the learned tilt's window, and pulls the fit toward the tilt it implies. The handle is fitted the same way: a smooth parametric handle (attachment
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

Measured with the gold set: 25 openly licensed photos (17 plain backgrounds, 8 real
settings, 2 Moomin) with verified silhouettes. The harness renders our fitted mug
through our fitted camera and scores it against the gold silhouette.

| | Result |
|---|---|
| Gold set, full reader | 12 of 25 read, mean IoU 40.7% (a photo turned away scores 0) |
| Gold set, fit from the gold cut-out | 24 of 25 read, mean IoU 91.3%, boundary 0.5–1% on most: **the cut-out is the bottleneck** |
| Drawn test mugs (8 shapes, tilts 0–25°, handle either side) | profile within 0.1–1.3% of the rim radius on average, tilt within 1.5°, handle attachments within 0.1 of the height |
| Example photos | 6 of 9 single-mug side views read: both Moomin mugs and four metal or enamel mugs, 5 of them with their handle (the sixth runs off the frame). Several mugs and a top view are turned away |
| Not yet | white on white, folded wire handles, perspective (the model assumes a distant camera) |
| Speed (M3) | reading 0.4–0.8 s, building 0.15 s, shading 0.1 s, all in a background worker; about 4 s from click to finished mug including the animations |

## Commands

```bash
node --test mug-from-photo/tests/*.test.mjs   # building and reading tests
node mug-from-photo/eval/run-gold.mjs --overlays   # score against the gold set (needs ImageMagick); --record, --gold-cutout, --cutout-dir
node mug-from-photo/eval/run-photos.mjs    # read the example photos; --candidates, --overlays <dir>
```
