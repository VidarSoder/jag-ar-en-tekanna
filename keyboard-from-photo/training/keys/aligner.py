"""Where the keys are, before they are read (second-pass.md: "a small search refines each key's box"): the
first pass's corners can be off by half a key, and then every crop sits on a neighbour (k1 reads 97 % of
main legends through true corners, 73 % through misplaced ones; nearly every error is the key beside it).

1. The board straightened through the first pass's corners, long side 1024.
2. A small network marks every cap top's centre on it (a heat map at a quarter of its size).
3. The layout's keys (u: where each sits, in key pitches) are fitted to those marks: first the layout's
   place and its scale along and across (the bezel round the keys is 0-2.5 keys and unknown; the first
   pass's corner error and the caps' height stretch the two directions differently), for the most keys on
   marks: a correlation over every place at once for each scale pair. Then a homography from u to the
   marks, refitted to the nearest marks a few times, growing out from the keys the placing already holds,
   from that placing and from it moved a key each way
   (the keystone of misplaced corners can leave the best single scale a key off), keeping the one where
   the most keys and marks find each other: a grid a key off leaves an edge column of marks alone. A homography is also right for the cap tops' own
   plane, which stands above the case top the corners lie on. Last, each key snaps to its own mark
   (the lens bends a wide board's ends off any one homography).
4. Each key's crop is its cap top (its footprint less the gap round a cap) through that homography.
"""

import numpy as np
import torch
import torch.nn as nn
import torch.nn.functional as F

LONG_SIDE = 1024                                              # the straightened board the aligner sees, px
STRIDE = 4                                                    # its heat map's cell, px
PITCH_MM = 19.05
GAP_U = 0.35                                                  # a cap top is its footprint less this (1u: 12.4 of 19.05 mm)
TIMM = {"repvit_m0_9": "repvit_m0_9.dist_450e_in1k"}


class AlignNet(nn.Module):
    """The cap-top centres' heat map (logits) at stride 4, from a timm backbone's strides 4, 8 and 16."""

    def __init__(self, backbone="repvit_m0_9", pretrained=True, width=64):
        super().__init__()
        import timm
        self.body = timm.create_model(TIMM[backbone], pretrained=pretrained, features_only=True, out_indices=(0, 1, 2))
        cfg = self.body.pretrained_cfg
        self.register_buffer("mean", torch.tensor(cfg.get("mean", (0.485, 0.456, 0.406))).view(1, 3, 1, 1), persistent=False)
        self.register_buffer("std", torch.tensor(cfg.get("std", (0.229, 0.224, 0.225))).view(1, 3, 1, 1), persistent=False)
        self.lateral = nn.ModuleList(nn.Conv2d(c, width, 1) for c in self.body.feature_info.channels())
        self.head = nn.Sequential(nn.Conv2d(width, width, 3, padding=1), nn.BatchNorm2d(width), nn.ReLU(inplace=True), nn.Conv2d(width, 1, 1))
        nn.init.constant_(self.head[-1].bias, -4.0)              # most cells are not a key's centre

    def forward(self, x):
        f4, f8, f16 = (l(f) for l, f in zip(self.lateral, self.body((x - self.mean) / self.std)))
        f8 = f8 + F.interpolate(f16, size=f8.shape[-2:], mode="bilinear", align_corners=False)
        f4 = f4 + F.interpolate(f8, size=f4.shape[-2:], mode="bilinear", align_corners=False)
        return self.head(f4)


def heat_target(centres, shape, pitch_px, sigma=0.12):
    """Gaussian bumps (sigma a share of the key pitch) at the centres (board px), on the stride-4 grid."""
    h, w = shape
    ys, xs = np.mgrid[0:h, 0:w]
    out = np.zeros(shape, np.float32)
    s = max(1.0, sigma * pitch_px / STRIDE)
    for x, y in np.asarray(centres) / STRIDE:
        x0, x1, y0, y1 = max(0, int(x - 3 * s)), min(w, int(x + 3 * s) + 2), max(0, int(y - 3 * s)), min(h, int(y + 3 * s) + 2)
        if x0 < x1 and y0 < y1:
            out[y0:y1, x0:x1] = np.maximum(out[y0:y1, x0:x1], np.exp(-((xs[y0:y1, x0:x1] - x) ** 2 + (ys[y0:y1, x0:x1] - y) ** 2) / (2 * s * s)))
    return out


