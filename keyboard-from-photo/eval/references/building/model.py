"""A reference keyboard as triangles, from its measured description (reference.json).

Millimetres; x to the right, y toward the back, z up; the case's front-left bottom corner near the
origin. Keys come in key units (u, top-left origin, y down, as keyboard/1 and KLE), placed at the
pitch (19.05 mm unless the reference says otherwise). The case is a rounded-rectangle wedge: its
top a plane rising from the front height to the back height, the keys standing on it. Keycaps
follow their profile's row heights and top tilts from description/keycap-profiles.json (sourced,
or marked approximate there): a frustum with rounded corners, the top tilted per row and dished
(cylindrical across the width). Every triangle carries a material name; the GLB writer makes one
primitive per material. The keycaps share one material, "keys", textured with the legend
atlas (legends.py): every cap's colour and legends.
"""

import json
import math
import sys
from pathlib import Path

import numpy as np
from scipy import ndimage

from . import decals, internals
from .from_description import controls_of, bodies, key_colours, key_rects, key_turn
from .legends import make_atlas

PROFILES = json.loads((Path(__file__).resolve().parents[3] / "description" / "keycap-profiles.json").read_text())["profiles"]

# Shapes the profile table has no sourced numbers for, drawn so a board looks like itself until a
# drawing or a measurement gives the real ones. Approximations, never claimed as accurate: a
# reference using one copies it into its description's keycaps.profileGeometry (basis
# "approximation"), which the builder reads.
APPROXIMATE = {
    "low-uniform": {"basis": "approximation", "note": "Low uniform caps with a shallow dish (K835, Raspberry Pi style), drawn by eye.", "dishDepthMm": 0.4, "bottomMm": {"w": 18.0, "d": 18.0},
                    "topMm": {"w": 14.8, "d": 14.4}, "rows": {"uniform": {"heightMm": 7.0, "topTiltDeg": 0}}},
    "chiclet": {"basis": "approximation", "note": "Flat chiclet caps in a frame (Apple style), drawn by eye.", "dishDepthMm": 0.0, "bottomMm": {"w": 15.6, "d": 15.6},
                "topMm": {"w": 15.2, "d": 15.2}, "rows": {"uniform": {"heightMm": 2.2, "topTiltDeg": 0}}},
}


class Mesh:
    """Triangles with a material each and a texture coordinate per corner (`uv`, a function of
    the point; (0, 0) where the material has no texture)."""

    def __init__(self):
        self.p, self.t, self.m, self.uv, self.k, self.g = [], [], [], [], [], []
        self.uv_of = None
        self.key = -1                                       # the key the next triangles belong to (-1: the case)
        self.group = "case"                                 # the part they belong to: case, layer:*, switch:i, stab:i, key:i
        self.xform = None                                   # a rotated key's turn, applied to every point drawn for it

    def tri(self, a, b, c, mat):
        uv = [self.uv_of(q) if self.uv_of else (0.0, 0.0) for q in (a, b, c)]   # from the unturned points
        if self.xform:
            a, b, c = self.xform(a), self.xform(b), self.xform(c)
        n = len(self.p)
        self.p += [a, b, c]
        self.uv += uv
        self.t.append((n, n + 1, n + 2))
        self.m.append(mat)
        self.k.append(self.key)
        self.g.append(f"key:{self.key}" if self.key >= 0 else self.group)

    def quad(self, a, b, c, d, mat):
        self.tri(a, b, c, mat)
        self.tri(a, c, d, mat)

    def arrays(self):
        return np.array(self.p, float), np.array(self.t, int), list(self.m), np.array(self.uv, float)

    def key_ids(self):
        return np.array(self.k, int)

    def groups(self):
        return list(self.g)


def rounded_rect(x0, y0, x1, y1, r, seg=4):
    """Counter-clockwise outline (seen from above) of a rectangle with rounded corners."""
    r = max(0.0, min(r, (x1 - x0) / 2 - 1e-6, (y1 - y0) / 2 - 1e-6))
    pts = []
    for cx, cy, a0 in ((x1 - r, y0 + r, -90), (x1 - r, y1 - r, 0), (x0 + r, y1 - r, 90), (x0 + r, y0 + r, 180)):
        for i in range(seg + 1):
            a = math.radians(a0 + 90 * i / seg)
            pts.append((cx + r * math.cos(a), cy + r * math.sin(a)))
    return pts


