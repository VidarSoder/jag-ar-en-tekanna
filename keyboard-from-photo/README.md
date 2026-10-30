# keyboard-from-photo

One photo of a keyboard in, a 3D keyboard out, in the browser. A new part, built on the same
principles as [mug-from-photo](../mug-from-photo/README.md): a hand-checked gold set first, then
every change scored against it and kept only when the numbers get better.

The site is **SeeTangent** (SeeKopp's sibling), live at https://tangent-xgm.pages.dev/ (Cloudflare
Pages project `tangent`, deployed by `.github/workflows/deploy-sites.yml` on every push to main that
touches it), on the shared shell (`web-shell/`):
SeeKopp's design, header, footer, stage and about page, with its own logo, texts and examples.
SeeLab (`landing-page/`) links both.

Status: the gold set (photos, checked masks), 3D reference keyboards that build themselves key by
key, and the site, whose examples are those references. The reading of one's own photos is not
trained yet; the page says so when given one.

    python3 keyboard-from-photo/dev-server.py                     # the site locally, port 4818
    mug-from-photo/training/.venv/bin/python keyboard-from-photo/publishing/make-setting.py      # the desk, when it changes
    mug-from-photo/training/.venv/bin/python keyboard-from-photo/publishing/make-examples.py
    mug-from-photo/training/.venv/bin/python keyboard-from-photo/publishing/make-standard.py
    mug-from-photo/training/.venv/bin/python keyboard-from-photo/publishing/make-about.py
    node keyboard-from-photo/publishing/build.mjs
    npx wrangler@3.114.0 pages deploy keyboard-from-photo/dist --project-name tangent --branch main   # by hand; a push does it
Start with [docs/handoff.md](docs/handoff.md): where the work stands and what comes next. Whoever
works here updates its "Now" section at the end of every session. Then
[docs/goal.md](docs/goal.md) and [docs/approach.md](docs/approach.md).

## Layout

