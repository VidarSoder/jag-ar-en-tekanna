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
  board seen upside down or a blank cap is not ambiguous;
- colour: the cap's true colour and its legend's (sRGB, 0-1, after a sigmoid), as the board was made: what the cap
  is, not how it looks in this light (the owner, 2026-11-02: "is it light hitting it weird, or is it actually a
  different colour"). Set against the photo's own average inside the cap top (measured_colour), a cap that only
  looks different (a coloured lamp, the sun, glare) is told from one that is;
- sticker, a head of its own (the owner: "one for color and one for sticker things"): whether a sticker is on the
  cap (a logit), its paper's colour, how much of the cap top it covers (a whole-cap sticker or a small one in a
  corner, as language stickers are), and what is on it (text, a picture, nothing). So a sticker is neither read
  as the cap's colour nor as its printed legend;
- anatomy, what the thing found is (the owner, 2026-11-04: not only "here is a key" but "this is the knob in the Esc
  place", "this cap is missing"): its kind (KINDS: a key, a knob or button in a key's place, or a control on the case:
  knob, dial, roller, scroll wheel, button; the case's controls are found as keys are), its state (STATES: complete,
  cap missing, switch missing, empty) and its role (ROLES, keyboard/1's); logits, a cross-entropy each;
- grid: where it sits in its layout, keyboard/1's x, y, w, h in u (the key grid's top-left key at 0, 0), so a found key
  maps onto the layout without a second model, and a teacher can label real photos key by key.