def tray(mesh, outer_box, radius, inner_box, rim, floor, mat="case"):
    """The case as a tray: outer walls up to the rim (rim(y)), a band across the rim's top, inner
    walls down to the floor (floor(y)), the floor, and the bottom. The two outlines have the same
    number of points, so the band joins them point to point."""
    ox0, oy0, ox1, oy1 = outer_box
    ix0, iy0, ix1, iy1 = inner_box
    outer = rounded_rect(ox0, oy0, ox1, oy1, radius, seg=6)
    inner = rounded_rect(ix0, iy0, ix1, iy1, max(0.5, radius - min(ix0 - ox0, iy0 - oy0, ox1 - ix1, oy1 - iy1)), seg=6)
    n = len(outer)
    for i in range(n):
        a, b = outer[i], outer[(i + 1) % n]
        mesh.quad((*a, 0.0), (*b, 0.0), (*b, rim(b[1])), (*a, rim(a[1])), mat)            # outer wall
        c, d = inner[i], inner[(i + 1) % n]
        mesh.quad((*a, rim(a[1])), (*b, rim(b[1])), (*d, rim(d[1])), (*c, rim(c[1])), mat)  # rim band
        mesh.quad((*d, rim(d[1])), (*d, floor(d[1])), (*c, floor(c[1])), (*c, rim(c[1])), mat)  # inner wall
    cx, cy = (ix0 + ix1) / 2, (iy0 + iy1) / 2
    for i in range(n):
        c, d = inner[i], inner[(i + 1) % n]
        mesh.tri((cx, cy, floor(cy)), (*c, floor(c[1])), (*d, floor(d[1])), mat)            # floor
        a, b = outer[i], outer[(i + 1) % n]
        mesh.tri(((ox0 + ox1) / 2, (oy0 + oy1) / 2, 0.0), (*b, 0.0), (*a, 0.0), mat)        # bottom


def deck(mesh, area, holes, top, mat="deck"):
    """The case's top between the keys: the key area (x0, y0, x1, y1) at height top(y), less a hole
    per keycap (holes: rectangles, mm). Cut into bands at every hole edge, the solid runs of each
    band one quad each. Returns the holes' outlines (mm segments at the deck), for the ink."""
    x0, y0, x1, y1 = area
    xs = sorted({x0, x1, *(v for h in holes for v in (h[0], h[2]) if x0 < v < x1)})
    ys = sorted({y0, y1, *(v for h in holes for v in (h[1], h[3]) if y0 < v < y1)})
    def quad(xa, xb, ya, yb):
        mesh.quad((xa, ya, top(ya)), (xb, ya, top(ya)), (xb, yb, top(yb)), (xa, yb, top(yb)), mat)
    for ya, yb in zip(ys, ys[1:]):
        band = [h for h in holes if h[1] < (ya + yb) / 2 < h[3]]
        run = None
        for xa, xb in zip(xs, xs[1:]):
            if any(h[0] < (xa + xb) / 2 < h[2] for h in band):
                if run:
                    quad(run, xa, ya, yb)
                    run = None
            elif run is None:
                run = xa
        if run is not None:
            quad(run, xs[-1], ya, yb)
    lift = 0.05
    return [((a[0], a[1], top(a[1]) + lift), (b[0], b[1], top(b[1]) + lift))
            for hx0, hy0, hx1, hy1 in holes
            for a, b in (((hx0, hy0), (hx1, hy0)), ((hx1, hy0), (hx1, hy1)), ((hx1, hy1), (hx0, hy1)), ((hx0, hy1), (hx0, hy0)))]


def prism(mesh, ring_bottom, ring_top, mat_side, mat_top=None, top_centre=None, mat_bottom=None):
    """Walls between two rings of the same length (counter-clockwise from above), a fan on top
    (around top_centre when given, for a dish), and optionally a bottom."""
    n = len(ring_bottom)
    for i in range(n):
        a, b = ring_bottom[i], ring_bottom[(i + 1) % n]
        c, d = ring_top[(i + 1) % n], ring_top[i]
        mesh.quad(a, b, c, d, mat_side)
    if mat_top:
        centre = top_centre if top_centre is not None else tuple(np.mean(ring_top, axis=0))
        for i in range(n):
            mesh.tri(centre, ring_top[i], ring_top[(i + 1) % n], mat_top)
    if mat_bottom:
        centre = tuple(np.mean(ring_bottom, axis=0))
        for i in range(n):
            mesh.tri(centre, ring_bottom[(i + 1) % n], ring_bottom[i], mat_bottom)


KNOB_RIDGES = 36          # knurls round a knob's side (an approximation: knobs vary)


def knob(mesh, cx, cy, z0, d, h, mat, mark_mat="knob-mark"):
    """A rotary knob standing on z0: a knurled side (ridges in and out), a chamfer to a flat top,
    and a short line on the top showing where it points."""
    n = KNOB_RIDGES * 2
    at = lambda r, k, z: (cx + r * math.cos(2 * math.pi * k / n), cy + r * math.sin(2 * math.pi * k / n), z)
    side = lambda k: d / 2 if k % 2 == 0 else d / 2 - 0.35
    prism(mesh, [at(side(k), k, z0) for k in range(n)], [at(side(k), k, z0 + h - 0.8) for k in range(n)], mat)
    prism(mesh, [at(side(k), k, z0 + h - 0.8) for k in range(n)], [at(d / 2 - 0.8, k, z0 + h) for k in range(n)], mat, mat,
          (cx, cy, z0 + h))
    w, l = 0.5, d * 0.28                                     # the pointer, toward the back
    mesh.quad((cx - w, cy + d / 2 - 1.4 - l, z0 + h + 0.03), (cx + w, cy + d / 2 - 1.4 - l, z0 + h + 0.03),
              (cx + w, cy + d / 2 - 1.4, z0 + h + 0.03), (cx - w, cy + d / 2 - 1.4, z0 + h + 0.03), mark_mat)


