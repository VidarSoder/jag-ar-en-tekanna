# Training: the keyboard reader, and its data

The reader (`reader/`) looks at a photo and says which keyboard it is in keyboard/1 terms (layout,
legends' language, cap profile, build, colours) and where it lies (mask, the case top's corners);
`reader/read-photo.py` turns that into a description and builds it. It learns from synthetic
photos (`synth/`): seeded keyboard/1 descriptions built by the same builder the page uses, drawn
on desks in headless Chrome with exact masks and labels. The gold set (`eval/gold/`) is only
scored, never trained on.

    mug-from-photo/training/.venv/bin/python keyboard-from-photo/training/synth/describe.py --start 1000 --count 500 [--catalog-share 0.3]
    node keyboard-from-photo/training/synth/make-synth.mjs --views 3
    keyboard-from-photo/training/synth/make-many.sh 1000 8000          # both, in chunks
    mug-from-photo/training/.venv/bin/python keyboard-from-photo/training/reader/train-reader.py --name r1 --steps 40000 [--input 384] [--extra keyboard-from-photo/training/data/meshes]
    mug-from-photo/training/.venv/bin/python keyboard-from-photo/training/reader/read-photo.py r1 <photo>

Run training and rendering through `time-tracking/bin/timelog run`.

This folder also gathers openly licensed 3D models of keycaps, keyboard cases and whole keyboards,
and materials to render them with. They serve three purposes:

1. **Keycap geometry**: profiles and rows `description/keycap-profiles.json` has no numbers for,
   and ISO Enter caps, as references for the builder and for printable Nordic keycaps
   (`docs/sweclockers-study.md`, last section).
2. **Synthetic training data**: cases and whole keyboards rendered in headless Chrome with exact
   masks, as `mug-from-photo/training/synth/` does for mugs.
3. **Looks**: realistic materials and lighting (Poly Haven, CC0) for those renders.

## Layout

