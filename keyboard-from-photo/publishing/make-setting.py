"""Make the setting SeeTangent's keyboards are shown in: a gaming desk at night, built in code.

    mug-from-photo/training/.venv/bin/python keyboard-from-photo/publishing/make-setting.py

Writes into app/scene/:
  setting.glb       the desk and everything on and behind it, real size (metres in the file)
  environment.hdr   the room's light, for model-viewer's environment-image (what lights the
                    keyboard and what its keycaps and the desk reflect)

The scene, in the builder's frame (millimetres, x right, y back, z up; the keyboard's footprint
centred on the origin, standing on the mat's top at z = 0):
  - a dark walnut desk (Poly Haven walnut_veneer, darkened), its top at z = -4, against the wall;
  - a large wool felt desk mat (Poly Haven poly_wool_herringbone, dyed charcoal) under the
    keyboard, with a stitched edge; room for a keyboard up to 470 x 160 mm and a laptop;
  - a curved 34" ultrawide monitor (1500R) on an aluminium stand behind, thin bezels, its screen
    an emissive nebula over a planet's limb, made here; a light bar on top;
  - an RGB LED strip behind the monitor and along the desk's back edge, seen as glow baked
    into the wall and the desk (the wall is unlit, so it reads exactly as painted);
  - a gaming mouse on the mat (RGB underglow), headphones on a stand, a mug, a snake plant;
  - soft contact shadows (a 9-slice texture), and a "setting-shadow" material that merge_setting
    uses to lay the keyboard's own shadow on the mat.
Everything fades to black at the edges, so the page behind the canvas should be black.

Few draw calls: one primitive per material. Normals are int8 (KHR_mesh_quantization), colours
per vertex where a material has no texture, so the file stays small.
"""

import io
import json
import math
import struct
from pathlib import Path

import numpy as np
from PIL import Image
from scipy import ndimage

PART = Path(__file__).resolve().parent.parent
OUT = PART / "app" / "scene"
POLYHAVEN = PART / "training" / "data" / "models3d" / "polyhaven"
RNG = np.random.default_rng(7)

# The layout (mm, builder frame).
MAT_TOP = 0.0
DESK_TOP = -4.0
DESK = dict(x0=-800.0, x1=800.0, y0=-330.0, y1=650.0, thick=32.0)
WALL_Y = DESK["y1"]
FLOOR_Z = -745.0
MAT = dict(cx=0.0, cy=10.0, hx=450.0, hy=200.0, r=22.0)
MONITOR = dict(R=1500.0, Ys=440.0, W=800.0, H=335.0, z0=150.0, side=3.0, top=3.0, chin=15.0, depth=16.0)
MOUSE = dict(x=345.0, y=-5.0)


def srgb_to_linear(c):
    c = np.asarray(c, float)
    return np.where(c <= 0.04045, c / 12.92, ((c + 0.055) / 1.055) ** 2.4)


def linear_to_srgb(c):
    c = np.clip(np.asarray(c, float), 0, 1)
    return np.where(c <= 0.0031308, c * 12.92, 1.055 * c ** (1 / 2.4) - 0.055)


def hexc(h):
    return [int(h[i:i + 2], 16) / 255 for i in (1, 3, 5)]


def norm(v):
    v = np.asarray(v, float)
    return v / np.maximum(np.linalg.norm(v, axis=-1, keepdims=True), 1e-12)


# ---------------------------------------------------------------------------------------------
# Geometry: grids of points (rows x columns) made into triangles, gathered per material.

class Geometry:
    def __init__(self):
        self.parts = {}

    def add(self, mat, P, N, UV=None, colour=None, wrap=False):
        """P, N: (rows, cols, 3); UV (rows, cols, 2); colour an sRGB hex or (rows, cols, 3) sRGB."""
        P, N = np.asarray(P, float), np.asarray(N, float)
        r, c = P.shape[:2]
        g = self.parts.setdefault(mat, {"p": [], "n": [], "uv": [], "c": [], "i": [], "count": 0})
        base = g["count"]
        idx = np.arange(r * c).reshape(r, c) + base
        a, b, d, e = idx[:-1, :-1], idx[1:, :-1], idx[1:, 1:], idx[:-1, 1:]
        tri = np.concatenate([np.stack([a, b, d], -1).reshape(-1, 3), np.stack([a, d, e], -1).reshape(-1, 3)])
        # Wind every triangle to face the way its corners' normals do (back faces are culled).
        Pf, Nf = P.reshape(-1, 3), norm(N).reshape(-1, 3)
        tl = tri - base
        geo_n = np.cross(Pf[tl[:, 1]] - Pf[tl[:, 0]], Pf[tl[:, 2]] - Pf[tl[:, 0]])
        flip = (geo_n * (Nf[tl[:, 0]] + Nf[tl[:, 1]] + Nf[tl[:, 2]])).sum(1) < 0
        tri[flip] = tri[flip][:, [0, 2, 1]]
        g["p"].append(Pf); g["n"].append(Nf)
        g["uv"].append(np.zeros((r * c, 2)) if UV is None else np.asarray(UV, float).reshape(-1, 2))
        if colour is None:
            colour = "#ffffff"
        col = np.broadcast_to(np.asarray(hexc(colour) if isinstance(colour, str) else colour, float), (r, c, 3))
        g["c"].append(col.reshape(-1, 3))
        g["i"].append(tri)
        g["count"] += r * c

    def surface(self, mat, P, colour=None, UV=None, flip=False, wrap=False):
        """Points only: normals from the grid's own derivatives (columns closed round if wrap)."""
        P = np.asarray(P, float)
        if wrap:
            dc = np.roll(P, -1, 1) - np.roll(P, 1, 1)
            dc[:, 0] = P[:, 1] - P[:, -2]
            dc[:, -1] = dc[:, 0]
        else:
            dc = np.gradient(P, axis=1)
        dr = np.gradient(P, axis=0)
        n = np.cross(dc, dr)
        bad = np.linalg.norm(n, axis=-1) < 1e-9
        if bad.any():                                           # a pole: the row's mean normal
            n2 = np.cross(dc, dr + 1e-9)
            n[bad] = np.nan_to_num(n2[bad])
            for i in range(P.shape[0]):
                if bad[i].all():
                    j = i + 1 if i + 1 < P.shape[0] else i - 1
                    n[i] = norm(np.cross(dc[j], dr[j])).mean(0)
        n = norm(n) * (-1 if flip else 1)
        self.add(mat, P, n, UV, colour)