def roller(mesh, cx, cy, z, d, width, mat):
    """A roller (a wheel turned by its edge): ridged round its rim, its axis left to right, its
    middle at z."""
    n = KNOB_RIDGES * 2
    rim = lambda k: d / 2 if k % 2 == 0 else d / 2 - 0.4
    at = lambda x, k: (x, cy + rim(k) * math.cos(2 * math.pi * k / n), z + rim(k) * math.sin(2 * math.pi * k / n))
    x0, x1 = cx - width / 2, cx + width / 2
    for k in range(n):
        mesh.quad(at(x0, k), at(x0, k + 1), at(x1, k + 1), at(x1, k), mat)
        mesh.tri((x0, cy, z), at(x0, k + 1), at(x0, k), mat)
        mesh.tri((x1, cy, z), at(x1, k), at(x1, k + 1), mat)


def row_of(key, profile):
    rows = profile.get("rows", {})
    want = key.get("profileRow")
    if want in rows:
        return rows[want]
    return next(iter(rows.values())) if rows else {"heightMm": 9.0, "topTiltDeg": 0}


def cap_top(x0, y0, x1, y1, profile):
    """The cap's top face (tx0, ty0, tx1, ty1) in mm over the slot (x0..x1, y0..y1)."""
    bw, tw = profile.get("bottomMm", {}), profile.get("topMm", {})
    dw, dd = 19.05 - (bw.get("w") or 18.16), 19.05 - (bw.get("d") or 18.16)
    sw = (bw.get("w") or 18.16) - (tw.get("w") or 12.36)
    sd = (bw.get("d") or 18.16) - (tw.get("d") or 14.16)
    bx0, bx1 = inset(x0, x1, dw / 2)
    by0, by1 = inset(y0, y1, dd / 2)
    tx0, tx1 = inset(bx0, bx1, sw / 2)
    ty0, ty1 = inset(by0, by1, sd / 2)
    return tx0, ty0, tx1, ty1


def inset(lo, hi, by, least=0.6):
    """lo..hi shrunk by `by` on each side, but never below `least` mm (or its own size) across: a
    tiny key (a 3 mm bar button) keeps a cap rather than turning inside out."""
    if hi - lo - 2 * by >= least:
        return lo + by, hi - by
    half = min(least, hi - lo) / 2
    mid = (lo + hi) / 2
    return mid - half, mid + half


def keycap(mesh, x0, y0, x1, y1, base_z, profile, row, mat, cell=None):
    """One keycap over the slot (x0..x1, y0..y1) in mm, y toward the back; base at base_z. With
    `cell` (its place in the legend atlas), the top face maps onto the cell (the back edge at the
    cell's top) and the sides onto a plain spot of it."""
    gap = 0.45                                           # each side: 18.16 mm caps on a 19.05 mm pitch
    bw = profile.get("bottomMm", {})
    dw = (19.05 - (bw.get("w") or 18.16))
    dd = (19.05 - (bw.get("d") or 18.16))
    (bx0, bx1), (by0, by1) = inset(x0, x1, dw / 2), inset(y0, y1, dd / 2)
    tw = profile.get("topMm", {})
    shrink_w = (bw.get("w") or 18.16) - (tw.get("w") or 12.36)
    shrink_d = (bw.get("d") or 18.16) - (tw.get("d") or 14.16)
    (tx0, tx1), (ty0, ty1) = inset(bx0, bx1, shrink_w / 2), inset(by0, by1, shrink_d / 2)
    h = row.get("heightMm") or 9.0
    tilt = math.radians(row.get("topTiltDeg") or 0)
    dish = profile.get("dishDepthMm") or 0.0
    cy = (ty0 + ty1) / 2
    W = tx1 - tx0
    bottom = [(x, y, base_z) for x, y in rounded_rect(bx0, by0, bx1, by1, 1.0)]
    def top_z(x, y):
        k = (2 * (x - (tx0 + tx1) / 2) / W) ** 2 if W > 0 else 0
        return base_z + h - (y - cy) * math.tan(tilt) - dish * (1 - min(k, 1))
    top = [(x, y, top_z(x, y)) for x, y in rounded_rect(tx0, ty0, tx1, ty1, 2.0)]
    centre = ((tx0 + tx1) / 2, cy, top_z((tx0 + tx1) / 2, cy))
    if cell:
        (u0, v0, u1, v1), plain = cell["rect"], cell["plain"]
        top_level = base_z + h - dish - abs(ty1 - ty0) * abs(math.tan(tilt)) - 0.5
        def uv_of(q):
            if q[2] < top_level:                           # bottom ring: a side
                return plain
            fx = min(max((q[0] - tx0) / (tx1 - tx0), 0), 1)
            fy = min(max((ty1 - q[1]) / (ty1 - ty0), 0), 1)
            return (u0 + fx * (u1 - u0), v0 + fy * (v1 - v0))
        mesh.uv_of = uv_of
    prism(mesh, bottom, top, mat, mat, centre)
    mesh.uv_of = None


