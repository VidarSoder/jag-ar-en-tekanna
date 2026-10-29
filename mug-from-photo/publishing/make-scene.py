"""Make the viewer's setting: app/scene/room.webp and app/scene/table.webp.

    python3 mug-from-photo/publishing/make-scene.py <room.hdr> <wood.jpg>

The room is a Poly Haven panorama (CC0, its 2k .hdr). It is blurred as a lens at full aperture
would, in linear light, with a disc: so the lamps, far brighter than the rest, spread into
round bokeh, as they do behind a product photo, and everything else goes soft. Then it is
tone mapped and only the band the viewer can see is kept (BAND, in elevation), at a width
where the blur is still sharper than a pixel on the screen needs. The wood is a Poly Haven
texture's colour map, made smaller.
"""
import sys
from pathlib import Path

import numpy as np
from PIL import Image
from scipy.signal import fftconvolve

APP = Path(__file__).resolve().parent.parent / "app"
WIDTH = 3072                     # the panorama's width as shipped (360 degrees)
BAND = (-50, 70)                 # the elevations kept, degrees; viewer.js ROOM_BAND says the same
BOKEH_DEG = 1.7                  # the disc's radius, degrees
EXPOSURE, WARM = 1.35, (1.04, 1.0, 0.93)
WOOD_SIZE = 768


def read_hdr(path):
    """A Radiance .hdr (RGBE, new-style run-length rows) as float32 linear RGB."""
    data = Path(path).read_bytes()
    head, _, rest = data.partition(b"\n\n")
    size, _, body = rest.partition(b"\n")
    _, h, _, w = size.split()
    h, w = int(h), int(w)
    out = np.empty((h, w, 4), np.uint8)
    pos = 0
    for y in range(h):
        if body[pos] != 2 or body[pos + 1] != 2:
            raise ValueError("only run-length encoded rows are read")
        pos += 4
        for c in range(4):
            x = 0
            while x < w:
                n = body[pos]; pos += 1
                if n > 128:
                    out[y, x:x + n - 128, c] = body[pos]; pos += 1; x += n - 128
                else:
                    out[y, x:x + n, c] = np.frombuffer(body, np.uint8, n, pos); pos += n; x += n
    e = out[..., 3].astype(np.float32)
    scale = np.where(e > 0, np.ldexp(1.0, (e - 136).astype(np.int32)), 0)
    return out[..., :3].astype(np.float32) * scale[..., None]


def room(hdr_path):
    img = read_hdr(hdr_path)
    # To the shipped width first (each channel as float), then the band.
    small = np.stack([np.asarray(Image.fromarray(img[..., c]).resize((WIDTH, WIDTH // 2), Image.BOX)) for c in range(3)], -1)
    px = WIDTH / 360
    top, bottom = int((90 - BAND[1]) * px), int((90 - BAND[0]) * px)
    r = BOKEH_DEG * px
    pad = int(r) + 2
    k = np.arange(-pad, pad + 1)
    disc = np.clip(r + 0.5 - np.hypot(*np.meshgrid(k, k)), 0, 1)
    disc /= disc.sum()
    # Wrap round the sides (it is a panorama), pad above and below with the edge rows.
    band = small[max(top - pad, 0):bottom + pad]
    band = np.concatenate([band[:, -pad:], band, band[:, :pad]], 1)
    blurred = np.stack([fftconvolve(band[..., c], disc, mode="same") for c in range(3)], -1)
    blurred = blurred[pad if top >= pad else top:, pad:-pad][: bottom - top]
    c = blurred * EXPOSURE * np.array(WARM, np.float32)
    c = c / (1 + c / 6)                                   # soft roll-off: lamps stay bright, never flat white
    c = np.clip(c, 0, 1) ** (1 / 2.2)
    out = APP / "scene" / "room.webp"
    Image.fromarray((c * 255 + 0.5).astype(np.uint8)).save(out, quality=72, method=6)
    print(out, out.stat().st_size, "bytes", c.shape[1], "x", c.shape[0])


def wood(path):
    out = APP / "scene" / "table.webp"
    Image.open(path).convert("RGB").resize((WOOD_SIZE, WOOD_SIZE), Image.LANCZOS).save(out, quality=78, method=6)
    print(out, out.stat().st_size, "bytes")


if __name__ == "__main__":
    room(sys.argv[1])
    wood(sys.argv[2])