A key is a peak of the heat map (3 x 3 local maximum above a threshold): its confidence is the peak, its cap
top the quad there. Matching found keys to true ones (score_photo): a pair when the found centre lies within
half a key (the true cap top's own short side) of the true centre, one to one, highest confidence first. A
true key less than half visible is neither wanted nor counted against a finder that finds it.
"""

import json
import math
from pathlib import Path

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
COLOURS = 6                                                   # the cap's colour and its legend's, sRGB 0-1
STICKER = 8                                                   # on (a logit), paper rgb, coverage, what is on it (3 logits)
CONTENT = ("text", "icon", "plain")
# keyboard/1's key kinds, then the case's controls the builder draws (describe.py control_labels; "case-button" is
# features.controls' button, "button" a key's). The order is part of a trained model: append only.
KINDS = ("key", "encoder", "button", "multiway", "touch", "blank", "decal", "knob", "dial", "roller", "scroll-wheel", "case-button")
STATES = ("complete", "cap-missing", "switch-missing", "empty")
ROLES = ("alpha", "modifier", "accent", "space", "function", "nav", "numpad", "macro", "media", "thumb", "system", "other")
ANATOMY = len(KINDS) + len(STATES) + len(ROLES)               # kind, state and role logits, in that order
GRID = 4                                                      # x, y, w, h in u


def hex_rgb(h):
    return [int(h[i:i + 2], 16) / 255 for i in (1, 3, 5)]


def rgb_hex(v):
    return "#" + "".join(f"{round(min(1.0, max(0.0, float(c))) * 255):02x}" for c in v)


class FinderNet(nn.Module):
    """Heat (1 channel), quad (8), colour (6) and sticker (8) at stride 4, from a timm backbone's strides 4-32."""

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
        self.heat, self.quad, self.colour, self.sticker = head(1), head(8), head(COLOURS), head(STICKER)
        nn.init.constant_(self.heat[-1].bias, -4.6)           # most cells are not a key's centre (CenterNet's prior)
        with torch.no_grad():
            self.sticker[-1].bias[0] = -3.0                   # most caps carry no sticker

    def forward(self, x):
        fs = self.body((x - self.mean) / self.std)
        f4, f8, f16, f32 = (l(fs[i]) for l, i in zip(self.lateral, self.taps))
        up = lambda a, b: b + F.interpolate(a, size=b.shape[-2:], mode="bilinear", align_corners=False)   # noqa: E731
        y = self.smooth(up(up(up(f32, f16), f8), f4))
        return self.heat(y), self.quad(y), self.colour(y), self.sticker(y)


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


def anatomy_of(k):
    """A board file's key or control (describe.py key_labels, control_labels) as the anatomy and grid heads learn it:
    (kind, state, role) indices (-1: not known) and its u (x, y, w, h)."""
    kind = ("case-button" if k["control"] == "button" else k["control"]) if k.get("kind") == "control" else k.get("kind", "key")
    return ([KINDS.index(kind) if kind in KINDS else -1, STATES.index(k["state"]) if k.get("state") in STATES else -1,
             ROLES.index(k["role"]) if k.get("role") in ROLES else -1], [float(v) for v in k["u"]] if k.get("u") else None)


def targets(keys, size, ignore=(), colours=None, stickers=None, anatomy=None):
    """Training targets for one photo at `size` input px: heat (H x W), quad offsets (8 x H x W), the quad's
    weight per cell (H x W: the bump's height where this key owns the cell), the heat loss's weight (H x W:
    0 round keys that are hidden, cut off or not to be judged), colour (6 x H x W) and its weights (2 x H x W: the
    cap's, the legend's). keys: cap tops in input px (4 x 2); ignore: quads round which nothing is judged;
    colours: per key (cap rgb or None, legend rgb or None), or None for a photo with no colours known; stickers:
    per key a sticker label (board_labels) or None when not known, or None for the photo. Also returns sticker
    (8 x H x W) and its weights (2 x H x W: whether there is one, and what it is like where there is one). With anatomy
    (per key anatomy_of's pair, or None when not known) also the kind, state and role per cell (3 x H x W, -1 where
    not known), their weight (H x W) and the grid place (4 x H x W) and its weight (H x W)."""
    h = w = size // STRIDE
    heat = np.zeros((h, w), np.float32)
    quad = np.zeros((8, h, w), np.float32)
    qw = np.zeros((h, w), np.float32)
    hw = np.ones((h, w), np.float32)
    col = np.zeros((COLOURS, h, w), np.float32)
    cw = np.zeros((2, h, w), np.float32)
    st = np.zeros((STICKER, h, w), np.float32)
    sw = np.zeros((2, h, w), np.float32)
    an = np.full((3, h, w), -1, np.int64)
    aw = np.zeros((h, w), np.float32)
    gr = np.zeros((GRID, h, w), np.float32)
    gw = np.zeros((h, w), np.float32)
    ys, xs = np.mgrid[0:h, 0:w]
    for q in ignore:
        q = np.asarray(q, float) / STRIDE
        x0, y0 = np.floor(q.min(0) - 1).astype(int)
        x1, y1 = np.ceil(q.max(0) + 1).astype(int)
        hw[max(0, y0):max(0, y1 + 1), max(0, x0):max(0, x1 + 1)] = 0
    for n, q in enumerate(keys):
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
        for part, rgb in enumerate(colours[n] if colours else ()):
            if rgb is not None:
                col[3 * part:3 * part + 3, y0:y1, x0:x1] = np.where(own[None], np.asarray(rgb, np.float32)[:, None, None], col[3 * part:3 * part + 3, y0:y1, x0:x1])
                cw[part, y0:y1, x0:x1] = np.where(own, g, np.where(mine, 0, cw[part, y0:y1, x0:x1]))
            else:
                cw[part, y0:y1, x0:x1] = np.where(mine, 0, cw[part, y0:y1, x0:x1])
        label = stickers[n] if stickers else None
        here = (slice(None), slice(y0, y1), slice(x0, x1))
        sw[here] = np.where(mine[None], 0, sw[here])
        if label is not None:
            v = np.zeros(STICKER, np.float32)
            v[0] = float(label["on"])
            if label["on"]:
                v[1:4] = label["rgb"]
                v[4] = label["cover"]
                v[5 + CONTENT.index(label["content"])] = 1
            st[here] = np.where(own[None], v[:, None, None], st[here])
            sw[0, y0:y1, x0:x1] = np.where(own, g, sw[0, y0:y1, x0:x1])
            if label["on"] and not label.get("clear"):
                sw[1, y0:y1, x0:x1] = np.where(own, g, sw[1, y0:y1, x0:x1])
        what = anatomy[n] if anatomy else None
        aw[y0:y1, x0:x1] = np.where(mine, 0, aw[y0:y1, x0:x1])
        gw[y0:y1, x0:x1] = np.where(mine, 0, gw[y0:y1, x0:x1])
        an[here] = np.where(mine[None], -1, an[here])
        if what is not None:
            an[here] = np.where(own[None], np.asarray(what[0], np.int64)[:, None, None], an[here])
            aw[y0:y1, x0:x1] = np.where(own, g, aw[y0:y1, x0:x1])
            if what[1] is not None:
                gr[here] = np.where(own[None], np.asarray(what[1], np.float32)[:, None, None], gr[here])
                gw[y0:y1, x0:x1] = np.where(own, g, gw[y0:y1, x0:x1])
    if anatomy is not None:
        return heat, quad, qw, hw, col, cw, st, sw, an, aw, gr, gw
    return heat, quad, qw, hw, col, cw, st, sw


def sticker_cover(mark, u):
    """How much of a cap top a sticker mark covers (legends.js draws it: a rounded box 2r wide and 1.4r tall, or a
    circle 2r across, r = size x the top's shorter side / 2), the key's u (x, y, w, h) giving the top's shape."""
    a = (u[2] or 1) / (u[3] or 1)
    w, h = (a, 1.0) if a >= 1 else (1.0, 1 / a)              # the top in units of its shorter side
    d = float(mark.get("size", 0.35))
    if mark.get("shape") == "round":
        return min(1.0, math.pi * d * d / 4 / (w * h)) if d <= min(w, h) else min(1.0, min(d, w) * min(d, h) * 0.9 / (w * h))
    return min(d, w) * min(0.7 * d, h) / (w * h)


def board_labels(folder, seed):
    """A board's keys' colour and sticker labels by index, from boards/<seed>.json (what the board was made of;
    every pass-2 set has them): cap (rgb, the cap under any sticker; None for a key with no cap), legend (rgb; None
    for a cap with nothing printed on it, or hidden under a whole-cap sticker) and sticker: {"on": False}, or on
    with paper rgb, ink rgb, cover (share of the top), content (text, icon, plain), what it says, and clear (film the
    cap shows through); details None when the board's patch for the key is not found by its ISO position or id.
    Also each key's anatomy (anatomy_of), and the case's controls (the board file's "controls", numbered on from the
    keys) with no colours and no sticker. {} when the set has no board files."""
    path = Path(folder) / "boards" / f"{seed}.json"
    if not path.exists():
        return {}
    board = json.loads(path.read_text())
    marks = {}
    for patch in board.get("keyboard", {}).get("keys") or []:
        for m in patch.get("marks") or []:
            if m.get("kind") == "sticker":
                for at in ("iso", "id"):
                    if patch.get(at):
                        marks[(at, patch[at])] = m
    out = {}
    for k in board.get("keys") or []:
        legend = k.get("legend") or {}
        printed = legend.get("main") or legend.get("shift") or k.get("custom")
        sticker = {"on": "sticker" in (k.get("marks") or [])}
        m = marks.get(("iso", k.get("iso"))) or marks.get(("id", k.get("id")))
        if sticker["on"] and m:
            sticker.update({"rgb": hex_rgb(m.get("colour") or "#f4f1e8"), "ink": hex_rgb(m.get("ink") or "#202020"),
                            "cover": round(sticker_cover(m, k.get("u") or [0, 0, 1, 1]), 3),
                            "content": "text" if m.get("text") else "icon" if m.get("icon") else "plain",
                            **({"text": m["text"]} if m.get("text") else {}), **({"icon": m["icon"]} if m.get("icon") else {}),
                            "clear": float(m.get("opacity", 1)) < 0.5})
        elif sticker["on"]:
            sticker = None                                    # on, but what it is like is not known: judged on nothing
        hidden = sticker and sticker["on"] and not sticker["clear"] and sticker["cover"] >= 0.6
        out[k["index"]] = {"cap": hex_rgb(k["cap"]) if k.get("cap") else None,
                           "legend": hex_rgb(k["legendColour"]) if printed and k.get("legendColour") and not hidden else None,
                           "sticker": sticker, "anatomy": anatomy_of(k)}
    for c in board.get("controls") or []:
        out[c["index"]] = {"cap": None, "legend": None, "sticker": {"on": False}, "anatomy": anatomy_of(c)}
    return out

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


def sticker_loss(pred, target, weight):
    """Whether a cap carries a sticker (binary cross-entropy where a key owns the cell), and where one does (and is
    not clear film), its paper's colour and coverage (L1 after a sigmoid) and what is on it (cross-entropy)."""
    on = F.binary_cross_entropy_with_logits(pred[:, 0], target[:, 0], reduction="none")
    detail = (torch.sigmoid(pred[:, 1:5]) - target[:, 1:5]).abs().sum(1) \
        + F.cross_entropy(pred[:, 5:], target[:, 5:].argmax(1), reduction="none")
    return (on * weight[:, 0]).sum() / weight[:, 0].sum().clamp(min=1) + (detail * weight[:, 1]).sum() / weight[:, 1].sum().clamp(min=1)


def colour_loss(pred, target, weight):
    """L1 on the cap's and the legend's colour (sRGB 0-1) where a key owns the cell, each by its own weight."""
    l = (torch.sigmoid(pred) - target).abs()
    cap, legend = l[:, :3].sum(1), l[:, 3:].sum(1)
    return (cap * weight[:, 0]).sum() / weight[:, 0].sum().clamp(min=1) + (legend * weight[:, 1]).sum() / weight[:, 1].sum().clamp(min=1)


def anatomy_loss(pred, an, aw, grid, gr, gw):
    """Kind, state and role (a cross-entropy each, where a key owns the cell and the label is known, weighted by its
    bump) and the grid place (L1 in u, over x, y, w, h, at a tenth: a key half a key off weighs as a fair guess of its kind)."""
    total, at = 0, 0
    for part, n in enumerate((len(KINDS), len(STATES), len(ROLES))):
        target = an[:, part]
        ce = F.cross_entropy(pred[:, at:at + n], target.clamp(min=0), reduction="none")
        w = aw * (target >= 0).float()
        total = total + (ce * w).sum() / w.sum().clamp(min=1)
        at += n
    place = (grid - gr).abs().sum(1)
    return total + 0.1 * (place * gw).sum() / gw.sum().clamp(min=1)


@torch.no_grad()
def decode(heat_logits, quad, threshold=0.3, top=600, colour=None, sticker=None, anatomy=None, grid=None):
    """One photo's keys from the net's outputs (1 x H x W, 8 x H x W, and colour 6 x H x W, sticker 8 x H x W,
    anatomy ANATOMY x H x W, grid 4 x H x W if given): [(quad 4 x 2 in input px, confidence)], or with any of those
    [(quad, confidence, {"cap": rgb, "legend": rgb, "sticker": {"p", "rgb", "cover", "content"}, "kind": (name, p),
    "state": (name, p), "role": (name, p), "u": [x, y, w, h]})], most confident first."""
    h = torch.sigmoid(heat_logits.float())[None]
    keep = (h == F.max_pool2d(h, 3, 1, 1)) & (h > threshold)
    ys, xs = torch.nonzero(keep[0, 0], as_tuple=True)
    scores = h[0, 0, ys, xs]
    order = torch.argsort(scores, descending=True)[:top]
    ys, xs, scores = ys[order], xs[order], scores[order]
    off = quad.float()[:, ys, xs].T.reshape(-1, 4, 2) * QUAD_SCALE
    centres = torch.stack([xs, ys], 1).float()[:, None] * STRIDE + STRIDE / 2
    out = list(zip((centres + off).cpu().numpy(), scores.cpu().numpy().tolist()))
    if colour is None and sticker is None and anatomy is None:
        return out
    extras = [{} for _ in out]
    if colour is not None:
        for e, v in zip(extras, torch.sigmoid(colour.float()[:, ys, xs]).T.cpu().numpy()):
            e.update(cap=v[:3], legend=v[3:])
    if sticker is not None:
        for e, v in zip(extras, sticker.float()[:, ys, xs].T.cpu()):
            e["sticker"] = {"p": float(torch.sigmoid(v[0])), "rgb": torch.sigmoid(v[1:4]).numpy(), "cover": float(torch.sigmoid(v[4])),
                            "content": CONTENT[int(v[5:].argmax())]}
    if anatomy is not None:
        for e, v in zip(extras, anatomy.float()[:, ys, xs].T.cpu()):
            at = 0
            for part, names in (("kind", KINDS), ("state", STATES), ("role", ROLES)):
                p = torch.softmax(v[at:at + len(names)], 0)
                e[part] = (names[int(p.argmax())], float(p.max()))
                at += len(names)
    if grid is not None:
        for e, v in zip(extras, grid.float()[:, ys, xs].T.cpu().numpy()):
            e["u"] = [round(float(x), 2) for x in v]
    return [(q, c, e) for (q, c), e in zip(out, extras)]


def measured_colour(pixels, quad, shrink=0.2):
    """The photo's own average colour inside a cap top (pixels: H x W x 3 uint8; quad in its px), the legend
    left out: the top shrunk toward its centre (no edges, no gap), then the pixels nearest the median colour
    (the legend is the smaller part). sRGB 0-1, or None for a top under a few pixels."""
    from PIL import Image, ImageDraw
    q = np.asarray(quad, float)
    q = q.mean(0) + (q - q.mean(0)) * (1 - shrink)
    h, w = pixels.shape[:2]
    x0, y0 = np.clip(np.floor(q.min(0)).astype(int), 0, [w, h])
    x1, y1 = np.clip(np.ceil(q.max(0)).astype(int) + 1, 0, [w, h])
    if x1 - x0 < 2 or y1 - y0 < 2:
        return None
    mask = Image.new("L", (x1 - x0, y1 - y0), 0)
    ImageDraw.Draw(mask).polygon([tuple(p) for p in q - [x0, y0]], fill=1)
    px = pixels[y0:y1, x0:x1][np.asarray(mask, bool)].astype(np.float32) / 255
    if len(px) < 6:
        return None
    d = np.abs(px - np.median(px, 0)).sum(1)
    return px[d <= np.quantile(d, 0.6)].mean(0)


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


def score_photo(found, truth, ignore=(), threshold=0.5, labels=None):
    """Found keys [(quad, confidence[, extras])] against true cap tops (and quads not judged): counts and
    per-match numbers; with labels (per true key: board_labels' cap, legend, sticker) and found extras (decode),
    each match's colour errors (mean over r, g, b, in 0-255) and sticker calls (on at p >= 0.5). A found key on an
    ignored quad counts neither way."""
    found = [(np.asarray(f[0], float), f[1], f[2] if len(f) > 2 else {}) for f in found if f[1] >= threshold]
    truth = [np.asarray(q, float) for q in truth]
    ignore = [np.asarray(q, float) for q in ignore]
    tc = np.array([q.mean(0) for q in truth]).reshape(-1, 2)
    ts = np.array([short_side(q) for q in truth])
    ic = np.array([q.mean(0) for q in ignore]).reshape(-1, 2)
    isz = np.array([short_side(q) for q in ignore])
    taken = np.zeros(len(truth), bool)
    ious, errs, made_up, cap_err, legend_err, stickers = [], [], 0, [], [], [0, 0, 0]   # stickers: right, made up, missed
    calls = {"kind": [], "state": [], "role": [], "odd": [], "grid": []}   # per match: right or not; odd: a kind not "key"; grid: u error
    for q, _, extra in sorted(found, key=lambda f: -f[1]):
        c = q.mean(0)
        d = np.linalg.norm(tc - c, axis=1) / np.maximum(ts, 1e-6) if len(truth) else np.array([])
        d[taken] = np.inf
        j = int(np.argmin(d)) if len(d) else -1
        if j >= 0 and d[j] <= GATE:
            taken[j] = True
            ious.append(quad_iou(q, truth[j]))
            errs.append(float(d[j]))
            label = labels[j] if labels else None
            if label and "cap" in extra:
                for errors, part in ((cap_err, "cap"), (legend_err, "legend")):
                    if label[part] is not None:
                        errors.append(float(np.abs(np.asarray(label[part]) - extra[part]).mean() * 255))
            if label and label.get("anatomy") and "kind" in extra:
                said = (KINDS.index(extra["kind"][0]), STATES.index(extra["state"][0]), ROLES.index(extra["role"][0]))
                for part, want, got in zip(("kind", "state", "role"), label["anatomy"][0], said):
                    if want >= 0:
                        calls[part].append(want == got)
                if label["anatomy"][0][0] > 0:                # a knob, a button, a case control...: named right?
                    calls["odd"].append(label["anatomy"][0][0] == said[0])
            if label and label.get("anatomy") and label["anatomy"][1] and "u" in extra:
                calls["grid"].append(float(np.abs(np.asarray(extra["u"][:2]) - label["anatomy"][1][:2]).max()))
            if label and label.get("sticker") is not None and "sticker" in extra:
                on, said = label["sticker"]["on"], extra["sticker"]["p"] >= 0.5
                if on or said:
                    stickers[0 if on and said else 1 if said else 2] += 1
        elif len(ignore) and (np.linalg.norm(ic - c, axis=1) / np.maximum(isz, 1e-6)).min() <= GATE:
            continue
        else:
            made_up += 1
    return {"truth": len(truth), "found": int(taken.sum()), "madeUp": made_up, "ious": ious, "errs": errs, "capErr": cap_err, "legendErr": legend_err,
            "stickers": stickers, "calls": calls}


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
            "perfect": round(float(np.mean([r["found"] == r["truth"] and r["madeUp"] == 0 for r in rows])), 4) if rows else None,
            **{f"{k}Colour": round(float(np.median(v)), 1) for k in ("cap", "legend") if len(v := [e for r in rows for e in r.get(f"{k}Err", [])])},
            **sticker_summary(rows), **anatomy_summary(rows)}


