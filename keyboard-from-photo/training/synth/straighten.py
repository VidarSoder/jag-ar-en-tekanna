"""Straightening a keyboard photo for the second pass (docs/pass-two-renders.md, second-pass.md): the
homography from the case top's four corners in the photo to a rectangle of the case top's own
proportions, the board drawn into it from the photo, every key's cap top moved with it, and corners
moved the way the first pass misplaces them (so the key reader learns to forgive a slightly wrong crop).

Corners and key tops are in pixels of the photo, in the order the renders write them: back-left,
back-right, front-right, front-left. Used by the review sheet (key-sheet.py) and meant for the key
reader's data loader.
"""

import numpy as np
from PIL import Image

# How the first pass misplaces the corners, in the board's own frame (u: a share of its width, along the
# back edge; v: a share of its depth, back to front): per corner sigma, and how much of it a corner shares
# with the other corner on its edge. Measured 2026-10-31 on r4's gold scores (MobileNetV3, 384 px), the
# 216 of 302 photos whose worst corner is within a quarter board; refit from the current first pass.
SIGMA_U, SIGMA_V = 0.018, 0.061
SHARED_U = {(0, 3): 0.35, (1, 2): 0.27}                      # left edge, right edge
SHARED_V = {(0, 1): 0.52, (2, 3): 0.67}                      # back edge, front edge


def homography(src, dst):
    """The 3x3 H with dst ~ H src, from four point pairs (direct linear transform)."""
    rows = []
    for (x, y), (u, v) in zip(src, dst):
        rows += [[x, y, 1, 0, 0, 0, -u * x, -u * y, -u], [0, 0, 0, x, y, 1, -v * x, -v * y, -v]]
    h = np.linalg.svd(np.asarray(rows, float))[2][-1]
    return (h / h[-1]).reshape(3, 3)


def apply(h, points):
    p = np.c_[np.asarray(points, float), np.ones(len(points))] @ h.T
    return p[:, :2] / p[:, 2:]


# Room round the case top in the straightened board, as shares of its depth (left, back, right, front).
# The caps stand 10-20 mm above the case top, so on the case top's plane a cap top moves away from the
# camera by about its height / tan(elevation): at 30 degrees the back row moves ~30 % of a board's depth
# past the back edge (seen on the first review sheet, 2026-10-31).
MARGIN = (0.1, 0.35, 0.1, 0.1)


def target(size_mm, long_side, margin=MARGIN):
    """The straightened board's size in pixels and the case top's rectangle in it: the case top's
    proportions plus the margin, the whole long side `long_side`."""
    w, d = size_mm
    left, back, right, front = (m * d for m in margin)
    s = long_side / max(w + left + right, d + back + front)
    rect = [[left * s, back * s], [(left + w) * s, back * s], [(left + w) * s, (back + d) * s], [left * s, (back + d) * s]]
    return (max(1, round((w + left + right) * s)), max(1, round((d + back + front) * s))), rect


def straighten(photo, corners, size_mm, long_side=1536, margin=MARGIN):
    """photo (PIL) and its case top's corners (px) -> the straightened board and H (photo px -> board px)."""
    (w, d), rect = target(size_mm, long_side, margin)
    h = homography(corners, rect)
    back = np.linalg.inv(h)                                  # PIL maps each output pixel back into the photo
    board = photo.transform((w, d), Image.PERSPECTIVE, tuple((back / back[2, 2]).ravel()[:8]), Image.BICUBIC, fillcolor=(128, 128, 128))
    return board, h


def misplace(corners, rng, scale=1.0):
    """The corners moved as the first pass misplaces them: each edge's shared shift plus each corner's own."""
    c = np.asarray(corners, float)
    across = ((c[1] - c[0]) + (c[2] - c[3])) / 2             # along the width
    down = ((c[3] - c[0]) + (c[2] - c[1])) / 2               # from back to front
    du, dv = np.zeros(4), np.zeros(4)
    for shift, sigma, shared in ((du, SIGMA_U, SHARED_U), (dv, SIGMA_V, SHARED_V)):
        for pair, rho in shared.items():
            common = rng.normal() * sigma * np.sqrt(rho)
            for i in pair:
                shift[i] += common + rng.normal() * sigma * np.sqrt(1 - rho)
    return c + (du * scale)[:, None] * across + (dv * scale)[:, None] * down
