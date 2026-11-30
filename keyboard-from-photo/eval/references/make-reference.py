"""Reference keyboards: the 3D gold. For each board measured by hand from its gold photo
(boards/<id>/layout.json read off the photo, keys.json from measuring/keys.py), this writes

    reference.json   the keyboard/1 description with provenance, the case, the camera
    model.glb        the reference model (real size, one material per colour)
    overlay.png      the photo with the model's edges (magenta) and the gold mask's outline (green)
    compare.png      photo | the model through the fitted camera | silhouettes (magenta: model only, green: photo only)
    turntable.png    six views of the model
    check.json       IoU against the gold mask, the camera's residual, counts

    mug-from-photo/training/.venv/bin/python keyboard-from-photo/eval/references/make-reference.py <id> [...]

A split board (layout.json "bodies", fitted per body by measuring/keys.py) is described with
keyboard/1 bodies[]: every key names its body, and each body gets its placement (where it lies,
relative to where the layout draws it) and its outline. One body (layout.json "referenceBody", else
the first) stays where the layout draws it; the others' key centres go back through the key plane
(a homography from u to the photo, fitted to every key once the bodies are placed, a few rounds) and
a rigid fit of each body's layout onto them gives its turn and shift. The camera is fitted to every
key's top as the builder places it. Each body's outline is read by eye as corners in the photo
(layout.json bodies.<id>.outlinePx, on the case's top face) and put on the case top through the
camera, into the body's own frame. The case's extent is then the placed outlines' (the builder's), and
refine_case is not used. A body without "rows" (a palm rest; its "role", "heightMm" and "colour",
or a whole "shell", given in layout.json) is not fitted or moved: its outlinePx corners are put on its own top (its
shell's heights, front to back). A one-body board whose case a rounded rectangle cannot draw takes
the same path with one body, "main", and its outlinePx.
When no body has rows (one keyed case read at the top level, keyless bodies beside it: a
raised back section), the board is fitted and its case found as any other, and the keyless bodies
are added for the final build only (add_keyless).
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
from corners import gold_file  # noqa: E402
from keys import apply_h, corners_of, homography, parse, private_board, to_straight, turn  # noqa: E402
from viewing.camera import Camera, fit_camera, place_on_case, ray_to_plane  # noqa: E402
from viewing.render import edges, rasterize, shade  # noqa: E402

GOLD = HERE.parent / "gold"
PITCH = 19.05                                                # the key pitch; a board with its own (layout.json describe.pitchMm) sets it in make()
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


def bezel_of(kb, extent_u, pitch=None):
    """The border (mm) between the key grid (the builder's, rotated keys by their corners) and a case
    outline given in u (left, back, right, front)."""
    pitch = pitch or PITCH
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
    own = layout["bodies"][key["body"]]["rows"] if key.get("body") else layout["rows"]   # a split board: its body's rows
    rows = sorted({float(y) for b, y, _ in own if b not in ROWS})
    rank = min(range(len(rows)), key=lambda i: abs(rows[i] - key["layoutY"]))
    return ("R1", "R2", "R3")[rank] if rank < 3 else "R4"


def key_photo(fit):
    """(key, points in u on the key, unturned) -> photo pixels: through the key fit (a split board's
    through its body's fit, the key's turn applied)."""
    if not fit.get("bodies"):
        ph = Photo(fit)
        return lambda k, uv: ph.to_photo(uv)
    photos = {b: Photo(f) for b, f in fit["bodies"].items()}
    return lambda k, uv: photos[k["body"]].to_photo(turn(uv, k.get("r", 0), k.get("rx", 0), k.get("ry", 0)))


def describe(id_, layout, fit, photo_img, mask):
    """The keyboard/1 description and the case, from the measurement."""
    split = bool(keyed_bodies(layout))
    ph = None if split else Photo(fit)
    to_photo = key_photo(fit)
    keys = fit["keys"]
    rgb = []
    for k in keys:
        uu, vv = np.meshgrid(np.linspace(k["x"] + 0.3, k["x"] + k["w"] - 0.3, 7), np.linspace(k["y"] + 0.3, k["y"] + k["h"] - 0.3, 7))
        px = to_photo(k, np.c_[uu.ravel(), vv.ravel()])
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
        legend = {f: spec[f] for f in ("main", "shift", "altgr", "extra", "glyphs") if spec.get(f)}
        entry = {"x": k["x"], "y": k["y"], "w": k["w"], "h": k["h"], "profileRow": profile_row(k, layout)}
        if legend:                                          # a cap with nothing printed (a space bar) has none
            entry["legend"] = legend
        if "x2" in k:
            entry.update(x2=k["x2"], y2=k["y2"], w2=k["w2"], h2=k["h2"])
        if k.get("body"):                                   # a split board: the key's body, and its turn
            entry["body"] = k["body"]
        if k.get("r"):
            entry.update(r=k["r"], rx=k["rx"], ry=k["ry"])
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
    ys, xs = np.nonzero(np.asarray(mask) > 127)
    pick = np.random.default_rng(0).choice(len(xs), min(40000, len(xs)), replace=False)
    pts = np.c_[xs[pick], ys[pick]].astype(float)
    if split:                                               # each key's slot drawn in the photo through its body's fit
        slots = Image.new("L", photo_img.size, 0)
        draw = ImageDraw.Draw(slots)
        for k in keys:
            for (x, y, w, h) in [(k["x"], k["y"], k["w"], k["h"])] + ([(k["x"] + k["x2"], k["y"] + k["y2"], k["w2"], k["h2"])] if "x2" in k else []):
                q = to_photo(k, np.array([[x - 0.08, y - 0.08], [x + w + 0.08, y - 0.08], [x + w + 0.08, y + h + 0.08], [x - 0.08, y + h + 0.08]]))
                draw.polygon([tuple(p) for p in q], fill=255)
        case_rgb = np.median(sample(photo_img, pts[sample(slots, pts) < 128]), 0)
        meta = layout.get("describe", {})
        case = {"extentU": None, "frontHeightMm": meta.get("frontHeightMm", 18.0), "backHeightMm": meta.get("backHeightMm", 26.0),
                "cornerRadiusMm": meta.get("cornerRadiusMm", 7.0), "keySinkMm": meta.get("keySinkMm", 3.0)}
        return assemble(id_, layout, keyed, alpha, case_rgb, None), case
    Wc, Hc = ph.size
    u = ph.straight_to_u(apply_h(ph.H, pts))
    outside = np.ones(len(u), bool)
    for k in keys:
        for (x, y, w, h) in [(k["x"], k["y"], k["w"], k["h"])] + ([(k["x"] + k["x2"], k["y"] + k["y2"], k["w2"], k["h2"])] if "x2" in k else []):
            outside &= ~((u[:, 0] > x - 0.08) & (u[:, 0] < x + w + 0.08) & (u[:, 1] > y - 0.08) & (u[:, 1] < y + h + 0.08))
    case_rgb = np.median(sample(photo_img, pts[outside]), 0)
    corners_u = ph.straight_to_u(np.array([[0, 0], [Wc, 0], [Wc, Hc], [0, Hc]], float))
    if layout.get("anchors"):
        # anchors place the keys' plane, and the straightened frame is only a box round it: the
        # case's outline is the top face's corners read by eye (answers/<id>.json), on that plane
        ans = json.loads((GOLD / "answers" / f"{id_}.json").read_text())
        quad = np.array(ans["corners"], float) * photo_img.size
        corners_u = ph.straight_to_u(apply_h(ph.H, quad))
    if layout.get("describe", {}).get("caseCentred") and layout["describe"].get("caseSizeMm"):
        # the case at its sourced size, centred on the key grid
        gx = [v for k in keys for v in (k["x"], k["x"] + k["w"])]
        gy = [v for k in keys for v in (k["y"], k["y"] + k["h"])]
        cx, cy = (min(gx) + max(gx)) / 2, (min(gy) + max(gy)) / 2
        wu, du = (v / PITCH / 2 for v in layout["describe"]["caseSizeMm"])
        corners_u = np.array([[cx - wu, cy - du], [cx + wu, cy - du], [cx + wu, cy + du], [cx - wu, cy + du]])
    left, back = corners_u[:, 0].min(), corners_u[:, 1].min()
    right, front = corners_u[:, 0].max(), corners_u[:, 1].max()
    meta = layout.get("describe", {})
    case = {"extentU": [round(float(left), 3), round(float(back), 3), round(float(right), 3), round(float(front), 3)],
            "frontHeightMm": meta.get("frontHeightMm", 18.0), "backHeightMm": meta.get("backHeightMm", 26.0),
            "cornerRadiusMm": meta.get("cornerRadiusMm", 7.0), "keySinkMm": meta.get("keySinkMm", 3.0)}
    width_mm, depth_mm = (right - left) * PITCH, (front - back) * PITCH
    return assemble(id_, layout, keyed, alpha, case_rgb, (width_mm, depth_mm)), case


def assemble(id_, layout, keyed, alpha, case_rgb, footprint):
    """The description from the keys, their colours and the case's (footprint: width, depth in mm;
    None for a split board, whose case the bodies' outlines make)."""
    meta = layout.get("describe", {})
    width_mm, depth_mm = footprint or (0.0, 0.0)
    kb = {
        "schema": "keyboard/1", "id": id_, "name": meta.get("name", id_),
        "form": meta["form"], "layout": {**meta["layout"], **({"pitchMm": {"x": PITCH, "y": PITCH}} if PITCH != 19.05 else {})},
        "keys": keyed,
        "keycaps": {**meta["keycaps"], "colourway": {"alpha": {"cap": hex_of(alpha)}}},
        **({"internals": meta["internals"]} if "internals" in meta else {}),
        **({"switches": meta["switches"]} if "switches" in meta else {}),
        **({"features": meta["features"]} if "features" in meta else {}),   # knobs, rollers, screens off the key grid (keyboard/1 features)
        "case": {**meta.get("case", {}), "colour": hex_of(case_rgb),
                 "footprintMm": {"width": round(float(width_mm), 1), "depth": round(float(depth_mm), 1)}},
        "provenanceDefault": {"source": "measured", "by": "claude", "ref": str(gold_file("photos", f"{id_}.jpg").relative_to(GOLD.parents[1])),
                              "note": "Key positions and sizes fitted to the photo (measuring/keys.py) from a layout read off it by eye; colours sampled from the photo."},
        "provenance": meta.get("provenance", {}),
        "notes": layout.get("about", ""),
    }
    if not footprint:                                       # set once the bodies are placed and outlined
        del kb["case"]["footprintMm"]
        kb["bodies"] = [body_of(b, own) for b, own in layout["bodies"].items()]
    kb["form"]["keyCount"] = len(keyed)
    return kb


def keyed_bodies(layout):
    """The layout's bodies with keys (layout.json bodies.<id>.rows): any make a split board's path
    (each fitted on its own); a body without rows is keyless (a palm rest, a raised back section)."""
    return [b for b, own in layout.get("bodies", {}).items() if own.get("rows")]


def body_of(id_, own):
    """A keyboard/1 bodies[] entry from layout.json bodies.<id>: its role, and its shell (own "shell",
    with "heightMm" and "colour" given beside it taken in)."""
    shell = {**own.get("shell", {}), **{k: own[k] for k in ("heightMm", "colour") if k in own}}
    return {"id": id_, "role": own.get("role", id_ if id_ in ("left", "right", "main") else "other"), **({"shell": shell} if shell else {})}


def complete(kb, case, layout, fit):
    """Write what the builder needs into the description itself (keyboard/1 fields), so the
    description alone rebuilds the model (the one builder, building/): the case's border round
    the key grid and how deep the keys sit, the legend colour, every cap's legend arrangement and
    wear as read off the photo, and the approximated cap shape where no sourced one exists."""
    own = layout.get("describe", {}).get("bezelMm")
    split = bool(keyed_bodies(layout))                      # a split board's case is its bodies' outlines: no border round the keys
    kb["case"]["bezelMm"] = own or ({"left": 0.0, "top": 0.0, "right": 0.0, "bottom": 0.0} if split else bezel_of(kb, case["extentU"], PITCH))
    kb["case"]["keySinkMm"] = case["keySinkMm"]
    kb["case"]["cornerRadiusMm"] = case["cornerRadiusMm"]
    kb["case"]["heightMm"] = {"front": case["frontHeightMm"], "back": case["backHeightMm"]}
    if own and not split:                                   # a border read by eye: the case is the key grid plus it, not the corners'
        left, back, right, front = to_ref(kb)["case"]["extentU"]
        kb["case"]["footprintMm"] = {"width": round((right - left) * PITCH, 1), "depth": round((front - back) * PITCH, 1)}
    kb["keycaps"]["colourway"]["alpha"]["legend"] = layout.get("legendColour", "#e6e6e6")
    if layout.get("profile"):
        kb["keycaps"]["profileGeometry"] = APPROXIMATE[layout["profile"]]
    for key, k in zip(kb["keys"], fit["keys"]):              # a legend in another colour than the board's (layout.json legendColours)
        if k["label"] in layout.get("legendColours", {}):
            key["colour"] = {**key.get("colour", {}), "legend": layout["legendColours"][k["label"]]}
    worn = layout.get("worn", {})
    for key, k in zip(kb["keys"], fit["keys"]):
        style = layout.get("legends", {}).get(k["label"], {}).get("style", "center")
        if style != "center" or k["label"] in worn:
            key["legend"] = {**key.get("legend", {}), **({"layout": style} if style != "center" else {}),
                             **({"worn": worn[k["label"]]} if k["label"] in worn else {})}
    prov = kb.setdefault("provenance", {})
    # What is physically there, read off the photo (layout.json "states": label -> keyboard/1 state):
    # a pulled cap shows its switch, so the key carries no cap fields.
    for i, (key, k) in enumerate(zip(kb["keys"], fit["keys"])):
        state = layout.get("states", {}).get(k["label"])
        if state:
            key["state"] = state
            if state in ("cap-missing", "switch-missing", "empty"):        # keyboard/1: no cap fields
                for field in ("capSwap", "legend", "colour", "profile", "profileRow", "capHeightMm", "homing",
                              "material", "construction", "geometryRef", "display"):
                    key.pop(field, None)
            if state in ("switch-missing", "empty"):
                key.pop("switch", None)
            prov[f"/keys/{i}/state"] = {"source": "seen", "by": "claude", "note": "Read off the photo by eye (layout.json states)."}
    seen = layout.get("describe", {}).get("colours")
    if seen:                                                 # colours read by eye, where the sampled ones are off
        alpha = kb["keycaps"]["colourway"]["alpha"]
        accents = seen.get("accents", {})
        for key in kb["keys"]:
            cap = key.get("colour", {}).get("cap")
            if cap in accents:
                key["colour"]["cap"] = accents[cap]
        for i, (key, k) in enumerate(zip(kb["keys"], fit["keys"])):   # a cap's own colour read by eye (colours.keys, by label)
            if k["label"] in seen.get("keys", {}) and key.get("state", "complete") not in ("cap-missing", "switch-missing", "empty"):
                key["colour"] = {**key.get("colour", {}), "cap": seen["keys"][k["label"]]}
                prov[f"/keys/{i}/colour/cap"] = {"source": "seen", "by": "claude", "note": "Read by eye (layout.json describe.colours.keys)."}
        kb["case"]["colour"] = seen.get("case", kb["case"]["colour"])
        alpha["cap"] = seen.get("cap", alpha["cap"])
        alpha["legend"] = seen.get("legend", alpha["legend"])
        note = ("Read by eye against the photo (layout.json describe.colours): the photo's pixels mix in highlights "
                "and the room's light, which pull dark plastic lighter, light plastic darker and saturated colours greyer.")
        for path in ("/case/colour", "/keycaps/colourway"):
            prov[path] = {"source": "seen", "by": "claude", "note": note}
    prov["/case/bezelMm"] = ({"source": "seen", "by": "claude", "note": "Read off the photo by eye against the key pitch (layout.json describe.bezelMm): the corners' fit is unreliable from this angle."}
                             if own else {"source": "inferred", "by": "claude", "note": "Not used: each body's case is its own outline (bodies[].shell.outlineMm)."}
                             if split else {"source": "measured", "by": "claude", "note": "The case's outline (gold mask corners) round the fitted key grid."})
    if own and not split:
        prov.setdefault("/case/footprintMm", {"source": "inferred", "by": "claude", "note": "The fitted key grid plus the border read by eye (layout.json describe.bezelMm)."})
    prov.setdefault("/case/keySinkMm", {"source": "inferred", "by": "claude", "note": "Read off the photo by eye (layout.json describe.keySinkMm)."})


def key_height(layout):
    """How far a key's top stands above its base: the builder's shape for this board (chiclet caps
    stand 2 mm proud, OEM caps about 9 mm)."""
    shape = APPROXIMATE.get(layout.get("profile"))
    return next(iter(shape["rows"].values()))["heightMm"] if shape else 9.0


def fit_camera_to_keys(fit, case, size, key_h=9.0, corners_px=None):
    """The camera from each key's top centre (where the key fit puts it in the photo) and the
    case's outline corners, in the frame the builder uses (x from the case's left, y from its front).
    corners_px: the case top's corners read by eye (answers/<id>.json), for a key fit by anchors."""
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
    if corners_px is not None or (not case.get("silhouetteFitted") and not fit.get("photoToStraight")):  # the outline's corners, unless the silhouette or anchors place the case
        for (cu, cv), (px, py) in zip([[left, back], [right, back], [right, front], [left, front]], fit["corners"] if corners_px is None else corners_px):
            x, y = (cu - left) * PITCH, (front - cv) * PITCH
            world.append([x, y, plane(y)])
            pix.append([px, py])
    return fit_camera(np.array(world), np.array(pix), size, (right - left) * PITCH)


def body_pivot(keys):
    """Where the builder turns a body (from-description.js bodyPlaces): the middle of its keys'
    bounds in the layout frame (u), turned keys by their corners."""
    pts = np.vstack([c for k in keys for c in corners_of(k)])
    return (pts.min(0) + pts.max(0)) / 2


def place_bodies(kb, layout, fit):
    """A split board's bodies placed (keyboard/1 bodies[].placement): the reference body stays where
    the layout draws it; each other body's key centres (from its own fit) go back onto the key plane
    through the homography from u to the photo, and a rigid fit (Procrustes) of its layout onto them
    gives its turn and shift. The homography starts from the reference body's keys and is fitted
    again to every key once the others are placed, six rounds. Returns each body's fit residual (mm)."""
    to_photo = key_photo(fit)
    keys = fit["keys"]
    mid = lambda k: [[k["x"] + k["w"] / 2, k["y"] + k["h"] / 2]]
    centres = np.array([turn(mid(k), k.get("r", 0), k.get("rx", 0), k.get("ry", 0))[0] for k in keys])
    px = np.array([to_photo(k, mid(k))[0] for k in keys])
    of = np.array([k["body"] for k in keys])
    ids = [b for b in layout["bodies"] if b in fit["bodies"]]   # a body without keys (a palm rest) is placed by its outline alone
    first = layout.get("referenceBody", ids[0])
    moves = {b: (np.eye(2), np.zeros(2)) for b in ids}
    H = homography(centres[of == first], px[of == first])     # u -> photo
    for _ in range(6):
        Hinv = np.linalg.inv(H)
        for b in ids:
            if b == first:
                continue
            src, dst = centres[of == b], apply_h(Hinv, px[of == b])
            a, c = src - src.mean(0), dst - dst.mean(0)
            th = math.atan2((a[:, 0] * c[:, 1] - a[:, 1] * c[:, 0]).sum(), (a * c).sum())
            R = np.array([[math.cos(th), -math.sin(th)], [math.sin(th), math.cos(th)]])
            moves[b] = (R, dst.mean(0) - R @ src.mean(0))
        placed = np.array([moves[b][0] @ u + moves[b][1] for u, b in zip(centres, of)])
        H = homography(placed, px)
    Hinv = np.linalg.inv(H)
    residual = {}
    for body in kb["bodies"]:
        b = body["id"]
        if b not in moves:
            continue
        R, t = moves[b]
        if b != first:                                       # turned round the pivot, then shifted
            p = body_pivot([k for k in kb["keys"] if k.get("body") == b])
            d = t - p + R @ p
            body["placement"] = {"dxMm": round(float(d[0] * PITCH), 2), "dyMm": round(float(d[1] * PITCH), 2),
                                 "yawDeg": round(math.degrees(math.atan2(R[1, 0], R[0, 0])), 2)}
        on_plane = apply_h(Hinv, px[of == b])
        residual[b] = round(float(np.sqrt((((centres[of == b] @ R.T + t) - on_plane) ** 2).sum(1).mean()) * PITCH), 2)
    return residual


def unplace(body, keys, extent, pts):
    """Points (x, y mm, the builder's frame: x from the case's left, y from its front) on a moved body
    -> its own frame (the layout frame in mm, y toward the typist): the body's move undone."""
    left, back, right, front = extent
    p = body_pivot(keys) if keys else (left, front)          # a body without keys is not moved: its pivot does not matter
    cx, cy = (p[0] - left) * PITCH, (front - p[1]) * PITCH
    pl = body.get("placement") or {}
    a = math.radians(pl.get("yawDeg", 0.0))                  # the builder turns by -yaw in its frame (y back): undo it
    out = []
    for x, y in pts:
        x, y = x - pl.get("dxMm", 0.0) - cx, y + pl.get("dyMm", 0.0) - cy
        x, y = cx + x * math.cos(a) - y * math.sin(a), cy + x * math.sin(a) + y * math.cos(a)
        out.append([left * PITCH + x, front * PITCH - y])
    return out


def fit_camera_to_bodies(kb, fit, size, focal=None):
    """A split board's camera: every key's top centre where the builder places it (its body moved
    where it lies; the top the highest point of its cap) against its centre in the photo (its body's
    fit). focal (px, describe.focalPx): held, for a photo from straight above, where all the key
    tops lie on one plane and the free fit cannot part focal from distance."""
    b = BUILDER.build(kb, mesh=True, parts=True)
    tri = b.points.reshape(-1, 3, 3)
    caps = (b.key_ids >= 0) & (np.array(b.mats) == "keys")
    top = {}
    for i, z in zip(b.key_ids[caps], tri[caps][:, :, 2].max(1)):
        top[i] = max(top.get(i, -1e9), z)
    to_photo = key_photo(fit)
    world, pix = [], []
    for k in b.parts["keys"]:
        i = k["index"]
        f = fit["keys"][i]
        world.append([k["pivotMm"][0], k["pivotMm"][1], top[i]])
        pix.append(to_photo(f, [[f["x"] + f["w"] / 2, f["y"] + f["h"] / 2]])[0])
    return fit_camera(np.array(world), np.array(pix), size, b.parts["case"]["widthMm"], focal)


def outline_bodies(kb, layout, fit, size):
    """A split board's bodies outlined and its camera fitted: the camera to the placed keys, each
    body's outline (layout.json bodies.<id>.outlinePx, corners on the case's top face read by eye) put
    on the case top through it and into the body's own frame (bodies[].shell.outlineMm, clockwise
    seen from above), then the camera again (the outlines move the builder's frame)."""
    focal = layout.get("describe", {}).get("focalPx")
    cam, rms = fit_camera_to_bodies(kb, fit, size, focal)
    case = to_ref(kb)["case"]
    left, back, right, front = case["extentU"]
    D = (front - back) * PITCH
    plane = lambda y: case["frontHeightMm"] + (case["backHeightMm"] - case["frontHeightMm"]) * y / D
    for body in kb["bodies"]:
        corners = layout["bodies"][body["id"]].get("outlinePx")
        if corners:
            outline_body(body, corners, [k for k in kb["keys"] if k.get("body", "main") == body["id"]], cam, case, plane)
    left, back, right, front = to_ref(kb)["case"]["extentU"]
    kb["case"]["footprintMm"] = {"width": round((right - left) * PITCH, 1), "depth": round((front - back) * PITCH, 1)}
    return fit_camera_to_bodies(kb, fit, size, focal)


def outline_body(body, corners, keys, cam, case, plane):
    """A body's outline (corners read by eye in the photo) into its shell (keyboard/1 outlineMm, its own
    frame, clockwise seen from above): each corner's ray met with the case top (plane(y), the builder's
    frame) or, for a body without keys and with its own heights, with its own top (front height to
    back, across its own depth, as the builder draws it); then its move undone (unplace)."""
    world = [ray_to_plane(cam, u, v, plane) for u, v in corners]
    h = body.get("shell", {}).get("heightMm")
    if not keys and h:                                       # a palm rest, a raised back: corners on its own top
        fh, bh = h.get("front", h.get("back")), h.get("back", h.get("front"))
        world = [ray_to_plane(cam, u, v, lambda y: (fh + bh) / 2) for u, v in corners]
        y0, y1 = min(p[1] for p in world), max(p[1] for p in world)
        own = lambda y: fh + (bh - fh) * (y - y0) / max(y1 - y0, 1e-6)
        world = [ray_to_plane(cam, u, v, own) for u, v in corners]
    ring = unplace(body, keys, case["extentU"], world)
    area = sum(a[0] * b[1] - b[0] * a[1] for a, b in zip(ring, ring[1:] + ring[:1]))
    ring = ring if area > 0 else ring[::-1]                 # clockwise seen from above (y toward the typist)
    xs, ys = [p[0] for p in ring], [p[1] for p in ring]
    body["shell"] = {**body.get("shell", {}), "outline": "polygon", "outlineMm": [[round(x, 2), round(y, 2)] for x, y in ring],
                     "footprintMm": {"width": round(max(xs) - min(xs), 1), "depth": round(max(ys) - min(ys), 1)}}


def add_keyless(kb, layout, cam, case):
    """One keyed case with keyless bodies beside it (layout.json bodies without rows: a raised back
    section, palm rests): the keyed case stays as fitted (its silhouette fit, caseSizeMm and camera
    do not see them); each keyless body's outlinePx is put on its own top through the final camera
    and the bodies go into the description for the final build. The builder draws the keyed case
    as without bodies[] (from-description.js bodyPlaces: solo) and the keyless ones where they lie."""
    D = (case["extentU"][3] - case["extentU"][1]) * PITCH
    plane = lambda y: case["frontHeightMm"] + (case["backHeightMm"] - case["frontHeightMm"]) * y / D
    kb["bodies"] = [{"id": "main", "role": "main"}]
    for b, own in layout["bodies"].items():
        body = body_of(b, own)
        if own.get("outlinePx"):
            outline_body(body, own["outlinePx"], [], cam, case, plane)
        kb["bodies"].append(body)
    kb.setdefault("provenance", {}).setdefault("/bodies", {   # the layout's own note, when it gives one
        "source": "measured", "by": "claude",
        "note": "The keyless bodies' outlines: corners read by eye on each one's top face (layout.json bodies.<id>.outlinePx), put on it through the fitted camera at its own heights (bodies[].shell.heightMm)."})


def place_quad(quad_px, cam, plane):
    """A turned decal (layout.json describe.decals[].photoQuadPx: its corners in the photo, top left,
    top right, bottom right, bottom left, read by eye) on the case top: its middle, size and turn
    (keyboard/1 case.decals atMm, sizeMm, rotationDeg: counter-clockwise seen from above)."""
    p = np.array([ray_to_plane(cam, u, v, plane) for u, v in quad_px])
    across = ((p[1] - p[0]) + (p[2] - p[3])) / 2
    down = ((p[0] - p[3]) + (p[1] - p[2])) / 2
    return {"atMm": [round(float(v), 2) for v in p.mean(0)], "sizeMm": [round(float(np.linalg.norm(across)), 2), round(float(np.linalg.norm(down)), 2)],
            "rotationDeg": round(math.degrees(math.atan2(across[1], across[0])), 2)}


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


def refine_case(case, fit, size, gold, shrink=4, key_h=9.0, heights=True, size_mm=None, centred=False, corners_px=None, hidden=None):
    """For a photo from well off vertical, where the case's front face and thickness show: the
    case's extent (each side, in u) and its front and back heights chosen so its silhouette
    matches the gold mask (IoU, at 1/shrink size). For every candidate case the camera is fitted
    to the keys again (their height rides on the case), so case and camera are found together.
    With size_mm (the case's sourced width and depth), the case keeps that size, centred on its
    first extent, and only its place (within 1 u) and heights are fitted: from a steep view the
    silhouette alone trades the case's size against its heights. centred: and its place too (centred
    on its first extent, the key grid's middle), so only the heights are fitted."""
    from scipy import optimize
    left0, back0, right0, front0 = case["extentU"]
    if size_mm:
        wu, du = size_mm[0] / PITCH, size_mm[1] / PITCH
        cx, cy = (left0 + right0) / 2, (back0 + front0) / 2
        left0, right0, back0, front0 = cx - wu / 2, cx + wu / 2, cy - du / 2, cy + du / 2
    W, H = size[0] // shrink, size[1] // shrink
    mask = np.asarray(Image.fromarray(gold.astype(np.uint8) * 255).resize((W, H))) > 127
    keep = ~(np.asarray(Image.fromarray(hidden.astype(np.uint8) * 255).resize((W, H))) > 127) if hidden is not None else True

    def candidate(p):
        dl, db, dr, df, fh, bh = p
        if size_mm:                                          # one shift across, one front to back
            dr, df = dl, db
        if centred:                                          # True: in both directions; "x": across only
            dl = dr = 0.0
            if centred is True:
                db = df = 0.0
        if not heights:
            fh, bh = case["frontHeightMm"], case["backHeightMm"]
        elif heights == "front":                             # the back's height is sourced: only the front's fitted
            bh = case["backHeightMm"]
        return {**case, "extentU": [left0 + dl, back0 + db, right0 + dr, front0 + df],
                "frontHeightMm": fh, "backHeightMm": bh, "silhouetteFitted": True}

    fitted = [4, 5] if heights is True else [4] if heights == "front" else []   # a sourced height is not bounded

    def loss(p):
        if any(not 4 <= p[i] <= 60 for i in fitted) or max(abs(v) for v in p[:4]) > 1.0:
            return 1.0
        c = candidate(p)
        cam, _ = fit_camera_to_keys(fit, c, size, key_h, corners_px)
        small = Camera(cam.f / shrink, cam.rotvec, cam.t, cam.k1, (W, H))
        small.R = cam.R
        pts, tris = case_mesh(c)
        _, tid = rasterize(pts, tris, small)
        sil = tid >= 0
        return 1 - (sil & mask & keep).sum() / max(((sil | mask) & keep).sum(), 1)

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


def hidden_of(id_, shape):
    """Where something else hides the board in the photo (gold.json "ignore" boxes, shares of width and
    height, cut from the mask by make-masks.py): left out of the score on both sides."""
    entry = next((e for s in ("keyboards", "wide", "private") for e in json.loads((GOLD / "gold.json").read_text()).get(s, []) if e["id"] == id_), {})
    hidden = np.zeros(shape, bool)
    h, w = shape
    for x0, y0, x1, y1 in entry.get("ignore", []):
        hidden[int(y0 * h):int(y1 * h), int(x0 * w):int(x1 * w)] = True
    return hidden


def make(id_):
    out = HERE / "boards" / id_
    layout = json.loads((out / "layout.json").read_text())
    fit = json.loads((out / "keys.json").read_text())
    global PITCH
    PITCH = layout.get("describe", {}).get("pitchMm", 19.05)
    private = private_board(id_, out)                        # no open licence: none of its pixels go into the model
    if private and any("photoBoxPx" in d or "photoQuadPx" in d for d in layout.get("describe", {}).get("decals") or []):
        sys.exit(f"{id_}: a private photo's decals would carry its pixels into model.glb; leave them out and note them")
    photo = Image.open(gold_file("photos", f"{id_}.jpg")).convert("RGB")
    mask = Image.open(gold_file("masks", f"{id_}.png")).convert("L")
    kb, case = describe(id_, layout, fit, photo, mask)
    complete(kb, case, layout, fit)
    split = bool(keyed_bodies(layout))
    if split:                                                # a split board: each body placed where it lies
        residual = place_bodies(kb, layout, fit)
        print(id_, "bodies placed, rigid fit residual (mm):", residual)
        kb.setdefault("provenance", {}).setdefault("/bodies", {   # the layout's own note, when it gives one
            "source": "measured", "by": "claude",
            "note": f"Each body's keys fitted on their own (measuring/keys.py); placements from a rigid fit of each body's layout onto its keys on the key plane (the reference body, {layout.get('referenceBody', next(iter(layout['bodies'])))}, where the layout draws it; rms {residual} mm). Outlines: corners read by eye on the case's top face, put on it through the fitted camera."})
    ref = to_ref(kb)                                         # the builder's input, from the description alone
    case = ref["case"]

    # the camera from the keys; for a photo from well off vertical, the case's extent and heights
    # from the silhouette, then the camera again with that case (twice)
    key_h = key_height(layout)
    corners_px = None
    if layout.get("describe", {}).get("cornersInCamera"):
        ans = json.loads((GOLD / "answers" / f"{id_}.json").read_text())
        corners_px = (np.array(ans["corners"], float) * photo.size).tolist()
    if split:                                                # the camera to the placed keys, the outlines through it
        cam, rms = outline_bodies(kb, layout, fit, photo.size)
        ref = to_ref(kb)
        case = ref["case"]
    else:
        cam, rms = fit_camera_to_keys(fit, case, photo.size, key_h, corners_px)
    gold_mask = np.asarray(mask) > 127
    hidden = hidden_of(id_, gold_mask.shape)
    tilt = math.degrees(math.acos(min(1.0, abs(cam.R[2] @ np.array([0, 0, -1.0])))))
    if tilt > 20 and not layout.get("describe", {}).get("keepCase") and not split:
        fit_heights = layout.get("describe", {}).get("fitHeights", True)
        size_mm = layout.get("describe", {}).get("caseSizeMm")
        case, _ = refine_case(case, fit, photo.size, gold_mask, key_h=key_h, heights=fit_heights, size_mm=size_mm,
                              centred=layout.get("describe", {}).get("caseCentred", False), corners_px=corners_px, hidden=hidden)
        prov = kb.setdefault("provenance", {})
        if size_mm:
            prov["/case/footprintMm"] = {"source": "spec", "by": "claude",
                                         "note": f"The case kept at its sourced size ({size_mm[0]} x {size_mm[1]} mm, layout.json describe.caseSizeMm, from catalog/boards.json)"
                                                 + ("; centred on the key grid (assumed), only its heights fitted to the silhouette." if layout.get("describe", {}).get("caseCentred") else "; only its place over the keys fitted to the silhouette.")}
        if fit_heights == "front":
            prov["/case/heightMm"] = {**prov.get("/case/heightMm", {}), "source": "measured", "confidence": 0.5, "by": "claude",
                                      "note": prov.get("/case/heightMm", {}).get("note", "") + f" The front's height fitted to the gold silhouette through the camera (seen from {tilt:.0f} degrees off vertical)."}
        elif fit_heights:
            prov["/case/heightMm"] = {"source": "measured", "confidence": 0.6, "by": "claude",
                                      "note": f"Fitted to the gold silhouette through the camera (seen from {tilt:.0f} degrees off vertical)."}
        kb["case"]["heightMm"] = {"front": case["frontHeightMm"], "back": case["backHeightMm"]}
        kb["case"]["bezelMm"] = bezel_of(kb, case["extentU"], PITCH)
        left, back, right, front = case["extentU"]
        kb["case"]["footprintMm"] = {"width": round((right - left) * PITCH, 1), "depth": round((front - back) * PITCH, 1)}
        ref = to_ref(kb)
        case = ref["case"]
        cam, rms = fit_camera_to_keys(fit, case, photo.size, key_h, corners_px)
    if layout.get("bodies") and not split:                   # one keyed case and keyless bodies beside it
        add_keyless(kb, layout, cam, case)
    # What is printed on the case (layout.json describe.decals: boxes in the photo, read by eye):
    # placed on the case top through the camera and recorded in the description; then the final
    # build, which takes their pixels from the photo.
    boxes = layout.get("describe", {}).get("decals") or []
    if boxes:
        depth = (case["extentU"][3] - case["extentU"][1]) * PITCH
        top = lambda y: case["frontHeightMm"] + (case["backHeightMm"] - case["frontHeightMm"]) * y / depth
        kb["case"]["decals"] = [{**{k: v for k, v in d.items() if k not in ("photoBoxPx", "photoQuadPx")},
                                 **(place_on_case(d["photoBoxPx"], cam, top) if "photoBoxPx" in d else place_quad(d["photoQuadPx"], cam, top))} for d in boxes]
        kb.setdefault("provenance", {})["/case/decals"] = {"source": "seen", "by": "claude",
                                                             "note": "Boxed in the photo by eye; placed on the case top through the fitted camera."}
    ref = to_ref(kb)                                          # the camera as recorded, so a rebuild matches byte for byte
    case = ref["case"]
    glb, points, tris, mats, uvs, atlas, plain = build(kb, photo=None if private else photo, camera=cam.as_json())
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
    iou = float((sil & gold & ~hidden).sum() / max(((sil | gold) & ~hidden).sum(), 1))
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
    diff[hidden] = (205, 205, 215)                          # not scored: something else hides the board there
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
