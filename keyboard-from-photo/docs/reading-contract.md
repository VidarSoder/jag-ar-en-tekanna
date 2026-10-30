# The reading contract: photo in, this exact keyboard and build out

What the reading model has to produce so that one's own photo gives the same result as the
examples on SeeTangent: the same 3D keyboard, legends, colours, internals, desk and build
animation. Set 2026-10-29. Tests enforce it: `tests/test_descriptions_build.py`.

## The chain

```
photo ──reader──▶ keyboard/1 description ──to_ref──▶ builder input ──build──▶ triangles + parts
      ──to_glb──▶ GLB (every part a node, the "build" animation, extras.assembly)
      ──merge──▶ GLB on the desk ──page──▶ narrated, framed, lit build
```

- **There is one builder**, `app/src/building/` (JavaScript): the page runs it in the browser, and
  everything else (the references, the examples, the synthetic photos, reading a photo, the tests)
  through `building/` in Node (`cli.mjs`, and `builder.py` for Python).
- **The builder's inputs are the description, the photo and the camera fitted to it**; the photo
  only lends the case's decals and the special caps their pixels (without it a decal with text is
  drawn in type, and every cap is drawn).
- **The reader's only output is a keyboard/1 description** (`description/keyboard-1.schema.json`).
  Nothing else reaches the builder: `from-description.js` `toRef` is the only way in, and the
  hand-made references use it too. The reading becomes the description by `describe()`
  (`app/src/reading/describe.js`, the only one; Python calls it through the builder's command
  line), with the reader's names in `training/reader/vocab.json`.
- **Everything after it is deterministic.** A description rebuilds its GLB byte for byte (tested
  on every reference). The animation (`assembly.js`) is computed from the built parts
  (case, layers, switches, stabilizers, caps, their places), so it needs nothing of its own from
  the reader.
- **The page reads the GLB, nothing else** (`app/src/main.js` `showModel`): the build's beats, its
  length, the stack's heights and the board's footprint come from the file's
  `scenes[0].extras.assembly`. A GLB built in the browser plays exactly as the examples do.
- **The same bytes everywhere**: the legends are painted by the builder's own rasterizer
  (`raster.js`), so a description builds the same GLB in the browser and in Node. When the
  builder moved from Python (2026-10-30) it built every reference, example and 155 scenarios
  with the Python builder's nodes, positions, animation and extras bit for bit; only the legend
  atlas's pixels differ (Pillow drew the type before) and the special caps' print is a PNG (it was
  a JPEG). `tests/builder-in-javascript.test.mjs` keeps every committed model.

## What the reader outputs, and what each field does

The schema requires only `schema`, `form` and `layout`. The builder expands what the key array
leaves out: a description may list every key, or name a standard layout and patch it (the
natural way to read a common board: "qmk:tkl_iso in Swedish, Esc red, E's cap pulled"), or give
only its form (the standard layout of that size and standard is assumed). Boards whose keys have
no place on the key grid (placed by pose alone: DataHand, CharaChorder, Twiddler) are not built
yet; the builder says so instead of failing. With only keys and form it still builds and animates (tested): every other
field falls back to a default, and the builder never fails. But a default is a guess: the reader
should output every field it can see, and mark the rest in `provenance` as assumed.

