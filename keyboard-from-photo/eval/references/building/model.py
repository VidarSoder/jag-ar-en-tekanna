"""A reference keyboard as triangles, from its measured description (reference.json).

Millimetres; x to the right, y toward the back, z up; the case's front-left bottom corner near the
origin. Keys come in key units (u, top-left origin, y down, as keyboard/1 and KLE), placed at the
pitch (19.05 mm unless the reference says otherwise). The case is a rounded-rectangle wedge: its
top a plane rising from the front height to the back height, the keys standing on it. Keycaps
follow their profile's row heights and top tilts from description/keycap-profiles.json (sourced,
or marked approximate there): a frustum with rounded corners, the top tilted per row and dished
(cylindrical across the width). Every triangle carries a material name; the GLB writer makes one
primitive per material.
"""

import json
import math
from pathlib import Path

import numpy as np

PROFILES = json.loads((Path(__file__).resolve().parents[3] / "description" / "keycap-profiles.json").read_text())["profiles"]


class Mesh:
    def __init__(self):
        self.p, self.t, self.m = [], [], []

    def tri(self, a, b, c, mat):
        n = len(self.p)
        self.p += [a, b, c]
        self.t.append((n, n + 1, n + 2))
        self.m.append(mat)

    def quad(self, a, b, c, d, mat):
        self.tri(a, b, c, mat)
        self.tri(a, c, d, mat)

    def arrays(self):
        return np.array(self.p, float), np.array(self.t, int), list(self.m)


def rounded_rect(x0, y0, x1, y1, r, seg=4):
    """Counter-clockwise outline (seen from above) of a rectangle with rounded corners."""
    r = max(0.0, min(r, (x1 - x0) / 2 - 1e-6, (y1 - y0) / 2 - 1e-6))
    pts = []
    for cx, cy, a0 in ((x1 - r, y0 + r, -90), (x1 - r, y1 - r, 0), (x0 + r, y1 - r, 90), (x0 + r, y0 + r, 180)):
        for i in range(seg + 1):
            a = math.radians(a0 + 90 * i / seg)
            pts.append((cx + r * math.cos(a), cy + r * math.sin(a)))
    return pts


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


def row_of(key, profile):
    rows = profile.get("rows", {})
    want = key.get("profileRow")
    if want in rows:
        return rows[want]
    return next(iter(rows.values())) if rows else {"heightMm": 9.0, "topTiltDeg": 0}


def keycap(mesh, x0, y0, x1, y1, base_z, profile, row, mat):
    """One keycap over the slot (x0..x1, y0..y1) in mm, y toward the back; base at base_z."""
    gap = 0.45                                           # each side: 18.16 mm caps on a 19.05 mm pitch
    bw = profile.get("bottomMm", {})
    dw = (19.05 - (bw.get("w") or 18.16))
    dd = (19.05 - (bw.get("d") or 18.16))
    bx0, bx1, by0, by1 = x0 + dw / 2, x1 - dw / 2, y0 + dd / 2, y1 - dd / 2
    tw = profile.get("topMm", {})
    shrink_w = (bw.get("w") or 18.16) - (tw.get("w") or 12.36)
    shrink_d = (bw.get("d") or 18.16) - (tw.get("d") or 14.16)
    tx0, tx1 = bx0 + shrink_w / 2, bx1 - shrink_w / 2
    ty0, ty1 = by0 + shrink_d / 2, by1 - shrink_d / 2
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
    prism(mesh, bottom, top, mat, mat, centre)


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
    outline = rounded_rect(0, 0, W, D, r, seg=6)
    prism(mesh, [(x, y, 0.0) for x, y in outline], [(x, y, plane(y)) for x, y in outline], "case", "case", None, "case")
    profile = PROFILES.get(kb["keycaps"]["profile"], PROFILES["oem"])
    if profile.get("basis") == "unknown":
        profile = PROFILES["oem"]
    sink = case.get("keySinkMm", 2.0)
    for key in kb["keys"]:
        mat = "key:" + (key.get("colour", {}).get("cap") or kb["keycaps"]["colourway"]["alpha"]["cap"])
        row = row_of(key, profile)
        rects = [(key["x"], key["y"], key.get("w", 1), key.get("h", 1))]
        if "x2" in key:
            rects.append((key["x"] + key["x2"], key["y"] + key["y2"], key["w2"], key["h2"]))
        for (x, y, w, h) in rects:
            ax, ay = to_mm(x, y + h)
            bx, by = to_mm(x + w, y)
            base = plane((ay + by) / 2) - sink
            keycap(mesh, ax, ay, bx, by, base, profile, row, mat)
    return mesh.arrays()