def focal(logits, target):
    """CenterNet's penalty-reduced focal loss: the bumps' peaks are positives, cells near them count less."""
    p = torch.sigmoid(logits).clamp(1e-4, 1 - 1e-4)
    pos = target.ge(0.99).float()
    loss = -(pos * (1 - p) ** 2 * torch.log(p) + (1 - pos) * (1 - target) ** 4 * p ** 2 * torch.log(1 - p))
    return loss.sum() / pos.sum().clamp(min=1)


def peaks(heat, threshold=0.3):
    """The heat map's local maxima above the threshold: centres (board px) and their scores."""
    h = torch.as_tensor(heat)[None, None]
    keep = (h == F.max_pool2d(h, 5, 1, 2)) & (h > threshold)
    ys, xs = torch.nonzero(keep[0, 0], as_tuple=True)
    return np.stack([xs.numpy(), ys.numpy()], 1).astype(float) * STRIDE + STRIDE / 2, h[0, 0][ys, xs].numpy()


def _homography(src, dst):
    rows = []
    for (x, y), (u, v) in zip(src, dst):
        rows += [[x, y, 1, 0, 0, 0, -u * x, -u * y, -u], [0, 0, 0, x, y, 1, -v * x, -v * y, -v]]
    h = np.linalg.svd(np.asarray(rows, float))[2][-1]
    return (h / h[-1]).reshape(3, 3)


def _apply(g, p):
    q = np.c_[np.asarray(p, float), np.ones(len(p))] @ g.T
    return q[:, :2] / q[:, 2:]


def _nearest(a, b):
    d = np.linalg.norm(a[:, None] - b[None], axis=-1)
    return d.argmin(1), d.min(1)


def _dots(points, shape, cell):
    """Points (px) as single cells on a grid of `cell` px."""
    out = np.zeros(shape)
    ij = np.round(np.asarray(points) / cell).astype(int)
    ok = (ij[:, 0] >= 0) & (ij[:, 0] < shape[1]) & (ij[:, 1] >= 0) & (ij[:, 1] < shape[0])
    out[ij[ok, 1], ij[ok, 0]] = 1
    return out


