# Reference keyboards: the 3D gold

Our own 3D model of each gold keyboard, measured by hand from its gold photo and built as a real
model: the source of truth that the reader and builder are checked against (as mug-from-photo's
`eval/handmade/` reference mugs). Each one is drawn back over its photo through a fitted camera
and scored against the gold mask, so a reference is only gold when it lands on its photo.

## How one is made

1. **Read the layout off the photo** (by eye, zoomed: `measuring/zoom.py`): blocks of key rows in
   key units, written to `boards/<id>/layout.json` (format in `measuring/keys.py`), with what the
   photo shows about the board (`describe`: form, layout type, profile, case; every assumption
   marked in `provenance`), every key's legends as printed (`legends`: main, shift, extra and a
   drawing style, see `app/src/building/legends.js`), and the ones worn off (`worn`: drawn blank, as the
   board looks; the key keeps its legend in the description).
2. **Fit it to the photo** (`measuring/keys.py`): the photo straightened by the outline's corners
   (`measuring/corners.py`: tangents near each corner, since a phone lens bends long edges), then
   scale, angle and each block's offset found so key tops land on key tops and gaps on the dark
   seams. The fit's weakest keys point at a misread (a wrong width shows at once); the overlay
   `boards/<id>/keys.jpg` has quarter-u ticks for reading widths. Key pitch 19.05 mm gives the
   real size; a board with its own pitch (Apple's) sets `describe.pitchMm` from its sourced width.
   A photo too steep for the outline is placed by `anchors` (key-top centres marked by eye;
   `anchorOffsetU` when legends were marked instead, `hold` to keep their placement).
3. **Build and check** (`make-reference.py`): colours sampled from the photo (accent keys found
   and grouped), the keyboard/1 description, a camera fitted to the keys' top centres and the
   case corners (pinhole + one radial lens term), the model built by the one builder (the page's,
   `app/src/building/`, through `building/builder.py`: OEM-style profile rows from
   `description/keycap-profiles.json`, a wedge case, decals and special caps from the photo), and
   the renders. The camera starts top-down, and from the key plane's homography when that fails
   (steep, turned photos). Seen from far off vertical, the case's extent and heights are fitted
   to the silhouette, unless the board's sourced size holds them (`caseSizeMm`, `caseCentred`,
   `fitHeights`); `cornersInCamera` adds the photo's checked case corners to the camera fit.
   A border read by eye (`describe.bezelMm`) sets the case round the key grid, and the
   footprint is then the key grid plus that border. `describe.features` (knobs, rollers,
   screens; keyboard/1 `features`) goes into the description as it is.
   Where something else hides the board (a wrist rest over the front face), the gold entry's
   `ignore` boxes are left out of the IoU on both sides, and drawn pale in compare.jpg.
   `describe.colours.keys` ({label: colour}) gives single caps their colour read by eye, where
   sampling cannot part two close shades (modifiers a step darker than the alphas).
