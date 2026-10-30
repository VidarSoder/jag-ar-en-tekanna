"""Reference keyboards: the 3D gold. For each board measured by hand from its gold photo
(boards/<id>/layout.json read off the photo, keys.json from measuring/keys.py), this writes

    reference.json   the keyboard/1 description with provenance, the case, the camera
    model.glb        the reference model (real size, one material per colour)
    overlay.png      the photo with the model's edges (magenta) and the gold mask's outline (green)
    compare.png      photo | the model through the fitted camera | silhouettes (magenta: model only, green: photo only)
    turntable.png    six views of the model
    check.json       IoU against the gold mask, the camera's residual, counts

    mug-from-photo/training/.venv/bin/python keyboard-from-photo/eval/references/make-reference.py <id> [...]
"""

import json
import math
import sys
from pathlib import Path

import numpy as np
from PIL import Image, ImageChops, ImageDraw, ImageFilter

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE / "measuring"))
sys.path.insert(0, str(HERE.parent.parent / "building"))
from builder import Builder  # noqa: E402
from keys import apply_h, homography, parse, to_straight  # noqa: E402
from viewing.camera import Camera, fit_camera, place_on_case  # noqa: E402
from viewing.render import edges, rasterize, shade  # noqa: E402

GOLD = HERE.parent / "gold"
PITCH = 19.05
BUILDER = None                                               # the one builder (building/builder.py), started by make()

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


def bezel_of(kb, extent_u, pitch=PITCH):
    """The border (mm) between the key grid (the builder's, rotated keys by their corners) and a case
    outline given in u (left, back, right, front)."""
    _, (gx0, gy0, gx1, gy1) = BUILDER.ref(kb)
    left, back, right, front = extent_u
    return {"left": round((gx0 - left) * pitch, 2), "top": round((gy0 - back) * pitch, 2),
            "right": round((right - gx1) * pitch, 2), "bottom": round((front - gy1) * pitch, 2)}


def to_ref(kb):
    """The builder's input from the description (its case's extent in u and heights, among others),
    with the description and the case's numbers as Python has them (so reference.json keeps 1.0 as
    1.0: the builder's answer comes back through JSON)."""
    ref = BUILDER.ref(kb)[0]
    ref["keyboard"] = kb
    case, own = ref["case"], kb.get("case", {})
    case["extentU"] = [float(v) for v in case["extentU"]]
    height = {"front": 18.0, "back": 26.0, **{k: v for k, v in (own.get("heightMm") or {}).items() if v is not None}}
    case["frontHeightMm"], case["backHeightMm"] = height["front"], height["back"]
    case["cornerRadiusMm"] = own.get("cornerRadiusMm") or 7.0
    case["keySinkMm"] = 3.0 if own.get("keySinkMm") is None else own["keySinkMm"]
    return ref


def build(kb, photo=None, camera=None):
    """The description built: the GLB's bytes, the triangles (mm), their materials and texture
    coordinates, the legend atlas and the plain material colours."""
    b = BUILDER.build(kb, photo=photo, camera=camera, mesh=True)
    return b.glb, b.points, b.tris, b.mats, b.uvs, b.atlas, b.colours


def hex_of(rgb):
    return "#" + "".join(f"{int(round(max(0, min(255, c)))):02x}" for c in rgb)


