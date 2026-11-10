# Training: the cut-out model

The reader fits a mug precisely when it gets a clean cut-out. On the gold set it reads
24 of 25 at 91% mean IoU from the gold masks, against 12 of 25 with its own colour and
edge cut-outs. So the first thing trained is a small model that cuts the mug out of the
photo. It runs in the browser in plain JavaScript (`app/src/reading/cutout-net.js`).

Training runs here, on the Mac (Apple M3, PyTorch on MPS). Every run goes through
`time-tracking/bin/timelog run`.

## Layout

```
training/
├── README.md
├── model.py               the network: MobileNetV3-Small encoder (ImageNet, BSD-3) + a small decoder, ~0.2 M parameters
├── collect-photos.py      openly licensed photos from Wikimedia Commons (never the gold ones): mugs -> data/real/,
│                          --set backgrounds (tables, counters, cafés, no mugs) -> data/backgrounds/
├── collect-openverse.py   more mug photos from Openverse (Flickr, Commons, museums), searched with photo-queries.json;
│                          licences and links from Openverse itself -> data/openverse/, openverse-manifest.json;
│                          --not-cups: teapots, jugs, vases, bowls, jars (not-cup-queries.json) -> data/not-cups/,
│                          not-cups-manifest.json; --cups: cups from the same sources (cup-queries.json) ->
│                          data/commons-cups/, commons-cups-manifest.json; --commons: from Wikimedia Commons directly
├── photo-queries.json     the search queries, written by DeepSeek (labeling/suggest-queries.py)
├── not-cup-queries.json   the not-a-cup queries (by hand), for the reading model's cup check
├── not-cups-manifest.json the not-a-cup photos' sources, licences and credits (Commons and LVIS)
├── cup-queries.json       the cup queries (by hand), so the cup check does not learn "a Commons photo is not a cup"
├── commons-cups-manifest.json  those cups' sources, licences and credits
├── collect-lvis.py        mug photos with masks drawn by people: LVIS v1 on COCO photos with a usable licence,
│                          each cropped around one mug -> data/lvis/, lvis-manifest.json; --not-cups: LVIS's
│                          teapots, jugs, vases, bowls, jars, ... with no cup in the crop -> data/not-cups/
├── cutout-masks.py        the shipped cut-out's masks (two passes, as the page) of the accepted real photos, the
│                          rejected one-mug photos, the Commons cups and the not-a-cup photos -> data/<run>-masks/, what train-reading.py --real-masks reads them through
├── collect-openimages.py  cups with masks drawn by people: Open Images v7 (CC BY 2.0 photos), read from the
│                          owner's MugData copy on the external disk -> data/openimages/, openimages-manifest.json
├── collect-mugdata.py     the owner's MugData photos without masks (CC0, public domain, CC BY), metadata
│                          stripped -> data/mugdata/, mugdata-manifest.json, for the two teachers to label
├── teachers-labels.json   the two teachers' agreement per Open Images and MugData photo (on the MacBook Pro:
│                          BiRefNet-lite kept inside SAM 3's cup); masks in data/relabel/{combined,sam3,lite}/
├── labels-teachers.jsonl  the training list with the teachers' masks, made by labeling/merge-teachers.py
├── labeling/              the second opinion on every mask and the final say per photo:
│   ├── deepseek.py            DeepSeek v4.1 flash through opencode (a tool-less agent); every call in the token ledger
│   ├── suggest-queries.py     DeepSeek writes varied search queries (it never supplies licences or links)
│   ├── screen.py              DeepSeek's first look at a new photo: one whole mug, a usable view? -> screens.jsonl
│   ├── screens.jsonl          those answers, with tokens and cost per call
│   ├── review.py              photo beside its outlined mask -> a fixed JSON verdict per mask -> reviews.jsonl
│   ├── agreement.py           a token-free check of people's masks against the cut-out model -> <source>-labels.json
│   ├── kind_references.py     what review.py names the kind against: the outline's measured proportions and
│   │                          the catalog's kinds with shape ranges, handles, sizes and real products
│   ├── review-candidates.py   review sheets: labels where a model disagrees (label and model outlines side by side),
│   │                          or --all of them (the label's outline), or --zoom (cropped to the cup, label and model
│   │                          outlines close up, to check the edges, handle and opening); and the model's masks
│   ├── review-apply.py        the reviewer's choices -> a new labels file (B: the model's mask; neither: rejected)
│   ├── reviews-sonnet-2026-10-29.jsonl, reviews-sonnet-all-2026-10-29.jsonl  every choice, with a note
│   ├── reviews-sonnet-zoom-2026-10-29.jsonl  every accepted mask checked close up: A, B, both, neither, unsure
│   ├── build-labels.py        manifests + checks + reviews + decisions by eye (decisions.jsonl) -> ../labels.jsonl
│   ├── decisions.jsonl        rejections made by eye, with the reason (they override the review); the rules
│   │                          for what is accepted are in build-labels.py
│   ├── opencode/              the review agent's configuration
│   ├── shape-check.mjs        each teacher mask through the app's own reader (tilt hint, fit, gates) -> shapes/
│   ├── clean-below.mjs        cuts what lies under the fitted cup (reflections, shadows) out of the teachers' masks
│   │                          -> data/relabel/cleaned/, cleaned/; --labels -> labels-teachers-clean.jsonl
│   ├── shapes/                which masks the reader takes as a cup, and why the others are turned away
│   ├── teachers-decisions.json  which mask (combined, sam3, lite) or reject, per photo the teachers disagree on
│   ├── combine-teachers.py    the two teachers' masks into one: lite's edge inside SAM 3's cup, the opening filled
│   └── merge-teachers.py      labels.jsonl + teachers' masks + decisions, less what the reader turns away
│                              -> ../labels-teachers.jsonl
├── labels.jsonl           every training photo: source, licence, mask origin, review, status (accepted / rejected /
│                          needs-look / unreviewed) and why. Training uses accepted ones only.
├── labels-teachers-reviewed.jsonl  the teachers' labels after review (2026-10-29): every label looked at by a
│                          Claude Sonnet reviewer on sheets; 950 not cups or wrongly outlined rejected, 14 replaced
│                          by the model's outline (labeling/review-candidates.py, review-apply.py, reviews-sonnet-*.jsonl)
├── labels-teachers-final.jsonl  the reviewed labels after the close-up mask check (--zoom): 3,512 accepted masks
│                          looked at cropped to the cup; 122 replaced by the model's outline (mostly the drink or foam
│                          left out of the label), 19 rejected. 3,493 accepted. What v20-long trains on.
├── real-manifest.json     every collected photo: source, licence, credit (in git; the photos are not)
├── sketchfab-manifest.json  Sketchfab cup models for the wall bank: author, licence, link, kind (in git; the meshes
│                          are in data/sketchfab/, fetched from the Objaverse mirror, not in git)
├── backgrounds-manifest.json   the same for the background photos
├── own-manifest.json      the owner's own cup photos (iPhone, metadata stripped; the tape-measure ones
│                          are for the reference measurements too) -> data/own/, masks by label-teacher.py --source own
├── synth-made.json        how many synthetic photos exist (written by synth/make-synth.mjs)
├── label-teacher.py       the teacher (BiRefNet-lite, MIT, on MPS) labels each photo -> data/real-masks/, real-labels.json;
│                          --source openverse: the screened-usable Openverse photos -> data/openverse-masks/
├── real-labels.json       the teacher's statistics per photo, and a flag for likely junk
├── real-review.json       photos excluded after review, with the reason
├── synth/                 synthetic photos with exact labels: the middle mug among clutter, partly covered
│   ├── scene.js               random scenes from a seed: a mug/1 mug, decoration, things around and in front, camera, light;
│   │                          each later seed block adds one kind of scene (from 124000: printed cups, beside the handle too)
│   │                          (from seed 24000 a third are close phone shots; from 28000 half the mugs have a real cup's
│   │                          wall from profile-bank.json; from 32000 a third have the mug's shadow on a wall behind
│   │                          and a third its reflection in a glossy table, neither in the mask; from 36000 a saucer under the cup (a quarter,
│   │                          not cup), coffee or tea in it (45 %, cup) and a hand holding the handle (a fifth, not cup);
│   │                          from 70000 real tables and rooms' light; from 90000 hard low side light (40 %), pale cups on
│   │                          near-white paper in studio shots, a warped wall in half (randomMug's warp: no two shapes
│   │                          alike), a phone held crooked (a quarter) and more views part way from above)
│   ├── kinds-v3.json          the catalog's kinds (../../catalog/types.json), frozen for version 3 (seeds 18000 on):
│   │                          each mug is drawn as a real kind at its proportions; written once by freeze-kinds.mjs
│   ├── freeze-kinds.mjs       catalog -> kinds-v3.json (only for a new generator version, never to update one)
│   ├── render.js              WebGL: draws a scene (the app's own builder makes the mugs) and the exact mask
│   ├── render.html            the page make-synth.mjs drives
│   ├── make-synth.mjs         headless Chrome (GPU) -> data/synth/: photos, masks, scenes.jsonl (each scene's truth);
│   │                          --out <dir> renders elsewhere, to look at new scenes first
│   │                          handles/ and openings/ (the handle's part of each mask, and what is seen through the rim);
│   │                          --parts-only adds them to scenes already made
│   ├── camera.js              the synthetic camera, shared by the renderer and the targets
│   ├── targets.mjs            each scene's exact reading targets (tilt, base/rim in the image, mug/1) -> targets.jsonl
│   ├── review-sheet.py        a contact sheet with the masks outlined, to check by eye
│   ├── make-assets.py         Poly Haven table surfaces and room panoramas for the scenes from seed 70000 -> data/synth-assets/
│   ├── assets-manifest.json   their list and links (in git; the files are not)
│   ├── profile-bank.py        real cup wall profiles (16 radii, base to rim) measured on the permissively licensed
│   │                          3D meshes in the owner's MugData copy; --add measures more from a manifest (saucers cut off);
│   │                          --sheet draws a contact sheet to check by eye
│   └── profile-bank.json      the bank (Toys4K's slots by id only: their walls are in data/profile-bank-local.json, not
│                              distributed, merged in by scene.js): each profile with source, licence, credit, url, proportions, handle, and
│                              the rejected meshes with the reason (in git)
├── train-reading.py       the reading model: photo + mask -> tilt, base/rim points, profile, handle (side, curve,
│                          size), wall, in one pass; trained on the synthetic truth (synth/targets.mjs); from r6
│                          also the tilt as 5-degree bins (how sure "from above" is) and a cup check (cup or not),
│                          on MobileNetV3-Small, MobileNetV4 or RepViT-M0.9 (three stages); --not-cups and
│                          --more-cups add the not-a-cup photos and cups from the same sources, read through --real-masks;
│                          --real-tilts teaches the tilt on real photos too, where the fit alone was sure of it
├── label-tilts.mjs        real photos' tilts from the fit alone (no learned guess), with how sure it is (error,
│                          the error pinned 8 degrees either side, the opening as an ellipse) -> rows (jsonl)
├── pick-tilts.py          the rows the reading model may learn from -> real-tilts.json (id -> degrees)
├── real-tilts.json        the picked real tilts, for train-reading.py --real-tilts (428 of 3,416, made 2026-11-02
│                          before pinned fits placed the rim row by the front edge; a rerun may pick a few differently)
├── eval-reading.py        a reading run scored on the YCB rig photos (exact tilt and profile) -> runs/<name>/ycb.json
├── predict-reading.py     a reading run's readings of the gold photos, for eval/run-gold.mjs --reading or --hint
├── train-cutout.py        training on CUDA or MPS, real and synthetic photos mixed, scored on the gold set (never trained on) -> runs/<name>/
│                          --handles <weight>: a second output, the handle's pixels, learnt from synth handles/
│                          --openings <weight>: a third, the opening's pixels, from synth openings/
│                          --occlude: things painted in front of the mug; --init: fine-tune a run; --resume: from its checkpoint
│                          --keep-every <n>: also keep the weights every n steps (runs/<name>/steps/)
│                          --read <weight>: also the reading, one model for both jobs (backbone-trial.md: not yet as good)
├── average-steps.py       a run's kept steps (or a step of several runs, --runs) averaged into one model, batch norm measured afresh -> runs/<name>/
├── gpu-box/               training on an NVIDIA machine over ssh: setup, send the data, train and fetch (own README)
├── supervise.py           keeps any long run going (training, rendering, labelling): restarts it when it crashes, its log
│                          stalls, or with --progress when its progress mark stops changing (a run that loops); the log's
│                          last [supervise] line says done or giving up
├── predict-gold.py        a run's cut-outs of the gold photos, for eval/run-gold.mjs --cutout-dir
├── describe-backbone.py   the shipped cut-out's backbone (RepViT-M0.9 or MobileNetV3-Small) as its maker describes it, against our model -> backbone.json
├── backbone.json          those numbers, for the Hur funkar det page
├── backbone-trial.md      newer encoders (model.py TIMM_BACKBONES) against MobileNetV3, on equal terms: protocol, results
├── score-cutout-sets.py   cut-out runs on every gold set read as the page reads (two passes), any backbone: mean IoU
├── overnight.sh           a night's work in order: more synthetic photos, reading r2, labels, cut-out v3, all scored
├── export-js.py           a run -> app/models/cutout/ (layers as JSON, weights as float32, or float16 with --half) + a test reference; MobileNets and RepViT (M0.9 to M1.5)
├── make-sources-gallery.mjs  a local page of every source (photos per source and verdict, synthetic, backgrounds,
│                          gold sets, examples, models) -> data/sources-gallery/; serve mug-from-photo/ on 8790
│                          (launch config "mug-sources"), open /training/data/sources-gallery/
├── gallery/
│   └── how-a-cup-is-built.mjs  the gallery's first tab (#bygget): the app's path from photo to cup, step by step, with
│                              the functions and files, why, and what could be used instead
├── data/                  photos and masks (not in git)
├── models/                the teacher's weights (not in git)
├── runs/                  one folder per training run: metrics.json and scores (ycb.json, gold) in git; the weights
│                          (model.pt, model-last.pt, model.onnx, steps/) only for shipped and earlier runs, the
│                          rest local with a copy of every run on the SSD (/Volumes/SSD/seekopp/mug-runs); the Air's
│                          untracked weights of older runs moved on 2026-11-10 to the SSD (on the MacBook Pro) at
│                          /Volumes/SSD/jag-ar-en-tekanna-runs-archive/ under the same paths, checked by sha-256
└── .venv/                 Python environment: torch, torchvision, transformers (the teacher), onnx (not in git)
```

