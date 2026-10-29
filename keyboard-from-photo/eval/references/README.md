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
│   ├── model.py            reference -> triangles: case wedge, keycaps per profile row (height, tilt, dish)
│   ├── legends.py          the legend atlas: one texture cell per cap top, its colour and legends as printed
│   ├── assembly.py         how a keyboard assembles: the case rises, the keys drop in from F and J outward
│   ├── glb.py              GLB writer: the case and every key as nodes of their own, the "build" animation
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

## Every key a part of its own: the build animation

A keyboard appears on the page by building itself, so every model is made of parts: the case, and
each key as a node of its own at its pivot (the middle of its footprint, at its base), with its
own mesh, all keys sharing the legend atlas. A key node's `extras` hold its index, legend, place in
the layout, landing time and check time; the scene's `extras.assembly` names the choreography.
The file carries it as an animation, `build` (`building/assembly.py`), a teleporter:

1. a hologram of the case (translucent cyan) flickers up;
2. a scan beam sweeps the board front to back, printing the real case out of the table behind it;
3. as it passes, every key gets a glowing landing pad and a column of light, and teleports down
   it from high above, spinning a full turn and growing from a third of its size, then lands with
   a squash; the column collapses into the pad. The space bar comes last, heavier;
4. a system check: a ripple runs out from F and J, each key dipping as if pressed.

The effects (hologram, beam, pads, columns) are parts of the file with glowing translucent
materials, so any glTF viewer plays it; the site's own viewer can redo it in shaders (bloom,
dissolve) from the same timing.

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
