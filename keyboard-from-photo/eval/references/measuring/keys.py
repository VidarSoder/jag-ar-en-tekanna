"""Fit a keyboard's key layout to its photo.

The layout is read off the photo by a person, as blocks of key rows (layout.json, below): which
keys, how wide, in key units (u). This fits it onto the photo: the photo is straightened by the
homography from the outline's four corners (corners.py) to a rectangle, then a similarity (scale
in pixels per u, angle, shift) and each block's own offset are found so the predicted key tops
sit on the photo's key tops and the gaps between them on its dark seams (a difference of
Gaussians: seams are darker than key tops on any colour of board). The scale gives the photo's
size in u, and so the case's size in mm when the key pitch is known (19.05 mm on almost every
board).

layout.json: {"rows": [[block, y, "Esc:1 | _:1 | F1:1 | ..."]], "blocks": {name: [x, y]},
"guess": [px per u, x, y]} where a row's keys are "label:width" ("_:width" a gap, "label:1x2" a
key two rows tall, "label:iso" an ISO Enter: 1.5 u here and 1.25 u right-aligned on the next row),
a block's [x, y] is its first guess in u, and guess places u (0, 0) in the straightened photo.

Writes <out>/keys.json (every key in u, the fit, residuals) and <out>/keys.jpg (the fitted keys
drawn back on the photo, for checking by eye).

    mug-from-photo/training/.venv/bin/python keyboard-from-photo/eval/references/measuring/keys.py <id>
"""

import json
import sys
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFilter
from scipy import ndimage, optimize

HERE = Path(__file__).resolve().parent
REFS = HERE.parent / "boards"
GOLD = HERE.parents[1] / "gold"
sys.path.insert(0, str(HERE))
from corners import corners as fit_corners  # noqa: E402


def homography(src, dst):
    A = []
    for (x, y), (u, v) in zip(src, dst):
        A += [[x, y, 1, 0, 0, 0, -u * x, -u * y, -u], [0, 0, 0, x, y, 1, -v * x, -v * y, -v]]
    _, _, vt = np.linalg.svd(np.array(A, float))
    return vt[-1].reshape(3, 3) / vt[-1][-1]


def apply_h(H, pts):
    p = np.c_[pts, np.ones(len(pts))] @ H.T
    return p[:, :2] / p[:, 2:]


def parse(layout):
    """Keys as dicts with label, block, x, y, w, h (u, within the block) and an optional
    second rectangle (ISO Enter: the 1.25 u lower part, right-aligned, one row down)."""
    keys = []
    for block, row, text in layout["rows"]:
        x = 0.0
        for token in text.split("|"):
            label, _, size = token.strip().rpartition(":")
            if label == "_":
                x += float(size)
                continue
            key = {"label": label, "block": block, "x": x, "y": float(row), "w": 1.0, "h": 1.0}
            if size == "iso":
                key.update(w=1.5, x2=0.25, y2=1.0, w2=1.25, h2=1.0)
            elif "x" in size:
                key["w"], key["h"] = map(float, size.split("x"))
            else:
                key["w"] = float(size)
            x += key["w"]
            keys.append(key)
    return keys


def rects(key):
    out = [(key["x"], key["y"], key["w"], key["h"])]
    if "x2" in key:
        out.append((key["x"] + key["x2"], key["y"] + key["y2"], key["w2"], key["h2"]))
    return out


def seam_map(rect_img):
    g = np.asarray(rect_img.convert("L"), float)
    return ndimage.gaussian_filter(g, 1.5) - ndimage.gaussian_filter(g, 10)


class Fit:
    """The score of a placement, with every key's sample points made once: points on a grid
    inside each key's top (inset from its slot) and on a ring just outside the slot. A key scores
    the mean seam map inside minus the mean on its ring (key tops light, seams dark), and a
    placement the mean over its keys, so higher is better."""

    def __init__(self, keys, blocks, G, inset=0.18, ring=0.06, n=8):
        self.G, self.names = G, list(blocks)
        self.base = np.array([blocks[b] for b in self.names], float)
        pin, kin, pring, kring = [], [], [], []
        for i, k in enumerate(keys):
            for (x, y, w, h) in rects(k):
                uu, vv = np.meshgrid(np.linspace(x + inset, x + w - inset, n), np.linspace(y + inset, y + h - inset, n))
                pin.append(np.c_[uu.ravel(), vv.ravel()]); kin += [i] * uu.size
                t = np.linspace(0.1, 0.9, n)
                ring_pts = [np.c_[x + t * w, np.full(n, y - ring)], np.c_[x + t * w, np.full(n, y + h + ring)],
                            np.c_[np.full(n, x - ring), y + t * h], np.c_[np.full(n, x + w + ring), y + t * h]]
                pring += ring_pts; kring += [i] * (4 * n)
        self.pin, self.kin = np.vstack(pin), np.array(kin)
        self.pring, self.kring = np.vstack(pring), np.array(kring)
        self.kblock = np.array([self.names.index(k["block"]) for k in keys])
        self.nk = len(keys)

    def per_key(self, g, offs, only=None):
        s, th, tx, ty = g
        c, sn = np.cos(th), np.sin(th)
        R = np.array([[c, -sn], [sn, c]]) * s
        o = self.base + offs
        def values(pts, kid):
            if only is not None:
                sel = np.isin(self.kblock[kid], only)
                pts, kid = pts[sel], kid[sel]
            q = (pts + o[self.kblock[kid]]) @ R.T + [tx, ty]
            v = ndimage.map_coordinates(self.G, [q[:, 1], q[:, 0]], order=1, mode="nearest")
            return np.bincount(kid, v, self.nk) / np.maximum(np.bincount(kid, minlength=self.nk), 1), np.bincount(kid, minlength=self.nk) > 0
        a, used = values(self.pin, self.kin)
        b, _ = values(self.pring, self.kring)
        return (a - b), used

    def score(self, g, offs, only=None):
        v, used = self.per_key(g, offs, only)
        return v[used].mean()

    def placement(self, g):
        s, th, tx, ty = g
        c, sn = np.cos(th), np.sin(th)
        return np.array([[c, -sn], [sn, c]]) * s, np.array([tx, ty])

    def solve(self, guess):
        """The whole layout's scale, angle and shift from many starts (the score has a local best
        at every key pitch), then each block on its own on a grid within 0.4 u, twice over."""
        offs = np.zeros_like(self.base)
        best = None
        for ds in (0.96, 0.98, 1.0, 1.02, 1.04):
            for dx in (-0.4, -0.2, 0, 0.2, 0.4):
                for dy in (-0.4, -0.2, 0, 0.2, 0.4):
                    g0 = [guess[0] * ds, 0.0, guess[1] + dx * guess[0], guess[2] + dy * guess[0]]
                    r = optimize.minimize(lambda g: -self.score(g, offs), g0, method="Nelder-Mead",
                                          options={"xatol": 1e-3, "fatol": 1e-5, "maxiter": 300})
                    if best is None or r.fun < best.fun:
                        best = r
        g = best.x
        steps = np.arange(-0.4, 0.4001, 0.02)
        for _ in range(2):
            for b in range(len(self.names)):
                scores = []
                for dx in steps:
                    for dy in steps:
                        trial = offs.copy(); trial[b] = [dx, dy]
                        scores.append((self.score(g, trial, only=[b]), dx, dy))
                _, dx, dy = max(scores)
                offs[b] = [dx, dy]
            g = optimize.minimize(lambda q: -self.score(q, offs), g, method="Nelder-Mead",
                                  options={"xatol": 1e-4, "fatol": 1e-6, "maxiter": 600}).x
        return g, offs


