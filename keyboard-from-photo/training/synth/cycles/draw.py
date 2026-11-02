"""scene.js's seeded draws in Python, for the Cycles renderer: the same streams (scene, camera, effects) from
the same seeds in the same order, so a board's view gets the room, desk, light, things, camera and phone
effects look v2 gives it. Only what three.js fakes and Cycles draws for real (the contact patch, the
shadow map's softness, the screen-space shadows) is drawn and then used differently; what only Cycles
needs (the caps' subsurface glow, the case's coat) comes from a fourth stream, so the others stay as
they are. No Blender here: render.py builds the scene from what plan() returns, develop.py lays the
phone over it and writes the labels.

Coordinates are three.js's (y up, metres); render.py turns them into Blender's.
"""

import json
import math
import struct
from pathlib import Path

import numpy as np

M32 = 0xFFFFFFFF


def random(seed):
    """mulberry32, as scene.js has it (all its operations are modulo 2^32)."""
    a = int(seed) & M32

    def r():
        nonlocal a
        a = (a + 0x6D2B79F5) & M32
        t = a
        t = ((t ^ (t >> 15)) * (t | 1)) & M32
        t ^= (t + (((t ^ (t >> 7)) * (t | 61)) & M32)) & M32
        return ((t ^ (t >> 14)) & M32) / 4294967296
    return r


def pick(r, items):
    return items[math.floor(r() * len(items))]


def between(r, lo, hi):
    return lo + (hi - lo) * r()


def gauss(r):
    a = math.sqrt(-2 * math.log(1 - r()))
    return a * math.cos(2 * math.pi * r())


def weighted(r, pairs):
    """One of [value, weight] pairs; a callable value is called only when chosen."""
    x = r() * sum(w for _, w in pairs)
    chosen = pairs[-1][0]
    for v, w in pairs:
        x -= w
        if x < 0:
            chosen = v
            break
    return chosen() if callable(chosen) else chosen


def hsl(h, s, l):
    """THREE.Color.setHSL: the values land in the working (linear) space as they are."""
    def hue(p, q, t):
        t %= 1
        if t < 1 / 6:
            return p + (q - p) * 6 * t
        if t < 1 / 2:
            return q
        if t < 2 / 3:
            return p + (q - p) * 6 * (2 / 3 - t)
        return p
    h = ((h % 1) + 1) % 1
    s, l = min(max(s, 0), 1), min(max(l, 0), 1)
    if s == 0:
        return [l, l, l]
    p = l * (1 + s) if l <= 0.5 else l + s - l * s
    q = 2 * l - p
    return [hue(q, p, h + 1 / 3), hue(q, p, h), hue(q, p, h - 1 / 3)]


def srgb_to_linear(c):
    return [x * 0.0773993808 if x < 0.04045 else (x * 0.9478672986 + 0.0521327014) ** 2.4 for x in c]


PHONE_ASPECTS = [[1, 4], [4 / 3, 40], [16 / 9, 22], [3 / 4, 25], [9 / 16, 9]]
NOISE_GROWTH = 0.5
NEAR, FAR = 0.02, 20


def glb_facts(path):
    """What the draws need from a board's GLB: its box (all vertices, as Box3.setFromObject) and how many
    of its meshes wear the case's or deck's material (each takes one draw on a metal case)."""
    data = Path(path).read_bytes()
    n = struct.unpack("<I", data[12:16])[0]
    gltf = json.loads(data[20:20 + n])
    lo, hi, case_meshes = np.full(3, np.inf), np.full(3, -np.inf), 0
    for mesh in gltf["meshes"]:
        for p in mesh["primitives"]:
            acc = gltf["accessors"][p["attributes"]["POSITION"]]
            lo, hi = np.minimum(lo, acc["min"]), np.maximum(hi, acc["max"])
            if gltf["materials"][p["material"]].get("name") in ("case", "deck"):
                case_meshes += 1
    return {"min": lo.tolist(), "max": hi.tolist(), "caseMeshes": case_meshes}


def rotation_y(a):
    c, s = math.cos(a), math.sin(a)
    return np.array([[c, 0, s, 0], [0, 1, 0, 0], [-s, 0, c, 0], [0, 0, 0, 1]])


def translation(x, y, z):
    m = np.eye(4)
    m[:3, 3] = [x, y, z]
    return m


