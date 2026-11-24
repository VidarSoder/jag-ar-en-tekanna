"""The photo beside software renders of built GLBs, one JPEG per board, to look at the built models without a browser
(a hidden or headless browser draws no WebGL): painter's algorithm, Lambert shading, each material's colour (the
median of the geometry's part of its texture). Tiles: the photo, each GLB from the front and above, and the first GLB from straight above. Rough:
far faces can show through near ones where triangles cross.

    mug-from-photo/training/.venv/bin/python keyboard-from-photo/eval/looks/sheet.py <photo> <out.jpg> <glb> [<glb> ...]
"""
import sys

import numpy as np
import trimesh
from PIL import Image, ImageDraw

TILE = (560, 380)


def colour_of(geom):
    m = getattr(getattr(geom, "visual", None), "material", None)
    c = None
    if m is not None:
        c = getattr(m, "baseColorFactor", None)
        if c is None and getattr(m, "main_color", None) is not None:
            c = m.main_color
        tex = getattr(m, "baseColorTexture", None)
        if tex is not None:                     # the median of the geometry's own part of the texture (an atlas)
            a = np.asarray(tex.convert("RGB"), float)
            uv = getattr(geom.visual, "uv", None)
            if uv is not None and len(uv):
                h, w = a.shape[:2]
                (u0, v0), (u1, v1) = np.clip(uv.min(0), 0, 1), np.clip(uv.max(0), 0, 1)
                a = a[int((1 - v1) * h):max(int((1 - v0) * h), int((1 - v1) * h) + 1),
                      int(u0 * w):max(int(u1 * w), int(u0 * w) + 1)]
            t = np.median(a.reshape(-1, 3), 0)
            c = np.r_[t, 255] if c is None else np.r_[np.asarray(c[:3], float) * t / 255, 255]
    if c is None:
        return np.array([180, 180, 180], float)
    c = np.asarray(c, float)[:3]
    return c * 255 if c.max() <= 1.0 else c


def render(glb, size=TILE, tilt=35, turn=0):
    """The model seen tilted `tilt` degrees down from the front (90: straight above), turned `turn` degrees."""
    scene = trimesh.load(glb, force="scene")
    tris, cols = [], []
    for name, geom in scene.geometry.items():
        if not isinstance(geom, trimesh.Trimesh):
            continue
        for node in scene.graph.geometry_nodes.get(name, []):
            g = geom.copy()
            g.apply_transform(scene.graph.get(node)[0])
            tris.append(g.triangles)
            cols.append(np.repeat(colour_of(geom)[None], len(g.triangles), 0))
    P, C = np.concatenate(tris), np.concatenate(cols)
    e, a = np.radians(tilt), np.radians(turn)                  # glTF: y up, the viewer on +z
    Ry = np.array([[np.cos(a), 0, np.sin(a)], [0, 1, 0], [-np.sin(a), 0, np.cos(a)]])
    Rx = np.array([[1, 0, 0], [0, np.cos(e), -np.sin(e)], [0, np.sin(e), np.cos(e)]])
    Q = (P - P.reshape(-1, 3).mean(0)) @ (Rx @ Ry).T
    xy = Q[..., :2]
    lo, hi = xy.reshape(-1, 2).min(0), xy.reshape(-1, 2).max(0)
    s = 0.92 * min(size[0] / (hi[0] - lo[0]), size[1] / (hi[1] - lo[1]))
    px = (xy - (lo + hi) / 2) * s * [1, -1] + np.array(size) / 2
    n = np.cross(Q[:, 1] - Q[:, 0], Q[:, 2] - Q[:, 0])
    n /= np.linalg.norm(n, axis=1, keepdims=True) + 1e-12
    light = np.array([0.3, 0.6, 0.75]) / np.linalg.norm([0.3, 0.6, 0.75])
    shade = np.clip(0.35 + 0.65 * np.abs(n @ light), 0, 1)[:, None] * C
    im = Image.new("RGB", size, (58, 58, 58))
    d = ImageDraw.Draw(im)
    for i in np.argsort(Q[..., 2].mean(1)):                   # far first
        d.polygon([tuple(p) for p in px[i]], fill=tuple(int(v) for v in shade[i]))
    return im


def main():
    photo, out, glbs = sys.argv[1], sys.argv[2], sys.argv[3:]
    ph = Image.open(photo).convert("RGB")
    ph.thumbnail(TILE)
    tiles = [ph] + [render(g) for g in glbs] + [render(g, tilt=85) for g in glbs[:1]]
    sheet = Image.new("RGB", (2 * TILE[0], (len(tiles) + 1) // 2 * (TILE[1] + 4)), (20, 20, 20))
    for k, t in enumerate(tiles):
        sheet.paste(t, ((k % 2) * TILE[0], (k // 2) * (TILE[1] + 4)))
    sheet.save(out, quality=85)


if __name__ == "__main__":
    main()
