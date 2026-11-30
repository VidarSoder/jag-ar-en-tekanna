# scene

The setting SeeTangent's keyboards are shown in: a gaming desk at night. Made by
[`publishing/make-setting.py`](../../publishing/make-setting.py); do not edit these files by hand.

| File | What it is |
|---|---|
| `setting.glb` | The desk and everything on and behind it, real size: a dark walnut desk, a wool felt mat, a curved 34" monitor with a light bar, a mouse, headphones on a stand, a mug, a snake plant, the wall with its RGB glow, soft contact shadows. The keyboard's footprint centre is the origin, on the mat's top. |
| `environment.hdr` | The room's light (equirect, RGBE), for model-viewer's `environment-image`: the monitor and its glow behind, the light bar above it, a soft ceiling and fill from the front, a hint of cyan and magenta low at the sides. Close to white and near 1 upward, so caps show the colours read. Made in code. |

A keyboard is put into the setting by the builder's
[`src/building/merge-setting.js`](../src/building/merge-setting.js), which keeps the keyboard's
"build" animation (in the browser it fetches `setting.glb` from here; outside it, `building/` reads
it).

## Credits

Everything is made in code for SeeTangent except these textures, all from Poly Haven under
[CC0](https://creativecommons.org/publicdomain/zero/1.0/):

| Texture | Used for | Source |
|---|---|---|
| Walnut Veneer (diffuse) | the desk top, darkened, book-matched | <https://polyhaven.com/a/walnut_veneer> |
| Poly Wool Herringbone (diffuse, normal) | the desk mat, dyed charcoal | <https://polyhaven.com/a/poly_wool_herringbone> |

No HDRI is used: the environment and the monitor's picture (a nebula over a planet's limb) are
generated in `make-setting.py`.
