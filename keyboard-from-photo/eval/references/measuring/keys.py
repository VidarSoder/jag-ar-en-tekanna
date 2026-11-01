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
key two rows tall, "label:iso" an ISO Enter: 1.5 u here and 1.25 u right-aligned on the next row, "label:L1/0.75" the
same with other widths),
a block's [x, y] is its first guess in u, and guess places u (0, 0) in the straightened photo.
Optional: "fitAxes": {block: "x"} fits a block along one axis only ("" not at all: the reading's place stands) (where the photo leaves the other
in no doubt but the seams mislead, e.g. an F-row group over a bright plate), and "seams": "any"
(see seam_map). "anchors": [{"u": [x, y], "px": [X, Y]}, ...] (four or more key centres marked by eye) define the keys'
plane directly, for a photo too steep for the outline ("anchorOffsetU": [dx, dy] when the marked points
sit that far from the caps' centres, e.g. legends printed in front of the middle; "hold": true keeps
the anchors' placement without the seam search, where blur or glow mislead it). "boardU": [w, h] straightens to the board's own proportions (its outline in u, roughly) instead of
the outline's side lengths, for a photo so steep that its far end is much shortened. "cornerRotate":
n takes the outline's corners n steps on (a board turned in the photo,
whose back is not at the top). "guess" may carry a fourth value, the vertical scale to start from, and
"yScaleRange" how far it may move from 1 (default 0.12; a photo from 35 degrees up foreshortens
the depth that straightening by the outline cannot know). "perspective": true adds two projective
terms after the first fit, for an angled photo whose near end is drawn larger (the outline's
corners hold the case's front face, off the keys' plane, so the straightening leaves some).

