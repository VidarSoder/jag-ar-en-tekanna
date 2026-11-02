"""The key finder: every key in a whole keyboard photo, found directly, with no layout from the library and no
straightened board, so a board nobody has drawn still has its keys found (the owner's ask, 2026-11-02: "reliable
always point out where the keys are", whatever is on the caps).

The photo is letterboxed to a square (as the reader's photos are) and shrunk to INPUT px. A backbone (by default
the big teacher's, ConvNeXt-Large DINOv3, t1-large-dinov3) and a small feature pyramid give a map at stride 4
with, per cell:
- heat: the logit that a key's cap-top centre lies in this cell (CenterNet's Gaussian bumps, sigma a share of
  the key's own short side, so small and wide keys both get a peak);
- quad: the cap top's four corners as offsets from the cell's centre (input px / QUAD_SCALE), in image order:
  the corner nearest the top-left first, then clockwise. Image order, not the key's own back-left first, so a
  board seen upside down or a blank cap is not ambiguous.

A key is a peak of the heat map (3 x 3 local maximum above a threshold): its confidence is the peak, its cap
top the quad there. Matching found keys to true ones (score_photo): a pair when the found centre lies within
half a key (the true cap top's own short side) of the true centre, one to one, highest confidence first. A
true key less than half visible is neither wanted nor counted against a finder that finds it.
"""

import math

import numpy as np
import torch
import torch.nn as nn
import torch.nn.functional as F

INPUT = 1024                                                  # the default; a run says its own (metrics args "input")
STRIDE = 4
QUAD_SCALE = 16.0                                             # quad offsets are learned in units of 16 input px
SEEN = 0.5                                                    # a key at least this visible is one to find
SIGMA = 0.15                                                  # a bump's sigma, a share of the key's short side
GATE = 0.5                                                    # a match: within this share of the true key's short side
GREY = (128, 128, 128)                                        # the letterbox's bars, as the reader's


class FinderNet(nn.Module):
    """Heat (1 channel) and quad (8 channels) at stride 4, from a timm backbone's strides 4-32."""

    def __init__(self, backbone="convnext_large_dinov3", pretrained=True, width=128):
        super().__init__()
        import timm
        from model import TIMM_BACKBONES                     # the reader's backbone names (training/reader/model.py)
        self.body = timm.create_model(TIMM_BACKBONES[backbone], pretrained=pretrained, features_only=True)
        reductions = self.body.feature_info.reduction()
        self.taps = [max(i for i, r in enumerate(reductions) if r == s) for s in (4, 8, 16, 32)]
        channels = [self.body.feature_info.channels()[i] for i in self.taps]
        cfg = self.body.pretrained_cfg
        self.register_buffer("mean", torch.tensor(cfg.get("mean", (0.485, 0.456, 0.406))).view(1, 3, 1, 1), persistent=False)
        self.register_buffer("std", torch.tensor(cfg.get("std", (0.229, 0.224, 0.225))).view(1, 3, 1, 1), persistent=False)
        self.lateral = nn.ModuleList(nn.Conv2d(c, width, 1) for c in channels)
        self.smooth = nn.Sequential(nn.Conv2d(width, width, 3, padding=1), nn.GroupNorm(16, width), nn.ReLU(inplace=True),
                                    nn.Conv2d(width, width, 3, padding=1), nn.GroupNorm(16, width), nn.ReLU(inplace=True))

        def head(out):
            return nn.Sequential(nn.Conv2d(width, width, 3, padding=1), nn.ReLU(inplace=True), nn.Conv2d(width, out, 1))
        self.heat, self.quad = head(1), head(8)
        nn.init.constant_(self.heat[-1].bias, -4.6)           # most cells are not a key's centre (CenterNet's prior)

    def forward(self, x):
        fs = self.body((x - self.mean) / self.std)
        f4, f8, f16, f32 = (l(fs[i]) for l, i in zip(self.lateral, self.taps))
        up = lambda a, b: b + F.interpolate(a, size=b.shape[-2:], mode="bilinear", align_corners=False)   # noqa: E731
        y = self.smooth(up(up(up(f32, f16), f8), f4))
        return self.heat(y), self.quad(y)


def load_body(net, path):
    """The backbone's weights from a trained reader run's model.pt (the teacher's taps.body.*) or a finder's.
    Returns how many tensors were taken."""
    state = torch.load(path, map_location="cpu", weights_only=False)
    state = state.get("net", state)
    own = net.body.state_dict()
    taken = {}
    for prefix in ("taps.body.", "body."):
        taken.update({k[len(prefix):]: v for k, v in state.items() if k.startswith(prefix) and k[len(prefix):] in own
                      and v.shape == own[k[len(prefix):]].shape})
    net.body.load_state_dict(taken, strict=False)
    return len(taken)