```
training/
├── README.md          this map
├── synth/             the synthetic photos
│   ├── describe.py    seeded keyboard/1 descriptions (layout, language, colourway, case, profile, build, wear)
│   │                  built to static GLBs (case, switches, caps) with the reader's labels and the case top's corners
│   ├── legend_layouts.py how a board prints its legends (centred, top left, Apple, plain): a layout per key
│   ├── catalog_layouts.py the owner's catalogue's QMK layouts (description/layouts/catalog-layouts.json) as boards:
│   │                  a share of the unnamed boards when asked (describe.py --catalog-share, default 0), labelled
│   │                  with their standard, their size where two witnesses agree, a layout name only where gold has one
│   ├── check-catalog-layouts.py  every catalogue layout drawn once through describe() and the builder; drawn sizes
│   │                  against the catalogue's measured ones; --sheet N describes boards for a contact sheet
│   ├── catalog-layouts-sheet.py  those boards, once make-synth.mjs drew them, tiled with names and forms
│   ├── review/        catalog-layouts.json (that check's numbers and failures), catalog-layouts-sheet.jpg
│   ├── render.html    the page headless Chrome draws in; scene.js: desk or background photo, room light, a hard
│   │                  light and its shadow, things on the desk, a phone-like camera; the exact mask; corners projected
│   ├── make-synth.mjs drives Chrome over the built boards: photos/, masks/, scenes.jsonl
│   ├── make-many.sh   describe + draw in chunks, so the GLBs never pile up
│   ├── make-many-pro.sh  make-many.sh on the MacBook Pro, in a fresh copy, after its masking
│   ├── make-many-copy.sh make-many.sh on this Mac into a fresh copy (another size, its own seeds)
│   ├── relabel.py     new labels for photos already drawn, after a labelling fix in describe.py (same boards, checked)
│   ├── mesh-boards.py the branded Sketchfab models judged good, as boards for make-synth.mjs --meshes (mask and,
│   │                  where known, size only: which side is a mesh's back is not known)
│   └── vendor/three@0.169.0/  three.js (MIT) and the loaders render.html uses
├── real/              real photos for training (the owner's lists in sources/: 7,710 openly licensed, then 863 more)
│   ├── photo_lists.py the owner's lists read as one (the later lists' repeats left out); fetch and check use it
│   ├── fetch-real.py  downloads them politely onto the SSD (data/real), leaving out gold photos; retries failures
│   ├── fetch-reference.py  the catalogue's 14,279 pictures onto the SSD (data/reference), fetched once:
│   │                  shop and forum pictures, reference only, never trained on
│   ├── mask-real.py   the gold set's teacher (BiRefNet-lite, PyTorch on MPS) and clean-up; --part i/n to share
│   │                  the work between the two Macs
│   ├── mask-both.sh   runs it on this Mac and the MacBook Pro at once, syncing photos out and masks back
│   ├── mask-second.py a second mask teacher (BEN2, from eval/teachers/) over them, on CUDA or MPS: masks-<name>/
│   ├── judge-kind.py  whether each photo shows one computer keyboard (SigLIP, zero-shot): data/real/kind.jsonl
│   └── check-real.py  which masks are clean (share, pieces, solidity, frame edges, the teacher's certainty, and
│                      --second: the two teachers agree; the kind judge says keyboard), gold look-alikes left
│                      out; writes the training set data/real/train
├── reader/            the reader
│   ├── vocab.json     the names it reads, one list per head (append only: a trained model depends on the order),
│   │                  each layout's form size and standard, the build's mechanism: shared with the page and the builder
│   ├── vocab.py       reads vocab.json; --append adds new layouts, products and study boards at the end
│   ├── model.py       MobileNetV3 encoder, a decoder for the mask and corner heat maps, heads for names and colours
│   ├── train-reader.py  training on the synthetic photos, scored on held-out boards and the gold masks
│   ├── soup.py        several runs from one start averaged into a new run (a weight soup), scored like any run
│   ├── read-photo.py  a photo -> reading -> keyboard/1 description (the builder's describe()) -> model.glb
│   ├── export-js.py   a run -> app/models/reader/ (the page reads in the browser) and the JS tests' fixtures
│   └── serve-reading.py  the same over HTTP on this machine (localhost:4822); the page no longer uses it, it reads
│                      in the browser; launch.json "seetangent-reading"
├── keys/              the key reader (pass 2): each key's crop from the straightened board -> its legends, state,
│                      marks and colours (own README)
├── runs/<name>/       a training run: metrics.json, model.pt (best), model-last.pt, readings/
├── sources/
│   ├── real-photos.csv  the owner's list of real keyboard photos (2026-10-30), kept as given: link, licence,
│   │                  author, source, brand, kind, confidence; every licence used (ND too: the owner's call)
│   ├── keyboard-photos-2026-11-01.csv  the owner's photo list of 2026-11-01, kept as given: the same 7,710 and
│   │                  726 more from Open Images (Flickr, CC BY)
│   ├── keyboard-catalog-2026-11-01.csv  the owner's catalogue of 20,067 keyboard models and keycap sets (specs,
│   │                  sizes, layouts sold, a QMK folder for 3,402, one picture each: 225 free, the rest reference only)
│   ├── keyboard-dataset-2026-11-01.md  the README that came with those two
│   ├── backgrounds.json, scenery.json  the background photos, table surfaces and room panoramas behind the synthetic
│   │                  boards (copied from mug-from-photo's sets, each with its source, licence and credit)
│   ├── models3d.json  every downloaded 3D model and material: source, page, credit, licence, what it is
│   │                  (profile and rows, ISO Enter, layout), files with sizes and sha256, purposes;
│   │                  plus the models looked at and rejected, with the reason
│   ├── branded-models.md  the owner's list of 160 branded keyboards on Sketchfab (brand, model, licence, author)
│   └── sketchfab-keyboards.json  that list looked up: each model's uid, page, author, licence, Objaverse 1.0 path,
│                      file, size, sha256, faces, the Commons photo's licence, status (fetched, not in Objaverse,
│                      skipped and why) and what the model is like (whole board? keys separate? legends? scale,
│                      up axis). The GLBs are NOT in data/: they live on the MacBook Pro's SSD, in
│                      /Volumes/SSD/seetangent/models3d/sketchfab/ (fetched from Objaverse 1.0 on Hugging Face)
└── data/              git-ignored: the downloaded files themselves, never committed
    ├── synth/         boards/ (descriptions and labels), glb/ (until drawn), photos/, masks/, scenes.jsonl
    ├── keys-a/        pass 2's set A: boards/, photos/ (2048 px), masks/, scenes.jsonl (every key's cap top)
    ├── meshes/        boards.json, photos/, masks/, scenes.jsonl: the branded models drawn (files/ links to them)
    ├── real/          a link to /Volumes/SSD/seetangent/real-photos: photos/, teacher/, masks/, fetched.jsonl,
    │                  checks.jsonl, train/ (the good ones, letterboxed, with scenes.jsonl for --extra)
    ├── reference/     a link to /Volumes/SSD/seetangent/reference: the catalogue's pictures (photos/<id>.jpg,
    │                  fetched.jsonl), reference only
    ├── scenery/       backgrounds/, tables/, rooms/ (see sources/)
    └── models3d/
        ├── github/<model-id>/     files kept at their path in the source repository (pinned commit)
        └── polyhaven/<slug>/      glTF models, 2k texture maps and 2k HDRIs from api.polyhaven.com
```

`data/` is git-ignored (see the repository's `.gitignore`). Everything in it can be fetched again
from the commit and URLs recorded in `sources/models3d.json`, and checked against the sha256 there.

## Rules for adding a model

- The licence shown at the source is recorded per model. Accepted: CC0, public domain, CC BY,
  CC BY-SA, CC BY-NC, CC BY-NC-SA, GPL/LGPL/MIT, and other open licences that allow derivatives
  (Apache-2.0, CERN-OHL-P/-S, TAPR OHL; the reciprocal ones honoured like CC BY-SA). Source-available
  licences that forbid sharing modified files need the owner's word: Keychron's hardware repository is
  allowed for training only (owner, 2026-10-29), marked `trainingOnly` in the manifest; its files and
  anything made from them are never committed or shared.
  No-derivatives (ND) licences, Printables' Standard Digital File License, unlicensed repositories
  and re-uploads of someone else's work go in `rejected` with the reason.
- Credit every author as the licence asks, on the app's page and on GitHub.
- Be polite to the sites: official APIs first, one request per second, robots.txt and terms honoured.
  Printables (bot check) and Thingiverse (terms forbid automated requests) are not fetched by tools.
