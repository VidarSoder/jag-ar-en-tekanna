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

- **The reader's only output is a keyboard/1 description** (`description/keyboard-1.schema.json`).
  Nothing else reaches the builder: `eval/references/building/from_description.py` `to_ref` is
  the only way in, and the hand-made references use it too.
- **Everything after it is deterministic.** A description rebuilds its GLB byte for byte (tested
  on every reference). The animation (`building/assembly.py`) is computed from the built parts
  (case, layers, switches, stabilizers, caps, their places), so it needs nothing of its own from
  the reader.
- **The page reads the GLB, nothing else** (`app/src/main.js` `showModel`): the build's beats, its
  length, the stack's heights and the board's footprint come from the file's
  `scenes[0].extras.assembly`. A GLB built in the browser plays exactly as the examples do.
- **The same chain runs in the browser**: `app/src/building/` is the Python builder's JavaScript
  twin (`build-keyboard.js` `buildKeyboard(description, kit)`, then `main.js` `fromDescription`).
  For every reference (and the sparse, bare, key-state and chiclet variants of each) it writes the
  Python GLB's nodes, positions, animation and extras bit for bit; only the legend atlas's pixels
  differ a little (canvas text, not Pillow's), its cells and texture coordinates are the same.
  `tests/builder-in-javascript.test.mjs` checks it. Change the two builders together.

## What the reader outputs, and what each field does

The schema requires only `schema`, `form` and `layout` (a description may lean on a layout
reference); **the builder needs the full `keys` array** (`keysMode` "full", every key with its
place and legends). With only keys and form it still builds and animates (tested): every other
field falls back to a default, and the builder never fails. But a default is a guess: the reader
should output every field it can see, and mark the rest in `provenance` as assumed.

| Field | Read from the photo | Drives |
|---|---|---|
| `keys[]` x, y, w, h (u), x2/y2/w2/h2 | key outlines | every cap, its switch and stabilizer, the deck's holes, the plan lines, the waves' order |
| `keys[].legend` main/shift/altgr/front/extra | the printed legends | the legend atlas; F and J start the waves; letters for the typed word |
| `keys[].legend.layout` | how the legends sit on the cap (19 arrangements) | where each legend is drawn |
| `keys[].legend.worn` | worn-off print | the cap drawn blank, as it looks |
| `keys[].role` + `keycaps.colourway.<group>` | cap and legend colours per group | each cap's colour (own colour, else role group, else modifier/alpha fallback) |
| `keys[].colour` cap/legend | a cap unlike its group | that cap's colour |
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

## Still to build before the reader can run on the page

1. ~~**The builder in the browser.**~~ Done (2026-10-29): `app/src/building/`, tested against the
   Python GLBs. What is left of it: the build runs on the page's main thread (about half a second;
   a worker would keep the page answering), and a description that differs from the references can
   in rare cases come out one keyframe or one 0.01 mm ink weld apart from the Python file, since V8's
   and the Mac's sin/cos differ by an ulp on some angles (`python-numbers.js`); nothing a viewer sees.
2. **The reader** itself (approach.md, "The training recipe to start from"), trained to output
   these fields, with the references and synthetic renders made by this builder as targets.
3. Not drawn yet, though the schema has them: `keys[].colour.light` and `translucent`, per-key
   `profile` (mixed sets), `glyphs` with explicit places, case decals (logos), shaped case tops
   (the Apple battery tube, raised strips). A description that has them still builds; they are
   just not shown.
