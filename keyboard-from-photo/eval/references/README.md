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
   drawing style, see `building/legends.py`), and the ones worn off (`worn`: drawn blank, as the
   board looks; the key keeps its legend in the description).
2. **Fit it to the photo** (`measuring/keys.py`): the photo straightened by the outline's corners
   (`measuring/corners.py`: tangents near each corner, since a phone lens bends long edges), then
   scale, angle and each block's offset found so key tops land on key tops and gaps on the dark
   seams. The fit's weakest keys point at a misread (a wrong width shows at once); the overlay
   `boards/<id>/keys.jpg` has quarter-u ticks for reading widths. Key pitch 19.05 mm gives the
   real size.
3. **Build and check** (`make-reference.py`): colours sampled from the photo (accent keys found
   and grouped), the keyboard/1 description, the model (OEM-style profile rows from
   `description/keycap-profiles.json`, a wedge case), a camera fitted to the keys' top centres and
   the case corners (pinhole + one radial lens term), and the renders.

## Layout

```
eval/references/
├── README.md
├── make-reference.py       boards/<id>/{layout.json, keys.json} -> reference.json, model.glb, overlay/compare/turntable, check.json
├── measuring/
│   ├── zoom.py             a photo crop, enlarged, with a labelled pixel grid (and points) for reading by eye
│   ├── corners.py          the outline's four corners from the gold mask
│   └── keys.py             the layout fitted to the photo; keys.json and keys.png
├── building/
│   ├── from_description.py a keyboard/1 description -> the builder's input: the only way in
│   ├── decals.py           logos and text on the case: placed through the camera, their pixels from the photo
│   ├── model.py            builder input -> triangles: the case (tray and deck), the internals, keycaps per profile row,
│   │                       and with a photo the special caps' real print (stains, wear, stickers), straightened from it
│   ├── internals.py        what is inside: the mechanism's layers and every key's switch, stabilizer or dome
│   ├── legends.py          the legend atlas: one texture cell per cap top, its colour and legends as printed
│   ├── assembly.py         how a keyboard assembles: plan, exploded stack, assembly bottom up, a typed word,
│   │                       the photo laid on
│   ├── glb.py              GLB writer: every part a node with its ink outline, the plan, the "build" animation
│   ├── merge_setting.py    a keyboard's GLB put into the gaming desk (app/scene/setting.glb), its animation kept
│   └── fonts/              Noto Sans SemiBold, Noto Sans Symbols 2, Noto Sans Math (OFL.txt): the legends' type
├── viewing/
│   ├── camera.py           the fitted camera (pinhole, k1), its JSON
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
`description/mechanisms.json`. `building/internals.py` draws three builds, as they look opened up, from the description and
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
(the stem's red, the domes' grey) are assumptions (`glb.py` INTERNALS).

The file carries the assembly as an animation, `build` (`building/assembly.py`), an anatomy and
then the build:

1. the board's plan is drawn on the mat in cyan lines from the middle out: the case's outline,
   every key's outline, two dimension lines;
2. every part grows upward out of nothing at its height in an exploded stack over the plan, bottom
   first: the case, the layers, the switches (a wave from F and J out), the caps above them;
3. the stack holds, each level breathing out of step with the next;
4. it assembles from the bottom up: each layer drops (falling, speeding up), clicks a little below
   its place and settles; the switches drop into the plate in a wave; each cap lands on its switch,
   presses a key's travel and springs back, a cyan contact frame flashing out round it; the space
   bar last;
5. the board types SEETANGENT.

Parts only move straight up and down and grow only upward: nothing spins or swings through a
neighbour. Every part carries a thin ink outline (a LINES primitive of its sharp edges), dark on
light parts and light on dark ones, as in a technical drawing. The plan and the contact frames are
line parts too. The scene's `extras.assembly` lists the beats (what is shown from when) and the
length, which the site uses to narrate the build and move its camera.

## The references

| id | what it is | IoU | camera rms | doubts |
|---|---|---|---|---|
| office-black-100 | budget 100 % (zebronics): ANSI with an ISO-shaped Enter, 0.75 u F-row flush on the number row, two-row nav with the logo below, a 5.75 u space bar, red Z and arrows; worn legends drawn blank | 94.6 % | 3.0 px |  |
| logitech-k835-norwegian | Logitech K835 TKL, Norwegian ISO: combined Ø/Ö and Æ/Ä caps, media icons, low caps floating over a grey plate (the F-row placed by hand: the bright plate misleads the seam fit there) | 93.6 % | 2.6 px |  |
| raspberry-pi-keyboard-norwegian | official Raspberry Pi keyboard, Norwegian: 14.25 u compact, half-height top row, narrow Enter and 0.75 u keys beside it, numpad overlay, the berry key, half-height arrows | 92.6 % | 3.3 px |  |
| swedish-office-grey | grey 100 % office board, **Swedish** ISO, photographed from 40 degrees up: rows foreshortened (vertical scale 0.82), case extent and heights fitted to the silhouette | 96.8 % | 1.8 px | the fitted back height (54 mm) is too tall for an office board: the raised strip behind the F-keys and the shading pull it up; check against a spec |
| apple-wireless-keyboard-swedish | Apple Wireless Keyboard (A1314), **Swedish**, a steep packshot (56 degrees) turned 60 degrees: the key plane from four keys marked by eye (anchors), chiclet caps | 78.9 % | 0.9 px | **not gold yet**: the case is a wedge, not the battery tube, and the outline overlaps the photo only 79 %; the photo is the hardest kind (white on white, steep) |

## Not yet

- The maker's logo on the case (a decal), and the keys tilted with the typing angle.
- Case shapes beyond the wedge: Apple's battery tube, the raised strip behind an office board's
  F-keys, curved fronts.
- Sourced cap shapes for low and chiclet caps (`building/model.py` APPROXIMATE draws them until
  then, marked as approximate in each reference's provenance).
- The camera refined against the silhouette (the case heights are assumed until a side photo or a
  spec gives them; they shift the outline).
- Profiles other than OEM-like rows in the builder (SA, DSA, XDA, Cherry, low-profile, chiclet).
