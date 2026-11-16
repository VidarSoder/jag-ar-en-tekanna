"""The case shaped by step 1's own case mask (since 2026-11-16).

The built model's outline was where the product lost most after the legends (t11 end to end: modelIoU 0.84 against
the gold masks, while step 1's own case mask is 0.94 on gold): the layout library's case is a rounded rectangle round
the keys, and a real case is not (a laptop's deck, a wedge with a wide front, a knob's bump, a curved Alice). So, after
the chain has laid the keys, the case top's outline is taken from the mask itself:

1. the mask, sampled on the case top's plane through the chain's camera (each point of the plane, at the wedge's
   height there, drawn into the photo), is a raster over the plane in mm; its largest part, holes filled;
2. that raster, with every key's footprint added (a cap is never left off its case), becomes the case's polygon
   (`case.outline` "polygon", `case.outlineMm` in the layout frame), the board is built again and drawn through the
   same camera, moved by how far the new case's frame moved the keys;
3. the walls and caps stand above and below the plane, so the drawn outline overshoots the mask where the photo sees
   them (the front wall, a tall cap's back): the outline is corrected once by that overshoot (the level set
   2 d_mask - d_drawn, d the signed distance) and drawn again;
4. the best of the three (the library's case, the first and the corrected outline) by IoU with step 1's mask is kept,
   and the mask's shape only when it agrees at least GAIN better than the library's case. No gold is used: the photo
   decides, as the grown case's agreement does.

Boards of more than one body (split, modular, bodies[]) keep their cases: the mask's largest part is one half.
"""

import copy

import numpy as np
from PIL import Image
from scipy import ndimage
from skimage import measure

GAIN = 0.02        # the mask's case is kept only when the drawn outline agrees with the mask this much better
CELL = 1.0         # the plane raster's cell, mm
MARGIN = 0.35      # the raster reaches this share of the case (at least REACH mm) past each side
REACH = 40.0
KEY_PAD = 1.5      # mm round each key's footprint that the case always covers
TOLERANCE = 1.0    # the polygon's simplification, mm (raised until it has at most MAX_POINTS)
MAX_POINTS = 240   # keyboard/1 allows 512


def photo_mask(seen, photo_size, shape):
    """Step 1's case mask (frames.read: bool, in the letterbox square) over the photo, as a bool array of `shape`."""
    size, ox, oy, nw, nh = seen["square"]
    m = np.asarray(seen["mask"], bool)[oy:oy + nh, ox:ox + nw]
    im = Image.fromarray(m.astype(np.uint8) * 255).resize((shape[1], shape[0]), Image.BILINEAR)
    return np.asarray(im) > 127


def iou(a, b):
    union = (a | b).sum()
    return round(float((a & b).sum() / union), 4) if union else 0.0


def grid(case):
    """The plane raster's cell centres over world x, y (mm): the case and MARGIN past it."""
    W, D = case[:2]
    mx, my = max(MARGIN * W, REACH), max(MARGIN * D, REACH)
    return np.arange(-mx, W + mx, CELL), np.arange(-my, D + my, CELL)


def on_plane(mask, cam, case, xs, ys):
    """A photo-space mask (any scale) sampled on the case top's plane: rows over ys (world y, toward the back),
    columns over xs, each point at the wedge's height there (front height at y 0, back height at y D)."""
    W, D, fh, bh = case
    X, Y = np.meshgrid(xs, ys)
    Z = fh + (bh - fh) * Y / D
    px, z = cam.project(np.c_[X.ravel(), Y.ravel(), Z.ravel()])
    s = mask.shape[1] / cam.W
    u, v = np.floor(px[:, 0] * s).astype(int), np.floor(px[:, 1] * s).astype(int)
    ok = (z > 0) & (u >= 0) & (u < mask.shape[1]) & (v >= 0) & (v < mask.shape[0])
    out = np.zeros(X.size, bool)
    out[ok] = mask[v[ok], u[ok]]
    return out.reshape(X.shape)


def solid(r):
    """The raster's largest part, its holes filled."""
    lab, n = ndimage.label(r)
    if n == 0:
        return r
    sizes = ndimage.sum(r, lab, range(1, n + 1))
    return ndimage.binary_fill_holes(lab == 1 + int(np.argmax(sizes)))


def signed(r):
    """Signed distance (cells): positive inside."""
    return ndimage.distance_transform_edt(r) - ndimage.distance_transform_edt(~r)


def footprints(built, xs, ys):
    """Every key's footprint (its pivot and size: the middle and extent of what it covers, a turned key's too, KEY_PAD
    round it) on the plane raster."""
    out = np.zeros((len(ys), len(xs)), bool)
    for k in built.parts["keys"]:
        (cx, cy), (sx, sy) = k["pivotMm"][:2], k["sizeMm"]
        hx, hy = sx / 2 + KEY_PAD, sy / 2 + KEY_PAD
        c0, c1 = np.searchsorted(xs, [cx - hx, cx + hx])
        r0, r1 = np.searchsorted(ys, [cy - hy, cy + hy])
        out[r0:r1, c0:c1] = True
    return out