def lathe(geo, mat, axis, base, profile, colour=None, seg=48, uv=False):
    """A solid of revolution round axis through base: profile [(radius, height)]; a point given
    twice makes a sharp edge (as in espresso-machine.js)."""
    w = norm(axis)
    u = norm(np.cross(w, [0, 0, 1]) if abs(w[2]) < 0.9 else np.cross(w, [1, 0, 0]))
    v = np.cross(w, u)
    prof = [tuple(p) for p in profile]
    pn = []
    for k, (r, h) in enumerate(prof):
        prev = prof[k - 1] if k > 0 else None
        nxt = prof[k + 1] if k + 1 < len(prof) else None
        before = prev if prev and prev != (r, h) else None
        after = nxt if nxt and nxt != (r, h) else None
        a, b = before or (r, h), after or (r, h)
        t = (b[0] - a[0], b[1] - a[1])
        if nxt == (r, h) and prev:
            t = (r - prev[0], h - prev[1])
        if not before and not after:
            t = (0, 1)
        l = math.hypot(*t) or 1
        pn.append((t[1] / l, -t[0] / l))
    ang = np.linspace(0, 2 * np.pi, seg + 1)
    radial = np.cos(ang)[:, None] * u + np.sin(ang)[:, None] * v
    P = np.array([[np.asarray(base) + rad * r + w * h for rad in radial] for r, h in prof])
    N = np.array([[rad * nr + w * nh for rad in radial] for nr, nh in pn])
    UV = None
    if uv:
        UV = np.stack(np.meshgrid(ang / (2 * np.pi), np.linspace(0, 1, len(prof))), -1)
    geo.add(mat, P, N, UV, colour)


def tube(geo, mat, path, radius, colour=None, closed=False, seg=16, uv_u=None):
    """A tube of round section along a path; radius a number or one per point."""
    pts = np.asarray(path, float)
    if closed:
        pts = np.concatenate([pts, pts[:1]])
    n = len(pts)
    rad = np.broadcast_to(np.asarray(radius, float), (n,))
    t0 = norm(pts[1] - pts[0])
    side = norm(np.cross(t0, [0, 0, 1]) if abs(t0[2]) < 0.9 else np.cross(t0, [1, 0, 0]))
    P, N = [], []
    ang = np.linspace(0, 2 * np.pi, seg + 1)
    for k in range(n):
        if closed:
            t = norm(pts[(k + 1) % (n - 1)] - pts[(k - 1) % (n - 1)]) if 0 < k < n - 1 else norm(pts[1] - pts[-2])
        else:
            t = norm(pts[min(k + 1, n - 1)] - pts[max(k - 1, 0)])
        side = norm(np.cross(np.cross(t, side), t))
        up = np.cross(t, side)
        d = np.cos(ang)[:, None] * side + np.sin(ang)[:, None] * up
        P.append(pts[k] + d * rad[k]); N.append(d)
    UV = None
    if uv_u is not None:
        uu = np.broadcast_to(np.asarray(uv_u, float), (n,))
        UV = np.stack([np.repeat(uu[:, None], seg + 1, 1), np.full((n, seg + 1), 0.5)], -1)
    geo.add(mat, np.array(P), np.array(N), UV, colour)


def box(c, h, r, edge=4, sub=(1, 1, 1)):
    """A box with rounded edges (centre, half sizes, edge radius) as faces [(P, N)], each a grid;
    sub splits the flat middle of each axis (for bending)."""
    r = min(r, *h)
    inner = [v - r for v in h]

    def steps(i):
        s = [-inner[i] - r * math.sin(k / edge * math.pi / 2) for k in range(edge, 0, -1)]
        s += list(np.linspace(-inner[i], inner[i], sub[i] + 1))
        s += [inner[i] + r * math.sin(k / edge * math.pi / 2) for k in range(1, edge + 1)]
        return s

    faces = []
    for axis in range(3):
        for sgn in (-1, 1):
            a, b = [i for i in range(3) if i != axis]
            sa, sb = steps(a), steps(b)
            if sgn > 0:
                sa = sa[::-1]
            q = np.zeros((len(sa), len(sb), 3))
            q[..., axis] = sgn * h[axis]
            q[..., a] = np.array(sa)[:, None]
            q[..., b] = np.array(sb)[None, :]
            k = np.clip(q, -np.array(inner), np.array(inner))
            d = norm(q - k)
            faces.append((np.asarray(c) + k + d * r, d))
    return faces


def add_box(geo, mat, c, h, r, colour=None, edge=4):
    for P, N in box(c, h, r, edge):
        geo.add(mat, P, N, None, colour)


def bend(P, N, R, Cy):
    """Bend local (s, d, z) round a vertical axis at (0, Cy): s is the arc length, d the distance
    behind the arc of radius R (the monitor's curve)."""
    th = P[..., 0] / R
    rr = R + P[..., 1]
    out = np.stack([rr * np.sin(th), Cy + rr * np.cos(th), P[..., 2]], -1)
    t = np.stack([np.cos(th), -np.sin(th)], -1)
    rd = np.stack([np.sin(th), np.cos(th)], -1)
    n2 = N[..., :1] * t + N[..., 1:2] * rd
    return out, np.concatenate([n2, N[..., 2:]], -1)


def rounded_rect(cx, cy, hx, hy, r, per=10):
    """The outline (counter-clockwise from the right side) and its outward normals."""
    pts, nrm = [], []
    for (sx, sy, a0) in [(1, 1, 0), (-1, 1, 90), (-1, -1, 180), (1, -1, 270)]:
        ox, oy = cx + sx * (hx - r), cy + sy * (hy - r)
        for i in range(per + 1):
            a = math.radians(a0 + 90 * i / per)
            pts.append((ox + r * math.cos(a), oy + r * math.sin(a))); nrm.append((math.cos(a), math.sin(a)))
    pts.append(pts[0]); nrm.append(nrm[0])
    return np.array(pts), np.array(nrm)


def slab(geo, mat, cx, cy, hx, hy, r, profile, colour=None, uv_of=None, per=10, cap=True):
    """A rounded-rectangle solid from its edge profile [(outward offset, z)], bottom to top, and
    a flat top: the mat, the desk, the stand's base."""
    rings_p, rings_n = [], []
    prof = list(profile)
    for k, (off, z) in enumerate(prof):
        pts, nrm = rounded_rect(cx, cy, hx + off, hy + off, max(r + off, 0.5), per)
        a = prof[max(k - 1, 0)]; b = prof[min(k + 1, len(prof) - 1)]
        if k > 0 and prof[k - 1] == prof[k]:
            b = prof[k]
        if k + 1 < len(prof) and prof[k + 1] == prof[k]:
            a = prof[k - 1]
        dt = (b[0] - a[0], b[1] - a[1])
        l = math.hypot(*dt) or 1
        nr, nz = dt[1] / l, -dt[0] / l
        rings_p.append(np.column_stack([pts, np.full(len(pts), z)]))
        rings_n.append(np.column_stack([nrm * nr, np.full(len(pts), nz)]))
    P, N = np.array(rings_p), np.array(rings_n)
    UV = uv_of(P) if uv_of else None
    geo.add(mat, P, N, UV, colour)
    if cap:
        top = P[-1]
        c = np.array([cx, cy, top[0, 2]])
        Pc = np.stack([top, np.repeat(c[None], len(top), 0)])
        Nc = np.zeros_like(Pc); Nc[..., 2] = 1
        geo.add(mat, Pc, Nc, uv_of(Pc) if uv_of else None, colour)


def shadow(geo, cx, cy, hx, hy, out, inn, z, alpha=1.0):
    """A soft contact shadow: a 9-slice quad (4 x 4 points) over the shadow texture, solid inside
    hx - inn, gone at hx + out; alpha (0..1) in the vertex colour's red."""
    xs = [cx - hx - out, cx - hx + inn, cx + hx - inn, cx + hx + out]
    ys = [cy - hy - out, cy - hy + inn, cy + hy - inn, cy + hy + out]
    uvs = [0.0, 0.5, 0.5, 1.0]
    P = np.array([[[x, y, z] for x in xs] for y in ys])
    UV = np.array([[[u, v] for u in uvs] for v in uvs])
    N = np.zeros_like(P); N[..., 2] = 1
    geo.add("shadow", P, N, UV, np.full((4, 4, 3), alpha))