```
keyboard-from-photo/
├── README.md              this map
├── docs/
│   ├── handoff.md         where the work stands, what comes next, how to run it: read first, update last
│   ├── reading-contract.md  what the reading model must output for the exact keyboard and build, and what is left
│   ├── goal.md            what the gold set must hold before anything is built; the named boards
│   ├── sweclockers-study.md  the owner's study of what Swedish keyboard owners use: the priorities
│   ├── taxonomy.md        how keyboards are categorised (form, layout, keys, keycaps, switches, case), with sources
│   └── approach.md        how this part works and which of the project's tools it uses
├── dev-server.py          the site locally (web-shell's server), or --dist the built one
├── app/                   the site: open index.html through any web server
│   ├── index.html         the stage (shared markup), the examples; the shared header and footer
│   ├── hur-funkar-det.html, licenser.html  made by publishing/make-about.py from the records, never by hand
│   ├── site.json          the shared header and footer's contents: logo, name, motto, menu, facts
│   ├── src/main.js        reading an example (scan, trace, stamp), the photo's flight, the 3D build;
│   │                      fromDescription: a keyboard/1 description built in the browser and shown the same way
│   ├── src/building/      the builder's JavaScript twin (eval/references/building/ is the reference): a
│   │                      description -> the animated GLB on the desk, in the browser (build-keyboard.js)
│   │   ├── build-keyboard.js   the chain: toRef -> build -> atlas -> toGlb -> mergeSetting; loadKit (the page's data)
│   │   ├── from-description.js, model.js, internals.js, legends.js, assembly.js, glb.js, merge-setting.js
│   │   │                  one per Python module, same names and order of work
│   │   ├── shapes.js      Mesh, rounded rectangles, prisms (model.py's, shared by model.js and internals.js)
│   │   ├── python-numbers.js, libm-values.js  Python's rounding, modulo, mean and distance, and the Mac libm's
│   │   │                  sin/cos/tan where V8's differ: the same numbers as the Python builder
│   │   ├── png-encoding.js    the atlas as PNG where there is no canvas (Node)
│   │   └── data/          copies of description/keycap-profiles.json, mechanisms.json, layouts/ and the legend
│   │                      fonts (the test checks they are the originals), fetched by the page
│   ├── src/reading/       the reader in the browser: reader-net.js (the network in JS, Pillow's resize, readPhoto),
│   │                      reader-gpu.js (the same on WebGPU), describe.js (read-photo.py's describe), reader-worker.js
│   │                      and reader-client.js (it runs in a worker, started on the first photo)
│   ├── models/reader/     the trained reader for the page: model.json, model.bin (training/reader/export-js.py)
│   ├── src/style.css      only what differs from the shared stage: the key trace, the 3D view element
│   ├── examples/          the 3D gold as examples, on the desk: photo, thumb, model.glb, trace.json (make-examples.py)
│   ├── standard/          the standard keyboard built for one's own photo: model.glb, description.json (make-standard.py)
│   ├── scene/             the gaming desk the keyboards are shown on: setting.glb, environment.hdr (make-setting.py)
│   ├── about/             the Hur funkar det page's step pictures (make-about.py)
│   ├── vendor/            model-viewer 3.5.0 (Apache 2.0), pinned, SHA256SUMS: the 3D view until web-shell's viewer
│   └── icon.svg, favicon.ico, apple-touch-icon.png, icon-*.png, og.jpg, manifest.webmanifest
├── tests/
│   ├── test_descriptions_build.py   descriptions alone rebuild the models byte for byte; sparse ones, key states and colour roles build right
│   ├── test_scenarios.py   seeded scenarios (missing, recoloured, swapped, marked, pressed caps; layouts with changes; every product layout) build as described
│   ├── builder-in-javascript.test.mjs   the JavaScript twin builds each reference as the Python model.glb (and on
│   │                      the desk as its example): nodes, animation, positions, extras (`node --test keyboard-from-photo/tests/`)
│   ├── reader-in-javascript.test.mjs   the reader in JS answers as PyTorch, shrinks as Pillow, describes as read-photo.py
│   └── fixtures/          the reader's reference outputs and gold readings (training/reader/export-js.py)
├── publishing/
│   ├── build.mjs          app/ -> dist/ with web-shell's builder
│   ├── make-examples.py   eval/references/boards/ -> app/examples/ (each merged into the desk)
│   ├── make-standard.py   description/standard/ -> app/standard/ (on the desk)
│   ├── make-setting.py    the gaming desk, in code (two CC0 textures) -> app/scene/
│   ├── make-about.py      the two generated pages and their pictures, from the records
│   └── make-icons.sh      the icons and the share image from icon.svg
├── description/           keyboard/1: the JSON Schema, examples and their check (own README)
├── training/              what training needs: openly licensed 3D models of keycaps, cases and keyboards
│                          (sources/models3d.json, every licence; the files in data/, git-ignored) (own README)
├── catalog/               sourced specs of the named and SweClockers-study models (boards.json), every number with its
│                          source, and their factory looks for synthetic boards (looks.json) (own README)
└── eval/
    ├── gold/              the gold set: openly licensed keyboard photos with checked answers (own README:
    │                      photos/, teacher/, masks/, gold.json, make-masks.py, review-sheet.py, make-gallery.py)
    └── references/        the 3D gold: our own model of each gold keyboard, measured from its photo and
                           scored against it (own README)
```

Add folders as the work needs them, grouped by responsibility as in mug-from-photo (`app/`,
`training/`, `publishing/`, `tests/`), and keep this map current.

## Project-wide rules that apply here too

From the repository's [CLAUDE.md](../CLAUDE.md): every model call's usage goes to the token
ledger, tagged `keyboard` (a session working here runs `token-accounting/bin/tokenledger tag
keyboard` once; code passes `part="keyboard"`), so the part's share can be told apart; training, rendering and evaluation runs go through `time-tracking/bin/timelog run`;
all UI is in Swedish; nothing on a page shifts as it loads.
