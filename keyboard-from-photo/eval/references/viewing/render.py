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
    bary = np.zeros((H, W, 2))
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
        sub_b = bary[y0:y1 + 1, x0:x1 + 1]
        nearer = inside & (zz < sub_d)
        sub_d[nearer] = zz[nearer]
        sub_t[nearer] = k
        sub_b[nearer] = np.stack([w0[nearer], w1[nearer]], -1)
    rasterize.bary = bary                                   # the last call's barycentric weights
    return depth, tri_id


def shade(points, tris, mats, colours, tri_id, light=(0.25, -0.5, 1.0), ambient=0.35, uvs=None, atlas=None):
    """An RGB picture (H, W, 3) floats in 0..1, background NaN. Material "keys" samples the
    legend atlas at the pixel's texture coordinate (uvs per triangle corner)."""
    n = np.cross(points[tris[:, 1]] - points[tris[:, 0]], points[tris[:, 2]] - points[tris[:, 0]])
    n /= np.maximum(np.linalg.norm(n, axis=1, keepdims=True), 1e-12)
    L = np.asarray(light, float) / np.linalg.norm(light)
    lam = np.clip(np.abs(n @ L), 0, 1)
    base = np.array([colours.get(m, (1, 1, 1)) for m in mats], float)
    light_f = ambient + (1 - ambient) * lam
    img = np.full(tri_id.shape + (3,), np.nan)
    hit = tri_id >= 0
    t = tri_id[hit]
    rgb = base[t]
    if atlas is not None and uvs is not None:
        tex = np.asarray(atlas.convert("RGBA"), float) / 255
        keyed = np.array([m == "keys" for m in mats])[t]
        decal = np.array([m == "decal" for m in mats])[t]
        b = rasterize.bary[hit]
        w0, w1 = b[:, 0], b[:, 1]
        uv3 = uvs.reshape(-1, 3, 2)[t]
        uv = w0[:, None] * uv3[:, 0] + w1[:, None] * uv3[:, 1] + (1 - w0 - w1)[:, None] * uv3[:, 2]
        px = np.clip((uv * [tex.shape[1], tex.shape[0]]).astype(int), 0, [tex.shape[1] - 1, tex.shape[0] - 1])
        rgb[keyed] = tex[px[keyed, 1], px[keyed, 0], :3]
        texel = tex[px[decal, 1], px[decal, 0]]               # a decal: its print over the case, by its alpha
        rgb[decal] = texel[:, :3] * texel[:, 3:] + rgb[decal] * (1 - texel[:, 3:])
    img[hit] = rgb * light_f[t][:, None]
    return img


def edges(tri_id, mats_index):
    """Pixels on the outline or where the material changes."""
    m = np.where(tri_id >= 0, mats_index[np.maximum(tri_id, 0)], -1)
    e = np.zeros_like(m, bool)
    e[:, 1:] |= m[:, 1:] != m[:, :-1]
    e[1:, :] |= m[1:, :] != m[:-1, :]
    return e