def perspective(fov, aspect):
    """THREE.PerspectiveCamera's projection (row-major)."""
    top = NEAR * math.tan(math.radians(fov) / 2)
    height, width = 2 * top, aspect * 2 * top
    p = np.zeros((4, 4))
    p[0, 0], p[1, 1] = 2 * NEAR / width, 2 * NEAR / height
    p[2, 2], p[2, 3], p[3, 2] = -(FAR + NEAR) / (FAR - NEAR), -2 * FAR * NEAR / (FAR - NEAR), -1
    return p


def look_at(position, target, roll):
    """Object3D.lookAt for a camera (it looks down -z), then rotateZ(roll): the camera's world matrix."""
    z = position - target
    z /= np.linalg.norm(z)
    x = np.cross([0, 1, 0], z)
    x /= np.linalg.norm(x)
    y = np.cross(z, x)
    m = np.eye(4)
    m[:3, 0], m[:3, 1], m[:3, 2], m[:3, 3] = x, y, z, position
    c, s = math.cos(roll), math.sin(roll)
    return m @ np.array([[c, -s, 0, 0], [s, c, 0, 0], [0, 0, 1, 0], [0, 0, 0, 1]])


def project(points, model, view, proj):
    """Vector3.project: points (n, 3) through model, view and projection to normalised device coordinates."""
    p = np.c_[np.asarray(points, float), np.ones(len(points))] @ (proj @ view @ model).T
    return p[:, :3] / p[:, 3:]