class Photo:
    """u (key units of the layout) <-> photo pixels, through the key fit and the straightening."""

    def __init__(self, fit):
        q = np.array(fit["corners"])
        Wc, Hc = fit["straightenedPx"]
        self.H = (np.array(fit["photoToStraight"]) if fit.get("photoToStraight")
                  else homography(q, np.array([[0, 0], [Wc, 0], [Wc, Hc], [0, Hc]], float)))
        self.Hinv = np.linalg.inv(self.H)
        s, th, ry = fit["pxPerU"], math.radians(fit["angleDeg"]), fit.get("yScale", 1.0)
        self.R = np.array([[math.cos(th), -math.sin(th)], [math.sin(th), math.cos(th)]]) @ np.diag([s, s * ry])
        self.t = np.array(fit["shiftPx"])
        self.g = [s, th, *fit["shiftPx"], ry, *fit.get("perspective", [])]
        self.size = (Wc, Hc)

    def to_photo(self, uv):
        return apply_h(self.Hinv, to_straight(np.asarray(uv, float), self.g))

    def straight_to_u(self, p):
        """Straightened pixels -> u: the inverse of to_straight (exact without perspective;
        with it, a few fixed-point steps)."""
        p = np.asarray(p, float)
        u = (p - self.t) @ np.linalg.inv(self.R).T
        if len(self.g) > 6:
            for _ in range(20):
                w = 1 + self.g[5] * u[:, 0] / 20 + self.g[6] * u[:, 1] / 6
                u = ((p - self.t) * w[:, None]) @ np.linalg.inv(self.R).T
        return u


def sample(img, pts):
    a = np.asarray(img, float)
    xy = np.clip(np.round(pts).astype(int), 0, [a.shape[1] - 1, a.shape[0] - 1])
    return a[xy[:, 1], xy[:, 0]]


ROWS = {"f": "R5", "fnav": "R5", "esc": "R5", "f1": "R5", "f5": "R5", "f9": "R5"}  # the function row; main rows by y


def profile_row(key, layout):
    """The keycap row: R5 for the function row, then R1, R2, R3 for the first three rows below
    it (whatever their y: a board may have a gap under the F-row) and R4 for the rest."""
    if layout.get("profile"):                               # a uniform builder shape: one row
        return "uniform"
    if key["block"] in ROWS:
        return ROWS[key["block"]]
    rows = sorted({float(y) for b, y, _ in layout["rows"] if b not in ROWS})
    rank = min(range(len(rows)), key=lambda i: abs(rows[i] - key["layoutY"]))
    return ("R1", "R2", "R3")[rank] if rank < 3 else "R4"