# ---------------------------------------------------------------------------------------------
# The scene.

def build(geo):
    # The desk: a thick top with softened edges, against the wall, on two black steel frames.
    dx0, dx1, dy0, dy1 = DESK["x0"], DESK["x1"], DESK["y0"], DESK["y1"]
    dcx, dcy, dhx, dhy = (dx0 + dx1) / 2, (dy0 + dy1) / 2, (dx1 - dx0) / 2, (dy1 - dy0) / 2
    T = DESK["thick"]

    def desk_uv(P):
        u = (P[..., 0] - dx0) / (dx1 - dx0)
        v = 1 - (P[..., 1] - dy0) / (dy1 - dy0)
        v = np.where(P[..., 2] < DESK_TOP - 0.5, 1 - (DESK_TOP - P[..., 2]) / 400, v)   # the edges: the front strip
        return np.stack([u, v], -1)

    slab(geo, "desk", dcx, dcy, dhx, dhy, 4,
         [(-6, DESK_TOP - T), (-3, DESK_TOP - T), (0, DESK_TOP - T + 3), (0, DESK_TOP - 3),
          (-0.9, DESK_TOP - 0.9), (-3, DESK_TOP)], uv_of=desk_uv, per=4)
    for sx in (-1, 1):
        x = sx * (dhx - 70)
        for y in (dy0 + 60, dy1 - 60):
            add_box(geo, "metal", [x, y, (FLOOR_Z + DESK_TOP - T) / 2], [22, 22, (DESK_TOP - T - FLOOR_Z) / 2], 3, "#1c1d21")
        add_box(geo, "metal", [x, dcy, DESK_TOP - T - 25], [22, dhy - 50, 22], 3, "#1c1d21")
        add_box(geo, "metal", [x, dcy, FLOOR_Z + 22], [22, dhy - 50, 22], 3, "#1c1d21")

    # The mat: 4 mm wool felt, rounded corners, a stitched edge.
    mx, my, mhx, mhy, mr = MAT["cx"], MAT["cy"], MAT["hx"], MAT["hy"], MAT["r"]
    tile = 260.0
    slab(geo, "mat", mx, my, mhx, mhy, mr,
         [(0, DESK_TOP), (0, MAT_TOP - 1.2), (-0.6, MAT_TOP - 0.2), (-1.6, MAT_TOP)],
         uv_of=lambda P: np.stack([P[..., 0] / tile, -P[..., 1] / tile], -1), per=10)
    pts, nrm = rounded_rect(mx, my, mhx - 0.2, mhy - 0.2, mr - 0.2, 12)
    stitch = np.column_stack([pts[:-1], np.full(len(pts) - 1, MAT_TOP - 1.3)])
    tube(geo, "matte", stitch, 1.55, "#222327", closed=True, seg=8)
    shadow(geo, mx, my, mhx, mhy, 6, 2, DESK_TOP + 0.25, 0.5)

    monitor(geo)
    mouse(geo, MOUSE["x"], MOUSE["y"])
    headphones(geo, -610.0, 400.0)
    mug(geo, 565.0, 190.0)
    plant(geo, 655.0, 470.0)

    # The wall behind (unlit, its glow painted), and the floor: both fade to black.
    zs = np.array([FLOOR_Z, 1700.0])
    xs = np.array([-2600.0, 2600.0])
    P = np.array([[[x, WALL_Y, z] for x in xs] for z in zs[::-1]])
    N = np.zeros_like(P); N[..., 1] = -1
    UV = np.array([[[u, v] for u in (0.0, 1.0)] for v in (0.0, 1.0)])
    geo.add("wall", P, N, UV)
    P = np.array([[[x, y, FLOOR_Z] for x in xs] for y in (WALL_Y, -2600.0)])
    N = np.zeros_like(P); N[..., 2] = 1
    geo.add("floor", P, N, None, "#000000")


WALL_UV = dict(x0=-2600.0, x1=2600.0, z0=FLOOR_Z, z1=1700.0)


def monitor(geo):
    m = MONITOR
    R, Ys = m["R"], m["Ys"]
    Cy = Ys - R
    W, H, z0 = m["W"], m["H"], m["z0"]
    bw, bh = W + 2 * m["side"], H + m["top"] + m["chin"]
    bz = z0 - m["chin"] + bh / 2
    # The panel: a thin rounded box bent to the curve, the back's hump, the screen in front.
    for P, N in box([0, m["depth"] / 2, bz], [bw / 2, m["depth"] / 2, bh / 2], 2.5, 3, sub=(48, 1, 1)):
        Pb, Nb = bend(P, N, R, Cy)
        geo.add("satin", Pb, Nb, None, "#141519")
    for P, N in box([0, m["depth"] + 20, bz + 10], [240, 26, 150], 22, 5, sub=(16, 1, 1)):
        Pb, Nb = bend(P, N, R, Cy)
        geo.add("satin", Pb, Nb, None, "#16171b")
    s = np.linspace(-W / 2, W / 2, 65)
    zz = np.linspace(z0 + H, z0, 2)
    S, Z = np.meshgrid(s, zz)
    Pl = np.stack([S, np.full_like(S, -0.25), Z], -1)
    Nl = np.zeros_like(Pl); Nl[..., 1] = -1
    Ps, Ns = bend(Pl, Nl, R, Cy)
    UV = np.stack([(S + W / 2) / W, (z0 + H - Z) / H], -1)
    geo.add("screen", Ps, Ns, UV)
    # The stand: a neck from the hump down to a thin plate, brushed dark aluminium.
    back = Ys + m["depth"] + 46
    for P, N in box([0, back + 14, 175], [34, 10, 150], 6, 4):
        geo.add("satin", P, N, None, "#1a1b1f")
    add_box(geo, "satin", [0, back - 4, 300], [40, 12, 26], 6, "#1a1b1f")
    slab(geo, "satin", 0, Ys + 45, 150, 95, 40,
         [(-1.5, DESK_TOP), (0, DESK_TOP + 1.5), (0, DESK_TOP + 6), (-1.5, DESK_TOP + 7.5)], "#1a1b1f", per=8)
    shadow(geo, 0, Ys + 45, 150, 95, 16, 10, DESK_TOP + 0.3, 0.9)
    # The light bar on top: a slim cylinder on a clip, a warm strip under it.
    top = bz + bh / 2
    bar_y = Ys + 4
    tube(geo, "metal", [(-235, bar_y, top + 13), (235, bar_y, top + 13)], 9.5, "#2c2e33", seg=20)
    for x in (-235, 235):
        lathe(geo, "metal", (1 if x > 0 else -1, 0, 0), (x, bar_y, top + 13), [(0, 0), (9.5, 0), (9.5, 0), (9.5, 1.5), (7, 3), (0, 3)], "#2c2e33", seg=20)
    add_box(geo, "metal", [0, bar_y + 6, top + 2], [22, 14, 4], 2, "#2c2e33")
    add_box(geo, "metal", [0, bar_y + 20, top - 18], [22, 3, 22], 1.5, "#2c2e33")


