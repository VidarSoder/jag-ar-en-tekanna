"""A small software renderer for checking a reference keyboard against its photo: a z-buffer over
the triangles through a fitted camera (camera.py), giving the silhouette, which material each
pixel shows, and a shaded picture (each material's colour, lit from above-front, with a little
ambient). Pixel x spans [x, x+1); samples at centres. CPU only.
"""

import numpy as np

from .camera import Camera


def rasterize(points, tris, cam: Camera, supersample=1):
    S = supersample
    W, H = cam.W * S, cam.H * S
    uv, z = cam.project(points)
    uv = uv * S
    depth = np.full((H, W), np.inf)
    tri_id = np.full((H, W), -1, np.int64)
    for k, (a, b, c) in enumerate(tris):
        if z[a] <= 0 or z[b] <= 0 or z[c] <= 0:
            continue
        (ax, ay), (bx, by), (cx, cy) = uv[a], uv[b], uv[c]
        area = (bx - ax) * (cy - ay) - (by - ay) * (cx - ax)
        if abs(area) < 1e-9:
            continue
        x0, x1 = max(int(np.floor(min(ax, bx, cx))), 0), min(int(np.ceil(max(ax, bx, cx))), W - 1)
        y0, y1 = max(int(np.floor(min(ay, by, cy))), 0), min(int(np.ceil(max(ay, by, cy))), H - 1)
        if x0 > x1 or y0 > y1:
            continue
        px, py = np.meshgrid(np.arange(x0, x1 + 1) + 0.5, np.arange(y0, y1 + 1) + 0.5)
        w0 = ((bx - px) * (cy - py) - (by - py) * (cx - px)) / area
        w1 = ((cx - px) * (ay - py) - (cy - py) * (ax - px)) / area
        w2 = 1 - w0 - w1
        inside = (w0 >= 0) & (w1 >= 0) & (w2 >= 0)
        if not inside.any():
            continue
        zz = w0 * z[a] + w1 * z[b] + w2 * z[c]
        sub_d = depth[y0:y1 + 1, x0:x1 + 1]
        sub_t = tri_id[y0:y1 + 1, x0:x1 + 1]
        nearer = inside & (zz < sub_d)
        sub_d[nearer] = zz[nearer]
        sub_t[nearer] = k
    return depth, tri_id


def shade(points, tris, mats, colours, tri_id, light=(0.25, -0.5, 1.0), ambient=0.35):
    """An RGB picture (H, W, 3) floats in 0..1, background NaN."""
    n = np.cross(points[tris[:, 1]] - points[tris[:, 0]], points[tris[:, 2]] - points[tris[:, 0]])
    n /= np.maximum(np.linalg.norm(n, axis=1, keepdims=True), 1e-12)
    L = np.asarray(light, float) / np.linalg.norm(light)
    lam = np.clip(np.abs(n @ L), 0, 1)
    base = np.array([colours[m] for m in mats])
    tri_rgb = base * (ambient + (1 - ambient) * lam[:, None])
    img = np.full(tri_id.shape + (3,), np.nan)
    hit = tri_id >= 0
    img[hit] = tri_rgb[tri_id[hit]]
    return img


def edges(tri_id, mats_index):
    """Pixels on the outline or where the material changes."""
    m = np.where(tri_id >= 0, mats_index[np.maximum(tri_id, 0)], -1)
    e = np.zeros_like(m, bool)
    e[:, 1:] |= m[:, 1:] != m[:, :-1]
    e[1:, :] |= m[1:, :] != m[:-1, :]
    return e