def describe(id_, layout, fit, photo_img, mask):
    """The keyboard/1 description and the case, from the measurement."""
    ph = Photo(fit)
    keys = fit["keys"]
    rgb = []
    for k in keys:
        uu, vv = np.meshgrid(np.linspace(k["x"] + 0.3, k["x"] + k["w"] - 0.3, 7), np.linspace(k["y"] + 0.3, k["y"] + k["h"] - 0.3, 7))
        px = ph.to_photo(np.c_[uu.ravel(), vv.ravel()])
        v = sample(photo_img, px)
        bright = v.sum(1)
        rgb.append(np.median(v[bright <= np.percentile(bright, 70)], 0))     # leave the legend's pixels out
    rgb = np.array(rgb)
    alpha = np.median(rgb, 0)
    # keys whose colour stands well apart from the board's (accent keys) keep their own; a
    # lighter or darker shade of the same colour is the light in the photo, not the cap
    keyed = []
    for k, c in zip(keys, rgb):
        own = np.linalg.norm(c - alpha) > 70
        spec = layout.get("legends", {}).get(k["label"], {})
        legend = {f: spec[f] for f in ("main", "shift", "altgr", "extra") if spec.get(f)}
        entry = {"x": k["x"], "y": k["y"], "w": k["w"], "h": k["h"], "profileRow": profile_row(k, layout)}
        if legend:                                          # a cap with nothing printed (a space bar) has none
            entry["legend"] = legend
        if "x2" in k:
            entry.update(x2=k["x2"], y2=k["y2"], w2=k["w2"], h2=k["h2"])
        if own:
            entry["colour"] = {"cap": c}
        keyed.append(entry)
    # accent keys of about the same colour are one set of caps: each group gets its median
    groups = []
    for e in keyed:
        if "colour" not in e:
            continue
        for g in groups:
            if np.linalg.norm(np.median([x["colour"]["cap"] for x in g], 0) - e["colour"]["cap"]) < 80:
                g.append(e); break
        else:
            groups.append([e])
    for g in groups:
        c = hex_of(np.median([x["colour"]["cap"] for x in g], 0))
        for e in g:
            e["colour"] = {"cap": c}
    # the case: mask pixels outside every key slot
    Wc, Hc = ph.size
    ys, xs = np.nonzero(np.asarray(mask) > 127)
    pick = np.random.default_rng(0).choice(len(xs), min(40000, len(xs)), replace=False)
    pts = np.c_[xs[pick], ys[pick]].astype(float)
    u = ph.straight_to_u(apply_h(ph.H, pts))
    outside = np.ones(len(u), bool)
    for k in keys:
        for (x, y, w, h) in [(k["x"], k["y"], k["w"], k["h"])] + ([(k["x"] + k["x2"], k["y"] + k["y2"], k["w2"], k["h2"])] if "x2" in k else []):
            outside &= ~((u[:, 0] > x - 0.08) & (u[:, 0] < x + w + 0.08) & (u[:, 1] > y - 0.08) & (u[:, 1] < y + h + 0.08))
    case_rgb = np.median(sample(photo_img, pts[outside]), 0)
    corners_u = ph.straight_to_u(np.array([[0, 0], [Wc, 0], [Wc, Hc], [0, Hc]], float))
    left, back = corners_u[:, 0].min(), corners_u[:, 1].min()
    right, front = corners_u[:, 0].max(), corners_u[:, 1].max()
    meta = layout.get("describe", {})
    case = {"extentU": [round(float(left), 3), round(float(back), 3), round(float(right), 3), round(float(front), 3)],
            "frontHeightMm": meta.get("frontHeightMm", 18.0), "backHeightMm": meta.get("backHeightMm", 26.0),
            "cornerRadiusMm": meta.get("cornerRadiusMm", 7.0), "keySinkMm": meta.get("keySinkMm", 3.0)}
    width_mm, depth_mm = (right - left) * PITCH, (front - back) * PITCH
    kb = {
        "schema": "keyboard/1", "id": id_, "name": meta.get("name", id_),
        "form": meta["form"], "layout": meta["layout"],
        "keys": keyed,
        "keycaps": {**meta["keycaps"], "colourway": {"alpha": {"cap": hex_of(alpha)}}},
        **({"internals": meta["internals"]} if "internals" in meta else {}),
        "case": {**meta.get("case", {}), "colour": hex_of(case_rgb),
                 "footprintMm": {"width": round(float(width_mm), 1), "depth": round(float(depth_mm), 1)}},
        "provenanceDefault": {"source": "measured", "by": "claude", "ref": f"eval/gold/photos/{id_}.jpg",
                              "note": "Key positions and sizes fitted to the photo (measuring/keys.py) from a layout read off it by eye; colours sampled from the photo."},
        "provenance": meta.get("provenance", {}),
        "notes": layout.get("about", ""),
    }
    kb["form"]["keyCount"] = len(keyed)
    return kb, case