def frame_of(full, built):
    """The layout frame (mm, y toward the typist) from the world (mm, y toward the back), from the keys: world x =
    layout x - x0, world y = y0 - layout y; the median over the unturned keys. Returns (x0, y0) or None."""
    pitch = ((full.get("layout") or {}).get("pitchMm") or {})
    px, py = pitch.get("x") or 19.05, pitch.get("y") or pitch.get("x") or 19.05
    x0s, y0s = [], []
    for k in built.parts["keys"]:
        key = full["keys"][k["index"]] if k["index"] < len(full["keys"]) else None
        if not key or key.get("r"):
            continue
        lx, ly = (key["x"] + key.get("w", 1) / 2) * px, (key["y"] + key.get("h", 1) / 2) * py
        x0s.append(lx - k["pivotMm"][0])
        y0s.append(k["pivotMm"][1] + ly)
    return (float(np.median(x0s)), float(np.median(y0s))) if len(x0s) >= 4 else None


def polygon(r, xs, ys, frame):
    """The raster's outline as keyboard/1's outlineMm (layout frame, mm), simplified to at most MAX_POINTS."""
    contours = measure.find_contours(np.pad(r, 1).astype(float), 0.5)
    if not contours:
        return None
    c = max(contours, key=len) - 1                           # (row, col), the pad taken off
    tol = TOLERANCE / CELL
    while True:
        p = measure.approximate_polygon(c, tol)
        if len(p) <= MAX_POINTS + 1:
            break
        tol *= 1.5
    p = p[:-1] if len(p) > 3 and np.allclose(p[0], p[-1]) else p
    if len(p) < 3:
        return None
    x0, y0 = frame
    wx, wy = xs[0] + p[:, 1] * CELL, ys[0] + p[:, 0] * CELL
    return [[round(float(x + x0), 1), round(float(y0 - y), 1)] for x, y in zip(wx, wy)]


def shaped(full, outline):
    kb = copy.deepcopy(full)
    kb["case"] = {**(kb.get("case") or {}), "outline": "polygon", "outlineMm": outline}
    return kb


def moved(cam, built, built2, Camera):
    """The camera for built2, whose case frame moved its keys: the median shift of the same keys' pivots."""
    old = {k["index"]: np.asarray(k["pivotMm"], float) for k in built.parts["keys"]}
    d = [np.asarray(k["pivotMm"], float) - old[k["index"]] for k in built2.parts["keys"] if k["index"] in old]
    if not d:
        return None
    shift = np.median(np.array(d), axis=0)
    return Camera(cam.f, cam.rotvec, cam.t - cam.R @ shift, cam.k1, (cam.W, cam.H))


def shape(full, built, cam, case, mask, build, draw, Camera):
    """The case shaped by `mask` (photo-space bool at the silhouette's size). build(description) -> built,
    draw(built, camera) -> silhouette. Returns {"how": {...}} and, when the mask's case is kept, "description",
    "built", "camera", "silhouette"; None when it does not apply (no keys to place the frame, several bodies)."""
    if full.get("bodies") or (full.get("form") or {}).get("split") not in (None, "unibody") or full.get("split"):
        return None
    frame = frame_of(full, built)
    if frame is None or not mask.any():
        return None
    xs, ys = grid(case)
    keys = footprints(built, xs, ys)
    m_plane = solid(on_plane(mask, cam, case, xs, ys))
    base = draw(built, cam)
    tries = [{"iou": iou(base, mask), "silhouette": base}]
    plane = m_plane | keys
    for step in (1, 2):
        outline = polygon(solid(plane), xs, ys, frame)
        if outline is None:
            break
        kb = shaped(full, outline)
        try:
            built2 = build(kb)
        except Exception as err:                             # noqa: BLE001 - the builder refused the outline: keep the case
            tries.append({"iou": 0.0, "failed": str(err)[:200]})
            break
        cam2 = moved(cam, built, built2, Camera)
        if cam2 is None:
            break
        sil = draw(built2, cam2)
        tries.append({"iou": iou(sil, mask), "silhouette": sil, "description": kb, "built": built2, "camera": cam2,
                      "points": len(outline)})
        if step == 1:                                        # the overshoot of walls and caps, taken off once
            drawn = solid(on_plane(sil, cam, case, xs, ys))
            plane = ((2 * signed(m_plane) - signed(drawn)) > 0) | keys
    best = max(range(len(tries)), key=lambda i: tries[i]["iou"])
    kept = best > 0 and tries[best]["iou"] >= tries[0]["iou"] + GAIN
    how = {"iou": [t["iou"] for t in tries], "kept": bool(kept), "chosen": best if kept else 0}
    if kept:
        how["points"] = tries[best]["points"]
        return {"how": how, **{k: tries[best][k] for k in ("description", "built", "camera", "silhouette")}}
    return {"how": how}