def mouse(geo, cx, cy):
    """A symmetrical gaming mouse, 126 x 64 x 40 mm, its buttons toward the back (+y)."""
    L, Wd = 63.0, 32.0
    phi = np.linspace(0, 2 * np.pi, 73)
    rho = np.concatenate([np.linspace(0, 0.9, 10), 0.9 + 0.1 * np.sin(np.linspace(0, np.pi / 2, 9)[1:])])
    c, s = np.cos(phi), np.sin(phi)
    ex = 2 / 2.7
    ox = Wd * np.sign(c) * np.abs(c) ** ex
    oy = L * np.sign(s) * np.abs(s) ** (2 / 2.4)
    ox = ox * (1 - 0.07 * np.exp(-((oy - 8) / 22) ** 2))         # a waist for the thumb and ring finger

    def height(x, y):
        return (19.0 + 20.0 * np.exp(-((y + 14) / 44) ** 2)) * (1 - 0.18 * (x / Wd) ** 2)

    X = rho[:, None] * ox[None]
    Y = rho[:, None] * oy[None]
    Hh = height(X, Y) * (1 - rho[:, None] ** 5) ** 0.3
    P = np.stack([cx + X, cy + Y, MAT_TOP + 1.5 + Hh], -1)
    geo.surface("satin", P, "#17181c", flip=False, wrap=True)
    # The side wall down to the mat (a short skirt), the underglow, the wheel, the button split.
    ring = np.stack([cx + ox * 1.002, cy + oy * 1.002], -1)
    Pk = np.stack([np.column_stack([ring, np.full(len(ring), MAT_TOP + 1.6)]), np.column_stack([cx + ox * 0.97, cy + oy * 0.97, np.full(len(ring), MAT_TOP + 0.2)])])
    geo.surface("matte", Pk, "#101114", wrap=True, flip=True)
    hue = (np.arctan2(oy, ox) / (2 * np.pi)) % 1.0 * 0.78
    tube(geo, "glow", np.column_stack([cx + ox * 0.985, cy + oy * 0.985, np.full(len(ox), MAT_TOP + 1.3)])[:-1], 0.9,
         closed=True, seg=6, uv_u=np.append(hue[:-1], hue[0]))
    wy = cy + 30
    wz = MAT_TOP + 1.5 + height(0, wy - cy) * (1 - (30 / L) ** 5) ** 0.3
    lathe(geo, "matte", (1, 0, 0), (cx - 4, wy, wz - 8.5), [(0, 0), (8, 0), (11, 1.2), (11.4, 4), (11, 6.8), (8, 8), (0, 8)], "#2a2b30", seg=28)
    lathe(geo, "glow", (1, 0, 0), (cx - 0.6, wy, wz - 8.5), [(0, 0), (11.6, 0), (11.6, 1.2), (0, 1.2)], seg=28, uv=True)
    ys = np.linspace(wy - cy + 13, L * 0.995, 14)
    seam = np.column_stack([np.full(len(ys), cx), cy + ys, MAT_TOP + 1.5 + height(0, ys) * (1 - (ys / L) ** 5) ** 0.3 + 0.15])
    tube(geo, "matte", seam, 0.45, "#050506", seg=6)
    shadow(geo, cx, cy, Wd - 6, L - 10, 14, 14, MAT_TOP + 0.35, 0.85)


def headphones(geo, cx, cy):
    """Over-ear headphones on an aluminium stand, their cups facing left and right."""
    base = DESK_TOP
    lathe(geo, "metal", (0, 0, 1), (cx, cy, base), [(0, 0), (58, 0), (60, 2), (60, 6), (57, 9), (0, 9)], "#3b3e45", seg=40)
    tube(geo, "metal", [(cx, cy, base + 8), (cx, cy, base + 262)], 7.0, "#3b3e45", seg=14)
    sad = [(cx + x, cy, base + 270 - 0.004 * x * x) for x in np.linspace(-48, 48, 13)]
    tube(geo, "matte", sad, 9.0, "#1e1f23", seg=14)
    for sx in (-1, 1):
        lathe(geo, "matte", (sx, 0, 0), (cx + sx * 48, cy, base + 270 - 0.004 * 48 * 48), [(0, -1), (9, -1), (9, 0), (0, 0)], "#1e1f23", seg=14)
    shadow(geo, cx, cy, 55, 55, 22, 26, DESK_TOP + 0.3, 0.9)
    top = base + 270 + 9 + 3.5
    a, b = 92.0, 112.0
    ph = np.linspace(-np.pi / 2, np.pi / 2, 41)
    band = np.column_stack([cx + a * np.sin(ph), np.full(len(ph), cy), top - b + b * np.cos(ph)])
    tube(geo, "satin", band, 3.6, "#0f1013", seg=12)
    inner = np.abs(ph) < 1.0
    pad = band[inner] + [0, 0, -4.5]
    pad[:, 0] = cx + (a - 4.5) * np.sin(ph[inner])
    pad[:, 2] = top - b + (b - 4.5) * np.cos(ph[inner])
    tube(geo, "matte", pad, np.minimum(6.5, 1.5 + 9 * (1 - np.abs(ph[inner]))), "#202125", seg=12)
    cz = top - b - 46
    for sx in (-1, 1):
        x0 = cx + sx * a
        tube(geo, "satin", [(x0, cy - 34, top - b + 2), (x0, cy - 36, cz), (x0, cy + 36, cz), (x0, cy + 34, top - b + 2)], 2.6, "#26282d", seg=10)
        # The cup (outer shell toward the outside), the cushion toward the head.
        lathe(geo, "satin", (sx, 0, 0), (x0, cy, cz), [(0, 2), (40, 2), (47, 6), (49, 14), (47, 22), (40, 25), (0, 25)], "#121317", seg=40)
        lathe(geo, "glow", (sx, 0, 0), (x0, cy, cz), [(30, 25.2), (34, 25.2)], seg=40, uv=True)
        lathe(geo, "matte", (-sx, 0, 0), (x0, cy, cz), [(0, -2), (36, -2), (47, -6), (50, -14), (46, -22), (36, -24), (24, -21), (0, -19)], "#1b1c20", seg=40)


def mug(geo, cx, cy):
    """A glazed stoneware mug of coffee (SeeKopp's), its handle to the right."""
    z = DESK_TOP
    lathe(geo, "satin", (0, 0, 1), (cx, cy, z),
          [(0, 0.5), (36, 0.5), (38.5, 0), (40.5, 3), (41.5, 12), (42, 88), (41.6, 92.5), (40.2, 93.5), (38.8, 92.6), (38.5, 88),
           (38, 14), (36, 10), (0, 9.5)], "#cbc2b4", seg=56)
    lathe(geo, "glossy", (0, 0, 1), (cx, cy, z + 76), [(38.3, 0), (0, 0)], "#2b170b", seg=56)
    ang = math.radians(-35)
    d = np.array([math.cos(ang), math.sin(ang), 0])
    t = np.linspace(0, np.pi, 17)
    path = [np.array([cx, cy, z]) + d * (39 + 24 * np.sin(a)) + [0, 0, 50 + 26 * np.cos(a)] for a in t]
    tube(geo, "satin", path, 5.5, "#cbc2b4", seg=14)
    shadow(geo, cx, cy, 42, 42, 18, 24, DESK_TOP + 0.3, 0.9)