def complete(kb, case, layout, fit):
    """Write what the builder needs into the description itself (keyboard/1 fields), so the
    description alone rebuilds the model (the one builder, building/): the case's border round
    the key grid and how deep the keys sit, the legend colour, every cap's legend arrangement and
    wear as read off the photo, and the approximated cap shape where no sourced one exists."""
    own = layout.get("describe", {}).get("bezelMm")
    kb["case"]["bezelMm"] = own or bezel_of(kb, case["extentU"], PITCH)
    kb["case"]["keySinkMm"] = case["keySinkMm"]
    kb["case"]["cornerRadiusMm"] = case["cornerRadiusMm"]
    kb["case"]["heightMm"] = {"front": case["frontHeightMm"], "back": case["backHeightMm"]}
    kb["keycaps"]["colourway"]["alpha"]["legend"] = layout.get("legendColour", "#e6e6e6")
    if layout.get("profile"):
        kb["keycaps"]["profileGeometry"] = APPROXIMATE[layout["profile"]]
    worn = layout.get("worn", {})
    for key, k in zip(kb["keys"], fit["keys"]):
        style = layout.get("legends", {}).get(k["label"], {}).get("style", "center")
        if style != "center" or k["label"] in worn:
            key["legend"] = {**key.get("legend", {}), **({"layout": style} if style != "center" else {}),
                             **({"worn": worn[k["label"]]} if k["label"] in worn else {})}
    prov = kb.setdefault("provenance", {})
    seen = layout.get("describe", {}).get("colours")
    if seen:                                                 # colours read by eye, where the sampled ones are off
        alpha = kb["keycaps"]["colourway"]["alpha"]
        accents = seen.get("accents", {})
        for key in kb["keys"]:
            cap = key.get("colour", {}).get("cap")
            if cap in accents:
                key["colour"]["cap"] = accents[cap]
        kb["case"]["colour"] = seen.get("case", kb["case"]["colour"])
        alpha["cap"] = seen.get("cap", alpha["cap"])
        alpha["legend"] = seen.get("legend", alpha["legend"])
        note = ("Read by eye against the photo (layout.json describe.colours): the photo's pixels mix in highlights "
                "and the room's light, which pull dark plastic lighter, light plastic darker and saturated colours greyer.")
        for path in ("/case/colour", "/keycaps/colourway"):
            prov[path] = {"source": "seen", "by": "claude", "note": note}
    prov["/case/bezelMm"] = ({"source": "seen", "by": "claude", "note": "Read off the photo by eye against the key pitch (layout.json describe.bezelMm): the corners' fit is unreliable from this angle."}
                             if own else {"source": "measured", "by": "claude", "note": "The case's outline (gold mask corners) round the fitted key grid."})
    prov["/case/keySinkMm"] = {"source": "inferred", "by": "claude", "note": "Read off the photo by eye (layout.json describe.keySinkMm)."}


def key_height(layout):
    """How far a key's top stands above its base: the builder's shape for this board (chiclet caps
    stand 2 mm proud, OEM caps about 9 mm)."""
    shape = APPROXIMATE.get(layout.get("profile"))
    return next(iter(shape["rows"].values()))["heightMm"] if shape else 9.0


def fit_camera_to_keys(fit, case, size, key_h=9.0):
    """The camera from each key's top centre (where the key fit puts it in the photo) and the
    case's outline corners, in the frame the builder uses (x from the case's left, y from its front)."""
    ph = Photo(fit)
    left, back, right, front = case["extentU"]
    D = (front - back) * PITCH
    plane = lambda y: case["frontHeightMm"] + (case["backHeightMm"] - case["frontHeightMm"]) * y / D
    world, pix = [], []
    for k in fit["keys"]:
        cu, cv = k["x"] + k["w"] / 2, k["y"] + k["h"] / 2
        x, y = (cu - left) * PITCH, (front - cv) * PITCH
        world.append([x, y, plane(y) - case["keySinkMm"] + key_h])
        pix.append(ph.to_photo([[cu, cv]])[0])
    if not case.get("silhouetteFitted") and not fit.get("photoToStraight"):  # the outline's corners, unless the silhouette or anchors place the case
        for (cu, cv), (px, py) in zip([[left, back], [right, back], [right, front], [left, front]], fit["corners"]):
            x, y = (cu - left) * PITCH, (front - cv) * PITCH
            world.append([x, y, plane(y)])
            pix.append([px, py])
    return fit_camera(np.array(world), np.array(pix), size, (right - left) * PITCH)


