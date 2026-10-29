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

from . import decals, internals
from .from_description import key_colours, key_rects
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

    def tri(self, a, b, c, mat):
        n = len(self.p)
        self.p += [a, b, c]
        self.uv += [self.uv_of(q) if self.uv_of else (0.0, 0.0) for q in (a, b, c)]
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
    return x0 + dw / 2 + sw / 2, y0 + dd / 2 + sd / 2, x1 - dw / 2 - sw / 2, y1 - dd / 2 - sd / 2


def keycap(mesh, x0, y0, x1, y1, base_z, profile, row, mat, cell=None):
    """One keycap over the slot (x0..x1, y0..y1) in mm, y toward the back; base at base_z. With
    `cell` (its place in the legend atlas), the top face maps onto the cell (the back edge at the
    cell's top) and the sides onto a plain spot of it."""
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
    # What is inside: the mechanism's layers and every key's switch, under its cap.
    area = (min(s[1] for s in slots.values()) - 1.5, min(s[2] for s in slots.values()) - 1.5,
            max(s[3] for s in slots.values()) + 1.5, max(s[4] for s in slots.values()) + 1.5)
    area = (max(area[0], 2.0), max(area[1], 2.0), min(area[2], W - 2.0), min(area[3], D - 2.0))
    build_name, layers, zero = internals.add(mesh, sys.modules[__name__], ref,
                                             [(i, k, ax, ay, bx, by, st) for i, (k, ax, ay, bx, by, st) in slots.items()], cap_base, area)
    # The case: a tray round them, its rim at the measured case top, its floor under the lowest
    # layer, and its top deck over the key area with a hole per keycap (its bottom, 0.35 mm round),
    # so between the keys and the key blocks the case shows, as on the board, not its inside.
    floor = lambda y: max(1.2, zero(y) + min(b for _, b, _ in layers) - 0.3)
    mesh.group = "case"
    tray(mesh, (0, 0, W, D), r, area, plane, floor)
    bw = profile.get("bottomMm", {})
    gw, gd = (19.05 - (bw.get("w") or 18.16)) / 2 - 0.35, (19.05 - (bw.get("d") or 18.16)) / 2 - 0.35
    holes = []
    for key in kb["keys"]:
        if key.get("state") == "empty":                      # no key at all here: the case is whole
            continue
        for x, y, w, h in key_rects(key):
            ax, ay = to_mm(x, y + h)
            bx, by = to_mm(x + w, y)
            holes.append((max(ax + gw, area[0]), max(ay + gd, area[1]), min(bx - gw, area[2]), min(by - gd, area[3])))
    hole_ink = deck(mesh, area, holes, plane)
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
        keycap(mesh, ax, ay, bx, by, base, profile, row_of(key, profile), "keys", cell)
        x0, y0, x1, y1, z = spans.get(i, (ax, ay, bx, by, base))
        spans[i] = (min(x0, ax), min(y0, ay), max(x1, bx), max(y1, by), min(z, base))
    mesh.key = -1
    points, tris, mats, uvs = mesh.arrays()
    # Each key as a part of its own, for animating it: its pivot (the middle of its footprint, at
    # its base, in mm) and where it sits in the layout.
    keys = [{"index": i, "pivotMm": [round((x0 + x1) / 2, 3), round((y0 + y1) / 2, 3), round(z, 3)],
             "u": [kb["keys"][i]["x"], kb["keys"][i]["y"]], "w": kb["keys"][i].get("w", 1),
             "legend": kb["keys"][i].get("legend", {}).get("main", ""),
             "sizeMm": [round(x1 - x0, 3), round(y1 - y0, 3)], "cap": cap_of[i]}
            for i, (x0, y0, x1, y1, z) in sorted(spans.items())]
    switches = [{"index": i, "pivotMm": [round((ax + bx) / 2, 3), round((ay + by) / 2, 3), round(zero((ay + by) / 2), 3)],
                 "w": k.get("w", 1)} for i, (k, ax, ay, bx, by, st) in sorted(slots.items()) if st not in ("switch-missing", "empty")]
    build.parts = {"keyOfTriangle": mesh.key_ids(), "groupOfTriangle": mesh.groups(), "keys": keys,
                   "switches": switches, "layers": [label for label, _, _ in layers], "internals": build_name,
                   "stabs": sorted({int(g[5:]) for g in mesh.groups() if g.startswith("stab:")}),
                   "ink": {"case": hole_ink}, "lines": internals.add.lines, "anatomy": internals.add.anatomy, "subs": internals.add.subs,
                   "case": {"widthMm": round(W, 3), "depthMm": round(D, 3), "frontMm": fh, "backMm": bh, "cornerMm": r}}
    return points, tris, mats, uvs, atlas