def plant(geo, cx, cy):
    """A snake plant in a matte concrete pot."""
    z = DESK_TOP
    lathe(geo, "matte", (0, 0, 1), (cx, cy, z),
          [(0, 0), (48, 0), (49.5, 1.5), (56, 112), (55.5, 115), (53.5, 115.6), (51.5, 114.5), (51, 104), (0, 104)], "#55575c", seg=48)
    shadow(geo, cx, cy, 52, 52, 22, 28, DESK_TOP + 0.3, 0.9)
    leaves = [(-14, -6, 0.10, 330, 0.0), (10, 8, 0.12, 380, 1.2), (2, -14, 0.18, 300, 2.3), (-6, 14, 0.06, 410, 3.1),
              (18, -8, 0.22, 260, 4.0), (-20, 6, 0.20, 290, 5.1), (6, 2, 0.03, 350, 2.8), (-10, -16, 0.16, 240, 0.7),
              (22, 14, 0.15, 310, 0.6), (-24, -10, 0.17, 275, 3.7), (0, 22, 0.12, 330, 1.8), (14, -22, 0.2, 230, 5.6)]
    for i, (ox, oy, lean, Lh, yaw) in enumerate(leaves):
        sv = np.linspace(0, 1, 34)
        wv = 21 * np.clip(sv * 5 + 0.35, 0, 1) * (1 - sv) ** 0.75 + 0.3
        across = np.linspace(-1, 1, 5)
        twist = yaw + 0.9 * sv * (1 if i % 2 else -1)
        dirx, diry = np.cos(twist), np.sin(twist)
        bx = cx + ox + lean * 1.2 * Lh * sv ** 1.6 * math.cos(yaw)
        by = cy + oy + lean * 1.2 * Lh * sv ** 1.6 * math.sin(yaw)
        bz = z + 100 + Lh * sv
        fold = 4.0 * (1 - sv)
        P = np.stack([bx[:, None] + dirx[:, None] * wv[:, None] * across[None],
                      by[:, None] + diry[:, None] * wv[:, None] * across[None] - fold[:, None] * (1 - across[None] ** 2) * 0,
                      np.repeat(bz[:, None], 5, 1) - fold[:, None] * np.abs(across[None]) * 0.0], -1)
        # a shallow V across the leaf, toward its facing side
        nx, ny = -diry, dirx
        P[..., 0] += nx[:, None] * (fold[:, None] * (1 - np.abs(across[None])))
        P[..., 1] += ny[:, None] * (fold[:, None] * (1 - np.abs(across[None])))
        bands = 0.5 + 0.5 * np.sin(sv[:, None] * 46 + i * 1.7 + 3 * np.sin(across[None] * 2 + sv[:, None] * 9))
        dark = np.array(srgb_to_linear(hexc("#1f3a22")))
        light = np.array(srgb_to_linear(hexc("#4f7a3e")))
        edge = np.array(srgb_to_linear(hexc("#a9a24a")))
        col = dark + (light - dark) * (bands[..., None] * 0.55 if bands.ndim == 2 else bands[:, None, None] * 0.55)
        col = np.broadcast_to(col, (34, 5, 3)).copy()
        col[:, [0, -1]] = edge * 0.85
        geo.surface("leaf", P, linear_to_srgb(col))
    lathe(geo, "matte", (0, 0, 1), (cx, cy, z + 106), [(51.2, 0), (0, 0)], "#241b15", seg=48)


# ---------------------------------------------------------------------------------------------
# Textures.

def fbm(h, w, octaves=6, base=4, seed=0, wrap=False):
    rng = np.random.default_rng(seed)
    out = np.zeros((h, w))
    amp, total = 1.0, 0.0
    for o in range(octaves):
        gw = base * 2 ** o + 1
        gh = max(2, round(gw * h / w))
        g = rng.random((gh, gw))
        z = ndimage.zoom(g, (h / gh, w / gw), order=3, mode="grid-wrap" if wrap else "reflect", grid_mode=True)[:h, :w]
        out += amp * z
        total += amp
        amp *= 0.5
    return out / total


def screen_image(w=1280, h=536):
    """The monitor's picture: a deep blue-violet nebula with stars over a planet's glowing limb."""
    y, x = np.mgrid[0:h, 0:w].astype(float)
    u, v = x / w, y / h
    warp1, warp2 = fbm(h, w, 5, 3, 1), fbm(h, w, 5, 3, 2)
    big = fbm(h * 2, w * 2, 7, 3, 3)
    cy_ = (v + (warp1 - 0.5) * 0.35) * h * 2 * 0.9 + 40
    cx_ = (u + (warp2 - 0.5) * 0.35) * w * 2 * 0.9 + 40
    cloud = ndimage.map_coordinates(big, [cy_, cx_], order=1, mode="reflect")
    band = np.exp(-((v - (0.42 + 0.16 * np.sin(u * 3.2 + 0.6) - 0.25 * (u - 0.5))) / 0.2) ** 2)
    dens = np.clip((cloud - 0.38) * 2.6, 0, 1) ** 1.7 * (0.25 + 0.95 * band)
    hue = fbm(h, w, 4, 2, 5)
    violet, magenta, cyan = np.array([0.32, 0.10, 0.95]), np.array([0.95, 0.16, 0.62]), np.array([0.10, 0.62, 1.0])
    col = violet + (magenta - violet) * np.clip((hue - 0.42) * 3, 0, 1)[..., None]
    sky = (np.array([0.004, 0.005, 0.03]) * (1 - v[..., None]) + np.array([0.012, 0.006, 0.05]) * v[..., None])
    img = sky + col * dens[..., None] * 0.9
    wisps = np.clip((fbm(h, w, 6, 5, 9) - 0.55) * 4, 0, 1) ** 2 * band
    img += cyan * wisps[..., None] * 0.45
    core = np.exp(-(((u - 0.34) / 0.07) ** 2 + ((v - 0.42) / 0.10) ** 2))
    img += np.array([0.95, 0.45, 1.0]) * core[..., None] * 0.35 * (0.3 + dens[..., None])
    # Stars: many faint, a few bright with a soft halo.
    stars = np.zeros((h, w))
    n = 1400
    sy, sx = RNG.integers(0, h, n), RNG.integers(0, w, n)
    stars[sy, sx] = RNG.random(n) ** 6 * 1.6 + 0.08
    halo = ndimage.gaussian_filter(stars, 1.6) * 6
    img += (stars + halo)[..., None] * np.array([0.85, 0.9, 1.0]) * 0.55
    # The planet: a dark sphere low on the right, its limb lit cyan to violet.
    pcx, pcy, pr = 0.80 * w, 1.62 * h, 0.95 * h
    d = np.hypot(x - pcx, y - pcy)
    inside = d < pr
    rim = np.exp(-np.abs(d - pr) / (0.012 * h)) + 0.5 * np.exp(-np.maximum(d - pr, 0) / (0.07 * h)) * (d > pr)
    lit = np.clip((pcx - x) / pr * 0.7 + (pcy - y) / pr, 0, 1)
    rimcol = cyan * (1 - lit[..., None]) * 0.4 + np.array([0.55, 0.45, 1.0]) * lit[..., None]
    img = np.where(inside[..., None], np.array([0.006, 0.006, 0.016]) + rimcol * 0.05 * np.exp(-(pr - d) / (0.05 * h))[..., None], img)
    img += rimcol * (rim * (0.35 + 0.9 * lit))[..., None]
    img *= (1 - 0.35 * ((u - 0.5) * 2) ** 4)[..., None]
    return Image.fromarray((linear_to_srgb(img / (1 + img * 0.25)) * 255 + 0.5).astype(np.uint8))