SKIN_LIFT = 0.05                                            # mm over the cap top it covers
SKIN_PX_PER_MM = 10                                         # the skin atlas's resolution on the cap
SKIN_SEARCH_MM = 2.5                                        # how far the photo's cap may sit off the model's (fit error)
SKIN_MARGIN = 0.07                                          # each side of a cap top kept in its own colour (fit error)
SKIN_INK = (18.0, 52.0)                                     # RGB distance from the cap's own colour: clear .. fully printed
SKIN_CONTRAST = 1.3                                         # a photo's print is softer than the cap's: a little more
SKIN_MOST_INK = 0.38                                        # a cap whose top is more "ink" than this is misread: no skin


def cap_cell(photo, camera, top, cap_hex, printed=False, legend_hex=None):
    """One cap top's skin, straightened from the photo: the cap top's rectangle (tx0, ty0, tx1, ty1,
    and its plane z = a + b x + c y) sampled through the camera, row 0 at the back, moved by up to
    SKIN_SEARCH_MM to where the photo's own cap top is (the window whose rim the photo leaves clear).
    Only what the photo shows differing from the cap's own photographed colour (the median of the
    top) is taken: legends, wear, stains, stickers, as a difference laid on the description's cap
    colour (scaled to the described legend's contrast, `legend_hex`), so the model's colour and light
    stay. The margin stays plain, and so does a long thin mark along the edge of the trusted area (a
    fit off by a millimetre shows the gap or the cap's front there). None when the photo does not
    show this cap cleanly: its top mostly unlike a cap (hidden), print cut by the trusted area's rim,
    or no print where the cap has a legend (`printed`); the cap then keeps its drawn legend."""
    tx0, ty0, tx1, ty1, (a, b, c) = top
    k = SKIN_PX_PER_MM
    nw, nh = max(4, round((tx1 - tx0) * k)), max(4, round((ty1 - ty0) * k))
    e = round(SKIN_SEARCH_MM * k)                            # the photo round the cap, for finding where its top really is
    gx, gy = np.meshgrid(tx0 + (np.arange(-e, nw + e) + 0.5) / k, ty1 - (np.arange(-e, nh + e) + 0.5) / k)
    wide = decals.sample(photo, camera, np.stack([gx, gy, a + b * gx + c * gy], -1))
    inner = np.zeros((nh, nw), bool)
    mx, my = round(nw * SKIN_MARGIN), round(nh * SKIN_MARGIN)
    inner[my:nh - my, mx:nw - mx] = True
    rim = np.zeros((nh, nw), bool)                          # the trusted area's outer band: clear where the window fits
    rim[my:nh - my, mx:nw - mx] = True
    rim[my + 3:nh - my - 3, mx + 3:nw - mx - 3] = False
    own = np.median(wide[e:e + nh, e:e + nw][inner], 0)
    marked = np.linalg.norm(wide - own, axis=-1) > SKIN_INK[1]
    step = max(1, round(0.5 * k))
    best = min(((marked[e + dy:e + dy + nh, e + dx:e + dx + nw][rim].mean() + 0.01 * math.hypot(dx, dy) / max(e, 1), dx, dy)
                for dy in range(-e, e + 1, step) for dx in range(-e, e + 1, step)))
    _, dx, dy = best                                         # the window where the photo's cap top fits: nothing on its rim
    rgb = wide[e + dy:e + dy + nh, e + dx:e + dx + nw]
    own = np.median(rgb[inner], 0)
    ink = np.clip((np.linalg.norm(rgb - own, axis=-1) - SKIN_INK[0]) / (SKIN_INK[1] - SKIN_INK[0]), 0, 1) * inner
    if (ink[inner] > 0.5).mean() > SKIN_MOST_INK:
        return None
    blobs, _ = ndimage.label(ink > 0.15)
    x0, x1, y0, y1 = mx, nw - mx - 1, my, nh - my - 1         # the trusted area's rim
    for n, box in enumerate(ndimage.find_objects(blobs), 1):  # a long thin mark along the rim is the cap's edge
        ys, xs = box                                         # or the gap, seen off by a little: not print
        h, w = ys.stop - ys.start, xs.stop - xs.start
        along_x = (ys.start <= y0 or ys.stop - 1 >= y1) and w >= 0.35 * (x1 - x0) and h <= 0.3 * (y1 - y0)
        along_y = (xs.start <= x0 or xs.stop - 1 >= x1) and h >= 0.35 * (y1 - y0) and w <= 0.3 * (x1 - x0)
        if along_x or along_y:
            ink[blobs == n] = 0
        elif (ink[box] > 0.5).sum() >= 6 and (ys.start <= y0 or ys.stop - 1 >= y1 or xs.start <= x0 or xs.stop - 1 >= x1):
            return None                                      # print cut by the rim: the photo's cap sits off this one
    if printed and (ink > 0.5).sum() < 0.004 * inner.sum():
        return None                                          # the cap has a legend the photo does not show here: off
    cap = np.array([int(cap_hex[i:i + 2], 16) for i in (1, 3, 5)], float)
    gain = SKIN_CONTRAST
    if legend_hex and (ink > 0.5).any():                     # print as strong as the described legend: a washed-out
        want = np.linalg.norm(np.array([int(legend_hex[i:i + 2], 16) for i in (1, 3, 5)], float) - cap)   # photo
        got = np.percentile(np.linalg.norm(rgb - own, axis=-1)[ink > 0.5], 90)        # gets its print back
        gain = float(np.clip(want / max(got, 1.0), SKIN_CONTRAST, 3.0))
    out = np.clip(cap + gain * (rgb - own) * ink[..., None], 0, 255).astype(np.uint8)
    return out