def _place(marks, u, pitch, cell=STRIDE):
    """The layout's scale along and across and its place that lay the most keys on marks: each scale pair's
    every place at once, by correlating the marks with the layout's centres (FFT), both blurred a little."""
    span = u.max(0) * pitch * 1.2
    shape = tuple(int(2 ** np.ceil(np.log2(max(64, v / cell + 8)))) for v in (max(marks[:, 1].max(), span[1]) * 2, max(marks[:, 0].max(), span[0]) * 2))
    fy, fx = np.fft.fftfreq(shape[0])[:, None], np.fft.fftfreq(shape[1])[None]
    sigma = 0.15 * pitch / cell
    blur = np.exp(-2 * (np.pi * sigma) ** 2 * (fx ** 2 + fy ** 2))
    m = np.fft.fft2(_dots(marks, shape, cell)) * blur
    def best(scales):
        top = (-1, None)
        for sx, sy in scales:
            corr = np.fft.ifft2(m * np.conj(np.fft.fft2(_dots(u * pitch * (sx, sy), shape, cell)))).real
            j = corr.argmax()
            if corr.flat[j] > top[0]:
                ty, tx = np.unravel_index(j, shape)
                ty, tx = (ty if ty < shape[0] // 2 else ty - shape[0]), (tx if tx < shape[1] // 2 else tx - shape[1])
                top = (corr.flat[j], (sx, sy, tx * cell, ty * cell))
        return top[1]
    coarse = np.arange(0.8, 1.251, 0.05)
    sx, sy, _, _ = best([(a, b) for a in coarse for b in coarse])
    fine = np.arange(-0.025, 0.026, 0.0125)
    sx, sy, tx, ty = best([(sx + a, sy + b) for a in fine for b in fine])
    return np.array([[pitch * sx, 0, tx], [0, pitch * sy, ty], [0, 0, 1]])


def fit(marks, centres_u, px_per_mm, tolerance=0.3):
    """The homography from layout u (key centres) to board px that best lays the keys on the marks, and the
    share of keys that found a mark. px_per_mm sets the pitch. Returns (G, share)."""
    pitch = PITCH_MM * px_per_mm
    marks = np.asarray(marks, float)
    if len(marks) < 4:
        return None, 0.0
    low = np.asarray(centres_u, float).min(0)
    u = np.asarray(centres_u, float) - low
    start = _place(marks, u, pitch)
    best = (-1, None)
    for dx in (-1, 0, 1):                                     # the keystone can leave the best single scale a key off:
        for dy in (-1, 0, 1):                                 # each neighbour placing refined, and kept if more keys
            g = start @ np.array([[1, 0, dx], [0, 1, dy], [0, 0, 1]])   # and marks find each other both ways
            j, d = _nearest(_apply(g, u), marks)
            if (d < 0.25 * pitch).sum() < 6:
                continue
            middle = u[d < 0.25 * pitch].mean(0)             # grown from where the placing already holds: the
            for radius in (5, 9, 14, 99):                      # keystone puts a wide board's far end a key off
                for reach in (0.4, 0.3):
                    j, d = _nearest(_apply(g, u), marks)
                    ok = (d < reach * pitch) & (np.linalg.norm(u - middle, axis=1) <= radius)
                    if ok.sum() >= 6:
                        g = _homography(u[ok], marks[j[ok]])
            q = _apply(g, u)
            both = (_nearest(q, marks)[1] < tolerance * pitch).sum() + (_nearest(marks, q)[1] < tolerance * pitch).sum()
            if both > best[0]:
                best = (both, g)
    g = best[1]
    if g is None:                                             # no placing laid six keys on marks
        return None, 0.0
    _, d = _nearest(_apply(g, u), marks)
    shift = np.eye(3)
    shift[:2, 2] = -low                                       # back to the layout's own u
    return g @ shift, float((d < tolerance * pitch).mean())


def snap(g, centres_u, marks, px_per_mm, reach=0.35, near=4):
    """Per key, how far its cap top lies from where g puts it (px): to its nearest mark if one is within
    reach (a share of the pitch), else the median of its nearest snapped keys' (in u). The lens bends a
    wide board's ends away from any one homography; this follows them."""
    u = np.asarray(centres_u, float)
    q = _apply(g, u)
    j, d = _nearest(q, np.asarray(marks, float))
    ok = d < reach * PITCH_MM * px_per_mm
    out = np.zeros_like(q)
    out[ok] = np.asarray(marks)[j[ok]] - q[ok]
    if ok.any():
        for i in np.flatnonzero(~ok):
            k = np.argsort(np.linalg.norm(u[ok] - u[i], axis=1))[:near]
            out[i] = np.median(out[ok][k], axis=0)
    return out


def cap_boxes(g, keys_u, offsets=None):
    """Each key's cap top (its footprint [x, y, w, h] in u, less the gap) through g, moved by its offset
    (snap): its box in board px."""
    out = []
    for n, (x, y, w, h) in enumerate(keys_u):
        q = _apply(g, [[x + GAP_U / 2, y + GAP_U / 2], [x + w - GAP_U / 2, y + GAP_U / 2], [x + w - GAP_U / 2, y + h - GAP_U / 2], [x + GAP_U / 2, y + h - GAP_U / 2]])
        if offsets is not None:
            q = q + offsets[n]
        out.append((*q.min(0), *q.max(0)))
    return out