def rgb_at(t):
    """The LED strips' colours along a 0..1 run: cyan, blue, violet, magenta, pink (linear)."""
    stops = np.array([[0.0, 0.75, 1.0], [0.12, 0.3, 1.0], [0.45, 0.12, 1.0], [0.95, 0.12, 0.85], [1.0, 0.2, 0.45]])
    t = np.clip(np.asarray(t, float), 0, 1) * (len(stops) - 1)
    i = np.minimum(t.astype(int), len(stops) - 2)
    f = (t - i)[..., None]
    return stops[i] * (1 - f) + stops[i + 1] * f


def wall_image(w=1024, h=512):
    """The wall (unlit): near black, a faint violet bloom, the monitor's backlight round its
    outline and the desk's strip along the wall's foot; black at the edges."""
    x0, x1, z0, z1 = WALL_UV["x0"], WALL_UV["x1"], WALL_UV["z0"], WALL_UV["z1"]
    py, px = np.mgrid[0:h, 0:w].astype(float)
    X = x0 + (px + 0.5) / w * (x1 - x0)
    Z = z1 - (py + 0.5) / h * (z1 - z0)
    m = MONITOR
    mcz = m["z0"] + m["H"] / 2 + 20
    qx, qz = np.abs(X) - (m["W"] / 2 - 80), np.abs(Z - mcz) - (m["H"] / 2 - 80)
    sd = np.hypot(np.maximum(qx, 0), np.maximum(qz, 0)) + np.minimum(np.maximum(qx, qz), 0) - 80
    back = np.exp(-np.maximum(sd, 0) / 150) * 0.30 + np.exp(-np.maximum(sd, 0) / 420) * 0.06
    t = np.clip(0.5 - 0.5 * np.cos(np.arctan2(Z - mcz + 200, X)), 0, 1)
    col = rgb_at(t) * back[..., None] * 0.5
    # The strip along the desk's back edge, its light up the wall.
    above = Z - DESK_TOP
    strip = np.where(above > 0, np.exp(-above / 80) * 0.8 + np.exp(-above / 300) * 0.15, np.exp(above / 40) * 0.3)
    strip *= np.clip(1 - (np.abs(X) - DESK["x1"] + 60) / 120, 0, 1)
    col += rgb_at((X - DESK["x0"]) / (DESK["x1"] - DESK["x0"])) * strip[..., None] * 0.12
    # A faint room tone and a soft fade to black at the edges.
    col += np.array([0.016, 0.012, 0.034]) * np.exp(-((X / 2000) ** 2 + ((Z - 300) / 1000) ** 2))[..., None]
    # Behind and under the desk, in its shadow.
    under = np.clip((DESK_TOP - DESK["thick"] - Z) / 120, 0, 1) * np.clip((DESK["x1"] + 150 - np.abs(X)) / 300, 0, 1)
    col *= (1 - 0.75 * under)[..., None]
    fade = np.exp(-((X / 1900) ** 4)) * np.clip((z1 - Z) / 500, 0, 1)
    col *= fade[..., None]
    plaster = 1 + (fbm(h, w, 6, 16, 11) - 0.5) * 0.25
    col *= plaster[..., None]
    out = linear_to_srgb(col) + (RNG.random(col.shape) - 0.5) / 255
    return Image.fromarray((np.clip(out, 0, 1) * 255 + 0.5).astype(np.uint8))


def desk_images(w=1536, h=840):
    """The desk top's wood (walnut veneer, its grain along the desk, darkened toward black walnut)
    and its glow (emissive, low resolution): the strip's light near the wall and the screen's
    light under the monitor."""
    src = Image.open(POLYHAVEN / "walnut_veneer" / "walnut_veneer_diff_2k.jpg").convert("RGB").rotate(90, expand=True)
    a = np.asarray(src, float) / 255
    a = np.concatenate([a, a[:, ::-1]], 1)                     # two veneer sheets, book-matched
    img = Image.fromarray((a * 255).astype(np.uint8)).resize((w, h), Image.LANCZOS)
    lin = srgb_to_linear(np.asarray(img, float) / 255)
    lum = lin.mean(-1, keepdims=True)
    lin = (lin * 0.8 + lum * 0.2) * np.array([0.22, 0.17, 0.15])
    # The light bar's pool round the keyboard, the far corners in the dark (baked, as the
    # viewer's light is the same everywhere).
    py, px = np.mgrid[0:h, 0:w].astype(float)
    X = DESK["x0"] + (px + 0.5) / w * (DESK["x1"] - DESK["x0"])
    Y = DESK["y1"] - (py + 0.5) / h * (DESK["y1"] - DESK["y0"])
    pool = np.exp(-((X / 820) ** 2 + ((Y - 120) / 620) ** 2))
    lin *= (0.35 + 0.75 * pool)[..., None]
    wood = Image.fromarray((linear_to_srgb(lin) * 255 + 0.5).astype(np.uint8))
    gw, gh = 256, 140
    gy, gx = np.mgrid[0:gh, 0:gw].astype(float)
    X = DESK["x0"] + (gx + 0.5) / gw * (DESK["x1"] - DESK["x0"])
    Y = DESK["y1"] - (gy + 0.5) / gh * (DESK["y1"] - DESK["y0"])
    tint = lin.reshape(-1, 3).mean(0) / lin.reshape(-1, 3).mean() * 0.5
    near = np.exp(-(DESK["y1"] - Y) / 70) * 0.9 + np.exp(-(DESK["y1"] - Y) / 260) * 0.25
    g = rgb_at((X - DESK["x0"]) / (DESK["x1"] - DESK["x0"])) * near[..., None] * 0.12
    spill = np.exp(-((X / 520) ** 4)) * np.exp(-((Y - MONITOR["Ys"] + 120) / 200) ** 2) * 0.05
    g += np.array([0.35, 0.25, 1.0]) * spill[..., None]
    g *= tint * 2
    glow = Image.fromarray((linear_to_srgb(g) * 255 + 0.5).astype(np.uint8))
    return wood, glow


def mat_images(size=512):
    d = Image.open(POLYHAVEN / "poly_wool_herringbone" / "poly_wool_herringbone_diff_2k.jpg").convert("RGB").resize((size, size), Image.LANCZOS)
    lin = srgb_to_linear(np.asarray(d, float) / 255)
    lum = lin.mean(-1, keepdims=True)
    lin = lum / lum.mean() * np.array([0.045, 0.047, 0.056])
    diff = Image.fromarray((linear_to_srgb(lin) * 255 + 0.5).astype(np.uint8))
    nrm = Image.open(POLYHAVEN / "poly_wool_herringbone" / "poly_wool_herringbone_nor_gl_2k.jpg").convert("RGB").resize((size, size), Image.LANCZOS)
    return diff, nrm


