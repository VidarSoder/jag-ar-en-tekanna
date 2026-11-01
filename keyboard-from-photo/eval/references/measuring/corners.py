"""The four corners of a keyboard's outline in its photo: where the tangents of two sides of the
gold mask's outline meet, each tangent a robust total-least-squares line through the stretch of
its side nearest that corner (rounded corners left out; a phone lens bends long sides, so a line
through a whole side misses the corners). The start is the teacher's suggested quad
(eval/gold/teacher-corners.json). Three rounds.

Corners are in photo pixels, ordered back-left, back-right, front-right, front-left (top of the
photo is the back). Check them by eye (zoom.py --points) before they become gold.

    mug-from-photo/training/.venv/bin/python keyboard-from-photo/eval/references/measuring/corners.py <id> [piece]
"""

import json
import sys
from pathlib import Path

import numpy as np
from PIL import Image
from scipy import ndimage

GOLD = Path(__file__).resolve().parents[2] / "gold"


def outline(mask):
    edge = mask & ~ndimage.binary_erosion(mask)
    ys, xs = np.nonzero(edge)
    return np.stack([xs, ys], 1).astype(float) + 0.5


def fit_line(p):
    """Total least squares, then refitted without the points more than 2.5 robust deviations
    off the line (a cable's stub or a foot in the outline), three times."""
    for _ in range(4):
        c = p.mean(0)
        _, _, vt = np.linalg.svd(p - c)
        off = np.abs((p - c) @ np.array([-vt[0][1], vt[0][0]]))
        keep = off <= max(1.5, 2.5 * 1.4826 * np.median(off))
        if keep.all():
            break
        p = p[keep]
    return c, vt[0]                                     # a point and the direction


def intersect(a, b):
    (p, d), (q, e) = a, b
    t = np.linalg.solve(np.array([d, -e]).T, q - p)[0]
    return p + t * d


def side_points(points, quad, k, lo, hi):
    """Outline points nearest side k (quad[k] -> quad[k+1]) whose position along it is in [lo, hi]."""
    a, b = quad[k], quad[(k + 1) % 4]
    L = np.linalg.norm(b - a)
    u = (b - a) / L
    t = (points - a) @ u
    dist = [np.abs((points - quad[j]) @ np.array([-(quad[(j + 1) % 4] - quad[j])[1], (quad[(j + 1) % 4] - quad[j])[0]])
                   / np.linalg.norm(quad[(j + 1) % 4] - quad[j])) for j in range(4)]
    nearest = dist[k] <= np.min([dist[j] for j in range(4) if j != k], axis=0)
    return points[nearest & (t > lo * L) & (t < hi * L) & (dist[k] < 0.08 * L)]


def fit_quad(points, quad, skip=0.08, reach=0.33, rounds=3):
    """Each corner where the tangents of its two sides meet, each tangent fitted only on the
    stretch of the side nearest that corner (skip..reach of its length): a lens bends long
    sides, so whole-side lines miss the corners."""
    quad = np.asarray(quad, float)
    for _ in range(2):                                  # first whole sides, to come close from a rough start
        lines = [fit_line(side_points(points, quad, k, 0.12, 0.88)) for k in range(4)]
        quad = np.array([intersect(lines[(k - 1) % 4], lines[k]) for k in range(4)])
    for _ in range(rounds):
        new = []
        for k in range(4):
            before = fit_line(side_points(points, quad, (k - 1) % 4, 1 - reach, 1 - skip))
            after = fit_line(side_points(points, quad, k, skip, reach))
            new.append(intersect(before, after))
        quad = np.array(new)
    return quad


def gold_file(kind, name):
    """A gold photo's or mask's file: in eval/gold/<kind>/, or for a private photo (no open licence,
    never committed) in eval/gold/private/<kind>/."""
    own = GOLD / kind / name
    return own if own.exists() else GOLD / "private" / kind / name


def corners(id_, piece=0):
    mask = np.array(Image.open(gold_file("masks", f"{id_}.png"))) > 127
    h, w = mask.shape
    start = json.loads((GOLD / "teacher-corners.json").read_text())[id_][piece]
    quad = np.array(start) * [w, h]
    lab, n = ndimage.label(mask)
    if n > 1:                                           # the piece whose centre is nearest the start quad's
        c = quad.mean(0)
        dists = [np.linalg.norm(np.array(ndimage.center_of_mass(lab == i))[::-1] - c) for i in range(1, n + 1)]
        mask = lab == int(np.argmin(dists)) + 1
    return fit_quad(outline(mask), quad)


if __name__ == "__main__":
    q = corners(sys.argv[1], int(sys.argv[2]) if len(sys.argv) > 2 else 0)
    print(json.dumps([[round(float(x), 1), round(float(y), 1)] for x, y in q]))
