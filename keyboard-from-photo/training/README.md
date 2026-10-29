# Training: data for the keyboard reader and builder

Nothing is trained here yet. This folder gathers what training will need: openly licensed
3D models of keycaps, keyboard cases and whole keyboards, and materials to render them with.
They serve three purposes:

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
├── sources/
│   └── models3d.json  every downloaded 3D model and material: source, page, credit, licence, what it is
│                      (profile and rows, ISO Enter, layout), files with sizes and sha256, purposes;
│                      plus the models looked at and rejected, with the reason
└── data/              git-ignored: the downloaded files themselves, never committed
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