def glow_ramp():
    t = np.linspace(0, 1, 64)
    c = rgb_at(t / 0.78)
    c[t > 0.86] = [1.0, 0.86, 0.7]
    return Image.fromarray((np.repeat(linear_to_srgb(c)[None], 4, 0) * 255 + 0.5).astype(np.uint8))


def shadow_image(n=65):
    y, x = np.mgrid[0:n, 0:n].astype(float)
    dx, dy = np.abs((x + 0.5) / n - 0.5) * 2, np.abs((y + 0.5) / n - 0.5) * 2
    r = np.clip(np.hypot(dx, dy), 0, 1)
    a = (1 - r * r * (3 - 2 * r)) ** 1.6
    rgba = np.zeros((n, n, 4), np.uint8)
    rgba[..., 3] = (a * 255 + 0.5).astype(np.uint8)
    return Image.fromarray(rgba, "RGBA")


# ---------------------------------------------------------------------------------------------
# The room's light (environment-image): directions in glTF's frame (y up, the camera toward +z,
# the monitor toward -z), equirect as three.js reads it (u = 0.5 looks along +x).
# The scene's own lights glow in colour, but what falls on the board is close to white and near 1
# upward, so a cap shows the colour that was read and not the room's.

def environment(w=512, h=256):
    py, px = np.mgrid[0:h, 0:w].astype(float)
    phi = ((px + 0.5) / w - 0.5) * 2 * np.pi
    el = (0.5 - (py + 0.5) / h) * np.pi
    d = np.stack([np.cos(phi) * np.cos(el), np.sin(el), np.sin(phi) * np.cos(el)], -1)
    az = np.degrees(np.arctan2(d[..., 0], -d[..., 2]))      # 0 toward the monitor, + to the right
    E = np.degrees(el)

    def soft(v, lo, hi, s):
        return np.clip((v - lo) / s + 0.5, 0, 1) * np.clip((hi - v) / s + 0.5, 0, 1)

    c = np.zeros((h, w, 3))
    c += np.array([0.010, 0.010, 0.018])                                  # the dark room
    c += np.array([0.020, 0.018, 0.030]) * np.clip(E / 90, 0, 1)[..., None]
    c += np.array([0.010, 0.006, 0.004]) * (E < 0)[..., None]             # the walnut below
    # The monitor (the screen's mean colour) and the glow round it on the wall.
    c += np.array([0.30, 0.29, 0.38]) * (soft(az, -38, 38, 6) * soft(E, 4, 30, 4))[..., None] * 1.0
    halo = np.exp(-((az / 70) ** 2 + ((E - 18) / 32) ** 2))
    c += np.array([0.34, 0.33, 0.44]) * halo[..., None] * 0.06
    # The light bar above the monitor: the key light, warm, a long thin source.
    c += np.array([1.0, 0.95, 0.89]) * (soft(az, -26, 26, 5) * soft(E, 49, 57, 3))[..., None] * 16.0
    # A soft ceiling and a soft fill from behind the viewer, so the keys' fronts read.
    c += np.array([1.0, 1.0, 1.0]) * np.exp(-((E - 80) / 40) ** 2)[..., None] * 1.0
    front = np.exp(-(((np.abs(az) - 180) / 45) ** 2 + ((E - 25) / 25) ** 2))
    c += np.array([0.80, 0.80, 0.82]) * front[..., None]
    # The accents low at either side, only a hint of their colour: cyan on the left, magenta on the right.
    c += np.array([0.36, 0.43, 0.48]) * np.exp(-(((az + 95) / 30) ** 2 + ((E - 8) / 14) ** 2))[..., None] * 0.9
    c += np.array([0.48, 0.38, 0.44]) * np.exp(-(((az - 95) / 30) ** 2 + ((E - 8) / 14) ** 2))[..., None] * 0.9
    # The strip along the desk's back, a thin bright line just under the monitor.
    c += rgb_at(np.clip(az / 120 + 0.5, 0, 1)) * (soft(az, -70, 70, 10) * soft(E, -3, 3, 2))[..., None] * 0.12
    return c.astype(np.float32)


def write_hdr(path, img):
    """Radiance RGBE with new-style run-length rows."""
    h, w, _ = img.shape
    m = img.max(-1)
    mant, e = np.frexp(m)
    scale = np.where(m > 1e-32, mant * 256.0 / np.maximum(m, 1e-32), 0)
    rgbe = np.zeros((h, w, 4), np.uint8)
    rgbe[..., :3] = np.clip(img * scale[..., None], 0, 255).astype(np.uint8)
    rgbe[..., 3] = np.where(m > 1e-32, e + 128, 0).astype(np.uint8)
    out = bytearray(b"#?RADIANCE\nFORMAT=32-bit_rle_rgbe\n\n" + f"-Y {h} +X {w}\n".encode())
    for y in range(h):
        out += bytes([2, 2, w >> 8, w & 255])
        for c in range(4):
            row = rgbe[y, :, c].tolist()
            i = 0
            while i < w:
                run = 1
                while i + run < w and run < 127 and row[i + run] == row[i]:
                    run += 1
                if run >= 3:
                    out += bytes([128 + run, row[i]]); i += run
                    continue
                j = i
                while j < w and j - i < 128:
                    if j + 2 < w and row[j] == row[j + 1] == row[j + 2]:
                        break
                    j += 1
                out += bytes([j - i]) + bytes(row[i:j]); i = j
    Path(path).write_bytes(bytes(out))


# ---------------------------------------------------------------------------------------------
# The GLB.

def to_gl(p):
    p = np.asarray(p, float)
    return p[..., [0, 2, 1]] * [1, 1, -1] / 1000.0


def jpeg(img, q=82):
    b = io.BytesIO(); img.save(b, "JPEG", quality=q, optimize=True, progressive=False); return b.getvalue(), "image/jpeg"


def png(img):
    b = io.BytesIO(); img.save(b, "PNG", optimize=True); return b.getvalue(), "image/png"