def image_order(quad):
    """A quad's corners from the one nearest the top-left (y down), going clockwise as seen."""
    q = np.asarray(quad, float)
    c = q.mean(0)
    angle = np.arctan2(q[:, 1] - c[1], q[:, 0] - c[0])
    start = np.argmin(np.abs((angle + 3 * np.pi / 4 + np.pi) % (2 * np.pi) - np.pi))
    order = np.argsort((angle - angle[start]) % (2 * np.pi))
    return q[order]


def short_side(quad):
    q = np.asarray(quad, float)
    sides = np.linalg.norm(q - np.roll(q, -1, 0), axis=1)
    return float(min(sides[0] + sides[2], sides[1] + sides[3]) / 2)


def targets(keys, size, ignore=()):
    """Training targets for one photo at `size` input px: heat (H x W), quad offsets (8 x H x W), the quad's
    weight per cell (H x W: the bump's height where this key owns the cell), and the heat loss's weight (H x W:
    0 round keys that are hidden, cut off or not to be judged). keys: cap tops in input px (4 x 2); ignore:
    quads round which nothing is judged."""
    h = w = size // STRIDE
    heat = np.zeros((h, w), np.float32)
    quad = np.zeros((8, h, w), np.float32)
    qw = np.zeros((h, w), np.float32)
    hw = np.ones((h, w), np.float32)
    ys, xs = np.mgrid[0:h, 0:w]
    for q in ignore:
        q = np.asarray(q, float) / STRIDE
        x0, y0 = np.floor(q.min(0) - 1).astype(int)
        x1, y1 = np.ceil(q.max(0) + 1).astype(int)
        hw[max(0, y0):max(0, y1 + 1), max(0, x0):max(0, x1 + 1)] = 0
    for q in keys:
        q = image_order(q)
        cx, cy = q.mean(0) / STRIDE
        s = max(0.8, SIGMA * short_side(q) / STRIDE)
        x0, x1, y0, y1 = max(0, int(cx - 3 * s)), min(w, int(cx + 3 * s) + 2), max(0, int(cy - 3 * s)), min(h, int(cy + 3 * s) + 2)
        if x0 >= x1 or y0 >= y1:
            continue
        g = np.exp(-((xs[y0:y1, x0:x1] + 0.5 - cx) ** 2 + (ys[y0:y1, x0:x1] + 0.5 - cy) ** 2) / (2 * s * s))
        ix, iy = int(cx), int(cy)
        if 0 <= iy < h and 0 <= ix < w:                       # the centre's own cell is the peak, exactly 1
            g[iy - y0, ix - x0] = 1.0
        mine = g > heat[y0:y1, x0:x1]
        heat[y0:y1, x0:x1] = np.where(mine, g, heat[y0:y1, x0:x1])
        own = mine & (g > 0.3)
        qw[y0:y1, x0:x1] = np.where(own, g, qw[y0:y1, x0:x1])
        cells = np.stack([xs[y0:y1, x0:x1] + 0.5, ys[y0:y1, x0:x1] + 0.5], -1) * STRIDE
        off = (q[None, None] - cells[:, :, None]).reshape(y1 - y0, x1 - x0, 8).transpose(2, 0, 1) / QUAD_SCALE
        quad[:, y0:y1, x0:x1] = np.where(own[None], off, quad[:, y0:y1, x0:x1])
    return heat, quad, qw, hw


def focal(logits, target, weight):
    """CenterNet's penalty-reduced focal loss, weighted per cell, over the count of peaks."""
    p = torch.sigmoid(logits).clamp(1e-4, 1 - 1e-4)
    pos = target.ge(0.999).float()
    loss = -(pos * (1 - p) ** 2 * torch.log(p) + (1 - pos) * (1 - target) ** 4 * p ** 2 * torch.log(1 - p))
    return (loss * weight).sum() / (pos * weight).sum().clamp(min=1)


def quad_loss(pred, target, weight):
    """Smooth L1 on the quad offsets where a key owns the cell, weighted by its bump."""
    l = F.smooth_l1_loss(pred, target, reduction="none", beta=0.1).sum(1, keepdim=True)
    return (l * weight).sum() / weight.sum().clamp(min=1)


@torch.no_grad()
def decode(heat_logits, quad, threshold=0.3, top=600):
    """One photo's keys from the net's outputs (1 x H x W, 8 x H x W): [(quad 4 x 2 in input px, confidence)],
    most confident first."""
    h = torch.sigmoid(heat_logits.float())[None]
    keep = (h == F.max_pool2d(h, 3, 1, 1)) & (h > threshold)
    ys, xs = torch.nonzero(keep[0, 0], as_tuple=True)
    scores = h[0, 0, ys, xs]
    order = torch.argsort(scores, descending=True)[:top]
    ys, xs, scores = ys[order], xs[order], scores[order]
    off = quad.float()[:, ys, xs].T.reshape(-1, 4, 2) * QUAD_SCALE
    centres = torch.stack([xs, ys], 1).float()[:, None] * STRIDE + STRIDE / 2
    return list(zip((centres + off).cpu().numpy(), scores.cpu().numpy().tolist()))


