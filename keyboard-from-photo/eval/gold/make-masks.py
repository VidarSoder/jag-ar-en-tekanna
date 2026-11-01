"""Gold keyboard masks: a teacher model's cut-out of each gold photo, then the fixes recorded for it.

The teacher is BiRefNet-lite (MIT) run through rembg, offline, from mug-from-photo's training venv
and model folder (the same teacher mug-from-photo's gold masks start from). Its masks are the
starting point only: every one is checked by eye on a review sheet (review-sheet.py) and fixed where
it is wrong (`fixes` per entry in gold.json). The final masks in masks/ are the gold.

A keyboard's silhouette has no holes, so holes are filled unless the entry lists "keep-holes"
(a split board whose halves and cable enclose the desk).

It also suggests the four corners of each keyboard's top face (teacher-corners.json, a list of
quads, one per piece of the mask, left to right): the piece's convex hull simplified to four points. They are a start for the `corners` in gold.json, which are checked
and moved by eye on the review sheet, never copied unchecked.

    mug-from-photo/training/.venv/bin/python keyboard-from-photo/eval/gold/make-masks.py [--fixes-only] [ids...]

A private photo's (gold.json `private`) teacher mask and mask go to private/teacher/ and
private/masks/ beside it, out of git; with private/ not linked, it is skipped.
"""

import json
import os
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
os.environ.setdefault("U2NET_HOME", str(HERE.parents[2] / "mug-from-photo" / "training" / "models"))

import numpy as np  # noqa: E402
from PIL import Image  # noqa: E402
from scipy import ndimage  # noqa: E402
from scipy.spatial import ConvexHull  # noqa: E402

MODEL = "birefnet-general-lite"


def largest_component(m):
    if m.max() == 0:
        return m
    lab, _ = ndimage.label(m)
    return lab == np.argmax(np.bincount(lab.ravel())[1:]) + 1


def keep_box(m, box):
    """Only what lies inside box (x0, y0, x1, y1 as shares of width and height): one keyboard of two."""
    h, w = m.shape
    x0, y0, x1, y1 = box
    out = np.zeros_like(m)
    out[int(y0 * h):int(y1 * h), int(x0 * w):int(x1 * w)] = m[int(y0 * h):int(y1 * h), int(x0 * w):int(x1 * w)]
    return out


def disk(r):
    yy, xx = np.mgrid[-r:r + 1, -r:r + 1]
    return xx ** 2 + yy ** 2 <= r * r


def drop_thin(m, share=0.012):
    """Cables and other thin parts off: an opening with a disk `share` (1.2 %) of the photo's longer side
    finds the thick body, then the mask is kept only within that radius of it, so the body's
    own edge and corners stay exact. Pieces under a fifth of the largest are dropped."""
    r = max(3, round(share * max(m.shape)))
    pad = np.pad(m, r + 1)
    body = ndimage.binary_opening(pad, structure=disk(r))[r + 1:-r - 1, r + 1:-r - 1]
    near = ndimage.binary_dilation(body, structure=disk(r))
    out = m & near
    lab, n = ndimage.label(out)
    if n:
        sizes = np.bincount(lab.ravel())[1:]
        out = np.isin(lab, np.nonzero(sizes >= 0.2 * sizes.max())[0] + 1)
    return out


def convex_hull(m):
    from PIL import ImageDraw
    ys, xs = np.nonzero(m)
    if len(xs) < 3:
        return m
    pts = np.stack([xs, ys], 1)
    hull = pts[ConvexHull(pts).vertices]
    img = Image.new("L", (m.shape[1], m.shape[0]), 0)
    ImageDraw.Draw(img).polygon([tuple(p) for p in hull], fill=255)
    return np.array(img) > 127