def special_cap(key):
    """Whether a cap is one the photo shows better than the builder draws it, by its description:
    marks on it (stains, dirt, scratches, shine, stickers, yellowing), a worn legend, a cap moved,
    foreign or blank (capSwap), a logo or icon glyphs. Every other cap is drawn: a normal legend in
    the builder's type looks cleaner than a photo's."""
    legend = key.get("legend") or {}
    return bool(key.get("marks") or legend.get("worn") or key.get("capSwap") or legend.get("layout") == "logo"
                or any(g.get("icon") for g in legend.get("glyphs", []) if isinstance(g, dict)))


def photo_skin(mesh, ref, cap_of, turned):
    """The photo laid onto the special caps (special_cap; with a photo and its fitted camera): each
    whose photo reads cleanly (cap_cell) gets a copy of its top lifted SKIN_LIFT, textured with its
    real print on its own colour, in a group per key ("skin:key:i", riding with the key), never
    reaching past its own top. Turned keys keep their drawn legends. The case gets no skin: what is
    printed on it comes as decals. Returns (the groups as [{label, parent, kind, at}], at: 0..1
    across the board for the sweep; the cells, in group order)."""
    photo, camera = ref.get("photo"), ref.get("camera")
    if photo is None or camera is None or not mesh.t:
        return [], []
    P = np.array(mesh.p, float)
    T = np.array(mesh.t, int)
    tri = P[T]
    nrm = np.cross(tri[:, 1] - tri[:, 0], tri[:, 2] - tri[:, 0])
    nz = nrm[:, 2] / np.maximum(np.linalg.norm(nrm, axis=1), 1e-12)
    tops = {}
    for n in range(len(T)):
        key = mesh.k[n]
        if key >= 0 and key not in turned and mesh.m[n] == "keys" and nz[n] > 0.7:
            tops.setdefault(key, []).append(n)
    W = max(P[:, 0].max() - P[:, 0].min(), 1e-6)
    x_left = P[:, 0].min()
    out, cells = [], []
    for key in sorted(tops):
        sel = tops[key]
        v = tri[sel].reshape(-1, 3)
        tx0, ty0, tx1, ty1 = v[:, 0].min(), v[:, 1].min(), v[:, 0].max(), v[:, 1].max()
        plane = np.linalg.lstsq(np.c_[np.ones(len(v)), v[:, 0], v[:, 1]], v[:, 2], rcond=None)[0]
        k = ref["keyboard"]["keys"][key]
        if not special_cap(k):
            continue                                         # a normal cap: its drawn legend says it all
        legend = k.get("legend") or {}
        printed = any(isinstance(v, str) and v.strip() for f, v in legend.items() if f not in ("layout", "worn"))
        cell = cap_cell(photo, camera, (tx0, ty0, tx1, ty1, plane), cap_of[key], printed and not legend.get("worn"),
                        key_colours(ref["keyboard"], k)[1])
        if cell is None:
            continue
        label = f"skin:key:{key}"
        for n in sel:
            base = len(mesh.p)
            for q in tri[n]:
                mesh.p.append(tuple(q + [0, 0, SKIN_LIFT]))
                mesh.uv.append((float((q[0] - tx0) / (tx1 - tx0)), float((ty1 - q[1]) / (ty1 - ty0))))   # in the cell; placed by skin_atlas
            mesh.t.append((base, base + 1, base + 2))
            mesh.m.append("photo")
            mesh.k.append(-1)
            mesh.g.append(label)
        out.append({"label": label, "parent": f"key:{key}", "kind": "key",
                    "at": round(min(max(((tx0 + tx1) / 2 - x_left) / W, 0.0), 1.0), 4)})
        cells.append(cell)
    return out, cells