def _clip(poly, a, b):
    """Sutherland-Hodgman: the part of a convex polygon on the left of the edge a -> b."""
    out = []
    side = lambda p: (b[0] - a[0]) * (p[1] - a[1]) - (b[1] - a[1]) * (p[0] - a[0])   # noqa: E731
    for i in range(len(poly)):
        p, q = poly[i], poly[(i + 1) % len(poly)]
        sp, sq = side(p), side(q)
        if sp >= 0:
            out.append(p)
        if (sp >= 0) != (sq >= 0) and sp != sq:
            t = sp / (sp - sq)
            out.append((p[0] + t * (q[0] - p[0]), p[1] + t * (q[1] - p[1])))
    return out


def _area(poly):
    if len(poly) < 3:
        return 0.0
    x, y = np.asarray(poly, float).T
    return 0.5 * abs(float(np.dot(x, np.roll(y, -1)) - np.dot(y, np.roll(x, -1))))


def quad_iou(a, b):
    """IoU of two convex quads (any corner order)."""
    turn = lambda q: q if np.dot(q[:, 0], np.roll(q[:, 1], -1)) - np.dot(q[:, 1], np.roll(q[:, 0], -1)) > 0 else q[::-1]   # noqa: E731 - positive area
    a, b = turn(image_order(a)), turn(image_order(b))
    inter = [tuple(p) for p in a]
    for i in range(4):
        inter = _clip(inter, b[i], b[(i + 1) % 4])
        if not inter:
            return 0.0
    i = _area(inter)
    u = _area(a) + _area(b) - i
    return i / u if u > 0 else 0.0


def score_photo(found, truth, ignore=(), threshold=0.5):
    """Found keys [(quad, confidence)] against true cap tops (and quads not judged): counts and per-match
    numbers. A found key on an ignored quad counts neither way."""
    found = [(np.asarray(q, float), c) for q, c in found if c >= threshold]
    truth = [np.asarray(q, float) for q in truth]
    ignore = [np.asarray(q, float) for q in ignore]
    tc = np.array([q.mean(0) for q in truth]).reshape(-1, 2)
    ts = np.array([short_side(q) for q in truth])
    ic = np.array([q.mean(0) for q in ignore]).reshape(-1, 2)
    isz = np.array([short_side(q) for q in ignore])
    taken = np.zeros(len(truth), bool)
    ious, errs, made_up = [], [], 0
    for q, _ in sorted(found, key=lambda f: -f[1]):
        c = q.mean(0)
        d = np.linalg.norm(tc - c, axis=1) / np.maximum(ts, 1e-6) if len(truth) else np.array([])
        d[taken] = np.inf
        j = int(np.argmin(d)) if len(d) else -1
        if j >= 0 and d[j] <= GATE:
            taken[j] = True
            ious.append(quad_iou(q, truth[j]))
            errs.append(float(d[j]))
        elif len(ignore) and (np.linalg.norm(ic - c, axis=1) / np.maximum(isz, 1e-6)).min() <= GATE:
            continue
        else:
            made_up += 1
    return {"truth": len(truth), "found": int(taken.sum()), "madeUp": made_up, "ious": ious, "errs": errs}


def summary(rows):
    """Recall, precision, box accuracy over many photos' score_photo rows."""
    t = sum(r["truth"] for r in rows)
    f = sum(r["found"] for r in rows)
    m = sum(r["madeUp"] for r in rows)
    ious = np.array([i for r in rows for i in r["ious"]]) if rows else np.zeros(0)
    errs = np.array([e for r in rows for e in r["errs"]]) if rows else np.zeros(0)
    return {"photos": len(rows), "keys": t, "recall": round(f / max(1, t), 4), "precision": round(f / max(1, f + m), 4),
            "madeUp": m, "iou": round(float(ious.mean()), 4) if len(ious) else None,
            "iou50": round(float((ious >= 0.5).mean()), 4) if len(ious) else None,
            "iou75": round(float((ious >= 0.75).mean()), 4) if len(ious) else None,
            "centreErr": round(float(np.median(errs)), 4) if len(errs) else None,
            "perfect": round(float(np.mean([r["found"] == r["truth"] and r["madeUp"] == 0 for r in rows])), 4) if rows else None}


def letterbox(photo, size, fill=GREY):
    """A PIL photo padded to a square (centred, grey bars) and shrunk to size; returns it and the map
    (scale, x offset, y offset) from photo px to input px."""
    from PIL import Image
    w, h = photo.size
    side = max(w, h)
    s = size / side
    ox, oy = (side - w) / 2 * s, (side - h) / 2 * s
    canvas = Image.new("RGB", (size, size), fill)
    canvas.paste(photo.resize((max(1, round(w * s)), max(1, round(h * s))), Image.BILINEAR), (round(ox), round(oy)))
    return canvas, (s, round(ox), round(oy))


def lr_lambda(steps, warm=500):
    return lambda s: min(1, (s + 1) / warm) * 0.5 * (1 + math.cos(math.pi * min(s, steps) / steps))
