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
     places it; refine_case is not used. From straight above those tops lie on one plane and the
     fit cannot part focal from distance; `describe.focalPx` (read from the caps' lean) holds it.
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
    (key-units.json)        only where the caps are drawn as seen, not at their size (welled boards: kinesis-advantage-kb500):
                            each key's sourced size in u, which the end-to-end size check scores against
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

Rows marked private are built for photos in gold.json's private set (no open licence; see
eval/gold/README.md): the model is built without the photo, so it carries no decals, and keys.jpg,
overlay.jpg and compare.jpg stay out of git.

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
| filco-majestouch-105-top | Filco Majestouch, black, JIS layout in Latin letters only (no kana), 108 keys read key by key, from above | 99.0 % | 0.77 px | pitch 19.05 mm; heights assumed |
| cooler-master-quickfire-ultimate | CM Storm QuickFire Ultimate, black, US ANSI full size, backlight off, the QUICK FIRE space bar | 99.1 % | 1.40 px | heights assumed; the badge strip not drawn |
| leopold-fc660c-top | Leopold FC660C (Topre), Korean legends (한/영, 한자), 66 keys, from above; border by eye | 97.8 % | 1.86 px | Topre drawn with the rubber-dome build (no Topre build) |
| corsair-k65-rgb-box | Corsair K65 RGB (first TKL), caps floating over a black aluminium plate, US ANSI, Corsair's stacked print; one cap pulled (state cap-missing) | 94.0 % | 1.90 px | heights and border by eye; the plate's brushed finish drawn flat |
| atreus-and-anne-pro-2 | Anne Pro 2, 60 % ANSI, white with shine-through legends lit by RGB; the mask is the Anne alone (an Atreus lies below) | 96.5 % | 0.45 px | legends drawn in one colour, not lit; heights assumed |
| kinesis-advantage-kb500 | Kinesis Advantage (KB500), black with blue home-row caps, two key wells, turned thumb clusters, from above | 95.0 % | 0.56 px | the concave wells drawn flat, the caps at the size they show from above; key-units.json holds their sourced sizes in u (QMK LAYOUT) for the size check; footprint 425 x 211 mm against the sourced two halves |
| steelseries-apex-7-tkl-desk | SteelSeries Apex 7 TKL, black, US ANSI, per-key light, OLED and roller; the wrist rest outside the mask | 96.6 % | 1.34 px | legend colour assumed (lit); heights assumed |
| apple-extended-keyboard | Apple Extended Keyboard M0115 (1987), platinum, US ANSI, 105 keys with F13-F15, lock lights and the power key, from above | 99.2 % | 0.39 px | heights from the sourced overall height |
| apple-extended-keyboard-ii | Apple Extended Keyboard II (M3501), German ISO, yellowed, 106 keys, from in front and above | 97.3 % | 0.82 px | the flared sides drawn straight |
| apple-keyboard-ii-blue | Apple Keyboard II (M0487, ADB), platinum, US, the power key on a raised panel, dim soft photo | 93.9 % | 0.34 px | the raised rear panel not drawn; just over 93 % |
| apple-keyboard-m0116 | Apple Keyboard M0116 (ADB, 1987), platinum, US, the power key alone in the border, from above | 99.3 % | 0.61 px | the L-shaped Return's legend placement approximate |
| apple-m0110-top | Apple M0110, the original Macintosh keyboard (1984), 58 keys, from above | 99.5 % | 0.79 px |  |
| macintosh-plus-keyboard | the Macintosh Plus keyboard's photo, which shows an M0110 (58 keys), steep and turned, on a wooden desk | 95.8 % | 6.62 px | the gold source names the M0110A; coverage marks the Plus keyboard partial; camera rms high on a steep, soft photo |
| ducky-one-2-mini-purple | Ducky One 2 Mini, 60 % ANSI, purple frame, white caps with see-through legends; two caps pulled (state cap-missing) | 98.8 % | 0.12 px | heights assumed |
| ducky-one-2-sf-white-desk | Ducky One 2 SF, 65 % ANSI, white case and caps, under blue light, from above | 98.1 % | 3.18 px | heights assumed |
| glorious-gmmk-pro-honey-caps | Glorious GMMK Pro, 75 % ANSI, black, honey-and-milk XDA-style caps with US legends and kana, from above | 96.9 % | 1.54 px | XDA drawn with the nearest approximate profile; kana recorded, not drawn; the knob is a decal |
| glorious-gmmk-parts | Glorious GMMK full size, US ANSI, black, RGB lit, among loose parts; five caps off (V B N M and the space bar: state cap-missing); case at the sourced 440 x 129 mm | 95.8 % | 1.49 px | legends lit, colour assumed |
| ducky-shine-3-yellow-desk | Ducky Shine 3, full-size ANSI, yellow case and caps, on a desk behind a wrist rest, seen low from the front left; the hidden front strip not scored (gold ignore boxes) | 98.2 % | 0.04 px | heights assumed (22/30 mm); border by eye; no sourced Shine 3 size; legends unreadable |
| razer-blackwidow-chroma-box | Razer BlackWidow Chroma, US ANSI, on its box in a shop: M1-M5 macro column, Razer's own F-row places, two caps gone (state cap-missing) | 96.8 % | 1.87 px | the flared case drawn straight; border by eye (footprint 487 x 177 mm, no sourced size) |
| razer-huntsman-elite-german | Razer Huntsman Elite, German ISO, the media dial and buttons as decals | 95.8 % | 1.53 px | pitch 19.05 mm (no sourced size); border by eye; wrist rest not drawn |
| razer-huntsman-te-white | Razer Huntsman Tournament Edition, white, TKL, placed by eight anchors | 97.9 % | 3.07 px | pitch 19.05 mm (no sourced size); heights assumed 12/16 mm |
| wooting-60he-black-mat | Wooting 60HE, black, on a mat; the glare on the caps mapped back to black | 95.8 % | 3.99 px | heights not sourced (38 mm overall only); front badge not drawn |
| keychron-k3-v2-white | Keychron K3 V2, low-profile 75 %, Gateron low-profile switches on the low-profile build, darker modifiers set by eye, a low front view | 96.0 % | 7.26 px | the approximate low cap shape; the V2 size taken from the K3 Max; camera rms 7 px on a steep photo |
| asus-rog-azoth-75-grey | ASUS ROG Azoth, silver, from above, one cap pulled (state cap-missing); the OLED and the roller as features | 94.2 % | 1.27 px | heights from the 40 mm overall height; the screen also a decal |
| steelseries-apex-pro-wrist-rest | SteelSeries Apex Pro, full size, HyperX pudding caps, 15 anchors at the caps' tops; the front behind the wrist rest not scored (gold ignore box) | 99.1 % | 4.77 px | depth 127.8 mm from the photo against the Gen 3's sourced 139 mm; pudding skirts drawn in the caps' one colour |
| tofu65-silver-white-caps | KBDfans Tofu65 (the original), silver, white caps | 98.7 % | 0.98 px | not the 2.0, and boards.json has no original: extent from the silhouette; heights assumed |
| tofu65-black-white-alphas | KBDfans Tofu65, black, cream alphas, dark modifiers with cream legends | 98.8 % | 0.29 px | as the silver one; border by eye |
| asus-rog-strix-scope-ii-96-expo | ASUS ROG Strix Scope II 96, Korean legends, RGB lit at a trade show | 98.9 % | 0.87 px | Hangul recorded, not drawn (no glyphs); the side knob not drawn; heights assumed |
| apple-keyboard-a1048 | Apple Keyboard (2003, A1048), US, white caps in clear acrylic, names spelled out, legends at the lower left | 96.2 % | 2.59 px | no sourced size: pitch 19.05 mm assumed; heights copied from the Pro |
| apple-keyboard-aluminium-numpad | Apple Keyboard (2007, A1243) with numpad, UK ISO, seen from 41 degrees: half-height F-row with F13-F19, chiclet caps | 98.4 % | 1.89 px | the sourced depth (127 mm) disagrees with the photo |
| apple-pro-keyboard | Apple Pro Keyboard (2000), German ISO, white caps in clear acrylic, F13-F16 and the media keys; acrylic border by eye | 96.2 % | 0.74 px | pitch 19.72 mm from a museum width, probably too large; depth 128 mm against the museum's 152 mm |
| appledesign-keyboard-nmb | AppleDesign Keyboard (1994, M2980), UK ISO, cream, lock-light window and power key, the logo and a label as decals | 96.0 % | 0.11 px | the outline gives 466 mm against Apple's 475 mm |
| imac-g3-keyboard | Apple USB Keyboard (1998, iMac G3), Polish QWERTZ, graphite caps in translucent ice blue, half-height F-row and arrows | 96.3 % | 0.54 px | the back strip's notches and vents not drawn |
| magic-keyboard-us | Apple Magic Keyboard (2015, A1644), US, chiclet caps; pitch 18.98 mm from Apple's width | 98.1 % | 0.66 px | rows about 3 % closer than columns, one pitch for both |
| magic-keyboard-ipad-pro | Magic Keyboard for iPad Pro 11-inch, Japanese JIS, the base | 97.8 % | 0.11 px | pitch 19.05 mm assumed; kana recorded, not drawn |
| macbook-pro-thai | MacBook Pro 15-inch (late 2006) top case, Thai Kedmanee, from above | 97.4 % | 1.70 px | pitch 19.05 mm assumed; Thai legends recorded, not drawn |
| macbook-white-2006 | MacBook 13-inch (2006), white, US, the base seen from the side (base-only mask); trackpad decal | 96.7 % | 0.46 px | base heights 18/20 mm assumed; the decal is white on white |
| macbook-air-11-table | MacBook Air 11-inch (late 2010), US, the base on a table, steep (base-only mask); trackpad decal | 97.5 % | 0.40 px | heights 2/11 mm assumed; legends too small to read one by one |
| macbook-12-gold | MacBook 12-inch (2015), gold, Italian, the base | 99.2 % | 0.16 px | butterfly drawn as scissor; no trackpad (a decal does not lie on the sloped top) |
| powerbook-180c | Apple PowerBook 180c, US, the base with its trackball | 94.3 % | 0.07 px | heights 40/44 mm assumed |
| ibook-g4-12-white | iBook G4 12-inch, the base (base-only mask); trackpad, power button and grilles as decals | 99.1 % | 0.82 px | pitch 19.05 mm (no sourced size); three blank half caps in the F-row read as caps |
| ibook-g3-clamshell-blue | iBook G3 clamshell, blue, the base (base-only mask), placed by 11 anchors | 95.5 % | 0.44 px | the bulging shell and blue rim approximated by a wedge; keypad legends unread |
| apple-iic-plus-top | Apple IIc Plus, the whole computer from above | 97.8 % | 0.39 px | pitch 20.2 mm picked by silhouette (19.4 to 21.1 measured); the step to the vented top not drawn |
| apple-ii-1977-chm | Apple II (1977), the whole computer: the deck as one keyed case, the lid a keyless body at the sourced 114.3 mm | 95.9 % | 2.30 px | the deck's slope inferred from the sourced depth; vents, the step and the badge not drawn |
| lisa-2-museum | Apple Lisa keyboard under a Lisa 2, about 70 degrees steep; the case from its own outline (the diagonal right end); fixed mask | 93.8 % | 1.05 px | rows read as the M0110's; no legends readable; pitch 19.05 mm (no sourced size) |
| apple-adjustable-keyboard | Apple Adjustable Keyboard M1242, German ISO, opened: two turned halves, the space bar's centre piece and two palm rests as bodies; buttons as features | 95.7 % | 5.64 px | heights assumed; the curved space bar and fronts drawn straight; camera rms 5.6 px (one key plane for all bodies) |
| apple-iie-bilby | Apple IIe (enhanced, UK ISO), the whole computer from the front left: the keyed deck and the raised back section as a keyless body at the sourced 457.2 mm depth and 114.3 mm height | 96.5 % | 0.09 px | pitch 18.5 mm from Apple's width; the camera alone reads the depth about 6 % deeper; front 15 mm inferred; step face, vents and badge not drawn |
| apple-ii-plus-bilby | Apple II Plus (1979), the whole computer from the front left: the keyed deck and the raised back section as a keyless body at the sourced depth and height | 93.8 % | 0.15 px | pitch 18.8 mm from Apple's width; the camera alone reads the depth about 12 % deeper (the main loss); bevelled vents not drawn |
| dz60-tofu-keebtalk | DZ60 PCB in a silver KBDfans Tofu60 aluminium case, 60 % ANSI (61 keys), light alphas, grey modifiers, yellow Esc/Enter/space; private photo, front and above | 99.3 % | 1.0 px | the case is a Tofu60 with no sourced size (extent from the corners' fit); heights inferred (Tofu65 2.0 front 18.5 mm + 7°); OEM vs Cherry profile unsure; legend positions approximate |
| lofree-flow-windowscentral | Lofree Flow 84, white, low-profile, from straight above (private) | 99.5 % | 0.5 px | heights inferred from the sourced 24.5 mm overall and 3.9° angle; switch build drawn as low-profile plate and PCB (no Kailh-Lofree entry in mechanisms.json); side-by-side punctuation pairs drawn stacked |
| meletrix-zoom98-kfa | Meletrix Zoom98 (98 %, ANSI) in sky blue with a cream and blue GMK-style set and the LCD module, from straight above (private) | 99.3 % | 0.6 px | width and depth not sourced (corners at 19.05 mm/u); back height from the 7.7° angle; the screen module and the logo badge not drawn |
| qwertykeys-neo75-divinikey | Qwertykeys Neo75 (75 % ANSI, 80 keys, gapped F-row, dropped arrows), slate blue with white alphas, slate-blue modifiers and navy Esc/Enter; a retailer's product render straight from above (private) | 99.3 % | 0.23 px | judged a render, not a photo; letters drawn centred (printed at the upper left); keycap profile inferred (Cherry/GMK-style); back height from the 7° angle; silver bar and back-edge bumps not drawn |
| keychron-q5-nextrift | Keychron Q5 (original, no knob), 96 % ANSI Mac, silver case, dark/light grey caps, yellow Esc and Enter; straight top view (private) | 97.7 % | 0.91 px | size measured at 19.05 mm pitch (boards.json has only the wider Q5 Max, 408 x 145); heights are the Max's, assumed alike; OSA profile inferred; light-key icon not drawn |
| logitech-mx-mechanical-tomsguide | Logitech MX Mechanical, full size, US (Mac and Windows modifiers), graphite two-tone low-profile caps, from straight above (private) | 97.1 % | 0.72 px | front height 11 mm assumed (only 26.1 mm overall thickness sourced); dark logi bar along the back drawn in the light case colour; F-row icons as nearest Unicode signs; 1 ! drawn stacked, not side by side |
| qwertykeys-neo65-hlplanet | Qwertykeys Neo65 (Sonic HE+), silver aluminium, 65 % ANSI with a blocker, black caps with white legends, from straight above (private) | 97.1 % | 2.76 px | case size and heights from the Neo65 Core Plus variant (which Neo65 case is unknown; back height from the 7° angle); right-side legends washed out by the light, read as the US set; Hall-effect switches drawn as MX; cap profile assumed |
| glorious-gmmk-3-gamesradar | Glorious GMMK 3, 75 % ANSI US, white case, aftermarket four-shade blue gradient caps with dark legends, knob and badge plate, from above (private) | 96.6 % | 1.98 px | case 327 x 147 mm measured, under the catalog's 338 x 152 (that is the GMMK 3 PRO); heights assumed, and the front face renders about 18 px deeper than the photo shows; cap profile assumed (Cherry); switches not seen |
| keychron-q1-inverse | Keychron Q1 (original, Ins where the Max has its knob), 75 % ANSI Mac, white/slate caps, red Esc, straight from above (private) | 96.5 % | 1.1 px | heights are the Q1 Max's (assumed the same); measured width 322 mm vs sourced 327.5 mm; the model's back edge sits about 3 mm beyond the photo (camera fit slightly from behind) |
| keychron-q3-imore | Keychron Q3 with knob, TKL ANSI Mac legends, navy case with blue, grey-blue and mint caps, straight from above on a patterned mat (private) | 98.9 % | 2.88 px | case at the sourced 365.1 x 137 mm centred on the keys (photo's front border looks ~2 mm deeper than the back); keySinkMm 3.0 assumed; mic/light/F-row icons are the nearest font characters; OSA caps drawn as the builder's OEM-like rows |
| keychron-q2-inverse | Keychron Q2 (original, knob), 65 % ANSI Mac, black case, blue-grey/dark grey/red OSA caps, from above turned ~20° (private) | 95.5 % | 1.26 px | case at the sourced size (boards.json keychron-q2, original), centred (assumed); camera fit leans ~9° behind vertical, so a back-wall strip shows that the photo doesn't; keySinkMm 3 assumed; homing bars not drawn |
| meletrix-zoom65-input | Meletrix Zoom65, dark green aluminium, dark green + cream caps, brass knob module, 65 % ANSI; steep studio shot from the front left (private) | 99.3 % | 1.2 px | no sourced size: footprint from the 19.05 mm grid plus the fitted silhouette, heights fitted (7.3° vs sourced 6.5°); arrows 0.2 u towards the front, as fitted; knob size by eye; case corners from the answers (mask corner fit fails) |
| meletrix-zoom75-imore | Meletrix Zoom75 in yellow with a honey-and-milk MDA-like set and the screen module, seen from the front left at about 50° and turned 15° (private) | 99.5 % | 0.6 px | case extent fitted (326.5 x 139.2 mm; sourced 323.6 x 145.78 stood past the photo's back edge); sourced heights 22.14/34.73 mm; caps drawn as OEM rows; the screen module drawn as plain case; the three icon caps drawn blank |
| varmilo-minilo-pcworld | Varmilo Minilo 65 % (67 keys, ANSI blocker), white case with a mint frame, white/lavender/mint caps; steep front-left view, placed by 19 held key-top anchors (private) | 99.4 % | 3.9 px | case extent fitted (318.8 x 109.5 mm, sourced 320 x 113: back edge sat past the photo's); heights held 15/23 mm (back inferred from 33 mm overall); front-printed second legends not drawn; I key's icon uncertain |
| logitech-g915-tkl-techradar | Logitech G915 TKL, white, US ANSI, low-profile GL; near top view on light grey (private) | 97.6 % | 0.15 px | case heights assumed (22 mm overall only); case at sourced 368 x 150 via bezelMm (outline measured 2-3 % small at key-top plane); roller housing, logo, badge, lights not drawn; stacked legends drawn shift-on-top (Logitech prints them the other way) |
| zsa-moonlander-tomsguide | ZSA Moonlander Mark I, white, split 2 × 36 keys with turned thumb modules (red thumb key) and wings as keyless palm-rest bodies, lit shine-through legends, from nearly straight above; each half held at seven key-top anchors (private) | 97.1 % | 7.65 px | pitch 19.05 mm, the halves within 3 % of boards.json's 170 × 250 mm; case 13 mm and wings 12 mm assumed; the red pentagonal cap drawn as 2 × 1 u, the uniform profile as DSA, the hinged thumb module as one solid with its half; tenting legs and cables not drawn; camera rms high-ish (anchors fit a plain scale-and-turn to within about 6 px per half) |
| keychron-v1-rtings | Keychron V1 (no knob), 75 % ANSI Mac, smoke plastic case, slate-blue and black caps, red Esc and Enter, steep from the front left; keys placed by 31 held anchors on key tops (private) | 99.1 % | 0.35 px | heights the V1 Max's sourced 21.5 / 29.4 mm, assumed alike; the photo shows a thinner front face (likely an undercut bottom the builder cannot draw); extent fitted (321.9 x 131.6 mm; the Max's 328.5 x 148.7 gave 87.8 %) |
| epomaker-th80-rtings | Epomaker TH80 Pro (original 2022, not V2): white 75 % ANSI, 80 keys, red knob, yellow Esc/Enter/space, steep view on wood (private) | 98.8 % | 0.35 px | heights and extent fitted to the silhouette (boards.json is the V2 Pro, not used); caps 1.5 mm above the rim by eye; MDA caps drawn OEM-like; left Shift's robot icon not drawn |
| monsgeek-m1-hlplanet | MonsGeek M1 V5 TMR, 75 % ANSI with knob, black aluminium, grey-to-black gradient caps with side-printed legends, from nearly above (private) | 99.6 % | 2.1 px | V5 TMR, not catalog's base M1: size from the key grid and the read corners, heights assumed (20/29 mm); column names and profile not readable; Esc, column and arrows held across at 0.25 u steps |
| qwertykeys-qk80-geektopia | Qwertykeys QK80 (Mk1) x Eneba edition, TKL ANSI with a colour LCD right of the Up arrow, translucent periwinkle caps, red space bar; nearly top-down from the front (private) | 99.6 % | 0.99 px | not the Mk2 (nine-key nav, screen beside Up), so no boards.json sizes; heights held (front 17 mm from the front side through the camera, back assumed at 7°), footprint fitted to the silhouette; screen, lock lights, artwork and grey bottom band not drawn |
| wobkey-crush80-tomshardware | Wobkey Crush 80 Reboot Pro, warm silver, retro cream/grey/salmon caps, TKL ANSI with F13, from straight above (private) | 97.5 % | 2.2 px | size from boards.json (photo reads ~358 x 139 mm); heights not visible: front 23 mm inferred from the MX stack, back 30 mm assumed (the sourced 34 mm overall may or may not include caps) |
| logitech-g815-sypnotix | Logitech G815 LIGHTSYNC, white, US ANSI full size with G1–G5, M1–MR, media buttons and volume roller, RGB lit, from above (private) | 99.2 % | 0.07 px | case fitted to the silhouette at 471 x 147 mm (sourced 475 x 150 stood ~5 mm past the front, 3.6 mm past the left); heights assumed from the 22 mm overall, as the G915 TKL; legends drawn in the light's colour per key; roller diameter is the builder default |
| logitech-g915-trustedreviews | Logitech G915 LIGHTSPEED full size, black, UK ISO, G keys, bezel buttons and roller, RGB lit (private) | 99.2 % | 2.31 px | case fitted to the silhouette 469.8 x 147.1 mm (boards.json 475 x 150, 1-2 % less as on the G815); heights assumed; AltGr signs not drawn by the stack style; Caps Lock looks stepped, drawn plain |
| zsa-voyager-pcgamer | ZSA Voyager, black, split low-profile (26 keys a half, Choc), RGB-lit shine-through legends; steep front view on a dark mat, both halves held at 24 legend anchors each (private) | 98.6 % | 7.19 px | case 9 mm inferred from the sourced 16 mm overall; half measures ~136 x 135 mm vs sourced 140 x 145; thumb turn 30° mirrored (read 26–34°); light sheets show through the turned thumb keys' oversized deck holes |
| lily58-pro-fisenko | Lily58 Pro split 6x4+5, cream/grey sculpted caps, red Esc and thumb, OLEDs not drawn (private) | 98.6 % | 2.3 px | case height 11 mm assumed (boards.json has no size; pitch 19.05); caps drawn as SA (look MDA/KAT); big thumb keys 0.15 u behind QMK; builder adds a stray stabilizer under the 1.5 u thumbs |
| corsair-k70-rgb-pro-rtings | Corsair K70 RGB PRO, black, US ANSI full size with media keys, volume roller and clip-on wrist rest (keyless palm-rest body), ~45° view, placed by 14 anchors (private) | 98.1 % | 0.46 px | heights assumed (front 16, back 21.5; rest back 16); case front hidden under the rest (sourced depth); base sides inset in the photo, drawn straight; media keys drawn as flat round-ended buttons |
| cooler-master-sk630-tomshardware | Cooler Master SK630, US ANSI low-profile TKL, dark caps floating on brushed aluminium, RGB lit, steep front-left view turned ~37° (private) | 98.7 % | 0.3 px | no SK630 in boards.json: size is the 19.05 mm grid with the case fitted to the silhouette; back height held at a mild wedge (13.5 mm) as the silhouette cannot settle it; small F-key/nav/arrow icons left out |
| wooting-80he-rtings | Wooting 80HE, black, grey caps, US ANSI 80 % (84 keys), Lekker Hall-effect drawn as the MX build, on an acrylic stand seen almost face-on from the front (private) | 96.8 % | 1.06 px | back height assumed from the 2.8° typing angle (26.3 mm; matches RTINGS' 35 mm with caps); cap colours read as albedo under strong RGB light; LED bar, Wooting mark and stand not drawn |
| qwertykeys-qk65-tinhte | Qwertykeys QK65 Mk3 prebuilt (Console look): blue-grey 65 % with a screen module, white/charcoal caps with blue, red and green accents, from above-front on a kitchen scale (private) | 97.8 % | 0.10 px | no sourced size or heights: footprint measured through the camera, front 16 mm and 7° assumed (visible front only ~10 mm) |
| ducky-one-3-rtings | Ducky One 3 Yellow, full-size US ANSI plus four media keys, yellow case and caps, white Enter, seen from the front left on wood (private) | 93.4 % | 0.67 px | heights assumed (16/25 mm); the photo shows only ~7 mm of front face (undercut base, not drawable); top face read 444.6 x 132.1 mm vs boards.json 450 x 140 |
| kbdfans-kbd67-lite-cultists | KBDfans KBD67 Lite R2, teal see-through ABS case, white and dark grey GMK-style caps, 65 % ANSI blocker, from straight above (private) | 98.3 % | 2.29 px | heights assumed (none sourced; back from the R4's 6°); size measured (boards.json has only the R4, 315.5 × 110, within 0.7 %); camera needs cornersInCamera; see-through case drawn opaque |
| qwertykeys-qk75-milktooth | Qwertykeys QK75, anodized navy, blue kana caps with artisans and a knob, angled on dark wood (private, 1024 px) | 98.2 % | 1.36 px | no sourced size or heights (pitch-sized, heights held 16/32 mm from the photo); knob read from a round artisan; kana, picture caps and artisans not drawn |
| kbdfans-tofu60-keebtalk | KBDfans Tofu 60 %, silver aluminium, white GMK Pristine style caps, from straight above (private) | 98.2 % | 0.91 px | no sourced Tofu60 size: grid plus borders read off the photo (298.6 x 109.4 mm); heights from the Tofu65 2.0 front + 7°, not seen; profile Cherry assumed |
| kbdfans-kbd75-keebtalk | KBDfans KBD75, blue aluminium, GMK Nautilus-style caps (F7/F8 swapped, squid Enter), angled ~30° on white (private) | 99.4 % | 1.37 px | no sourced size or heights (no boards.json entry): borders read by eye to the answers' corners, front 16.5 mm checked against the photo, back 28 mm assumed; picture caps not drawn |
| apple-m0110a-keebtalk | Apple Macintosh Plus keyboard M0110A J (Japanese, 1986), from above: 78 keys, katakana beside US legends (not drawn), カナ and ¥ keys, inverted-L Return, keypad; yellowed beige case, warm-grey caps, yellowed space bar (private) | 98.5 % | 0.59 px | heights assumed from the M0110 reference (16.7/45 mm), not the catalogue's 62.5 mm; pitch 19.24 mm from the sourced 395 mm width; Alps assumed, drawn with the MX build; three kana legends uncertain |
| vortex-pok3r-pokde | Vortex Pok3r (classic, black aluminium, dark grey PBT OEM caps), 60 % ANSI from straight above (private) | 95.5 % | 2.5 px | border read by eye (the outline alone gave a case narrower than the keys); heights from a side photo of the Pok3r RGB in the same case; only a 1000 px photo |
| varmilo-va69-inet | Varmilo VA69 Special Edition, Nordic ISO 65 % with a two-column Insert/PgUp/Delete/PgDn cluster, dark grey case, white and red caps, from straight above (private, inet.se) | 98.1 % | 0.9 px | heights inferred from the 35 mm spec (keycaps assumed included) and the shop's side photo; front-printed F-keys and the frame's inner walls not drawn |
| ducky-mecha-mini-rtings | Ducky Mecha Mini V2, black aluminium 60 % US ANSI, black caps and red Enter, angled 45° on light wood (private, RTINGS; same picture as catalogue/shop-search row COM-01036) | 97.8 % | 0.30 px | heights assumed (12/17 mm, nothing sourced for the Mecha); undercut front with feet not drawable; Fn-layer front legends and logo left out |
| vortex-tab-75-mechkeys | Vortex Tab 75 (Race 3 layout), black case, light and mid grey caps, a shop's studio photo from straight above (private) | 98.9 % | 1.72 px | no sourced size (pitch x fitted grid); heights assumed; framed not confirmed from the side; cap profile unknown (drawn OEM-like) |
| das-keyboard-6-pro-digitaltrends | Das Keyboard 6 Professional, black, US ANSI, backlit; the stepped back-right section as a polygon outline; knob and media buttons as features; nearly from above (private) | 98.0 % | 3.12 px | front 10 mm from the visible front face (thin for MX); sourced depth taken as the main case's; knob 28 mm (25–30 by two photos); number-row legends drawn stacked the other way |
| varmilo-va109-inet | Varmilo VEA109M Moonlight V2 (VA109 V2), Nordic ISO full-size + 4 media keys, black case, grey/cyan caps, inet.se studio top view (private) | 98.2 % | 1.02 px | heights from a side photo of the VA108M Sea Melody (same case); key sink assumed; short fitted focal |
| hyperx-alloy-origins-techpowerup | HyperX Alloy Origins, black full-size ANSI with floating keys on an aluminium top, LEDs off, straight from above on white (private, techpowerup) | 99.1 % | 1.2 px | heights assumed (36.4 mm overall taken as with caps, front 14 mm guessed); low-res photo (960 px); legend icons approximated by Unicode; shifted signs drawn above, not beside |
| corsair-k100-rgb-tomshardware | Corsair K100 RGB, black US ANSI full size plus G1-G6 macro column, iCUE wheel, media keys and volume roller, lit RGB, no wrist rest, angled from the front on a bamboo desk (private) | 98.6 % | 2.22 px | no sourced size (pitch × layout, borders from the corners through the camera); back height 21.5 mm assumed from the K70 sibling, front 16 mm measured; legends marked as anchors with a 0.15 u offset |
| nuphy-air75-v2-trustedreviews | NuPhy Air75 V2, black, US ANSI Mac caps, low-profile, nearly top-down on a grey mat (private) | 98.2 % | 2.13 px | heights inferred (13.5 mm read as case without caps, back from the 2.5° incline); sourced width stands ~1 mm a side past the photo's outline; one corner radius for 8 and 6 mm corners |
| mode-sonnet-tomshardware | Mode Sonnet (75 % ANSI, Tsangan bottom row), navy with a copper accent bar, Mode Anthracite caps, straight from above (private) | 98.8 % | 1.54 px | size and heights (without caps) from boards.json mode-designs Sonnet; copper accent bar not drawn (keyless bodies take the case colour, no decals on private boards); keySinkMm assumed |
| keychron-q1-max-kitguru | Keychron Q1 Max with knob, 75 % ANSI Windows, black case, light grey/navy/teal KSA caps, from above on white (private) | 98.1 % | 2.02 px | KitGuru's image was stretched sideways; the gold photo undoes it (1920x1536); knob size read by eye |
| drop-ctrl-v2-gamesradar | Drop CTRL V2 TKL, black aluminium, grey two-tone OEM caps lit blue/violet, nearly from above on wood (private) | 98.6 % | 0.94 px | case heights assumed (boards.json height conflicting); back/front border split read off the silhouette; side-by-side legends drawn stacked |
| wooting-two-he-techpowerup | Wooting Two HE, black, US ANSI full size with 4 extra keys over the numpad, near top-down on white (private, greyscale photo) | 98.6 % | 2.29 px | width 445 mm from the photo, not the sourced 460 (RTINGS 44.6 cm, search summary only); heights from the sourced 39 mm overall less cap and switch; colours from spec (greyscale photo) |
| sofle-v1-adamcik | Sofle v1 (the designer's own 2019 build), split 6x4+5, 58 white and blue DSA-like caps on a white PCB sandwich, two bare OLEDs, one knob, from straight above; per-body anchor fits with the measured v1 stagger, thumbs turned 15/30 degrees, outlines from the mask (private) | 96.7 % | 1.3 px | heights assumed (11 mm); focal and k1 poorly constrained from straight above (k1 at its bound); stabilizers drawn under the 1x1.5 u thumbs (builder) |
| akko-5075b-plus-nextrift | Akko 5075B Plus (Black & Silver), 75 % ANSI Windows, black case, dark grey alphas and black modifiers, knob, RGB lit, from above ~14° off vertical (private) | 96.1 % | 2.57 px | case at the sourced 335 x 146 mm with a border read by eye (deeper at the back); heights read roughly off the review's side photo; the front wall leans in, drawn vertical (~20 px more front face); separate case pockets and light strip not drawn; ASA drawn as OEM-like rows |
| lotus-58-oppi | Lotus 58 Glow (v1.11), acrylic sandwich, blank black DSA caps with mint/pink accents, split, right half turned 90°, from straight above (private) | 95.1 % | 2.08 px | focal held at 1400 px (describe.focalPx, read off the caps' lean; the free fit stopped at its 691 px bound); heights 11 mm assumed; no encoder or OLED in this build |
| gdk-lab-dk1-tkl-geekhack | GDK Lab DK1-TKL (the study's "GDK TK1", by the owner's decision), WKL TKL ANSI with F13, silver case, dark grey and purple caps, a 3×2 u mixer novelty over the nav block; private, top-down | 98.7 % | 0.5 px | no published size (pitch × layout, borders read by eye); back height from the vendor's 7° angle; profile Cherry by look; novelty icons approximate; focal at its upper bound (10080 px, near orthographic, harmless from straight above) |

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
- Found while building the named and study boards (2026-11-01):
  - Shells: stepped computer cases (the Apple II family's steps and vents), flared sides
    (Extended Keyboard II, BlackWidow), bulging or bevelled shells (iBook G3).
  - Laptops: a trackpad as a recessed part, not a decal; a decal that follows a sloped top
    (MacBook 12).
  - Caps: the Kinesis's concave key wells; two-colour caps (pudding skirts).
  - Switches and builds: a Topre build (drawn as rubber dome) and a butterfly build (drawn as
    scissor).
  - Fonts: kana, Hangul and Thai legends (recorded, not drawn).
  - Controls: knobs on a side face.
  - Bodies: decals on keyless bodies; each keyed body's own key-plane heights (today one plane runs
    under every keyed body).
  - Scoring: occlusion where no `ignore` box is set (a wrist rest, a hand).
  - Tools: `capSwap` is not passed from layout.json into the description; a rubber-dome board with
    no free spot puts its controller board under the sheets with the chip on top, which can poke
    through.