def apply_fixes(mask, g):
    fixes = g.get("fixes", [])
    # Before any fix: a keyboard's silhouette has no cable and no holes, unless the entry says
    # otherwise ("keep-thin": a part as thin as a cable belongs to it; "drop-thin:0.005": a smaller
    # radius, as a share of the longer side, for a thin rim that belongs to the case; "keep-holes": a split
    # board whose halves and cable enclose the desk).
    thin = [f for f in fixes if f.startswith("drop-thin:")]
    if "keep-thin" not in fixes:
        mask = drop_thin(mask, float(thin[0].split(":")[1]) if thin else 0.012)
    for fix in fixes:
        name, _, arg = fix.partition(":")
        if name == "largest-component":
            mask = largest_component(mask)
        elif name == "keep-box":
            mask = keep_box(mask, [float(v) for v in arg.split(",")])
        elif name == "convex-hull":
            mask = convex_hull(mask)
        elif name == "polygon":
            # drawn by eye on a grid where the teacher cannot see the case (frosted acrylic on grey):
            # replaces the mask; x, y pairs as shares of width and height
            from PIL import ImageDraw
            v = [float(t) for t in arg.split(",")]
            img = Image.new("L", (mask.shape[1], mask.shape[0]), 0)
            ImageDraw.Draw(img).polygon([(v[i] * mask.shape[1], v[i + 1] * mask.shape[0]) for i in range(0, len(v), 2)], fill=255)
            mask = np.array(img) > 127
        elif name in ("keep-holes", "keep-thin", "drop-thin"):
            pass
        else:
            raise SystemExit(f"{g['id']}: unknown fix {fix!r}")
    if "keep-holes" not in fixes:
        mask = ndimage.binary_fill_holes(mask)
    # Regions where something else hides the keyboard (a hand, a mug): cut out of the mask and
    # not scored, given as shares of width and height.
    h, w = mask.shape
    for x0, y0, x1, y1 in g.get("ignore", []):
        mask[int(y0 * h):int(y1 * h), int(x0 * w):int(x1 * w)] = False
    return mask


def four_corners(mask):
    """The convex hull simplified to four points (Visvalingam: drop the point whose triangle with its
    neighbours is smallest), as shares of width and height, ordered back-left, back-right,
    front-right, front-left (top of the photo is the back)."""
    ys, xs = np.nonzero(mask)
    if len(xs) < 10:
        return None
    pts = np.stack([xs, ys], 1).astype(float)
    hull = list(pts[ConvexHull(pts).vertices])
    while len(hull) > 4:
        areas = []
        for i in range(len(hull)):
            (ax, ay), (bx, by) = hull[i] - hull[i - 1], hull[(i + 1) % len(hull)] - hull[i - 1]
            areas.append(abs(ax * by - ay * bx))
        hull.pop(int(np.argmin(areas)))
    quad = np.array(hull)
    by_y = quad[np.argsort(quad[:, 1])]
    back, front = by_y[:2][np.argsort(by_y[:2, 0])], by_y[2:][np.argsort(by_y[2:, 0])]
    h, w = mask.shape
    ordered = [back[0], back[1], front[1], front[0]]
    return [[round(x / w, 4), round(y / h, 4)] for x, y in ordered]


def main():
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    fixes_only = "--fixes-only" in sys.argv
    sets = json.loads((HERE / "gold.json").read_text())
    gold = sets["keyboards"] + sets.get("wide", []) + sets.get("private", [])
    private = {g["id"] for g in sets.get("private", [])}
    wanted = set(args)
    corners_path = HERE / "teacher-corners.json"
    corners = json.loads(corners_path.read_text()) if corners_path.exists() else {}
    session = None
    for g in gold:
        if wanted and g["id"] not in wanted:
            continue
        base = HERE / "private" if g["id"] in private else HERE   # a private photo's masks stay with it, out of git
        if not (HERE / g["photo"]).exists():
            print(g["id"], "skipped: its photo is not here (a private photo: eval/gold/private is not linked)")
            continue
        (base / "teacher").mkdir(exist_ok=True)
        (base / "masks").mkdir(exist_ok=True)
        if not fixes_only:
            from rembg import new_session, remove
            session = session or new_session(MODEL)
            photo = Image.open(HERE / g["photo"]).convert("RGB")
            alpha = remove(photo, session=session, only_mask=True)
            alpha.point(lambda v: 255 if v >= 128 else 0).convert("L").save(base / "teacher" / f"{g['id']}.png", optimize=True)
        mask = apply_fixes(np.array(Image.open(base / "teacher" / f"{g['id']}.png")) > 127, g)
        Image.fromarray((mask * 255).astype(np.uint8)).save(base / "masks" / f"{g['id']}.png", optimize=True)
        lab, n = ndimage.label(mask)
        pieces = sorted((lab == i for i in range(1, n + 1)), key=lambda p: np.nonzero(p)[1].mean())
        corners[g["id"]] = [q for q in (four_corners(p) for p in pieces) if q]
        print(g["id"], "fixes:", ", ".join(g.get("fixes", [])) or "none")
    corners_path.write_text(json.dumps(dict(sorted(corners.items())), indent=1) + "\n")


if __name__ == "__main__":
    main()