4. **Bodies: split halves, outlines, keyless parts** (layout.json `bodies`; the builder's
   keyboard/1 `bodies[]`, `placement`, `shell.outlineMm`, `shell.heightMm`).
   - *Split boards* (two or more bodies with `rows`, e.g. corne-split-oled-wood, ergodox-wood):
     `bodies: {id: {...}}` holds per body what a whole layout holds (`rows`, `blocks`, `guess`,
     `anchors`, `boardU`, `hold`, ...; the rest comes from the top level), all in one layout frame
     (u), each body drawn where the layout draws it. keys.py fits each body on its own and tags its
     keys with `body`. A block may carry a turn, `[x, y, r]` (degrees clockwise, as KLE's r, round
     the block's corner), for fanned thumb keys. make-reference keeps one body (`referenceBody`,
     else the first) where the layout draws it and places the others by a rigid fit of their keys
     on the key plane (`bodies[].placement`: `yawDeg` round the middle of the body's keys, then
     `dxMm`, `dyMm` toward the typist). The camera is fitted to every key's top as the builder
     places it; refine_case is not used.
   - *Outlines* (`bodies.<id>.outlinePx`): a body's corners read by eye on its case's top face,
     in photo pixels, in order round it. They are put on the top through the camera, into the
     body's own frame, as `shell.outlineMm` (layout frame in mm, y toward the typist, clockwise,
     concave allowed). The builder draws that polygon as the body's case, with walls up to its
     deck, instead of a rounded rectangle. The case's extent then covers the placed outlines.
     A one-body board whose case a rounded rectangle cannot draw (a diagonal end) takes the same
     path with one body, `main`, with `rows` and `outlinePx`; in a hand-written description the
     top-level `case.outlineMm` does the same.
   - *Keyless bodies* (a body without `rows`: palm rests, a computer's raised back section):
     `{"role": "palm-rest" | "other", "outlinePx": [...], "heightMm": {"front": f, "back": b},
     "colour": ...}` (or a whole `shell`). keys.py skips it, and it is not in keys.json. Its
     corners are put on its own top (its heights, from front to back across its own depth) and it
     is drawn as a solid of its outline at those heights, in the case's colour; it is not moved.
     Beside a split board's halves (the Apple Adjustable's palm rests), it goes through the split
     path above. Beside one keyed case read at the top level (`rows` at the top, no body with
     rows: apple-iie-bilby's raised back), the board is fitted and its case found as any other
     (`caseSizeMm`, `fitHeights`, refine_case), and the keyless bodies are added for the final
     build only. The builder then draws the keyed case exactly as without `bodies[]` and the
     keyless bodies where their outlines say, outside its extent if need be. refine_case does not
     see them, so a mask that includes them pulls the keyed case toward them: hold it
     (`caseCentred`, `keepCase`, or `fitHeights: false`).
   - Decals on a turned body take `photoQuadPx` (four corners: top left, top right, bottom right,
     bottom left) instead of `photoBoxPx`; `legendColours` {label: colour} sets single keys'
     legend colours. A control (`describe.features.controls`) names its `body` and is given in
     that body's frame (u); the builder moves it with the body. A button with `h` is drawn w by h
     with round ends (an oval), without it w by 2/3 w.
   - Inside a body drawn as a polygon, the internals' controller board and screws go only under
     the closed deck: every cap's whole footprint is kept clear (a space bar's ends too).

## Layout

```
eval/references/
├── README.md
├── make-reference.py       boards/<id>/{layout.json, keys.json} -> reference.json, model.glb, overlay/compare/turntable, check.json
├── measuring/
│   ├── zoom.py             a photo crop, enlarged, with a labelled pixel grid (and points) for reading by eye
│   ├── corners.py          the outline's four corners from the gold mask
│   └── keys.py             the layout fitted to the photo; keys.json and keys.png
├── viewing/
│   ├── camera.py           the fitted camera (pinhole, k1), its JSON; place_on_case: a box in the photo onto the case top
│   └── render.py           z-buffer silhouette, shaded picture, edges (CPU)
└── boards/<id>/
    ├── layout.json         the layout read off the photo, and what the photo says about the board
    ├── keys.json, keys.jpg the fitted layout and its overlay
    ├── reference.json      the keyboard/1 description (validates), the case, the camera
    ├── model.glb           the reference model
    ├── overlay.jpg, compare.jpg, turntable.jpg
    └── check.json          IoU against the gold mask, camera residual, sizes
```

    mug-from-photo/training/.venv/bin/python keyboard-from-photo/eval/references/measuring/keys.py <id>
    mug-from-photo/training/.venv/bin/python keyboard-from-photo/eval/references/make-reference.py <id>

Run both through `time-tracking/bin/timelog run --activity "keyboard-from-photo: 3D gold, ..." --`.
The gallery (`eval/gold/make-gallery.py`) shows each reference in 3D beside its photo.

## Every part a node of its own: the build animation

A keyboard appears on the page by building itself the way it is built, from the inside out, so
every model is made of parts: the case (a tray), each of the mechanism's layers, each key's switch
and stabilizer, and each key, every one a node at its pivot (the middle of its footprint, at its
base) with its own mesh. The keys share the legend atlas. A node's `extras` hold its landing time
(and a key's index, legend, place in the layout and check time); the scene's `extras.assembly`
names the choreography and the build inside.

What is inside comes from the description's `internals` (each board's `layout.json` names its
mechanism and the build it resolves to, with a note on why), else the default chain in
`description/mechanisms.json`. The builder (`app/src/building/internals.js`) draws three builds, as they look opened up, from the description and
`description/mechanisms.json` (sourced numbers; the few approximations named in the file):

