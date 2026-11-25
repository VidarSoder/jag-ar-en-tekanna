"""A split board's halves placed where the fit by halves lays them (2026-11-25, SPLIT_PLACE).

The layout library draws a split board's halves side by side and straight, while a photo shows them apart and turned
(ergodox-wood: the right half 27 degrees). Pass 2's fit by halves (chain.fit_halves) already lays each half's keys on
the photo, so the keys score right, but the description built and drawn kept the library's halves: ergodox-wood's
outline on gold was 0.30 with every key found. Here each half is moved as a whole in the description (keyboard/1
bodies[], one per half, with a placement: turned yawDeg round the middle of its keys, then shifted dxMm, dyMm, as the
builder places a body): the turn and shift that lay its cap tops, through the chain's camera, on its fitted centres
(a rigid fit in the case plane, least squares in photo px). The board is built again and drawn through the same
camera, moved by how far the new case's frame moved the keys. The keys' fitted centres, sizes and legends stay as they
were. Kept only when the drawn outline agrees with step 1's own case mask at least GAIN better (no gold: the photo
decides, as mask_case.py's does).

Scratch oracle on the Pro (t11 alone): ergodox-wood outline on gold 0.299 -> 0.731 (e2e 0.719 -> 0.827), step 1's mask
agreement 0.344 -> 0.661; per half the rigid fit's median 23 px and 11 px against 243 px and 450 px straight (a
similarity fit would scale the left half 0.88: the camera's scale on this board is off, and a body cannot scale).
kinesis-advantage-kb500 (read unibody, so not tried) would have lost (mask agreement 0.969 -> 0.638). Only boards read
split whose layout was fitted by halves (secondPass halves kept) are tried. SPLIT_PLACE=0 turns it off.
"""

import copy
import os

import numpy as np
from scipy.optimize import least_squares

SPLIT_PLACE = os.environ.get("SPLIT_PLACE", "1") == "1"
GAIN = 0.02              # the moved halves are kept only when their outline agrees with step 1's mask this much better
TURNS = range(-40, 41, 10)   # starting turns for each half's fit (deg)
NAMES = ("left", "right")


def _rot(t):
    c, s = np.cos(t), np.sin(t)
    return np.array([[c, -s], [s, c]])


def half_move(cam, P, target):
    """The rigid move in the case plane (turn t round the middle of P's xy, then shift d; mm) that lays the 3-D points
    P (n x 3, built frame) on target (n x 2 photo px) through cam. Returns (t radians, centre, d, median px)."""
    c = P[:, :2].mean(0)

    def place(x):
        q = (_rot(x[0]) @ (P[:, :2] - c).T).T + c + x[1:3]
        return np.c_[q, P[:, 2]]

    def res(x):
        return (cam.project(place(x))[0] - target).ravel()
    best = None
    for t0 in np.radians(list(TURNS)):
        r = least_squares(res, [t0, 0.0, 0.0], loss="soft_l1", f_scale=5.0)
        if best is None or r.cost < best.cost:
            best = r
    err = np.linalg.norm(res(best.x).reshape(-1, 2), axis=1)
    t = float((best.x[0] + np.pi) % (2 * np.pi) - np.pi)    # the same turn, within half a turn either way
    return t, c, best.x[1:3], float(np.median(err))


def _pivots(built):
    return {k["index"]: np.asarray(k["pivotMm"], float) for k in built.parts["keys"]}


def place(description, built, cam, tops, keys, halves, build, draw, Camera, mask, base):
    """description with its two halves (halves: two lists of key indices) moved where the keys' fitCentre lay them.
    build(description) -> built, draw(built, camera) -> silhouette, mask: step 1's case mask (bool, the silhouette's
    size), base: the board as drawn now. Returns {"how": {...}} and, when kept, "description", "built", "camera", "silhouette"; None when it does not
    apply (fewer than 3 fitted keys in a half)."""
    piv = _pivots(built)
    want, how = {}, {"halves": []}
    for members in halves:
        idx = [i for i in members if i in tops and keys[i].get("fitCentre") is not None]
        if len(idx) < 3:
            return None
        P = np.array([tops[i].mean(0) for i in idx])
        T = np.array([keys[i]["fitCentre"] for i in idx], float)
        t, c, d, px = half_move(cam, P, T)
        for i in members:
            if i in piv:
                want[i] = np.r_[_rot(t) @ (piv[i][:2] - c) + c + d, piv[i][2]]
        how["halves"].append({"yawDeg": round(-float(np.degrees(t)), 2), "medianPx": round(px, 2)})
    kb = copy.deepcopy(description)
    for h, members in enumerate(halves):
        for i in members:
            kb["keys"][i]["body"] = NAMES[h]
    kb["bodies"] = [{"id": NAMES[h], "role": NAMES[h], "placement": {"dxMm": 0.0, "dyMm": 0.0, "yawDeg": how["halves"][h]["yawDeg"]}}
                    for h in range(2)]
    for _ in range(4):                                     # each half's shift, found by building and measuring
        built2 = build(kb)
        p2 = _pivots(built2)
        frame = np.median([want[i] - p2[i] for i in want if i in p2], axis=0)
        rel = [np.median([want[i] - p2[i] for i in members if i in p2 and i in want], axis=0) - frame for members in halves]
        if max(float(np.linalg.norm(r[:2])) for r in rel) < 0.05:
            break
        for h in range(2):                                 # the builder's dyMm points toward the typist: -y in the built frame
            pl = kb["bodies"][h]["placement"]
            pl["dxMm"], pl["dyMm"] = round(pl["dxMm"] + float(rel[h][0]), 2), round(pl["dyMm"] - float(rel[h][1]), 2)
    cam2 = Camera(cam.f, cam.rotvec, cam.t + cam.R @ frame, cam.k1, (cam.W, cam.H))
    sil = draw(built2, cam2)
    iou = lambda a: float((a & mask).sum() / max(1, (a | mask).sum()))   # noqa: E731
    how["iou"] = [round(iou(base), 4), round(iou(sil), 4)]
    how["kept"] = how["iou"][1] >= how["iou"][0] + GAIN
    out = {"how": how}
    if how["kept"]:
        out.update(description=kb, built=built2, camera=cam2, silhouette=sil)
    return out