def skin_atlas(mesh, skins, cells, pad=2):
    """The skin cells packed in rows into one JPEG; each skin triangle's uv moved from its cell's
    0..1 into the cell's place. Returns the JPEG's bytes."""
    import io
    from PIL import Image
    width = 1024
    while True:
        places, x, y, row = [], 0, 0, 0
        for c in cells:
            h, w = c.shape[:2]
            if x + w + 2 * pad > width:
                x, y, row = 0, y + row, 0
            places.append((x + pad, y + pad))
            x += w + 2 * pad
            row = max(row, h + 2 * pad)
        if y + row <= width:
            break
        width *= 2
    img = Image.new("RGB", (width, width), (128, 128, 128))
    for c, (px, py) in zip(cells, places):
        tile = Image.fromarray(c, "RGB")
        img.paste(tile.resize((tile.width + 2 * pad, tile.height + 2 * pad)), (px - pad, py - pad))   # bleed for filtering
        img.paste(tile, (px, py))
    rect = {sk["label"]: ((px) / width, (py) / width, (px + c.shape[1]) / width, (py + c.shape[0]) / width)
            for sk, c, (px, py) in zip(skins, cells, places)}
    for n, label in enumerate(mesh.g):
        if label in rect:
            u0, v0, u1, v1 = rect[label]
            for j in mesh.t[n]:
                fu, fv = mesh.uv[j]
                mesh.uv[j] = (u0 + fu * (u1 - u0), v0 + fv * (v1 - v0))
    buf = io.BytesIO()
    img.save(buf, "JPEG", quality=90)
    return buf.getvalue()