- `mx-plate-pcb`: a PCB with the switch matrix routed in copper (rows through a diode per key,
  columns through the switches' first pins), the MX pin pads and centre-post holes (ai03's
  footprint), a controller chip and USB-C port in the free space nearest the back, screw holes; a
  steel plate with a 14.0 mm cut-out per switch and 6.65 x 12.3 mm per stabilizer housing; MX
  switches (bottom and top housing, cross stem in the description's colours, two pins and the
  centre post below), Cherry stabilizers with their bent 1.6 mm wire;
- `rubber-dome-membrane`: the membrane stack from mechanisms.json: a bottom circuit sheet (rows in
  silver, a pad per key, the controller board with its lock lights), a spacer with a hole per key,
  a top circuit sheet (columns in silver), the dome sheet, and per key a rubber dome and slider;
- `scissor-membrane`: a steel base plate with hooks per key, the three sheets, and per key a small
  dome and a scissor (two frames, crossed arms).

What the builder derives from the layout (the matrix, the controller's and connector's places,
the screws) is written into the GLB's `extras.assembly.anatomy`, so it is data too.

The caps stay where the measurement put them; the internals are placed down from each cap. A key
whose `state` says its cap or switch is gone is built without it. Colours the photo cannot show
(the stem's red, the domes' grey) are assumptions (`glb.js` INTERNALS).

The file carries the assembly as an animation, `build` (`app/src/building/assembly.js`), an anatomy
and then the build:

1. the board's plan is drawn on the mat in cyan lines from the middle out: the case's outline,
   every key's outline, two dimension lines;
2. every part grows upward out of nothing at its height in an exploded stack over the plan, bottom
   first: the case, the layers, the switches (a wave from F and J out), the caps above them;
3. the stack holds, each level breathing out of step with the next;
4. it assembles from the bottom up: each layer drops (falling, speeding up), clicks a little below
   its place and settles; the switches drop into the plate in a wave; each cap lands on its switch,
   presses a key's travel and springs back, a cyan contact frame flashing out round it; the space
   bar last;
5. power on: a band of light sweeps under the caps, each key lifting as it passes;
6. the board types SEETANGENT (on the desk, the words appear on the monitor); with special caps,
   their print from the photo is laid on behind a second sweep of the light.

Parts only move straight up and down and grow only upward: nothing spins or swings through a
neighbour. Every part carries a thin ink outline (a LINES primitive of its sharp edges), dark on
light parts and light on dark ones, as in a technical drawing. The plan and the contact frames are
line parts too. The scene's `extras.assembly` lists the beats (what is shown from when) and the
length, which the site uses to narrate the build and move its camera.

## The references

