# keyboard-from-photo

One photo of a keyboard in, a 3D keyboard out, in the browser. A new part, built on the same
principles as [mug-from-photo](../mug-from-photo/README.md): a hand-checked gold set first, then
every change scored against it and kept only when the numbers get better.

The site is **SeeTangent** (SeeKopp's sibling), live at https://tangent-xgm.pages.dev/ (Cloudflare
Pages project `tangent`, deployed by hand with the commands below), on the shared shell (`web-shell/`):
SeeKopp's design, header, footer, stage and about page, with its own logo, texts and examples.
SeeLab (`landing-page/`) links both.

Status: the gold set (photos, checked masks), 3D reference keyboards that build themselves key by
key, the site, whose examples are those references, and the models that read one's own photos in the
browser (`app/models/`): the layout, every key's print, the colours and the personal parts. Where the
work stands: [docs/handoff.md](docs/handoff.md).

    python3 keyboard-from-photo/dev-server.py                     # the site locally, port 4818
    mug-from-photo/training/.venv/bin/python keyboard-from-photo/publishing/make-setting.py      # the desk, when it changes
    mug-from-photo/training/.venv/bin/python keyboard-from-photo/publishing/make-examples.py
    mug-from-photo/training/.venv/bin/python keyboard-from-photo/publishing/make-standard.py
    mug-from-photo/training/.venv/bin/python keyboard-from-photo/publishing/make-about.py
    node keyboard-from-photo/publishing/build.mjs
    (cd keyboard-from-photo/publishing && npx wrangler@3.114.0 pages deploy ../dist --project-name tangent --branch main)   # from there: wrangler.toml has the sharing's bindings
Start with [docs/handoff.md](docs/handoff.md): where the work stands and what comes next. Whoever
works here updates its "Now" section at the end of every session. The fixed plan (model, judges,
renders, machines, the loop) is [docs/gameplan.md](docs/gameplan.md). Then
[docs/goal.md](docs/goal.md) and [docs/approach.md](docs/approach.md).

## Layout