def plan(board, view, size, scenery, glb):
    """Every choice scene.js draws for this board's view, in its order. board: make-synth.mjs's facts (seed,
    finish, split, purpose); scenery: the sorted file names of tables, rooms and backgrounds; glb: glb_facts()."""
    keys = board.get("purpose") == "keys"
    base = board["seed"] * 7919 + view * 104729 + 17
    r, rc, rf = random(base), random((base & M32) ^ 0x5BD1E995), random((base & M32) ^ 0x27D4EB2F)
    rx = random((base & M32) ^ 0x3C6EF372)            # Cycles' own choices
    out = {"id": None, "seed": board["seed"], "view": view, "size": size, "purpose": "keys" if keys else "photo"}

    out["room"] = pick(r, scenery["rooms"])
    out["envIntensity"] = between(r, 0.35, 1.4)
    out["envTurn"] = between(r, 0, math.pi * 2)

    # surfaces.dress
    caps = "pbt" if r() < 0.6 else "abs"
    cap_rough = between(r, 0.55, 0.85) if caps == "pbt" else between(r, 0.25, 0.5)
    cap_relief = between(r, 0.03, 0.1) if caps == "pbt" else between(r, 0.0, 0.02)
    finish = board.get("finish") or "matte"
    metal = finish in ("brushed", "anodised")
    case_rough = between(r, 0.22, 0.5) if metal else between(r, 0.04, 0.18) if finish == "glossy" else between(r, 0.45, 0.85)
    case_relief = 0 if finish == "glossy" else between(r, 0.08, 0.25) if finish == "brushed" else between(r, 0.02, 0.12)
    metalness = [between(r, 0.75, 1) if metal else 0 for _ in range(glb["caseMeshes"])]
    out["surface"] = {"caps": caps, "capRough": cap_rough, "capRelief": cap_relief, "finish": finish, "metal": metal,
                      "caseRough": case_rough, "caseRelief": case_relief, "metalness": metalness[0] if metalness else 0,
                      "capGlow": between(rx, 0.05, 0.2), "capGlowMm": between(rx, 0.5, 2.0),
                      "coat": between(rx, 0.4, 1.0) if finish == "glossy" else 0, "coatRough": between(rx, 0.02, 0.08)}

    yaw = weighted(r, [[lambda: between(r, -0.06, 0.06), 55], [lambda: between(r, -0.3, 0.3), 25], [lambda: between(r, -math.pi, math.pi), 20]])
    lo, hi = np.array(glb["min"]), np.array(glb["max"])
    centre, extent = (lo + hi) / 2, hi - lo
    radius = 0.5 * math.hypot(extent[0], extent[2])
    model = rotation_y(yaw) @ translation(-centre[0], -lo[1], -centre[2])
    out.update(yaw=yaw, model=model.tolist(), extent=extent.tolist())

    ground = weighted(r, [["table", 45], ["plain", 27], ["photo", 28]])
    desk = {"kind": ground}
    if ground == "table":
        desk["texture"] = pick(r, scenery["tables"])
        desk["tile"] = [between(r, 0.4, 1.4), between(r, 0.4, 1.4)]     # metres per repeat (12 / repeat)
        desk["turn"] = between(r, 0, math.pi)
        desk["roughness"] = between(r, 0.35, 0.95)
        desk["colour"] = hsl(0, 0, between(r, 0.6, 1))
    elif ground == "plain":
        colour = weighted(r, [
            [lambda: hsl(between(r, 0.05, 0.15), between(r, 0, 0.15), between(r, 0.82, 0.97)), 45],
            [lambda: hsl(r(), between(r, 0, 0.06), between(r, 0.45, 0.82)), 22],
            [lambda: hsl(r(), between(r, 0, 0.08), between(r, 0.03, 0.2)), 15],
            [lambda: hsl(between(r, 0.06, 0.12), between(r, 0.2, 0.45), between(r, 0.4, 0.75)), 9],
            [lambda: hsl(r(), between(r, 0.4, 0.85), between(r, 0.35, 0.6)), 9]])
        desk["colour"] = srgb_to_linear(colour)
        desk["roughness"] = between(r, 0.5, 0.95)
        desk["reliefRepeat"] = between(r, 30, 120)
        desk["relief"] = between(r, 0, 0.2)
    else:
        desk["shadowOpacity"] = between(r, 0.15, 0.5)
        desk["photo"] = pick(r, scenery["backgrounds"])
    if ground != "photo":
        desk["background"] = "room" if r() < 0.5 else hsl(r(), between(r, 0, 0.12), between(r, 0.05, 0.6))
    out["desk"] = desk
    if not board.get("split"):
        between(r, 0.2, 0.65)                         # the contact patch's darkness: Cycles shadows for real

    cable = None
    if r() < 0.55:
        thick = between(r, 0.0015, 0.0028)
        start = np.array([between(r, -0.35, 0.35) * extent[0], thick, -extent[2] / 2])
        points = [np.array([start[0], extent[1] * between(r, 0.2, 0.6), -extent[2] / 2 + 0.004]), start.copy()]
        heading, at = math.pi + gauss(r) * 0.3, start.copy()
        coiled = r() < 0.2
        for _ in range(9):
            heading += gauss(r) * (1.2 if coiled else 0.45)
            step = between(r, 0.05, 0.16)
            at = at + np.array([math.sin(heading) * step, 0, math.cos(heading) * step])
            at[2] = min(at[2], -extent[2] / 2 - 0.01)
            points.append(at.copy())
        colour = weighted(r, [[lambda: hsl(0, 0, between(r, 0.02, 0.08)), 60],
                              [lambda: hsl(between(r, 0.08, 0.14), between(r, 0, 0.2), between(r, 0.55, 0.9)), 30],
                              [lambda: hsl(r(), between(r, 0.4, 0.8), 0.45), 10]])
        cable = {"radius": thick, "points": catmull_rom([p.tolist() for p in points], 240), "colour": colour, "roughness": between(r, 0.35, 0.8)}
    out["cable"] = cable                              # in the holder's (turned board's) frame

    sun_colour = hsl(between(r, 0.05, 0.6), between(r, 0, 0.25), 1)
    sun_strength = between(r, 0.3, 3)
    up, turn = between(r, 0.5, 1.4), between(r, 0, math.pi * 2)
    out["sun"] = {"colour": sun_colour, "strength": sun_strength,
                  "towards": [math.cos(turn) * math.cos(up), math.sin(up), math.sin(turn) * math.cos(up)],
                  "softness": between(r, 1, 6)}     # the shadow map's blur in texels: the sun's size in Cycles

    things = []
    count = 1 + math.floor(r() * 3) if r() < 0.35 else 0
    for _ in range(count):
        kind = pick(r, ["mug", "slab", "lump"])
        if kind == "mug":
            shape = {"radius": 0.04, "height": 0.09}
            half = np.array([0.04, 0.045, 0.04])
        elif kind == "slab":
            shape = {"size": [between(r, 0.07, 0.25), between(r, 0.005, 0.02), between(r, 0.12, 0.3)]}
            half = np.array(shape["size"]) / 2
        else:
            shape = {"radius": between(r, 0.03, 0.06)}
            half = np.full(3, shape["radius"])
        colour, roughness = hsl(r(), between(r, 0, 0.7), between(r, 0.1, 0.85)), between(r, 0.2, 0.9)
        angle = between(r, 0, math.pi * 2)
        away = radius * between(r, 0.6, 1.3)
        reach = max(half[0], half[2])

        def inside(d):
            x, z = math.cos(angle) * d, math.sin(angle) * d * 0.5
            lx, lz = x * math.cos(yaw) - z * math.sin(yaw), x * math.sin(yaw) + z * math.cos(yaw)
            return abs(lx) < extent[0] / 2 + reach and abs(lz) < extent[2] / 2 + reach
        on_top = kind == "lump" and r() < 0.5
        if not on_top:
            while inside(away):
                away *= 1.1
        things.append({"kind": kind, **shape, "colour": colour, "roughness": roughness,
                       "position": [math.cos(angle) * away, half[1] + (extent[1] if on_top else 0), math.sin(angle) * away * 0.5],
                       "turn": between(r, 0, math.pi)})
    out["things"] = things

    # The camera
    cropped = rc() < (0.85 if keys else 0.55)
    aspect = 1 if cropped else weighted(rc, PHONE_ASPECTS)
    long_fov = between(rc, 50, 72) if rc() < 0.7 else between(rc, 25, 50)
    fov = between(rc, 14, 45) if cropped else (2 * math.atan(math.tan(long_fov * math.pi / 360) / aspect) * 180 / math.pi if aspect >= 1 else long_fov)
    if keys:
        elevation = weighted(rc, [[lambda: between(rc, 0.96, 1.52), 70], [lambda: between(rc, 0.52, 0.96), 30]])
    else:
        elevation = weighted(rc, [[lambda: between(rc, 1.3, 1.52), 30], [lambda: between(rc, 1.05, 1.3), 18], [lambda: between(rc, 0.55, 1.05), 28],
                                  [lambda: between(rc, 0.28, 0.55), 14], [lambda: between(rc, 0.1, 0.28), 10]])
    azimuth = between(rc, -0.6, 0.6) if rc() < (0.5 if elevation < 0.28 else 0.85) else between(rc, -math.pi, math.pi)
    roll = between(rc, -1, 1) * (0.03 if rc() < 0.5 else 0.12)
    if cropped:
        fill = between(rc, 0.55, 0.97)
    else:
        fill = weighted(rc, [[lambda: between(rc, 0.85, 1.0), 35], [lambda: between(rc, 0.65, 0.85), 40], [lambda: between(rc, 0.45, 0.65), 17],
                             [lambda: between(rc, 1.0, 1.1), 0 if keys else 8]])
    fill_width = min(0.95 if keys else 1.03, max(0.75, 0.92 + gauss(rc) * 0.05))
    proj = perspective(fov, aspect)
    target = np.array([0, extent[1] * 0.4, 0])
    toward = np.array([math.cos(elevation) * math.sin(azimuth), math.sin(elevation), math.cos(elevation) * math.cos(azimuth)])
    box = np.array([[x, y, z] for x in (lo[0], hi[0]) for y in (lo[1], hi[1]) for z in (lo[2], hi[2])])
    distance = radius / math.tan(fov * math.pi / 360)
    cam = None

    def place():
        nonlocal cam
        cam = look_at(target + toward * distance, target, roll)

    def spans():
        p = project(box, model, np.linalg.inv(cam), proj)
        xs, ys = p[:, 0], p[:, 1]
        return {"x": (xs.max() - xs.min()) / 2, "y": (ys.max() - ys.min()) / 2, "cx": (xs.max() + xs.min()) / 2, "cy": (ys.max() + ys.min()) / 2}
    for _ in range(6):
        place()
        s = spans()
        distance = max(radius * 1.1, distance * (max(s["y"] / fill, s["x"] / (3.4 * fill_width)) if cropped else max(s["x"], s["y"]) / fill))
    if cropped:
        place()
        aspect = min(3.4, max(0.75, spans()["x"] / fill_width))
        proj = perspective(fov, aspect)
    W, H = (size, round(size / aspect)) if aspect >= 1 else (round(size * aspect), size)
    place()
    s = spans()
    to = [between(rc, -0.7, 0.7) * max(0, 1 - s["x"]), between(rc, -0.7, 0.7) * max(0, 1 - s["y"])]
    proj[0, 2] += s["cx"] - to[0]                      # a shifted lens: the board off centre, not a turn
    proj[1, 2] += s["cy"] - to[1]
    view_m = np.linalg.inv(cam)
    focus_at = -(view_m @ np.r_[target, 1])[2]
    out["camera"] = {"fov": fov, "aspect": aspect, "W": W, "H": H, "world": cam.tolist(), "view": view_m.tolist(), "projection": proj.tolist(),
                     "shift": [(s["cx"] - to[0]) * W / (2 * H), (s["cy"] - to[1]) / 2],   # Blender's lens shift, in the photo's height
                     "elevation": elevation, "azimuth": azimuth, "fill": fill, "cropped": cropped}

    # The phone (phone-camera.js), from the effects stream
    iso = weighted(rf, [[lambda: 2 ** between(rf, 5.6, 7.6), 60], [lambda: 2 ** between(rf, 7.6, 9.6), 30], [lambda: 2 ** between(rf, 9.6, 11.6), 10]])
    denoise = between(rf, 0.25, 0.9)
    fx = {"seed": (board["seed"] * 31 + view) % 9973}
    fx["k1"] = gauss(rf) * 0.015 if rf() < 0.85 else between(rf, 0.04, 0.12)
    fx["k2"] = 0
    fx["fringe"] = between(rf, -0.004, 0.004)
    fx["vignette"] = 0 if rf() < 0.3 else between(rf, 0, 0.35)
    fx["aperture"] = weighted(rf, [[lambda: between(rf, 0, 0.6), 55], [lambda: between(rf, 0.6, 2), 30], [lambda: between(rf, 2, 6), 12], [lambda: between(rf, 6, 12), 3]])
    fx["focus"] = focus_at * (1 + gauss(rf) * 0.06)
    length = 0 if rf() < 0.7 else between(rf, 0.5, 2.5)
    a = between(rf, 0, math.pi)
    fx["motion"] = [length * math.cos(a), length * math.sin(a)]
    fx["aoRadius"], fx["aoStrength"] = between(rf, 0.004, 0.012), between(rf, 0.4, 1.0)   # screen-space shadows: Cycles has real ones
    fx["iso"] = iso
    fx["shot"] = 0.00001 * (iso / 100) * denoise
    fx["read"] = (0.00005 * (iso / 100) * denoise) ** 2
    fx["chroma"] = between(rf, 0.4, 1.0)
    fx["blotch"] = between(rf, 1.5, 3.5)
    fx["contrast"] = between(rf, 1.0, 1.25)
    fx["saturation"] = between(rf, 0.7, 0.95)
    fx["sharpen"] = 0 if rf() < 0.3 else between(rf, 0.15, 0.7)
    fx["quality"] = between(rf, 0.6, 0.82) if rf() < 0.2 else between(rf, 0.82, 0.97)
    fx["k2"] = fx["k1"] * between(rf, -0.3, 0.3)
    if keys:
        grow = size / 512
        fx.update(aperture=fx["aperture"] * grow, motion=[m * grow for m in fx["motion"]], blotch=fx["blotch"] * grow,
                  shot=fx["shot"] * grow ** (2 * NOISE_GROWTH), read=fx["read"] * grow ** (2 * NOISE_GROWTH))
    fx["bias"] = max(-1, min(0.8, gauss(rf) * 0.4))
    fx["awb"] = between(rf, 0.7, 1.0)
    fx["warmth"] = gauss(rf) * 0.02 - 0.01
    fx["tint"] = gauss(rf) * 0.012
    fx["denoise"] = denoise
    out["fx"] = fx
    return out