A block may carry a third value, a turn in degrees ("blocks": {name: [x, y, r]}): its keys are
turned r degrees clockwise (KLE's r) round the block's corner (its x, y after the fit), for keys set
at an angle (a split board's fanned thumb keys); the turn is read by eye, the block's place fitted.

A split board is fitted one body at a time: "bodies": {id: {...}} holds per body what a whole
layout holds (its own rows, blocks, guess, anchors, boardU, hold, ...; anything left out comes from
the top level). Each body's keys are in the one layout frame (u) the description uses, so each
body's blocks sit where the layout draws that body; the bodies' places in the photo come from each
body's own fit (make-reference.py turns them into bodies[].placement). keys.json then has the
combined "keys" (each with its "body") and per body its fit under "bodies". A body without
"rows" (a palm rest, a raised back section) is not fitted here and is not in keys.json:
make-reference.py places it by its outline alone. When no body has rows, the top-level layout is
fitted as on a board without bodies (one keyed case, its keyless bodies beside it).

Writes <out>/keys.json (every key in u, the fit, residuals) and <out>/keys.jpg (the fitted keys
drawn back on the photo, for checking by eye). A private gold photo (eval/gold/README.md) is read from
eval/gold/private/, and the pictures that show it are kept out of git (private_board below).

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
from corners import corners as fit_corners, gold_file  # noqa: E402

PICTURES_OF_THE_PHOTO = ("keys.jpg", "overlay.jpg", "compare.jpg")


def private_board(id_, out):
    """True for a private gold photo (gold.json `private`: no open licence). Its board folder gets a
    .gitignore for the pictures that show the photo, so they stay on this machine."""
    private = any(e["id"] == id_ for e in json.loads((GOLD / "gold.json").read_text()).get("private", []))
    if private:
        (out / ".gitignore").write_text("# a private gold photo (eval/gold/README.md): the pictures that show it stay local\n"
                                        + "".join(f"{n}\n" for n in PICTURES_OF_THE_PHOTO))
    return private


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
            elif size.startswith("L"):                      # "L1/0.75": an ISO-like Enter, top w, lower w2 right-aligned
                w, w2 = map(float, size[1:].split("/"))
                key.update(w=w, x2=w - w2, y2=1.0, w2=w2, h2=1.0)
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


def turn(pts, r, rx, ry):
    """Points (u) turned r degrees clockwise on the layout (y down) round (rx, ry), as KLE turns a key."""
    pts = np.asarray(pts, float)
    if not r:
        return pts
    a = np.radians(r)
    c, s = np.cos(a), np.sin(a)
    return np.c_[rx + (pts[:, 0] - rx) * c - (pts[:, 1] - ry) * s, ry + (pts[:, 0] - rx) * s + (pts[:, 1] - ry) * c]


def corners_of(key):
    """Each of a key's rectangles as its four corners (u), turned as the key is (r, rx, ry)."""
    return [turn([[x, y], [x + w, y], [x + w, y + h], [x, y + h]], key.get("r", 0), key.get("rx", 0), key.get("ry", 0))
            for (x, y, w, h) in rects(key)]


def seam_map(rect_img, seams="dark"):
    """A difference of Gaussians: key tops high, the seams between keys low. seams "dark" (the
    default): gaps darker than the caps, as on most boards. "any": dark keys floating over a light
    plate show light gaps, so the seam is wherever the local contrast is strong, either way
    (-|DoG|: smooth tops near 0, seams of either polarity strongly negative)."""
    g = np.asarray(rect_img.convert("L"), float)
    d = ndimage.gaussian_filter(g, 1.5) - ndimage.gaussian_filter(g, 10)
    return -np.abs(d) if seams == "any" else d


def to_straight(uv, g):
    """Key units -> straightened pixels for a placement g = [s, angle, tx, ty, ry, p1, p2]:
    scale and angle (with the vertical scale ry), then, when g has them, two projective terms
    (p1 across, p2 down: the near end of an angled board is drawn larger), then the shift."""
    uv = np.asarray(uv, float)
    q = uv @ Fit.matrix(g).T
    if len(g) > 6:
        w = 1 + g[5] * uv[:, 0] / 20 + g[6] * uv[:, 1] / 6
        q = q / w[:, None]
    return q + [g[2], g[3]]


class Fit:
    """The score of a placement, with every key's sample points made once: points on a grid
    inside each key's top (inset from its slot) and on a ring just outside the slot. A key scores
    the mean seam map inside minus the mean on its ring (key tops light, seams dark), and a
    placement the mean over its keys, so higher is better."""

    def __init__(self, keys, blocks, G, inset=0.18, ring=0.06, n=8, axes=None, y_range=0.12, perspective=False):
        self.G, self.names = G, list(blocks)
        self.perspective = perspective
        self.y_range = y_range
        self.axes = axes or {}                              # block -> "x" or "y": fit only that axis
        self.base = np.array([list(blocks[b]) + [0.0] * (3 - len(blocks[b])) for b in self.names], float)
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
        self.turns = np.radians([blocks[b][2] if len(blocks[b]) > 2 else 0.0 for b in self.names])   # a turned block's keys
        self.base = self.base[:, :2]

    @staticmethod
    def matrix(g):
        """u -> straightened pixels: scale s (px per u across), a vertical scale ry relative to it
        (the outline holds the case's front face too, which is off the keys' plane, so the
        straightening can squash rows a little), then the angle."""
        s, th, ry = g[0], g[1], (g[4] if len(g) > 4 else 1.0)
        c, sn = np.cos(th), np.sin(th)
        return np.array([[c, -sn], [sn, c]]) @ np.diag([s, s * ry])

    def per_key(self, g, offs, only=None):
        o = self.base + offs
        def values(pts, kid):
            if only is not None:
                sel = np.isin(self.kblock[kid], only)
                pts, kid = pts[sel], kid[sel]
            if self.turns.any():                            # turned blocks: their keys round the block's corner
                a = self.turns[self.kblock[kid]]
                c, sn = np.cos(a), np.sin(a)
                pts = np.c_[c * pts[:, 0] - sn * pts[:, 1], sn * pts[:, 0] + c * pts[:, 1]]
            q = to_straight(pts + o[self.kblock[kid]], g)
            v = ndimage.map_coordinates(self.G, [q[:, 1], q[:, 0]], order=1, mode="nearest")
            return np.bincount(kid, v, self.nk) / np.maximum(np.bincount(kid, minlength=self.nk), 1), np.bincount(kid, minlength=self.nk) > 0
        a, used = values(self.pin, self.kin)
        b, _ = values(self.pring, self.kring)
        return (a - b), used

    def score(self, g, offs, only=None):
        if len(g) > 4 and abs(g[4] - 1) > self.y_range:     # the vertical scale stays within its range
            return -1e9
        v, used = self.per_key(g, offs, only)
        return v[used].mean()

    def placement(self, g):
        return self.matrix(g), np.array([g[2], g[3]])

    def solve(self, guess):
        """The whole layout's scale, angle and shift from many starts (the score has a local best
        at every key pitch), then each block on its own on a grid within 0.4 u, twice over."""
        offs = np.zeros_like(self.base)
        best = None
        for ds in (0.96, 0.98, 1.0, 1.02, 1.04):
            for dx in (-0.4, -0.2, 0, 0.2, 0.4):
                for dy in (-0.4, -0.2, 0, 0.2, 0.4):
                    g0 = [guess[0] * ds, 0.0, guess[1] + dx * guess[0], guess[2] + dy * guess[0], guess[3] if len(guess) > 3 else 1.0]
                    r = optimize.minimize(lambda g: -self.score(g, offs), g0, method="Nelder-Mead",
                                          options={"xatol": 1e-3, "fatol": 1e-5, "maxiter": 300})
                    if best is None or r.fun < best.fun:
                        best = r
        g = best.x
        steps = np.arange(-0.4, 0.4001, 0.02)
        for _ in range(2):
            for b in range(len(self.names)):
                scores = []
                axis = self.axes.get(self.names[b], "xy")
                for dx in (steps if "x" in axis else [0.0]):
                    for dy in (steps if "y" in axis else [0.0]):
                        trial = offs.copy(); trial[b] = [dx, dy]
                        scores.append((self.score(g, trial, only=[b]), dx, dy))
                _, dx, dy = max(scores)
                offs[b] = [dx, dy]
            g = optimize.minimize(lambda q: -self.score(q, offs), g, method="Nelder-Mead",
                                  options={"xatol": 1e-4, "fatol": 1e-6, "maxiter": 600}).x
        if self.perspective:                                 # then the two projective terms, and the blocks again
            g = np.r_[g, 0.0, 0.0]
            for _ in range(2):
                g = optimize.minimize(lambda q: -self.score(q, offs), g, method="Nelder-Mead",
                                      options={"xatol": 1e-4, "fatol": 1e-6, "maxiter": 2000}).x
                for b in range(len(self.names)):
                    axis = self.axes.get(self.names[b], "xy")
                    scores = []
                    for dx in (np.arange(-0.2, 0.2001, 0.02) + offs[b][0] if "x" in axis else [offs[b][0]]):
                        for dy in (np.arange(-0.2, 0.2001, 0.02) + offs[b][1] if "y" in axis else [offs[b][1]]):
                            if abs(dx) > 0.4 or abs(dy) > 0.4:
                                continue
                            trial = offs.copy(); trial[b] = [dx, dy]
                            scores.append((self.score(g, trial, only=[b]), dx, dy))
                    _, dx, dy = max(scores)
                    offs[b] = [dx, dy]
        return g, offs


def fit_layout(id_, layout, photo):
    """One layout (a whole board, or one body of a split board) fitted to the photo: keys.json's
    fields, and what drawing it back needs."""
    quad = np.array(layout.get("corners") or fit_corners(id_))
    quad = np.roll(quad, -layout.get("cornerRotate", 0), axis=0)    # a board turned in the photo: its back-left first
    top = (np.linalg.norm(quad[1] - quad[0]) + np.linalg.norm(quad[2] - quad[3])) / 2
    side = (np.linalg.norm(quad[3] - quad[0]) + np.linalg.norm(quad[2] - quad[1])) / 2
    Wc, Hc = int(round(top)), int(round(side))
    if layout.get("boardU"):                                         # the board's own proportions: a steep photo shortens
        Hc = int(round(Wc * layout["boardU"][1] / layout["boardU"][0]))  # its far end, so the outline's sides mislead
    rect_pts = np.array([[0, 0], [Wc, 0], [Wc, Hc], [0, Hc]], float)
    Hm = homography(quad, rect_pts)                                  # photo -> straightened
    if layout.get("anchors"):
        # Keys whose centres were marked in the photo define the keys' plane directly: straightened
        # pixels are then u at guess[0] px per u, shifted by guess[1:3] (for a photo too steep for the outline)
        a = layout["anchors"]
        off = np.array(layout.get("anchorOffsetU", [0.0, 0.0]))   # where on the cap the marked point is (a legend in front of the top's centre)
        H_u = homography(np.array([x["u"] for x in a], float) + off, np.array([x["px"] for x in a], float))   # u -> photo
        s0, ox, oy = layout["guess"][:3]
        A = np.array([[s0, 0, ox], [0, s0, oy], [0, 0, 1.0]])
        Hm = A @ np.linalg.inv(H_u)
        Hm /= Hm[2, 2]
        Wc, Hc = int(round(layout["boardU"][0] * s0 + 2 * ox)), int(round(layout["boardU"][1] * s0 + 2 * oy))
    Hinv = np.linalg.inv(Hm)
    straight = photo.transform((Wc, Hc), Image.PERSPECTIVE, tuple((Hinv / Hinv[2, 2]).ravel()[:8]), Image.BICUBIC)
    G = seam_map(straight, layout.get("seams", "dark"))
    keys = parse(layout)
    blocks = layout["blocks"]
    g = layout["guess"]                                              # [px per u, origin x, origin y] in the straightened photo
    fit = Fit(keys, blocks, G, axes=layout.get("fitAxes"), y_range=layout.get("yScaleRange", 0.12),
              perspective=layout.get("perspective", False))
    if layout.get("hold"):                                           # the anchors' placement as it stands, no seam search
        gl, boffs = np.array([g[0], 0.0, g[1], g[2], 1.0]), np.zeros_like(fit.base)
    else:
        gl, boffs = fit.solve(g)
    R, t = fit.placement(gl)
    s, th = gl[0], gl[1]
    offs = {name: fit.base[i] + boffs[i] for i, name in enumerate(fit.names)}
    placed = []
    for k in keys:
        ox, oy = offs[k["block"]]
        placed.append({**k, "x": round(k["x"] + ox, 3), "y": round(k["y"] + oy, 3), "layoutY": k["y"]})
        r = blocks[k["block"]][2] if len(blocks[k["block"]]) > 2 else 0
        if r:                                                        # a turned block: its keys turned round its corner
            placed[-1].update(r=r, rx=round(float(ox), 3), ry=round(float(oy), 3))
    per_key, _ = fit.per_key(gl, boffs)
    result = {"pxPerU": round(float(s), 3), "angleDeg": round(float(np.degrees(th)), 3),
              "yScale": round(float(gl[4]), 4),
              **({"perspective": [round(float(gl[5]), 5), round(float(gl[6]), 5)]} if len(gl) > 6 else {}),
              "shiftPx": [round(float(v), 3) for v in t],
              "blocks": {b: [round(float(v), 3) for v in offs[b]] for b in blocks},
              "photoToStraight": [[round(float(v), 9) for v in row] for row in Hm],
              "straightenedPx": [Wc, Hc], "sizeU": [round(Wc / s, 3), round(Hc / (s * gl[4]), 3)],
              "corners": [[round(float(x), 1), round(float(y), 1)] for x, y in quad],
              "score": round(float(fit.score(gl, boffs)), 3),
              "weakest": sorted(({"label": k["label"], "score": round(float(v), 2)} for k, v in zip(keys, per_key)), key=lambda e: e["score"])[:8],
              "keys": placed}
    return result, (gl, Hinv, quad, keys, offs, placed)


def draw_fit(d, drawn):
    """The fitted keys drawn back on the photo (cyan), the outline's corners (magenta) and quarter-u
    ticks under the main block's rows."""
    gl, Hinv, quad, keys, offs, placed = drawn
    for k in placed:
        for pts in corners_of(k):
            pts = to_straight(pts, gl)
            pts = apply_h(Hinv, pts)
            d.polygon([tuple(q) for q in pts], outline=(0, 255, 255))
    d.polygon([tuple(q) for q in quad], outline=(255, 0, 255))
    # quarter-u ticks under every row of the main block, whole units longer: widths read off directly
    main_x, main_y = offs.get("main", (0, 0))
    for row in sorted({k["y"] for k in keys if k["block"] == "main"}):
        for i in range(0, int(4 * 16) + 1):
            u = main_x + i / 4
            a = apply_h(Hinv, to_straight(np.array([[u, main_y + row + 1.0]]), gl))[0]
            b = apply_h(Hinv, to_straight(np.array([[u, main_y + row + (0.8 if i % 4 else 0.65)]]), gl))[0]
            d.line([tuple(a), tuple(b)], fill=(255, 255, 0) if i % 4 == 0 else (255, 140, 0), width=1)


def main():
    id_ = sys.argv[1]
    out = REFS / id_
    layout = json.loads((out / "layout.json").read_text())
    private_board(id_, out)
    photo = Image.open(gold_file("photos", f"{id_}.jpg")).convert("RGB")
    if any(own.get("rows") for own in layout.get("bodies", {}).values()):   # a split board: each body fitted on its own
        shared = {k: v for k, v in layout.items() if k not in ("bodies", "rows", "blocks", "anchors")}
        result, drawn = {"bodies": {}, "keys": []}, []
        for body, own in layout["bodies"].items():
            if not own.get("rows"):                                  # a body without keys (a palm rest): placed by its outline alone
                continue
            r, dr = fit_layout(id_, {**shared, **own}, photo)
            for k in r["keys"]:
                k["body"] = body
            result["keys"] += r["keys"]
            result["bodies"][body] = {k: v for k, v in r.items() if k != "keys"}
            drawn.append(dr)
    else:
        result, drawn = fit_layout(id_, layout, photo)
        drawn = [drawn]
    (out / "keys.json").write_text(json.dumps(result, indent=1, ensure_ascii=False) + "\n")
    draw = photo.copy()
    d = ImageDraw.Draw(draw)
    for dr in drawn:
        draw_fit(d, dr)
    draw.save(out / "keys.jpg", quality=85)
    print(json.dumps({k: v for k, v in result.items() if k != "keys"}, indent=1))


if __name__ == "__main__":
    main()