def main():
    id_ = sys.argv[1]
    out = REFS / id_
    layout = json.loads((out / "layout.json").read_text())
    photo = Image.open(GOLD / "photos" / f"{id_}.jpg").convert("RGB")
    quad = np.array(layout.get("corners") or fit_corners(id_))
    top = (np.linalg.norm(quad[1] - quad[0]) + np.linalg.norm(quad[2] - quad[3])) / 2
    side = (np.linalg.norm(quad[3] - quad[0]) + np.linalg.norm(quad[2] - quad[1])) / 2
    Wc, Hc = int(round(top)), int(round(side))
    rect_pts = np.array([[0, 0], [Wc, 0], [Wc, Hc], [0, Hc]], float)
    Hm = homography(quad, rect_pts)                                  # photo -> straightened
    Hinv = np.linalg.inv(Hm)
    straight = photo.transform((Wc, Hc), Image.PERSPECTIVE, tuple((Hinv / Hinv[2, 2]).ravel()[:8]), Image.BICUBIC)
    G = seam_map(straight)
    keys = parse(layout)
    blocks = layout["blocks"]
    g = layout["guess"]                                              # [px per u, origin x, origin y] in the straightened photo
    fit = Fit(keys, blocks, G)
    gl, boffs = fit.solve(g)
    R, t = fit.placement(gl)
    s, th = gl[0], gl[1]
    offs = {name: fit.base[i] + boffs[i] for i, name in enumerate(fit.names)}
    placed = []
    for k in keys:
        ox, oy = offs[k["block"]]
        placed.append({**k, "x": round(k["x"] + ox, 3), "y": round(k["y"] + oy, 3)})
    per_key, _ = fit.per_key(gl, boffs)
    result = {"pxPerU": round(float(s), 3), "angleDeg": round(float(np.degrees(th)), 3),
              "shiftPx": [round(float(v), 3) for v in t],
              "blocks": {b: [round(float(v), 3) for v in offs[b]] for b in blocks},
              "straightenedPx": [Wc, Hc], "sizeU": [round(Wc / s, 3), round(Hc / s, 3)],
              "corners": [[round(float(x), 1), round(float(y), 1)] for x, y in quad],
              "score": round(float(fit.score(gl, boffs)), 3),
              "weakest": sorted(({"label": k["label"], "score": round(float(v), 2)} for k, v in zip(keys, per_key)), key=lambda e: e["score"])[:8],
              "keys": placed}
    (out / "keys.json").write_text(json.dumps(result, indent=1, ensure_ascii=False) + "\n")
    draw = photo.copy()
    d = ImageDraw.Draw(draw)
    for k in placed:
        for (x, y, w, h) in rects(k):
            pts = np.array([[x, y], [x + w, y], [x + w, y + h], [x, y + h]]) @ R.T + t
            pts = apply_h(Hinv, pts)
            d.polygon([tuple(q) for q in pts], outline=(0, 255, 255))
    d.polygon([tuple(q) for q in quad], outline=(255, 0, 255))
    # quarter-u ticks under every row of the main block, whole units longer: widths read off directly
    main_x, main_y = offs.get("main", (0, 0))
    for row in sorted({k["y"] for k in keys if k["block"] == "main"}):
        for i in range(0, int(4 * 16) + 1):
            u = main_x + i / 4
            a = apply_h(Hinv, np.array([[u, main_y + row + 1.0]]) @ R.T + t)[0]
            b = apply_h(Hinv, np.array([[u, main_y + row + (0.8 if i % 4 else 0.65)]]) @ R.T + t)[0]
            d.line([tuple(a), tuple(b)], fill=(255, 255, 0) if i % 4 == 0 else (255, 140, 0), width=1)
    draw.save(out / "keys.jpg", quality=85)
    print(json.dumps({k: v for k, v in result.items() if k != "keys"}, indent=1))


if __name__ == "__main__":
    main()