def write_glb(geo, images):
    chunks, views, accessors = [], [], []
    offset = [0]

    def view(b, target=None):
        pad = (-len(b)) % 4
        chunks.append(b + b"\0" * pad)
        v = {"buffer": 0, "byteOffset": offset[0], "byteLength": len(b)}
        if target:
            v["target"] = target
        views.append(v); offset[0] += len(b) + pad
        return len(views) - 1

    def accessor(a, comp, kind, target=None, minmax=False, normalized=False):
        a = np.ascontiguousarray(a)
        acc = {"bufferView": view(a.tobytes(), target), "componentType": comp, "count": len(a), "type": kind}
        if normalized:
            acc["normalized"] = True
        if minmax:
            acc["min"], acc["max"] = a.min(0).tolist(), a.max(0).tolist()
        accessors.append(acc)
        return len(accessors) - 1

    tex = {}
    gimages, textures = [], []
    for name, (data, mime, sampler) in images.items():
        gimages.append({"bufferView": view(data), "mimeType": mime, "name": name})
        textures.append({"source": len(gimages) - 1, "sampler": sampler})
        tex[name] = len(textures) - 1
    samplers = [{"magFilter": 9729, "minFilter": 9987, "wrapS": 10497, "wrapT": 10497},
                {"magFilter": 9729, "minFilter": 9987, "wrapS": 33071, "wrapT": 33071}]

    def pbr(name, colour=(1, 1, 1), rough=0.6, metal=0.0, **kw):
        m = {"name": f"setting-{name}", "pbrMetallicRoughness": {"baseColorFactor": [*colour, 1.0], "metallicFactor": metal, "roughnessFactor": rough}}
        m.update(kw)
        return m

    unlit = {"KHR_materials_unlit": {}}
    materials = {
        "desk": pbr("desk", rough=0.42, emissiveFactor=[1, 1, 1], extensions={"KHR_materials_specular": {"specularFactor": 0.45}}),
        "mat": pbr("mat", rough=0.95),
        "matte": pbr("matte", rough=0.8, doubleSided=True),
        "satin": pbr("satin", rough=0.42),
        "glossy": pbr("glossy", rough=0.12),
        "metal": pbr("metal", rough=0.38, metal=1.0),
        "leaf": pbr("leaf", rough=0.5, doubleSided=True),
        "screen": pbr("screen", colour=(0, 0, 0), rough=0.18, emissiveFactor=[1, 1, 1],
                      extensions={"KHR_materials_emissive_strength": {"emissiveStrength": 1.0}}),
        "glow": pbr("glow", colour=(0, 0, 0), rough=0.5, emissiveFactor=[1, 1, 1],
                    extensions={"KHR_materials_emissive_strength": {"emissiveStrength": 3.0}}),
        "wall": pbr("wall", rough=1.0, extensions=unlit),
        "floor": pbr("floor", rough=1.0, extensions=unlit),
        "shadow": pbr("shadow", colour=(0, 0, 0), rough=1.0, alphaMode="BLEND", extensions=unlit),
    }
    materials["shadow"]["pbrMetallicRoughness"]["baseColorFactor"] = [0, 0, 0, 0.82]
    textured = {"desk": ["baseColorTexture", "emissiveTexture"], "mat": ["baseColorTexture", "normalTexture"],
                "screen": ["emissiveTexture"], "glow": ["emissiveTexture"], "wall": ["baseColorTexture"], "shadow": ["baseColorTexture"]}
    which = {("desk", "baseColorTexture"): "desk", ("desk", "emissiveTexture"): "desk-glow", ("mat", "baseColorTexture"): "mat",
             ("mat", "normalTexture"): "mat-normal", ("screen", "emissiveTexture"): "screen", ("glow", "emissiveTexture"): "glow",
             ("wall", "baseColorTexture"): "wall", ("shadow", "baseColorTexture"): "shadow"}
    for (mname, slot), img in which.items():
        info = {"index": tex[img]}
        if slot == "baseColorTexture":
            materials[mname]["pbrMetallicRoughness"]["baseColorTexture"] = info
        else:
            materials[mname][slot] = info
    materials["mat"]["normalTexture"]["scale"] = 0.8

    order = list(materials)
    meshes, nodes = [], []
    for name in order:
        if name not in geo.parts:
            continue
        g = geo.parts[name]
        p = to_gl(np.concatenate(g["p"])).astype(np.float32)
        n = np.concatenate(g["n"])[:, [0, 2, 1]] * [1, 1, -1]
        nq = np.zeros((len(n), 4), np.int8)
        nq[:, :3] = np.clip(np.round(norm(n) * 127), -127, 127)
        idx = np.concatenate(g["i"])
        attrs = {"POSITION": accessor(p, 5126, "VEC3", 34962, minmax=True),
                 "NORMAL": accessor(nq, 5120, "VEC3", 34962, normalized=True)}
        views[accessors[attrs["NORMAL"]]["bufferView"]]["byteStride"] = 4      # int8 xyz + padding
        if name in textured:
            attrs["TEXCOORD_0"] = accessor(np.concatenate(g["uv"]).astype(np.float32), 5126, "VEC2", 34962)
        if name in ("matte", "satin", "glossy", "metal", "leaf", "floor", "shadow"):
            c = np.concatenate(g["c"])
            if name == "shadow":
                rgba = np.column_stack([np.ones((len(c), 3)), c[:, :1]])
            else:
                rgba = np.column_stack([srgb_to_linear(c), np.ones(len(c))])
            attrs["COLOR_0"] = accessor(np.round(np.clip(rgba, 0, 1) * 255).astype(np.uint8), 5121, "VEC4", 34962, normalized=True)
        it = idx.astype(np.uint16) if idx.max() < 65535 else idx.astype(np.uint32)
        prim = {"attributes": attrs, "indices": accessor(it.reshape(-1), 5123 if it.dtype == np.uint16 else 5125, "SCALAR", 34963),
                "material": order.index(name)}
        meshes.append({"name": f"setting-{name}", "primitives": [prim]})
        nodes.append({"name": f"setting-{name}", "mesh": len(meshes) - 1})
    nodes.append({"name": "setting", "children": list(range(len(nodes)))})
    gltf = {
        "asset": {"version": "2.0", "generator": "keyboard-from-photo make-setting.py",
                  "copyright": "Textures: Poly Haven (CC0). Everything else made in code for SeeTangent."},
        "extensionsUsed": ["KHR_materials_unlit", "KHR_materials_emissive_strength", "KHR_materials_specular", "KHR_mesh_quantization"],
        "extensionsRequired": ["KHR_mesh_quantization"],
        "scene": 0, "scenes": [{"nodes": [len(nodes) - 1]}], "nodes": nodes, "meshes": meshes,
        "materials": [materials[n] for n in order], "textures": textures, "images": gimages, "samplers": samplers,
        "accessors": accessors, "bufferViews": views, "buffers": [{"byteLength": offset[0]}],
    }
    js = json.dumps(gltf, separators=(",", ":")).encode()
    js += b" " * ((-len(js)) % 4)
    binary = b"".join(chunks)
    total = 12 + 8 + len(js) + 8 + len(binary)
    return (struct.pack("<III", 0x46546C67, 2, total) + struct.pack("<II", len(js), 0x4E4F534A) + js
            + struct.pack("<II", len(binary), 0x004E4942) + binary)


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    geo = Geometry()
    build(geo)
    wood, glow = desk_images()
    mat_d, mat_n = mat_images()
    images = {
        "desk": (*jpeg(wood, 80), 1), "desk-glow": (*jpeg(glow, 85), 1),
        "mat": (*jpeg(mat_d, 82), 0), "mat-normal": (*jpeg(mat_n, 82), 0),
        "screen": (*jpeg(screen_image(), 86), 1), "glow": (*png(glow_ramp()), 1),
        "wall": (*jpeg(wall_image(), 85), 1), "shadow": (*png(shadow_image()), 1),
    }
    glb = write_glb(geo, images)
    (OUT / "setting.glb").write_bytes(glb)
    write_hdr(OUT / "environment.hdr", environment())
    verts = sum(g["count"] for g in geo.parts.values())
    tris = sum(sum(len(i) for i in g["i"]) for g in geo.parts.values())
    print(f"setting.glb {len(glb):,} bytes, {len(geo.parts)} materials (draw calls), {verts:,} vertices, {tris:,} triangles; "
          f"images {sum(len(v[0]) for v in images.values()):,} bytes")
    print(f"environment.hdr {(OUT / 'environment.hdr').stat().st_size:,} bytes")


if __name__ == "__main__":
    main()