```
keyboard-from-photo/
├── README.md              this map
├── LICENSE                MIT, for the code (scope: the main README)
├── docs/
│   ├── handoff.md         where the work stands, what comes next, how to run it: read first, update last
│   ├── gameplan.md        the fixed plan: two passes, the judges, the renders, the machines, the loop, the targets
│   ├── reading-contract.md  what the reading model must output for the exact keyboard and build, and what is left
│   ├── second-pass.md     the plan for reading key by key: the board straightened at 1536 px, a key reader per cap
│   ├── path-traced-photos.md  the Blender Cycles share of the synthetic photos: plan, what is built (training/synth/cycles/),
│   │                      the 50-board trial (exact port, labels checked), how the continuous run on the 5070 starts
│   ├── pass-two-renders.md  the plan (not run) for the second pass's 2048 px renders: per-key labels, straightening
│   │                      and pass 1's corner error applied at crop time, the runs and their cost
│   ├── studio-speed.md    how to make training on the Mac Studio faster: where a step's time goes, what was found, the plan
│   ├── free-shapes.md     the plan for reading any keyboard's geometry (free key arrays, bodies, curved wells) instead of
│   │                      choosing a layout from the list
│   ├── goal.md            what the gold set must hold before anything is built; the named boards
│   ├── sweclockers-study.md  the owner's study of what Swedish keyboard owners use: the priorities
│   ├── taxonomy.md        how keyboards are categorised (form, layout, keys, keycaps, switches, case), with sources
│   ├── colours.md         the cap colours: how a cap gets its own, which boards come out wrong, how to fix each kind
│   └── approach.md        how this part works and which of the project's tools it uses
├── dev-server.py          the site locally (web-shell's server), or --dist the built one
├── app/                   the site: open index.html through any web server
│   ├── index.html         the stage (shared markup), the examples; the shared header and footer
│   ├── delade.html        Delade: the keyboards visitors shared (src/sharing/gallery.js)
│   ├── 404.html  what a missing address answers with
│   ├── hur-funkar-det.html, licenser.html  made by publishing/make-about.py from the records, never by hand
│   ├── site.json          the shared header and footer's contents: logo, name, motto, menu, facts
│   ├── src/main.js        reading an example (scan, trace, stamp), the photo's flight, the 3D build; one's own photo
│   │                      read and built in the browser (fromPhoto); fromDescription for any keyboard/1 description
│   ├── src/fetch-again.js the files the page cannot do without, asked for again when the network drops them
│   ├── src/building/      THE keyboard builder (the only one): a keyboard/1 description -> the animated GLB on the
│   │                      desk; the page runs it in the browser, everything else through building/ in Node
│   │   ├── build-keyboard.js   the chain: toRef -> build -> atlas -> toGlb -> mergeSetting; loadKit (the page's data)
│   │   ├── build-worker.js     the builder off the page's thread; build-client.js is the page's side of it
│   │   ├── from-description.js  the only way in: expand (layout library, patches), rotated keys, bodies, controls
│   │   ├── model.js       the triangles: case trays and decks, keycaps per profile row, knobs, rollers, decals
│   │   ├── internals.js   what is inside: PCB and plate, MX switches and stabilizers; membranes, domes, scissors
│   │   ├── legends.js     the legend atlas (19 arrangements, marks, decals, custom glyphs and typefaces, icons,
│   │   │                  sticker pictures); raster.js paints it, fonts and all
│   │   ├── photo-print.js decals and special caps' print from the photo, through its fitted camera
│   │   ├── assembly.js    the build's timing (v5); glb.js the GLB (parts, outlines, animation); stl.js the STL (each part a closed
│   │   │                  solid); merge-setting.js the desk
│   │   ├── shapes.js      Mesh, rounded rectangles, prisms, the deck
│   │   ├── python-numbers.js, libm-values.js  the numbers as the builder's first (Python) version made them
│   │   ├── png-encoding.js    PNG without a canvas
│   │   └── data/          copies of description/keycap-profiles.json, mechanisms.json and layouts/ (the test checks
│   │                      they are the originals) and the legend fonts (fonts/: Noto Sans; eight OFL typefaces and
│   │                      Font Awesome Free for custom caps, fetched only when used; sources.json, icons.json, licences/)
│   ├── src/reading/       the reader in the browser: reader-net.js (the network in JS, Pillow's resize, readPhoto),
│   │                      reader-gpu.js (the same on WebGPU), describe.js (the one describe()), reader-worker.js
│   │                      and reader-client.js (it runs in a worker, which loads the model once the page is idle),
│   │                      letters.js (pass 2 on ISO readings: aligner, fit, the keys right of P, L and 0 read, the
│   │                      language their letters name; both networks on WebGPU where it runs), place-gpu.js (the
│   │                      fit's correlation over its 125 scales on WebGPU), split-letters.js (pass 2 on split boards:
│   │                      each half laid by itself, then its caps' colours and missing caps only)
│   ├── models/reader/     the trained reader for the page: model.json, model.bin (training/reader/export-js.py)
│   ├── models/pass-two/   pass 2's aligner and key reader for letters.js: {aligner,keys}.{json,bin} (training/keys/export-js.py)
│   ├── src/sharing/       the Dela button's side (share.js: shrink to 384 px, send, take back, load ?delad=) and gallery.js
│   ├── src/style.css      only what differs from the shared stage: the key trace, the 3D view element
│   ├── examples/          the 3D gold as examples, on the desk: photo, thumb, model.glb, trace.json (make-examples.py)
│   ├── standard/          the standard keyboard built for one's own photo: model.glb, description.json (make-standard.py)
│   ├── scene/             the gaming desk the keyboards are shown on: setting.glb, environment.hdr (make-setting.py)
│   ├── about/             the Hur funkar det page's step pictures (make-about.py)
│   ├── vendor/            model-viewer 3.5.0 (Apache 2.0), pinned, SHA256SUMS: the 3D view until web-shell's viewer
│   └── icon.svg, favicon.ico, apple-touch-icon.png, icon-*.png, og.jpg, manifest.webmanifest
├── tests/
│   ├── test_descriptions_build.py   descriptions alone (with the photo) rebuild the models byte for byte; sparse ones,
│   │                      key states, special caps and colour roles build right (through building/builder.py)
│   ├── test_personalise.py   the personalise step: nothing before its first seed, valid boards, honest key labels
│   ├── test_free_keys.py   the free key array's geometry (eval/end-to-end/free_keys.py): cap tops on the board and back,
│   │                      sizes snapped, rows, the pitch measured on turned or staggered keys, a frame made from the keys
│   ├── test_legend_rules.py  when the key reader's legend replaces the layout's (eval/end-to-end/legend_rules.py)
│   ├── test_accent_colours.py  accent caps from the key reader's colours (eval/end-to-end/accent_colours.py)
│   ├── test_media_row.py   media rows' icons written in only where the key reader sees them (eval/end-to-end/media_row.py)
│   ├── test_split_place.py   a split half's turn and shift found from its fitted centres (eval/end-to-end/split_place.py)
│   ├── test_mask_case.py   the case shaped by step 1's mask (eval/end-to-end/mask_case.py): the mask on the plane, the
│   │                      layout frame from the keys, the outline, the overshoot taken off, kept only when better
│   ├── test_swedish_retail.py   every keyboard Swedish shops sell builds out of the box (catalog/swedish-retail.json): each
│   │                      layout the Nordic listings need, in Swedish, Norwegian and Danish, the letters in their places
│   ├── test_reader_shares.py   train-reader.py --share: a shared set gets its fraction, the rest split by size
│   ├── test_reader_ddp.py   train-reader.py on several GPUs: the distributed weighted sampler deals one draw out
│   │                      between the ranks and keeps the weights' shares; every head gets a gradient every step
│   ├── personal-things.test.mjs   custom legends, icons, stickers, artisans and other sets' caps draw from keyboard/1
│   ├── test_scenarios.py   seeded scenarios (missing, recoloured, swapped, marked, pressed caps; layouts with changes; every product layout) build as described
│   ├── builder-in-javascript.test.mjs   the builder still builds each committed model (and the examples on the desk,
│   │                      the standard keyboard): nodes, animation, positions, extras (`node --test keyboard-from-photo/tests/`)
│   ├── reader-in-javascript.test.mjs   the reader in JS answers as PyTorch, shrinks as Pillow, describes as recorded
│   ├── split-letters.test.mjs   a split board's halves laid on marks, and which caps are coloured
│   ├── letters-in-javascript.test.mjs   pass 2's letters in JS: both networks as PyTorch; on traced gold photos the same
│   │                      keys, case, fit, letter keys and language as Python
│   └── fixtures/          the reader's reference outputs and gold readings (training/reader/export-js.py); pass 2's
│                          (pass-two-*.json, training/keys/export-js.py)
├── building/              how everything outside the page calls the builder: cli.mjs (Node, many jobs per process),
│                          builder.py (the Python client) (own README)
├── sharing/               photo sharing, the site's server (_worker.js: Cloudflare KV + a Workers AI keyboard check): sharing/README.md
├── publishing/
│   ├── build.mjs          app/ -> dist/ with web-shell's builder
│   ├── make-examples.py   eval/references/boards/ -> app/examples/ (each merged into the desk)
│   ├── make-standard.py   description/standard/ -> app/standard/ (on the desk)
│   ├── make-setting.py    the gaming desk, in code (two CC0 textures) -> app/scene/
│   ├── make-about.py      the two generated pages and their pictures, from the records
│   ├── share-card.html    the share image as a page (og.jpg): an example on its desk
│   └── make-icons.sh      the icons from icon.svg, the share image from share-card.html
├── description/           keyboard/1: the JSON Schema, examples and their check (own README)
├── training/              what training needs: openly licensed 3D models of keycaps, cases and keyboards
│                          (sources/models3d.json, every licence; the files in data/, git-ignored) (own README)
├── catalog/               sourced specs of the named and SweClockers-study models (boards.json), every number with its
│                          source, their factory looks for synthetic boards (looks.json), and the keyboards Swedish shops
│                          sell (swedish-retail.json) (own README)
└── eval/
    ├── gold/              the gold set: openly licensed keyboard photos with checked answers (own README:
    │                      photos/, teacher/, masks/, gold.json, make-masks.py, review-sheet.py, make-gallery.py)
    ├── references/        the 3D gold: our own model of each gold keyboard, measured from its photo and
    │                      scored against it (own README)
    ├── end-to-end/        the whole chain scored on the references: the built keyboard put back on the photo, keys
    │                      found and made up, sizes, legends, colours, outline (own README)
    ├── teachers/          which offline mask teacher labels the real training photos, tried on gold (own README)
    ├── looks/             the built models looked at beside their photos: GLBs from kept descriptions, render sheets
    │                      without a browser, a side-by-side viewer (own README; out/ git-ignored)
    ├── fresh-photos/      the shipped reader on 43 public photos it never saw, judged by eye: source, licence and
    │                      verdict per photo (manifest.json), the site's chain in Node (own README; photos/ git-ignored)
    ├── scoreboard.py      every big teacher run and the live r3 side by side on gold and the references, against
    │                      the game plan's targets (from the runs' own scores)
    └── scoreboard.md      what it last wrote
```

Add folders as the work needs them, grouped by responsibility as in mug-from-photo (`app/`,
`training/`, `publishing/`, `tests/`), and keep this map current.

## Project-wide rules that apply here too

From the repository's [CLAUDE.md](../CLAUDE.md): every model call's usage goes to the token
ledger, tagged `keyboard` (a session working here runs `token-accounting/bin/tokenledger tag
keyboard` once; code passes `part="keyboard"`), so the part's share can be told apart; training, rendering and evaluation runs go through `time-tracking/bin/timelog run`;
all UI is in Swedish; nothing on a page shifts as it loads.
