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
from building.glb import to_glb  # noqa: E402
from building.model import build  # noqa: E402
from keys import apply_h, homography, parse  # noqa: E402
from viewing.camera import Camera, fit_camera  # noqa: E402
from viewing.render import edges, rasterize, shade  # noqa: E402

GOLD = HERE.parent / "gold"
PITCH = 19.05


def hex_of(rgb):
    return "#" + "".join(f"{int(round(max(0, min(255, c)))):02x}" for c in rgb)


class Photo:
    """u (key units of the layout) <-> photo pixels, through the key fit and the straightening."""

    def __init__(self, fit):
        q = np.array(fit["corners"])
        Wc, Hc = fit["straightenedPx"]
        self.H = homography(q, np.array([[0, 0], [Wc, 0], [Wc, Hc], [0, Hc]], float))
        self.Hinv = np.linalg.inv(self.H)
        s, th = fit["pxPerU"], math.radians(fit["angleDeg"])
        self.R = np.array([[math.cos(th), -math.sin(th)], [math.sin(th), math.cos(th)]]) * s
        self.t = np.array(fit["shiftPx"])
        self.size = (Wc, Hc)

    def to_photo(self, uv):
        return apply_h(self.Hinv, np.asarray(uv, float) @ self.R.T + self.t)

    def straight_to_u(self, p):
        return (np.asarray(p, float) - self.t) @ np.linalg.inv(self.R).T


def sample(img, pts):
    a = np.asarray(img, float)
    xy = np.clip(np.round(pts).astype(int), 0, [a.shape[1] - 1, a.shape[0] - 1])
    return a[xy[:, 1], xy[:, 0]]


ROWS = {"f": "R5", "fnav": "R5"}


def profile_row(key):
    if key["block"] in ROWS:
        return ROWS[key["block"]]
    return {1: "R1", 2: "R2", 3: "R3"}.get(int(round(key["y"])), "R4")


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
        legend = {f: spec[f] for f in ("main", "shift", "extra") if spec.get(f)}
        entry = {"x": k["x"], "y": k["y"], "w": k["w"], "h": k["h"], "profileRow": profile_row(k)}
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
        "case": {**meta.get("case", {}), "colour": hex_of(case_rgb),
                 "footprintMm": {"width": round(float(width_mm), 1), "depth": round(float(depth_mm), 1)}},
        "provenanceDefault": {"source": "measured", "by": "claude", "ref": f"eval/gold/photos/{id_}.jpg",
                              "note": "Key positions and sizes fitted to the photo (measuring/keys.py) from a layout read off it by eye; colours sampled from the photo."},
        "provenance": meta.get("provenance", {}),
        "notes": layout.get("about", ""),
    }
    kb["form"]["keyCount"] = len(keyed)
    return kb, case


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
    worn = layout.get("worn", {})
    drawing = {str(i): {"style": layout.get("legends", {}).get(k["label"], {}).get("style", "center"),
                        **({"worn": worn[k["label"]]} if k["label"] in worn else {})}
               for i, k in enumerate(fit["keys"])}
    ref = {"keyboard": kb, "pitchMm": PITCH, "case": case, "legendColour": layout.get("legendColour", "#e6e6e6"),
           "legendDrawing": drawing}
    points, tris, mats, uvs, atlas = build(ref)
    colours = {m: np.array([int(m[i:i + 2], 16) for i in (5, 7, 9)]) / 255 for m in set(mats) if m.startswith("key:")}
    colours["case"] = np.array([int(kb["case"]["colour"][i:i + 2], 16) for i in (1, 3, 5)]) / 255
    (out / "model.glb").write_bytes(to_glb(points, tris, mats, kb["case"]["colour"], kb["case"].get("finish", "matte"),
                                           uvs=uvs, atlas=atlas))

    # the camera: each key's top centre where the key fit puts it in the photo, and the case's corners
    ph = Photo(fit)
    left, back, right, front = case["extentU"]
    D = (front - back) * PITCH
    plane = lambda y: case["frontHeightMm"] + (case["backHeightMm"] - case["frontHeightMm"]) * y / D
    world, pix = [], []
    for k in fit["keys"]:
        cu, cv = k["x"] + k["w"] / 2, k["y"] + k["h"] / 2
        x, y = (cu - left) * PITCH, (front - cv) * PITCH
        world.append([x, y, plane(y) - case["keySinkMm"] + 9.0])
        pix.append(ph.to_photo([[cu, cv]])[0])
    for (cu, cv), (px, py) in zip([[left, back], [right, back], [right, front], [left, front]], fit["corners"]):
        x, y = (cu - left) * PITCH, (front - cv) * PITCH
        world.append([x, y, plane(y)])
        pix.append([px, py])
    cam, rms = fit_camera(np.array(world), np.array(pix), photo.size, (right - left) * PITCH)
    ref["camera"] = cam.as_json()
    (out / "reference.json").write_text(json.dumps(ref, indent=1, ensure_ascii=False) + "\n")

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
    for i in sys.argv[1:]:
        make(i)