## Running it

```bash
uv venv mug-from-photo/training/.venv --python 3.12
uv pip install --python mug-from-photo/training/.venv/bin/python torch torchvision onnx transformers timm kornia einops
python3 mug-from-photo/training/collect-photos.py --limit 600
python3 mug-from-photo/training/collect-photos.py --set backgrounds --limit 500
mug-from-photo/training/.venv/bin/python mug-from-photo/training/label-teacher.py
mug-from-photo/training/.venv/bin/python mug-from-photo/training/collect-lvis.py
mug-from-photo/training/.venv/bin/python mug-from-photo/training/labeling/review.py --source real   # and --source lvis
mug-from-photo/training/.venv/bin/python mug-from-photo/training/labeling/build-labels.py
node mug-from-photo/training/synth/make-synth.mjs --count 4000
time-tracking/bin/timelog run --activity "mug-from-photo: training <name>" -- \
  mug-from-photo/training/.venv/bin/python mug-from-photo/training/train-cutout.py --name <name>
mug-from-photo/training/.venv/bin/python mug-from-photo/training/predict-gold.py <name>
node mug-from-photo/eval/run-gold.mjs --cutout-dir mug-from-photo/eval/out/cutouts-<name>
mug-from-photo/training/.venv/bin/python mug-from-photo/training/export-js.py <name>   # only if adopted
```

A model is adopted (exported to the app) only if the end-to-end harness score with its
cut-outs is strictly better than the best so far (the adoption rule in `eval/run-gold.mjs`).
