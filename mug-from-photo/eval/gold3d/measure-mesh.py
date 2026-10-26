"""The true shape of a scanned mug, measured from its mesh in millimetres: the 3D gold.

A mug's body is a surface of revolution, so its axis is the direction whose cross-sections
are the most circular (one of the scan's own three axes: scans stand upright). Each slice's outer
radius is the median over 72 angle bins of the furthest point in each bin: the inside
wall never counts, and the handle covers too few bins to move the median. The base end is
the one whose end slice is a filled disk (the rim's is a ring). The handle is what sticks
out beyond the body.

Output (gold3d/<id>.json): height, rim and base diameters, the 16-point profile as radius
in mm and as mug/1's relative radii, the overall width with the handle, and the axis.

    mug-from-photo/training/.venv/bin/python mug-from-photo/eval/gold3d/measure-mesh.py <obj> <id>
"""

import json
import sys
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
PROFILE_POINTS = 16


def load_obj(path):
    return np.array([list(map(float, l.split()[1:4])) for l in open(path) if l.startswith("v ")]) * 1000  # metres -> mm


BINS = 72


def bin_maxima(xy, centre):
    """The outer surface in one slice: the furthest point in each of 72 angle bins."""
    d = xy - centre
    ang = ((np.arctan2(d[:, 1], d[:, 0]) + np.pi) / (2 * np.pi) * BINS).astype(int) % BINS
    rad = np.linalg.norm(d, axis=1)
    out = np.full(BINS, np.nan)
    np.fmax.at(out, ang, rad)
    return out


def slice_centre(xy):
    """Centre of the outer circle, refitted on the outer points without the handle."""
    centre = xy.mean(0)
    for _ in range(5):
        m = bin_maxima(xy, centre)
        ok = ~np.isnan(m) & (m < np.nanmedian(m) * 1.08)
        d = xy - centre
        ang = ((np.arctan2(d[:, 1], d[:, 0]) + np.pi) / (2 * np.pi) * BINS).astype(int) % BINS
        pts = np.array([xy[(ang == k)][np.argmax(np.linalg.norm(d[ang == k], axis=1))] for k in np.flatnonzero(ok)])
        a = np.c_[2 * pts, np.ones(len(pts))]
        cx, cy, _ = np.linalg.lstsq(a, (pts ** 2).sum(1), rcond=None)[0]
        centre = np.array([cx, cy])
    return centre


def slice_radius(xy, centre):
    m = bin_maxima(xy, centre)
    return float(np.nanmedian(m)), m


def frame(axis):
    up = axis / np.linalg.norm(axis)
    a = np.cross(up, [1, 0, 0] if abs(up[0]) < 0.9 else [0, 1, 0])
    a /= np.linalg.norm(a)
    return up, a, np.cross(up, a)


def roundness(v, axis):
    """How far the slices across this axis are from circles (spread of the outer radius over
    the angle bins, relative to the radius; the handle's bins are excluded by the median)."""
    up, a, b = frame(axis)
    h = v @ up
    xy = np.c_[v @ a, v @ b]
    lo, hi = np.percentile(h, [20, 80])
    res = []
    for t in np.linspace(lo, hi, 7):
        sl = xy[np.abs(h - t) < (hi - lo) / 25]
        if len(sl) < 60:
            continue
        c = slice_centre(sl)
        r, m = slice_radius(sl, c)
        m = m[~np.isnan(m)]
        res.append(np.median(np.abs(m - r)) / max(r, 1e-6) + (1 - len(m) / BINS))
    return np.mean(res) if res else 1e9


def main():
    path, gid = sys.argv[1], sys.argv[2]
    v = load_obj(path)
    # The scans stand upright on one of their own axes; finding it by tilting is fooled by
    # paneled bodies and handles, so only the three axes are compared.
    best = min(np.eye(3), key=lambda ax: roundness(v, ax))
    up, a, b = frame(best)
    h = v @ up
    xy = np.c_[v @ a, v @ b]
    lo, hi = h.min(), h.max()
    height = hi - lo
    centre = slice_centre(xy[np.abs(h - (lo + hi) / 2) < height / 25])

    # Which end is the base: its end slice is a filled disk, the rim's is a ring.
    def filled(t):
        sl = xy[np.abs(h - t) < height / 40]
        r = np.linalg.norm(sl - centre, axis=1)
        return np.mean(r < 0.5 * np.median(r)) if len(sl) else 0

    if filled(hi - height / 80) > filled(lo + height / 80):
        up, h, b = -up, -h, -b
        xy = np.c_[v @ a, v @ b]
        lo, hi = h.min(), h.max()
        centre = slice_centre(xy[np.abs(h - (lo + hi) / 2) < height / 25])

    profile_mm = []
    for i in range(PROFILE_POINTS):
        t = lo + height * (0.012 + 0.976 * i / (PROFILE_POINTS - 1))
        r, _ = slice_radius(xy[np.abs(h - t) < height / 80], centre)
        profile_mm.append(r)
    radial = np.linalg.norm(xy - centre, axis=1)
    body_at = np.interp(h, lo + height * np.linspace(0.012, 0.988, PROFILE_POINTS), profile_mm)
    handle_pts = radial > body_at + max(3.0, 0.06 * max(profile_mm))
    handle = None
    if handle_pts.sum() > 30:
        hp = xy[handle_pts] - centre
        handle = {
            "reach_mm": round(float(radial[handle_pts].max()), 2),
            "top_h": round(float((h[handle_pts].max() - lo) / height), 4),
            "bottom_h": round(float((h[handle_pts].min() - lo) / height), 4),
            "direction_deg": round(float(np.degrees(np.arctan2(hp[:, 1].mean(), hp[:, 0].mean()))), 1),
        }
    result = {
        "id": gid, "source_mesh": str(path), "units": "mm",
        "height_mm": round(float(height), 2),
        "rim_diameter_mm": round(2 * profile_mm[-1], 2), "base_diameter_mm": round(2 * profile_mm[0], 2),
        "max_diameter_mm": round(2 * max(profile_mm), 2),
        "width_with_handle_mm": round(float(max(profile_mm) + (handle["reach_mm"] if handle else max(profile_mm))), 2),
        "profile_mm": [round(r, 2) for r in profile_mm],
        "profile": [round(r / height, 4) for r in profile_mm],
        "handle": handle,
        "axis": [round(float(x), 5) for x in up],
        "roundness": round(float(roundness(v, up)), 4),
    }
    (HERE / f"{gid}.json").write_text(json.dumps(result, indent=1))
    print(json.dumps({k: result[k] for k in ("id", "height_mm", "rim_diameter_mm", "base_diameter_mm", "max_diameter_mm", "width_with_handle_mm", "roundness")}))
    print("  profile mm:", result["profile_mm"])
    print("  handle:", handle, " axis:", result["axis"])


if __name__ == "__main__":
    main()