| Field | Read from the photo | Drives |
|---|---|---|
| `layout.ref` + `keysMode` "patch" + `keys[]` changes | "a standard Nordic TKL, except …" | the key array from the layout library (`description/layouts/`) with the language's legends, then each change matched by `iso`, `id` or `at` (changed, `remove`d, or added) |
| `layout.ref` naming a product (`catalog:glove80`, `catalog:zsa-moonlander`, …) | "a Moonlander, its red thumb key" | the product's own keys, legends and pitch (`layouts/products.json`, 43 boards); a change on one is matched by its legend (`{"legend": {"main": "Esc"}, "colour": …}`), since products have no ISO positions |
| `keys[]` x, y, w, h (u), x2/y2/w2/h2 | key outlines (when no standard layout fits) | every cap, its switch and stabilizer, the deck's holes, the plan lines, the waves' order |
| `keys[].marks` | stains, dirt, scratches, shine, stickers, yellowing on a cap | painted over the cap's colour and legends |
| `case.decals` (kind, text, `atMm`, `sizeMm`) | logos, model names, labels, lock lights on the case | a patch of the case top textured with the photo's own pixels (straightened through the fitted camera, clear where it matches the case), under the keys |
| `keys[].legend` main/shift/altgr/front/extra | the printed legends | the legend atlas; F and J start the waves; letters for the typed word |
| `keys[].legend.layout` | how the legends sit on the cap (19 arrangements) | where each legend is drawn |
| `keys[].legend.worn` | worn-off print | the cap drawn blank, as it looks |
| `keys[].role` + `keycaps.colourway.<group>` | cap and legend colours per group | each cap's colour (own colour, else role group, else modifier/alpha fallback) |
| `keys[].colour` cap/legend | a cap unlike its group | that cap's colour |
| `keys[].kind` "encoder" | a knob in a key's place (Keychron Q1, GMMK Pro, Zoom75) | a knurled knob with its pointer (its own `colour.cap`, else aluminium), a rotary encoder under it instead of a switch |
| `features.controls[]` knob, dial, roller, scroll-wheel, button (x, y in u, `diameterMm`, `w`, `colour`) | knobs, rollers and buttons on the case (G915's roller, K65 Plus dial, media buttons) | drawn on the case top; the case reaches round them. A product layout may carry them (`products.json` `controls`) |
| `keys[].state` | complete, cap-missing, switch-missing, empty, unknown | no cap (switch shows), no switch (hole shows), nothing (case whole), drawn as complete |
| `keys[].pressed` | a key held down | the cap a key's travel lower (`internals.TRAVEL`) |
| `keys[].profileRow` | row of a sculpted set | the cap's height and tilt |
| `keycaps.profile` (+ `profileGeometry`) | the cap shape | every cap's shape (from keycap-profiles.json, or the geometry given) |
| `case.colour`, `case.finish` | the case | the case and deck colour and shine |
| `case.bezelMm` top/bottom/left/right | the border round the keys | the case's outline |
| `case.heightMm` front/back | the case's side | the case's wedge and where the keys stand |
| `case.keySinkMm` | how deep the keys sit (negative: above) | cap heights against the case |
| `case.cornerRadiusMm` | the case's corners | its outline |
| `internals.mechanism` (+ `resolution.build`) | cues: floating keys, chiclet frame, office look, brand | the layers, switches or domes, stabilizers, and so the whole anatomy |

**Colours are the plastic's own colour, not the photo's average pixel.** Sampling lit pixels
pulls dark plastic lighter and bluer, light plastic darker and reds greyer; the references'
colours were corrected by eye (`layout.json` `describe.colours`, provenance "seen"). Train on
those.

## Every scenario, tested

`tests/test_scenarios.py` generates seeded variations of every reference and of the layout library
and checks the build does what each says: caps pulled, switches out, empty slots, recoloured caps
and groups, swapped caps, marks, keys held down, standard layouts with changes in several
languages, a description with only its form. It is the place to add a scenario the reader meets
(each one a description, and what the build must show), and the training set's generator can
draw from the same variations.

## The reader's second output: where the keyboard is in the photo

The photo laid onto the model at the end of the build needs the reading of the photo itself, not only the keyboard: the keyboard's outline and every
key's four corners in the photo (as shares of its width and height, `trace.json` `outline` and
`keys`, in the description's key order). From those and the built model, a camera is fitted
(pinhole, one radial term: `eval/references/viewing/camera.py` `fit_camera`, least squares on the
keys' top centres) and written as `trace.json` `camera`. The reader outputs the outline and the
corners; the fit is deterministic and moves to the browser with the builder.

The same camera lays **the photo's print onto the special caps** at the end of the build (beat
"texture"): a cap the description calls special (`keys[].marks`, `legend.worn`, `capSwap`, a logo
or icon glyph) takes its real print from the photo (`model.special_cap`, `model.cap_cell`); every
other cap is drawn. So the reader should mark what is special on a cap; a normal legend it only
has to name. It is only as good as the key positions and the camera (a cap may sit up to 2.5 mm
off and still be found), which is one more reason to score the reader on corners.

A photo the reader cannot read (or, until it is trained, any photo) builds **the standard
keyboard** (`description/standard/standard-keyboard.json`); the page says so in plain words.

## Still to build before the reader can run on the page

1. ~~**The builder in the browser.**~~ Done (2026-10-30): `app/src/building/` is the only builder.
   Left for the page: the camera fit (`viewing/camera.py`, Python) and with it the photo's print on
   special caps and decals from one's own photo (the builder can, given a camera); the build runs
   on the page's thread (about half a second). The reader runs in the browser too
   (`app/src/reading/`, tests/reader-in-javascript).
2. **The reader** itself (approach.md, "The training recipe to start from"), trained to output
   these fields, with the references and synthetic renders made by this builder as targets.
3. Not drawn yet, though the schema has them: `keys[].colour.light` and `translucent`, per-key
   `profile` (mixed sets), `glyphs` with explicit places, case decals (logos), shaped case tops
   (the Apple battery tube, raised strips). A description that has them still builds; they are
   just not shown.