| id | what it is | IoU | camera rms | doubts |
|---|---|---|---|---|
| office-black-100 | budget 100 % (zebronics): ANSI with an ISO-shaped Enter, 0.75 u F-row flush on the number row, two-row nav with the logo below, a 5.75 u space bar, red Z and arrows; worn legends drawn blank | 94.6 % | 3.0 px |  |
| logitech-k835-norwegian | Logitech K835 TKL, Norwegian ISO: combined Ø/Ö and Æ/Ä caps, media icons, low caps floating over a grey plate (the F-row placed by hand: the bright plate misleads the seam fit there) | 94.5 % | 2.1 px |  |
| raspberry-pi-keyboard-norwegian | official Raspberry Pi keyboard, Norwegian: 14.25 u compact, half-height top row, narrow Enter and 0.75 u keys beside it, numpad overlay, the berry key, half-height arrows | 93.1 % | 3.2 px |  |
| swedish-office-grey | grey 100 % office board, **Swedish** ISO, photographed from 40 degrees up: rows foreshortened (vertical scale 0.82), case extent and heights fitted to the silhouette | 98.0 % | 1.8 px | the fitted back height (54 mm) is too tall for an office board: the raised strip behind the F-keys and the shading pull it up; check against a spec |
| keychron-k2-top | Keychron K2, 75 % ANSI with Mac legends, from above; heights from the K2 Max's sourced numbers less a cap | 96.1 % | 0.06 px | light letters and dark-grey modifiers drawn one colour (the accent threshold) |
| keychron-k8-grey-wood | Keychron K8 TKL ANSI, grey frame, red Esc, 19 degrees up; heights from the K8 Pro's sourced numbers | 94.4 % | 0.22 px | ten lit dark-grey modifiers drawn light grey |
| keychron-q6-wrist-rest | Keychron Q6, 100 % German ISO, custom caps, a wide lens close up | 94.4 % | 3.6 px | teal and steel-blue caps sampled as one colour; the knob is not drawn |
| logitech-mx-keys-top | Logitech MX Keys, US with Mac and Windows legends, Logitech's own key widths; corners by eye (the mask meets the frame) | 96.8 % | 0.21 px | the raised back strip is not drawn |
| hhkb-pro-2-angled | HHKB Professional 2, charcoal, US; Topre drawn with the rubber-dome build (there is no Topre build) | 99.5 % | 0.89 px | the front-printed Fn layer is not in the description |
| planck-ez-cyan | Planck EZ, 12 x 4 grid with a 2 u space bar, ZSA icon legends; border by eye | 94.2 % | 0.10 px | no Planck EZ product layout (the library's ortho_4x12 is all 1 u) |
| cherry-g80-german | Cherry G80-3000, black, German ISO, every legend read; one case (the F-row 1 u up no longer splits it) | 99.2 % | 0.43 px | heights fitted to the outline |
| realforce-103-top | Realforce 103, US, one Windows key, 7 u space bar; drawn with the rubber-dome build | 98.9 % | 0.74 px | border widened 2.5 mm a side to the case's bottom edge |
| ibm-model-m-uk | IBM Model M, UK ISO, grey and white caps, the IBM badge and lock lights as decals; one case | 93.7 % | 0.52 px | heights assumed (only the overall 47 mm is sourced) |
| varmilo-va87m-green | Varmilo VA87M, a steep, turned, shallow-focus photo; eight anchors on legends moved 0.4 u back to the cap centres, the camera started from the anchors' homography, the case at its sourced 356 x 134 mm placed front to back only; MX caps floating over a white plate (key sink -7.4 mm) | 94.4 % | 5.3 px | heights assumed (front 9.5, back 14.4 mm); the border is by fit, thin at the front; the shallow focus blurs the far keys |
| corne-split-oled-wood | Corne (crkbd) split 3x6+3, 42 DSA-like caps, dark grey with cyan accents, two halves turned 18 and 57 degrees apart on a table; per-body fits, thumbs fanned 0/15/30 degrees, each half's PCB outline by eye, the OLED modules as decals | 93.3 % | 3.2 px | the camera's focal length sits at its lower bound (369 px for a 1024 px photo, a near-flat board barely constrains it); heights assumed (11 mm); the OLEDs stand 8 mm proud and the TRRS cable is not drawn |
| ergodox-wood | hand-built ErgoDox, 76 blank black caps, a wood top plate over clear acrylic, two halves turned apart, seen from about 40 degrees off vertical; anchors per half (the right half held at its anchors), thumb clusters turned 25 degrees, each half's wood outline by eye | 94.5 % | 4.1 px | no sourced size: pitch 19.05 mm, case height 26 mm by eye against the photo's sides (the mask takes in feet and shadow below the front edges); the plate's openings round each key group are drawn as a hole per key |
| apple-wireless-keyboard-swedish | Apple Wireless Keyboard (A1314), **Swedish**, a steep packshot (56 degrees) turned 60 degrees: the key plane from four keys marked by eye (anchors), the case from the photo's checked corners, the battery tube drawn, scissor internals under the low caps | 94.9 % | 0.9 px | no sourced A1314 size: pitch 19.05 mm and heights assumed (front 5 mm, an AA tube at the back) |

## Not yet

- The maker's logo on the case (a decal), and the keys tilted with the typing angle.
- Case shapes beyond the wedge, the battery tube (`case.sideProfile: "tube-back"`), polygon
  outlines and keyless bodies (step 4): the raised strip behind an office board's F-keys, curved
  fronts, a laptop's deck and screen; a keyless body is a flat-topped or sloped solid in the case's
  colour, with no steps, vents or rounding of its own.
- Sourced cap shapes for low and chiclet caps (`make-reference.py` APPROXIMATE draws them until
  then, marked as approximate in each reference's provenance).
- The camera refined against the silhouette (the case heights are assumed until a side photo or a
  spec gives them; they shift the outline).
- Profiles other than OEM-like rows in the builder (SA, DSA, XDA, Cherry, low-profile, chiclet).