def anatomy_summary(rows):
    """Kind, state and role right; odd: the share of keys that are not plain keys (knobs, buttons, the case's controls)
    named right; grid: the median error of a key's place (u, the larger of x and y) and the share within half a key."""
    calls = {k: [c for r in rows for c in (r.get("calls") or {}).get(k, [])] for k in ("kind", "state", "role", "odd", "grid")}
    out = {f"{k}Acc": round(float(np.mean(calls[k])), 4) for k in ("kind", "state", "role") if calls[k]}
    if calls["odd"]:
        out.update(odd=len(calls["odd"]), oddAcc=round(float(np.mean(calls["odd"])), 4))
    if calls["grid"]:
        out.update(gridErr=round(float(np.median(calls["grid"])), 3), gridHalf=round(float(np.mean(np.asarray(calls["grid"]) <= 0.5)), 4))
    return out


def sticker_summary(rows):
    right, made_up, missed = (sum(r.get("stickers", [0, 0, 0])[i] for r in rows) for i in range(3))
    if not right + made_up + missed:
        return {}
    return {"stickers": right + missed, "stickerRecall": round(right / max(1, right + missed), 4),
            "stickerPrecision": round(right / max(1, right + made_up), 4)}


def letterbox(photo, size, fill=GREY):
    """A PIL photo (or mask, with its own fill) padded to a square (centred, grey bars) and shrunk to size; returns it and the map
    (scale, x offset, y offset) from photo px to input px."""
    from PIL import Image
    w, h = photo.size
    side = max(w, h)
    s = size / side
    ox, oy = (side - w) / 2 * s, (side - h) / 2 * s
    canvas = Image.new(photo.mode, (size, size), fill)
    canvas.paste(photo.resize((max(1, round(w * s)), max(1, round(h * s))), Image.BILINEAR), (round(ox), round(oy)))
    return canvas, (s, round(ox), round(oy))


def lr_lambda(steps, warm=500):
    return lambda s: min(1, (s + 1) / warm) * 0.5 * (1 + math.cos(math.pi * min(s, steps) / steps))