def catmull_rom(points, segments):
    """THREE.CatmullRomCurve3 (centripetal, open) sampled at segments + 1 evenly spaced parameters."""
    p = np.asarray(points, float)
    n = len(p)
    out = []
    for i in range(segments + 1):
        t = i / segments * (n - 1)
        k = min(int(math.floor(t)), n - 2)
        w = t - k
        p0 = p[k - 1] if k > 0 else 2 * p[0] - p[1]
        p1, p2 = p[k], p[k + 1]
        p3 = p[k + 2] if k + 2 < n else 2 * p[n - 1] - p[n - 2]
        d = [max(np.sum((b - a) ** 2) ** 0.25, 1e-4) for a, b in ((p0, p1), (p1, p2), (p2, p3))]
        if d[1] < 1e-4:
            d[1] = 1.0
        if d[0] < 1e-4:
            d[0] = d[1]
        if d[2] < 1e-4:
            d[2] = d[1]
        t1 = (p1 - p0) / d[0] - (p2 - p0) / (d[0] + d[1]) + (p2 - p1) / d[1]
        t2 = (p2 - p1) / d[1] - (p3 - p1) / (d[1] + d[2]) + (p3 - p2) / d[2]
        t1, t2 = t1 * d[1], t2 * d[1]
        c0, c1, c2, c3 = p1, t1, -3 * p1 + 3 * p2 - 2 * t1 - t2, 2 * p1 - 2 * p2 + t1 + t2
        out.append((c0 + c1 * w + c2 * w * w + c3 * w * w * w).round(5).tolist())
    return out