def case_mesh(case):
    """The case alone (no keys), in the builder's frame, for silhouette fitting."""
    left, back, right, front = case["extentU"]
    W, D = (right - left) * PITCH, (front - back) * PITCH
    fh, bh = case["frontHeightMm"], case["backHeightMm"]
    r = max(0.0, min(case.get("cornerRadiusMm", 6.0), W / 2 - 1e-6, D / 2 - 1e-6))
    ring = [(cx + r * math.cos(math.radians(a0 + 90 * i / 4)), cy + r * math.sin(math.radians(a0 + 90 * i / 4)))
            for cx, cy, a0 in ((W - r, r, -90), (W - r, D - r, 0), (r, D - r, 90), (r, r, 180)) for i in range(5)]
    n = len(ring)
    bottom = [(x, y, 0.0) for x, y in ring]
    top = [(x, y, fh + (bh - fh) * y / D) for x, y in ring]
    tri = []
    for i in range(n):                                       # the walls, the top and the bottom
        a, b, c, d = bottom[i], bottom[(i + 1) % n], top[(i + 1) % n], top[i]
        tri += [(a, b, c), (a, c, d), ((W / 2, D / 2, fh + (bh - fh) / 2), top[i], top[(i + 1) % n]), ((W / 2, D / 2, 0.0), b, a)]
    pts = np.array([p for t in tri for p in t], float)
    return pts, np.arange(len(pts)).reshape(-1, 3)


def refine_case(case, fit, size, gold, shrink=4, key_h=9.0, heights=True):
    """For a photo from well off vertical, where the case's front face and thickness show: the
    case's extent (each side, in u) and its front and back heights chosen so its silhouette
    matches the gold mask (IoU, at 1/shrink size). For every candidate case the camera is fitted
    to the keys again (their height rides on the case), so case and camera are found together."""
    from scipy import optimize
    left0, back0, right0, front0 = case["extentU"]
    W, H = size[0] // shrink, size[1] // shrink
    mask = np.asarray(Image.fromarray(gold.astype(np.uint8) * 255).resize((W, H))) > 127

    def candidate(p):
        dl, db, dr, df, fh, bh = p
        if not heights:
            fh, bh = case["frontHeightMm"], case["backHeightMm"]
        return {**case, "extentU": [left0 + dl, back0 + db, right0 + dr, front0 + df],
                "frontHeightMm": fh, "backHeightMm": bh, "silhouetteFitted": True}

    def loss(p):
        if min(p[4], p[5]) < 4 or max(p[4], p[5]) > 60 or max(abs(v) for v in p[:4]) > 1.0:
            return 1.0
        c = candidate(p)
        cam, _ = fit_camera_to_keys(fit, c, size, key_h)
        small = Camera(cam.f / shrink, cam.rotvec, cam.t, cam.k1, (W, H))
        small.R = cam.R
        pts, tris = case_mesh(c)
        _, tid = rasterize(pts, tris, small)
        sil = tid >= 0
        return 1 - (sil & mask).sum() / max((sil | mask).sum(), 1)

    p0 = np.array([0, 0, 0, 0, case["frontHeightMm"], case["backHeightMm"]], float)
    simplex = np.array([p0] + [p0 + np.eye(6)[i] * (0.15 if i < 4 else 4.0) for i in range(6)])
    r = optimize.minimize(loss, p0, method="Nelder-Mead",
                          options={"xatol": 1e-3, "fatol": 1e-5, "maxiter": 500, "initial_simplex": simplex})
    c = candidate(r.x)
    c["extentU"] = [round(float(v), 3) for v in c["extentU"]]
    c["frontHeightMm"], c["backHeightMm"] = round(float(c["frontHeightMm"]), 1), round(float(c["backHeightMm"]), 1)
    return c, 1 - r.fun


def look_at(eye, target, f, size):
    z = np.asarray(target, float) - eye
    z /= np.linalg.norm(z)
    x = np.cross(z, [0, 0, 1.0])
    x /= np.linalg.norm(x)
    y = np.cross(z, x)
    cam = Camera(f, [0, 0, 0], [0, 0, 0], 0, size)
    cam.R = np.array([x, y, z])
    cam.t = -cam.R @ eye
    return cam