def build(ref):
    """Triangles for the case and every key of a reference."""
    kb = ref["keyboard"]
    pitch = ref.get("pitchMm", 19.05)
    case = ref["case"]                                    # in u: left, back (top of photo), right, front
    left, back, right, front = case["extentU"]
    W, D = (right - left) * pitch, (front - back) * pitch
    fh, bh = case["frontHeightMm"], case["backHeightMm"]
    r = case.get("cornerRadiusMm", 6.0)
    to_mm = lambda u, v: ((u - left) * pitch, (front - v) * pitch)          # u (y down) -> mm (y back)
    plane = lambda y: fh + (bh - fh) * y / D
    mesh = Mesh()
    keycaps = kb.get("keycaps", {})
    profile = keycaps.get("profileGeometry") or PROFILES.get(keycaps.get("profile"), PROFILES["oem"])
    if profile.get("basis") == "unknown":
        profile = PROFILES["oem"]
    sink = case.get("keySinkMm", 2.0)
    cap_base = lambda y: plane(y) - sink
    drawing = ref.get("legendDrawing", {})
    rgb = lambda h: tuple(int(h[i:i + 2], 16) for i in (1, 3, 5))
    caps, faces, slots, cap_of = [], [], {}, {}
    for i, key in enumerate(kb["keys"]):
        state = key.get("state", "complete")
        cap, legend_colour = key_colours(kb, key)
        rects = key_rects(key)
        for j, (x, y, w, h) in enumerate(rects):
            ax, ay = to_mm(x, y + h)
            bx, by = to_mm(x + w, y)
            if j == 0:
                slots[i] = (key, ax, ay, bx, by, state)
            if state in ("cap-missing", "switch-missing", "empty"):
                continue                                     # no cap on it: the board as it is
            tx0, ty0, tx1, ty1 = cap_top(ax, ay, bx, by, profile)
            draw = drawing.get(str(i), {})
            faces.append({"w_mm": tx1 - tx0, "h_mm": ty1 - ty0, "cap_rgb": rgb(cap),
                          "legend": key.get("legend") if j == 0 else None, "style": draw.get("style", "center"),
                          "worn": draw.get("worn"), "colour": rgb(legend_colour), "marks": key.get("marks") if j == 0 else None})
            caps.append((i, key, ax, ay, bx, by))
            cap_of.setdefault(i, cap)
    # A rotated key (KLE's r, rx, ry): its cap is drawn turned (mesh.xform); its switch, holes and
    # cut-outs sit under the turned cap's middle, square to the board.
    def turn_of(key):
        t = key_turn(key)
        if not t:
            return None
        cx, cy = to_mm(t[1], t[2])
        a = -math.radians(t[0])                              # clockwise on the layout (y down) is negative here
        return lambda q: (cx + (q[0] - cx) * math.cos(a) - (q[1] - cy) * math.sin(a),
                          cy + (q[0] - cx) * math.sin(a) + (q[1] - cy) * math.cos(a), *q[2:])
    turns = {i: turn_of(k) for i, k in enumerate(kb["keys"]) if key_turn(k)}
    def settled(i, ax, ay, bx, by):
        if i not in turns:
            return ax, ay, bx, by
        mx, my = turns[i](((ax + bx) / 2, (ay + by) / 2))[:2]
        return mx - (bx - ax) / 2, my - (by - ay) / 2, mx + (bx - ax) / 2, my + (by - ay) / 2
    # What is inside, per body (a split board's halves each have theirs): the mechanism's layers
    # and every key's switch, under its cap.
    form_split = (kb.get("form") or {}).get("split")
    groups = (bodies(kb["keys"], split=form_split == "split", whole=form_split == "unibody") if len(kb["keys"]) > 1
              else [list(range(len(kb["keys"])))])
    margin = sum(((kb.get("case") or {}).get("bezelMm") or {}).get(side) or 8.0 for side in ("left", "top", "right", "bottom")) / 4
    lines, subs, anatomy, outlines = {}, [], [], []
    for members in groups:
        mine = {i: settled(i, *slots[i][1:5]) for i in members if i in slots}
        if not mine:
            continue
        area = (min(v[0] for v in mine.values()) - 1.5, min(v[1] for v in mine.values()) - 1.5,
                max(v[2] for v in mine.values()) + 1.5, max(v[3] for v in mine.values()) + 1.5)
        area = (max(area[0], 2.0), max(area[1], 2.0), min(area[2], W - 2.0), min(area[3], D - 2.0))
        build_name, layers, zero = internals.add(mesh, sys.modules[__name__], ref,
                                                 [(i, slots[i][0], *mine[i], slots[i][5]) for i in sorted(mine)], cap_base, area)
        for group, items in internals.add.lines.items():
            lines.setdefault(group, []).extend(items)
        subs += [p for p in internals.add.subs if p["label"] not in {q["label"] for q in subs}]
        anatomy.append(internals.add.anatomy)
        outer = (0, 0, W, D) if len(groups) == 1 else (max(area[0] - margin + 1.5, 0), max(area[1] - margin + 1.5, 0),
                                                       min(area[2] + margin - 1.5, W), min(area[3] + margin - 1.5, D))
        outlines.append((outer, area, members))
    internals.add.lines, internals.add.subs = lines, subs
    internals.add.anatomy = anatomy[0] if len(anatomy) == 1 else {"build": anatomy[0]["build"], "bodies": anatomy}
    # The case: per body a tray round them, its rim at the measured case top, its floor under the
    # lowest layer, and its top deck over the key area with a hole per keycap (its bottom, 0.35 mm
    # round), so between the keys and the key blocks the case shows, as on the board, not its inside.
    floor = lambda y: max(1.2, zero(y) + min(b for _, b, _ in layers) - 0.3)
    mesh.group = "case"
    bw = profile.get("bottomMm", {})
    gw, gd = (19.05 - (bw.get("w") or 18.16)) / 2 - 0.35, (19.05 - (bw.get("d") or 18.16)) / 2 - 0.35
    hole_ink = []
    for outer, area, members in outlines:
        tray(mesh, outer, r, area, plane, floor)
        holes = []
        for i in members:
            key = kb["keys"][i]
            if key.get("state") == "empty":                  # no key at all here: the case is whole
                continue
            for x, y, w, h in key_rects(key):
                ax, ay = to_mm(x, y + h)
                bx, by = to_mm(x + w, y)
                if i in turns:                               # a turned key: the hole round its turned outline
                    pts = [turns[i]((px, py)) for px, py in ((ax, ay), (bx, ay), (bx, by), (ax, by))]
                    ax, ay, bx, by = min(p[0] for p in pts), min(p[1] for p in pts), max(p[0] for p in pts), max(p[1] for p in pts)
                holes.append((max(ax + gw, area[0]), max(ay + gd, area[1]), min(bx - gw, area[2]), min(by - gd, area[3])))
        hole_ink += deck(mesh, area, holes, plane)
    # What is printed on the case outside the keys (case.decals): taken from the photo where there is
    # one (through its fitted camera), else drawn from its text; packed into the same atlas.
    marks = []
    for decal in (kb.get("case") or {}).get("decals") or []:
        if not decal.get("atMm") or not decal.get("sizeMm"):
            continue
        image = (decals.texture(ref["photo"], ref["camera"], plane, decal) if ref.get("photo") is not None and ref.get("camera") is not None
                 else decals.drawn(decal))
        faces.append({"w_mm": decal["sizeMm"][0], "h_mm": decal["sizeMm"][1], "image": image})
        marks.append(decal)
    atlas, cells = make_atlas(faces)
    for decal, cell in zip(marks, cells[len(cells) - len(marks):]):
        (cx, cy), (w, h) = decal["atMm"], decal["sizeMm"]
        a = math.radians(decal.get("rotationDeg", 0.0))
        corner = lambda lx, ly: (cx + lx * math.cos(a) - ly * math.sin(a), cy + lx * math.sin(a) + ly * math.cos(a))
        (u0, v0, u1, v1) = cell["rect"]
        pts = [corner(-w / 2, -h / 2), corner(w / 2, -h / 2), corner(w / 2, h / 2), corner(-w / 2, h / 2)]
        uvs_of = {pts[0]: (u0, v1), pts[1]: (u1, v1), pts[2]: (u1, v0), pts[3]: (u0, v0)}   # the cell's top is the back
        mesh.uv_of = lambda q: uvs_of.get((q[0], q[1]), (u0, v0))
        mesh.group = "case"
        mesh.quad(*[(x, y, plane(y) + 0.06) for x, y in pts], "decal")
        mesh.uv_of = None
    cells = cells[:len(cells) - len(marks)] if marks else cells
    spans = {}
    travel = internals.TRAVEL.get(build_name, 3.5)
    for (i, key, ax, ay, bx, by), cell in zip(caps, cells):
        base = cap_base((ay + by) / 2) - (travel if key.get("pressed") else 0.0)   # held down in the photo
        mesh.key = i
        mesh.xform = turns.get(i)
        if key.get("kind") == "encoder":                     # a knob in the key's place, its own colour or metal
            own = (key.get("colour") or {}).get("cap")
            knob(mesh, (ax + bx) / 2, (ay + by) / 2, base, min(bx - ax, by - ay) * 0.92, (row_of(key, profile).get("heightMm") or 9.0) + 3.0,
                 f"int:{own}" if own else "knob")
        else:
            keycap(mesh, ax, ay, bx, by, base, profile, row_of(key, profile), "keys", cell)
        mesh.xform = None
        sx0, sy0, sx1, sy1 = settled(i, ax, ay, bx, by)
        x0, y0, x1, y1, z = spans.get(i, (sx0, sy0, sx1, sy1, base))
        spans[i] = (min(x0, sx0), min(y0, sy0), max(x1, sx1), max(y1, sy1), min(z, base))
    mesh.key = -1
    mesh.group = "case"                                      # knobs, dials, rollers and buttons on the case
    for c in controls_of(kb):
        cx, cy = to_mm(c["x"], c["y"])
        mat = f"int:{c['colour']}" if c.get("colour") else "knob"
        if c["kind"] in ("knob", "dial"):
            d = c.get("diameterMm") or (18.0 if c["kind"] == "knob" else 30.0)
            knob(mesh, cx, cy, plane(cy), d, 10.0 if c["kind"] == "knob" else 6.0, mat)
        elif c["kind"] in ("roller", "scroll-wheel"):         # a wheel turned by its edge, half sunk in the case
            d = c.get("diameterMm") or 16.0
            roller(mesh, cx, cy, plane(cy) - d * 0.15, d, (c.get("w") or 1.0) * pitch * 0.9, mat)
        else:                                                # a small flat button
            w = (c.get("w") or 0.5) * pitch
            prism(mesh, [(x, y, plane(cy)) for x, y in rounded_rect(cx - w / 2, cy - w / 3, cx + w / 2, cy + w / 3, 1.2)],
                  [(x, y, plane(cy) + 1.6) for x, y in rounded_rect(cx - w / 2, cy - w / 3, cx + w / 2, cy + w / 3, 1.2)], mat, mat)
    skins, cells = photo_skin(mesh, ref, cap_of, turns)
    skin_jpeg = skin_atlas(mesh, skins, cells) if skins else None
    points, tris, mats, uvs = mesh.arrays()
    # Each key as a part of its own, for animating it: its pivot (the middle of its footprint, at
    # its base, in mm) and where it sits in the layout.
    keys = [{"index": i, "pivotMm": [round((x0 + x1) / 2, 3), round((y0 + y1) / 2, 3), round(z, 3)],
             "u": [kb["keys"][i]["x"], kb["keys"][i]["y"]], "w": kb["keys"][i].get("w", 1),
             "legend": kb["keys"][i].get("legend", {}).get("main", ""),
             "sizeMm": [round(x1 - x0, 3), round(y1 - y0, 3)], "cap": cap_of[i]}
            for i, (x0, y0, x1, y1, z) in sorted(spans.items())]
    switches = []
    for i, (k, ax, ay, bx, by, st) in sorted(slots.items()):
        if st in ("switch-missing", "empty"):
            continue
        ax, ay, bx, by = settled(i, ax, ay, bx, by)
        switches.append({"index": i, "pivotMm": [round((ax + bx) / 2, 3), round((ay + by) / 2, 3), round(zero((ay + by) / 2), 3)], "w": k.get("w", 1)})
    build.parts = {"keyOfTriangle": mesh.key_ids(), "groupOfTriangle": mesh.groups(), "keys": keys,
                   "switches": switches, "layers": [label for label, _, _ in layers], "internals": build_name,
                   "stabs": sorted({int(g[5:]) for g in mesh.groups() if g.startswith("stab:")}),
                   "ink": {"case": hole_ink}, "skins": skins,
                   "skinJpeg": skin_jpeg, "lines": internals.add.lines, "anatomy": internals.add.anatomy, "subs": internals.add.subs,
                   "case": {"widthMm": round(W, 3), "depthMm": round(D, 3), "frontMm": fh, "backMm": bh, "cornerMm": r}}
    return points, tris, mats, uvs, atlas
