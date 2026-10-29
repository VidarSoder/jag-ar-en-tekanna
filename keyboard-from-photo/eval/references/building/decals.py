"""What is printed or fitted on the case outside the keys (keyboard/1 case.decals: logos, text,
labels, lock lights), as textures taken from the photo itself.

A decal is a rectangle on the case's top (its middle and size in mm, in the builder's frame: x from
the case's left, y from its front), so the description says where it is and what it is; the
pixels come from the photo, looked at through the camera fitted to it: the rectangle is sampled
point by point where the camera sees it, so it comes out straight, as if photographed from above.
Pixels like the case round the decal turn transparent, so only the print lands on the model's case,
under the keys. Without a photo (a description alone), a decal with text is drawn in type.

    place(bbox_px, camera, plane)                -> {"atMm": [x, y], "sizeMm": [w, h]}
    texture(photo, camera, plane, decal, ...)    -> RGBA image, top edge toward the back
"""

import math

import numpy as np
from PIL import Image, ImageDraw, ImageFont

from .legends import FAMILY

PX_PER_MM = 12
CLEAR = (16.0, 48.0)          # a pixel this far (RGB distance) from the case round it: clear .. fully printed


def _ray(camera, u, v):
    """The world ray (origin, direction) through photo pixel (u, v), the lens term undone."""
    x, y = (u - camera.W / 2) / camera.f, (v - camera.H / 2) / camera.f
    for _ in range(5):                                       # invert x * (1 + k1 r^2) by iteration
        d = 1 + camera.k1 * (x * x + y * y)
        x, y = (u - camera.W / 2) / camera.f / d, (v - camera.H / 2) / camera.f / d
    direction = camera.R.T @ np.array([x, y, 1.0])
    return camera.position(), direction


def _on_plane(camera, u, v, plane):
    """Where the ray through (u, v) meets the case's top (z = plane(y), a plane rising to the back)."""
    o, d = _ray(camera, u, v)
    z0, k = plane(0.0), plane(1.0) - plane(0.0)
    t = (z0 + k * o[1] - o[2]) / (d[2] - k * d[1])
    p = o + t * d
    return p[0], p[1]


def place(bbox_px, camera, plane):
    """A decal's place on the case top from its box in the photo (x0, y0, x1, y1 px)."""
    x0, y0, x1, y1 = bbox_px
    pts = [_on_plane(camera, u, v, plane) for u, v in ((x0, y0), (x1, y0), (x1, y1), (x0, y1))]
    xs, ys = [p[0] for p in pts], [p[1] for p in pts]
    return {"atMm": [round((min(xs) + max(xs)) / 2, 2), round((min(ys) + max(ys)) / 2, 2)],
            "sizeMm": [round(max(xs) - min(xs), 2), round(max(ys) - min(ys), 2)]}


def _grid(decal, plane):
    """The decal's points on the case top, a row per pixel from its back edge: (h, w, 3) mm."""
    (cx, cy), (w, h) = decal["atMm"], decal["sizeMm"]
    a = math.radians(decal.get("rotationDeg", 0.0))
    nw, nh = max(2, round(w * PX_PER_MM)), max(2, round(h * PX_PER_MM))
    lx = (np.arange(nw) + 0.5) / nw * w - w / 2
    ly = h / 2 - (np.arange(nh) + 0.5) / nh * h               # top row: the back edge
    gx, gy = np.meshgrid(lx, ly)
    x = cx + gx * math.cos(a) - gy * math.sin(a)
    y = cy + gx * math.sin(a) + gy * math.cos(a)
    z = np.vectorize(plane)(y)
    return np.stack([x, y, z], -1)


def sample(photo, camera, pts):
    """The photo's colour (bilinear, RGB floats) where the camera sees each point of pts (..., 3) mm."""
    shape = pts.shape[:-1]
    px, _ = camera.project(pts.reshape(-1, 3))
    img = np.asarray(photo.convert("RGB"), float)
    u = np.clip(px[:, 0] - 0.5, 0, img.shape[1] - 1.001)
    v = np.clip(px[:, 1] - 0.5, 0, img.shape[0] - 1.001)
    u0, v0 = np.floor(u).astype(int), np.floor(v).astype(int)
    fu, fv = (u - u0)[:, None], (v - v0)[:, None]
    return (img[v0, u0] * (1 - fu) * (1 - fv) + img[v0, u0 + 1] * fu * (1 - fv)
            + img[v0 + 1, u0] * (1 - fu) * fv + img[v0 + 1, u0 + 1] * fu * fv).reshape(*shape, 3)


def texture(photo, camera, plane, decal):
    """The decal as an RGBA image: the photo sampled across its rectangle (bilinear), clear where it
    matches the case round it (the median of its border), printed where it does not."""
    rgb = sample(photo, camera, _grid(decal, plane))
    border = np.concatenate([rgb[0], rgb[-1], rgb[:, 0], rgb[:, -1]])
    case = np.median(border, 0)
    dist = np.linalg.norm(rgb - case, axis=-1)
    alpha = np.clip((dist - CLEAR[0]) / (CLEAR[1] - CLEAR[0]), 0, 1)
    out = np.dstack([rgb, alpha * 255]).astype(np.uint8)
    return Image.fromarray(out, "RGBA")


def drawn(decal, colour="#d8d8d8"):
    """A decal with no photo to take it from: its text in type, else nothing (fully clear)."""
    w, h = decal["sizeMm"]
    img = Image.new("RGBA", (max(2, round(w * PX_PER_MM)), max(2, round(h * PX_PER_MM))), (0, 0, 0, 0))
    text = decal.get("text")
    if text:
        rgb = tuple(int((decal.get("colour") or colour)[i:i + 2], 16) for i in (1, 3, 5))
        size = max(8, int(img.height * 0.8))
        font = ImageFont.truetype(str(FAMILY[0]), size)
        while font.getlength(text) > img.width * 0.95 and size > 8:
            size -= 2
            font = ImageFont.truetype(str(FAMILY[0]), size)
        ImageDraw.Draw(img).text((img.width / 2, img.height / 2), text, font=font, fill=rgb + (255,), anchor="mm")
    return img