def to_image(rgb, background=(246, 245, 242)):
    out = np.where(np.isnan(rgb), np.array(background) / 255, rgb)
    return Image.fromarray((np.clip(out, 0, 1) ** (1 / 1.0) * 255).astype(np.uint8))


def make(id_):
    out = HERE / "boards" / id_
    layout = json.loads((out / "layout.json").read_text())
    fit = json.loads((out / "keys.json").read_text())
    photo = Image.open(GOLD / "photos" / f"{id_}.jpg").convert("RGB")
    mask = Image.open(GOLD / "masks" / f"{id_}.png").convert("L")
    kb, case = describe(id_, layout, fit, photo, mask)
    complete(kb, case, layout, fit)
    ref = to_ref(kb)                                         # the builder's input, from the description alone
    case = ref["case"]

    # the camera from the keys; for a photo from well off vertical, the case's extent and heights
    # from the silhouette, then the camera again with that case (twice)
    key_h = key_height(layout)
    cam, rms = fit_camera_to_keys(fit, case, photo.size, key_h)
    gold_mask = np.asarray(mask) > 127
    tilt = math.degrees(math.acos(min(1.0, abs(cam.R[2] @ np.array([0, 0, -1.0])))))
    if tilt > 20 and not layout.get("describe", {}).get("keepCase"):
        fit_heights = layout.get("describe", {}).get("fitHeights", True)
        case, _ = refine_case(case, fit, photo.size, gold_mask, key_h=key_h, heights=fit_heights)
        prov = kb.setdefault("provenance", {})
        if fit_heights:
            prov["/case/heightMm"] = {"source": "measured", "confidence": 0.6, "by": "claude",
                                      "note": f"Fitted to the gold silhouette through the camera (seen from {tilt:.0f} degrees off vertical)."}
        kb["case"]["heightMm"] = {"front": case["frontHeightMm"], "back": case["backHeightMm"]}
        kb["case"]["bezelMm"] = bezel_of(kb, case["extentU"], PITCH)
        left, back, right, front = case["extentU"]
        kb["case"]["footprintMm"] = {"width": round((right - left) * PITCH, 1), "depth": round((front - back) * PITCH, 1)}
        ref = to_ref(kb)
        case = ref["case"]
        cam, rms = fit_camera_to_keys(fit, case, photo.size, key_h)
    # What is printed on the case (layout.json describe.decals: boxes in the photo, read by eye):
    # placed on the case top through the camera and recorded in the description; then the final
    # build, which takes their pixels from the photo.
    boxes = layout.get("describe", {}).get("decals") or []
    if boxes:
        depth = (case["extentU"][3] - case["extentU"][1]) * PITCH
        top = lambda y: case["frontHeightMm"] + (case["backHeightMm"] - case["frontHeightMm"]) * y / depth
        kb["case"]["decals"] = [{**{k: v for k, v in d.items() if k != "photoBoxPx"}, **place_on_case(d["photoBoxPx"], cam, top)} for d in boxes]
        kb.setdefault("provenance", {})["/case/decals"] = {"source": "seen", "by": "claude",
                                                             "note": "Boxed in the photo by eye; placed on the case top through the fitted camera."}
    ref = to_ref(kb)                                          # the camera as recorded, so a rebuild matches byte for byte
    case = ref["case"]
    glb, points, tris, mats, uvs, atlas, plain = build(kb, photo=photo, camera=cam.as_json())
    (out / "model.glb").write_bytes(glb)
    colours = {m: np.array([int(m[i:i + 2], 16) for i in (5, 7, 9)]) / 255 for m in set(mats) if m.startswith("key:")}
    colours["case"] = colours["deck"] = colours["decal"] = np.array([int(kb["case"]["colour"][i:i + 2], 16) for i in (1, 3, 5)]) / 255
    colours.update({m: np.array([int(c[i:i + 2], 16) for i in (1, 3, 5)]) / 255 for m, c in plain.items()})
    ref["cameraTiltDeg"] = round(tilt, 1)
    ref["camera"] = cam.as_json()
    (out / "reference.json").write_text(json.dumps(ref, indent=1, ensure_ascii=False) + "\n")
    right, left, front, back = case["extentU"][2], case["extentU"][0], case["extentU"][3], case["extentU"][1]
    D = (front - back) * PITCH

    mat_names = sorted(set(mats))
    mat_index = np.array([mat_names.index(m) for m in mats])
    depth, tri_id = rasterize(points, tris, cam)
    sil = tri_id >= 0
    gold = np.asarray(mask) > 127
    iou = float((sil & gold).sum() / max((sil | gold).sum(), 1))
    render = shade(points, tris, mats, colours, tri_id, uvs=uvs, atlas=atlas)

    # overlay: photo, model edges magenta, mask outline green
    over = photo.copy()
    e = edges(tri_id, mat_index)
    over.paste(Image.new("RGB", photo.size, (255, 40, 255)), mask=Image.fromarray((e * 255).astype(np.uint8)))
    m_edge = ImageChops.subtract(mask.filter(ImageFilter.MaxFilter(3)), mask.filter(ImageFilter.MinFilter(3)))
    over.paste(Image.new("RGB", photo.size, (40, 255, 140)), mask=m_edge)
    over.save(out / "overlay.jpg", quality=85)
    # compare: photo | render | silhouettes
    diff = np.full(gold.shape + (3,), 235, np.uint8)
    diff[sil & gold] = (150, 150, 150)
    diff[sil & ~gold] = (230, 40, 230)
    diff[~sil & gold] = (40, 200, 120)
    w = 900
    tiles = [photo, to_image(render), Image.fromarray(diff)]
    tiles = [t.resize((w, round(t.height * w / t.width))) for t in tiles]
    comp = Image.new("RGB", (w, sum(t.height for t in tiles)), (255, 255, 255))
    y = 0
    for t in tiles:
        comp.paste(t, (0, y)); y += t.height
    comp.save(out / "compare.jpg", quality=85)
    # turntable: six views around the board, from 35 degrees up
    centre = np.array([(right - left) * PITCH / 2, D / 2, 10.0])
    size = (640, 400)
    views = []
    for az in (-90, -30, 30, 90, 150, 210):
        a, el = math.radians(az), math.radians(35)
        dist = 1.9 * (right - left) * PITCH
        eye = centre + dist * np.array([math.cos(el) * math.cos(a), math.cos(el) * math.sin(a), math.sin(el)])
        vc = look_at(eye, centre, 1.25 * size[0], size)
        _, tid = rasterize(points, tris, vc)
        views.append(to_image(shade(points, tris, mats, colours, tid, light=tuple(eye - centre), uvs=uvs, atlas=atlas)))
    sheet = Image.new("RGB", (3 * size[0], 2 * size[1]), (246, 245, 242))
    for i, v in enumerate(views):
        sheet.paste(v, ((i % 3) * size[0], (i // 3) * size[1]))
    sheet.save(out / "turntable.jpg", quality=85)
    check = {"iou": round(iou, 4), "cameraRmsPx": round(rms, 2), "triangles": int(len(tris)),
             "keys": len(kb["keys"]), "glbBytes": (out / "model.glb").stat().st_size,
             "footprintMm": kb["case"]["footprintMm"], "camera": ref["camera"]}
    (out / "check.json").write_text(json.dumps(check, indent=1) + "\n")
    print(id_, json.dumps({k: check[k] for k in ("iou", "cameraRmsPx", "triangles", "keys", "glbBytes", "footprintMm")}))


if __name__ == "__main__":
    with Builder() as BUILDER:
        for i in sys.argv[1:]:
            make(i)
