"""Train the cut-out model on this Mac (MPS), scored on the gold set it never trains on.

Data: the accepted real photos (labels.jsonl: teacher or LVIS masks, each reviewed), and the
synthetic photos (synth/: exact masks of the middle mug among clutter and occluders),
letterboxed once into uint8 arrays that live on the GPU (or with --data-on-host in main memory, a
batch at a time to the GPU; on CUDA --amp runs the forward pass in bfloat16). Every batch is a mix of both
(--synth-share), augmented on the GPU: random scale and crop, flips, colour jitter, blur;
real photos are also sometimes pasted onto a generated background (copy-paste), so the
model learns the mug, not the setting. Synthetic ones never are: their clutter is the point.
With --occlude, a share of each batch also gets something painted in front of the mug (a
tape measure, a spoon or pen, fingers, a patch of another photo), and those pixels leave the
target: the model learns to mark the mug it can see, so the reader can tell where something
covers it. Every check then also scores the gold set with a tape-like band in front
(as eval/run-gold.mjs --occlude does); the best checkpoint is the best on both.
--init starts from a trained run's weights (a fine-tune) instead of ImageNet's.
--read <weight> also teaches the same network the reading model's job (model.py read=N: tilt,
base and rim points, profile, handle, kind), one model in place of two: every step adds a batch
of synthetic scenes with their exact reading (train-reading.py scene_sample, batch, loss_fn) and
real photos with their kind and handle side (labels.jsonl), photo only, no mask given.

Steady and resumable: every 100 steps the whole state (weights, optimiser, schedule, random
generator, step, best so far, history) goes to runs/<name>/checkpoint.pt, written to a
temporary file first so a crash mid-save cannot spoil it; --resume carries on from there. A
heartbeat line every 50 steps gives seconds per step and memory, so a stall shows
(supervise.py watches it and restarts from the checkpoint).

Each run writes runs/<name>/: model.pt (best on gold), model.onnx, metrics.json with the
gold IoU over time and the time spent per stage. Run it through the time log:

    time-tracking/bin/timelog run --activity "mug-from-photo: training <name>" -- \\
      mug-from-photo/training/.venv/bin/python mug-from-photo/training/train-cutout.py --name <name> [--steps 4000]
"""

import argparse
import contextlib
import importlib.util
import json
import math
import os
import random
import resource
import sys
import time
from pathlib import Path
from urllib.parse import unquote

import numpy as np
import torch
import torch.nn.functional as F
from PIL import Image
from scipy import ndimage

from model import INPUT, TIMM_BACKBONES, CutoutNet, load_run

HERE = Path(__file__).resolve().parent
GOLD = HERE.parent / "eval" / "gold"
PREP = 320  # stored size; batches are random crops/scales down to INPUT


def letterbox(img, size, fill=None):
    """Fit the longest side to `size`, pad the rest by repeating the edge pixels (or `fill`)."""
    w, h = img.size
    s = size / max(w, h)
    img = img.resize((max(1, round(w * s)), max(1, round(h * s))), Image.BILINEAR)
    arr = np.array(img)
    pad_y, pad_x = size - arr.shape[0], size - arr.shape[1]
    pads = ((pad_y // 2, pad_y - pad_y // 2), (pad_x // 2, pad_x - pad_x // 2)) + ((0, 0),) * (arr.ndim - 2)
    return np.pad(arr, pads, mode="constant", constant_values=fill) if fill is not None else np.pad(arr, pads, mode="edge")


def largest_piece(mask):
    """The teacher marks whatever stands out; the mug is its largest piece."""
    labels, n = ndimage.label(mask)
    return mask if n < 2 else labels == (np.argmax(np.bincount(labels.ravel())[1:]) + 1)


def load(entries, photo_of, mask_of, size, clean=lambda e: False, handle_of=None, parts=1, opening_of=None):
    """Photos and masks; with parts=2 the masks get a second channel, the handle's pixels, and
    with parts=3 a third, the opening's (what is seen through the rim); from handle_of's and
    opening_of's masks, or none where they are not given: the real photos."""
    # Filled in place, already channels-first: a list then np.stack and a permuted copy held the
    # whole set two or three times over while loading (14.7 of 15 GB on the RTX 5070's WSL).
    images = np.empty((len(entries), 3, size, size), np.uint8)
    masks = np.empty((len(entries), parts, size, size), bool)
    for k, e in enumerate(entries):
        images[k] = letterbox(Image.open(photo_of(e)).convert("RGB"), size).transpose(2, 0, 1)
        mask = letterbox(Image.open(mask_of(e)).convert("L"), size, fill=0) > 127
        mask = largest_piece(mask) if clean(e) else mask
        masks[k, 0] = mask
        if parts >= 2:
            part = lambda of: letterbox(Image.open(of(e)).convert("L"), size, fill=0) > 127 if of else np.zeros_like(mask)  # noqa: E731
            masks[k, 1] = part(handle_of) & mask
            if parts == 3:
                masks[k, 2] = part(opening_of) & mask
    return torch.from_numpy(images), torch.from_numpy(masks)


def backgrounds(n, size, device, gen):
    """Generated backgrounds, the whole batch at once: smooth gradients in random colours,
    some with stripes (tiles, boards) or a wood-like grain, all with a little grain."""
    rand = lambda *shape: torch.rand(*shape, device=device, generator=gen)
    yy, xx = torch.meshgrid(torch.linspace(0, 1, size, device=device), torch.linspace(0, 1, size, device=device), indexing="ij")
    c1, c2, a = rand(n, 3, 1, 1), rand(n, 3, 1, 1), rand(n, 1, 1, 1) * math.pi
    t = (xx * torch.cos(a) + yy * torch.sin(a)).clamp(0, 1)
    img = c1 * (1 - t) + c2 * t
    kind = torch.randint(0, 3, (n, 1, 1, 1), device=device, generator=gen)
    along = torch.where(rand(n, 1, 1, 1) < 0.5, xx, yy)
    stripes = 0.85 + 0.15 * torch.sign(torch.sin((4 + 20 * rand(n, 1, 1, 1)) * math.pi * along))
    grain = 0.85 + 0.15 * torch.sin((30 + 80 * rand(n, 1, 1, 1)) * yy + 3 * torch.sin(6 * xx))
    img = img * torch.where(kind == 1, stripes, torch.where(kind == 2, grain, torch.ones_like(grain)))
    return (img + 0.04 * torch.randn(img.shape, device=device, generator=gen)).clamp(0, 1)


def page_crop_grid(m, n, dev, gen, jitter=True):
    """The sampling grid of the page's second pass (cutout-net.js cropFor): the cup's box plus a
    sixth of its size on each side, the longer side fitted to the input, the rest the crop's
    edge pixels repeated. m: N×C×S×S float masks (the cup first). Jittered as a first pass's box
    would be. Also the box itself (normalised -1..1), and which rows had a cup at all."""
    cup = m[:, 0] > 0.5
    S = cup.shape[-1]
    rows, cols = cup.any(2), cup.any(1)  # N×S: which rows / columns hold cup
    has = rows.any(1)
    idx = torch.arange(S, device=dev).float()
    big = torch.full_like(idx, 1e9)
    y0 = torch.where(rows, idx, big).amin(1); y1 = torch.where(rows, idx, -big).amax(1)
    x0 = torch.where(cols, idx, big).amin(1); x1 = torch.where(cols, idx, -big).amax(1)
    w, h = (x1 - x0 + 1).clamp(min=1), (y1 - y0 + 1).clamp(min=1)
    k = (lambda: 1 + 0.35 * (torch.rand(n, device=dev, generator=gen) - 0.5) * 2) if jitter else (lambda: torch.ones(n, device=dev))
    mx, my = w / 6 * k(), h / 6 * k()
    sx, sy = (w * 0.06 * (torch.rand(n, device=dev, generator=gen) - 0.5) * 2, h * 0.06 * (torch.rand(n, device=dev, generator=gen) - 0.5) * 2) if jitter else (0, 0)
    bx0, bx1 = (x0 - mx + sx).clamp(0, S), (x1 + 1 + mx + sx).clamp(0, S)
    by0, by1 = (y0 - my + sy).clamp(0, S), (y1 + 1 + my + sy).clamp(0, S)
    to_n = lambda v: v / S * 2 - 1  # noqa: E731  pixel edge -> normalised
    box = torch.stack([to_n(bx0), to_n(by0), to_n(bx1), to_n(by1)], 1)
    cx, cy = (box[:, 0] + box[:, 2]) / 2, (box[:, 1] + box[:, 3]) / 2
    half = torch.maximum(box[:, 2] - box[:, 0], box[:, 3] - box[:, 1]) / 2
    zero = torch.zeros_like(half)
    theta = torch.stack([torch.stack([half, zero, cx], 1), torch.stack([zero, half, cy], 1)], 1)
    grid = F.affine_grid(theta, (n, 1, INPUT, INPUT), align_corners=False)
    eps = 1 / S
    gx = torch.minimum(torch.maximum(grid[..., 0], (box[:, 0] + eps).view(n, 1, 1)), (box[:, 2] - eps).view(n, 1, 1))
    gy = torch.minimum(torch.maximum(grid[..., 1], (box[:, 1] + eps).view(n, 1, 1)), (box[:, 3] - eps).view(n, 1, 1))
    return torch.stack([gx, gy], -1), box, half, has


def shade(x, gen, share):
    """Hard side light on that share of the batch: the photo darkened towards one side (any
    direction, down to 20-60 % of its brightness over a soft edge), the mask left as it was, so
    a cup's own shaded part (a handle's underside, a base in shadow) stays cup. The large cut-outs
    dropped exactly those parts (mustard-tall, diner-dark in the gold set)."""
    n, dev, size = x.shape[0], x.device, x.shape[-1]
    rand = lambda *shape: torch.rand(*shape, device=dev, generator=gen)  # noqa: E731
    yy, xx = torch.meshgrid(torch.linspace(0, 1, size, device=dev), torch.linspace(0, 1, size, device=dev), indexing="ij")
    a = rand(n, 1, 1) * 2 * math.pi
    t = (xx - 0.5) * torch.cos(a) + (yy - 0.5) * torch.sin(a) + 0.5
    ramp = ((t - (0.35 + 0.3 * rand(n, 1, 1))) / (0.1 + 0.3 * rand(n, 1, 1))).clamp(0, 1)
    dark = 0.2 + 0.4 * rand(n, 1, 1)
    pick = (rand(n, 1, 1) < share).float()
    return x * (1 - pick * (1 - dark) * ramp).unsqueeze(1)


def augment(images, masks, gen, paste_prob=0.5, occlude_share=0.0, page_crop=0.0, shade_share=0.0):
    """images uint8 N×3×PREP×PREP, masks bool N×1×PREP×PREP, on the GPU -> float batch at INPUT.
    page_crop: that share framed as the page's second pass frames a cup (page_crop_grid);
    shade_share: that share under hard side light (shade)."""
    n, dev = images.shape[0], images.device
    x, m = images.float() / 255, masks.float()
    # random scale and crop via an affine grid (zoom 0.75–1.25, shift, small rotation)
    s = 0.75 + 0.5 * torch.rand(n, device=dev, generator=gen)
    r = (torch.rand(n, device=dev, generator=gen) - 0.5) * 0.2
    tx, ty = (torch.rand(n, device=dev, generator=gen) - 0.5) * 0.3, (torch.rand(n, device=dev, generator=gen) - 0.5) * 0.3
    flip = torch.where(torch.rand(n, device=dev, generator=gen) < 0.5, -1.0, 1.0)
    theta = torch.stack([torch.stack([s * torch.cos(r) * flip, -s * torch.sin(r), tx], 1), torch.stack([s * torch.sin(r) * flip, s * torch.cos(r), ty], 1)], 1)
    grid = F.affine_grid(theta, (n, 3, INPUT, INPUT), align_corners=False)
    if page_crop:
        pgrid, _, _, has = page_crop_grid(m, n, dev, gen)
        pick = (torch.rand(n, device=dev, generator=gen) < page_crop) & has
        grid = torch.where(pick.view(n, 1, 1, 1), pgrid, grid)
    x = F.grid_sample(x, grid, padding_mode="border", align_corners=False)
    m = (F.grid_sample(m, grid, padding_mode="zeros", align_corners=False) > 0.5).float()
    # copy-paste onto a generated background
    paste = (torch.rand(n, 1, 1, 1, device=dev, generator=gen) < paste_prob).float()
    bg = backgrounds(n, INPUT, dev, gen)
    soft = F.avg_pool2d(m[:, :1], 3, 1, 1)
    x = paste * (x * soft + bg * (1 - soft)) + (1 - paste) * x
    if occlude_share:
        x, m = occlude(x, m, gen, occlude_share)
    if shade_share:
        x = shade(x, gen, shade_share)
    # colour jitter: brightness, contrast, saturation, a colour cast
    b = 0.75 + 0.5 * torch.rand(n, 1, 1, 1, device=dev, generator=gen)
    c = 0.7 + 0.6 * torch.rand(n, 1, 1, 1, device=dev, generator=gen)
    gray = x.mean(1, keepdim=True)
    sat = 0.6 + 0.8 * torch.rand(n, 1, 1, 1, device=dev, generator=gen)
    cast = 1 + 0.08 * torch.randn(n, 3, 1, 1, device=dev, generator=gen)
    x = ((gray + (x - gray) * sat) - 0.5) * c + 0.5
    x = (x * b * cast).clamp(0, 1)
    # sometimes a little blur (phone shake) and noise
    if torch.rand(1, generator=gen, device=dev) < 0.3:
        x = F.avg_pool2d(x, 3, 1, 1)
    x = (x + 0.02 * torch.randn(x.shape, device=dev, generator=gen)).clamp(0, 1)
    return x, m


def occlude(x, m, gen, share):
    """Paint one thing in front of the mug in `share` of the batch; returns the photo and the
    mask of what is still visible. x float N×3×S×S in 0–1, m float N×1×S×S. The thing crosses
    the mug: a band (a tape measure: yellow with ticks, or a plain colour) or a thin rod
    (spoon, pen: a metal gradient or a colour) at an angle, reaching in from one side part way
    or all the way across; or a blob (fingers: skin tones). One in three is textured with a
    patch of another photo in the batch instead. Never more than half the mug is covered."""
    n, _, S, _ = x.shape
    dev = x.device
    rand = lambda *shape: torch.rand(*shape, device=dev, generator=gen)  # noqa: E731
    yy, xx = torch.meshgrid(torch.arange(S, device=dev, dtype=torch.float32), torch.arange(S, device=dev, dtype=torch.float32), indexing="ij")
    area = m[:, :1].sum((1, 2, 3)).clamp(min=1)
    cx, cy = (m[:, 0] * xx).sum((1, 2)) / area, (m[:, 0] * yy).sum((1, 2)) / area
    R = torch.sqrt(area / math.pi)
    v = lambda t: t.view(n, 1, 1)  # noqa: E731
    kind = torch.randint(0, 3, (n,), device=dev, generator=gen)  # 0 band, 1 rod, 2 blob
    # bands lie near level, rods at any angle
    a = torch.where(kind == 0, (rand(n) - 0.5) * 0.8, rand(n) * math.pi)
    side = torch.where(rand(n) < 0.5, -1.0, 1.0)
    ux, uy = torch.cos(a) * side, torch.sin(a) * side
    px, py = xx - v(cx), yy - v(cy)
    along, across = px * v(ux) + py * v(uy), -px * v(uy) + py * v(ux)
    half = torch.where(kind == 0, 0.08 + 0.12 * rand(n), 0.03 + 0.06 * rand(n)) * R
    offset = (rand(n) - 0.5) * 1.6 * R
    reach = torch.where(rand(n) < 0.4, 3 * R, (-0.4 + 1.6 * rand(n)) * R)  # how far across it gets
    line = ((across - v(offset)).abs() < v(half)) & (along > v(-4 * R)) & (along < v(reach))
    # a blob near the mug's edge, as wide as two or three fingers
    d = rand(n) * 2 * math.pi
    bx, by = cx + torch.cos(d) * R * (0.7 + 0.5 * rand(n)), cy + torch.sin(d) * R * (0.7 + 0.5 * rand(n))
    ra, rb, ang = R * (0.25 + 0.3 * rand(n)), R * (0.15 + 0.15 * rand(n)), rand(n) * math.pi
    qx, qy = xx - v(bx), yy - v(by)
    e1, e2 = qx * v(torch.cos(ang)) + qy * v(torch.sin(ang)), -qx * v(torch.sin(ang)) + qy * v(torch.cos(ang))
    blob = (e1 / v(ra)) ** 2 + (e2 / v(rb)) ** 2 < 1
    occ = torch.where(v(kind == 2), blob, line).unsqueeze(1).float()
    covered = (occ * m[:, :1]).sum((1, 2, 3)) / area
    occ = occ * ((rand(n) < share) & (covered > 0.01) & (covered < 0.5)).float().view(n, 1, 1, 1)
    # what it looks like
    base = rand(n, 3, 1, 1)
    tape = torch.tensor([0.93, 0.78, 0.16], device=dev).view(1, 3, 1, 1) * (1 - 0.45 * ((along.unsqueeze(1) % 9) < 1).float())
    metal = (0.55 + 0.35 * torch.cos(across.unsqueeze(1) / v(half).unsqueeze(1).clamp(min=1) * 2.5)) * torch.ones(1, 3, 1, 1, device=dev)
    skin = torch.stack([0.55 + 0.4 * rand(n), 0.38 + 0.3 * rand(n), 0.28 + 0.25 * rand(n)], 1).view(n, 3, 1, 1)
    look = torch.where(v(kind == 0).unsqueeze(1), torch.where((rand(n) < 0.5).view(n, 1, 1, 1), tape, base),
                       torch.where(v(kind == 1).unsqueeze(1), torch.where((rand(n) < 0.6).view(n, 1, 1, 1), metal, base), skin))
    look = torch.where((rand(n) < 0.33).view(n, 1, 1, 1), x.roll(1, 0).flip(3), look)
    look = (look * (0.85 + 0.15 * torch.cos(along.unsqueeze(1) * 0.05)) + 0.03 * torch.randn(x.shape, device=dev, generator=gen)).clamp(0, 1)
    soft = F.avg_pool2d(occ, 3, 1, 1)
    return x * (1 - soft) + look * soft, m * (1 - occ)


def two_pass_iou(net, images, masks, batch=8):
    """Gold read as the page reads it (cutout-net.js cutOutParts): the whole photo at INPUT, then,
    unless the cup already fills 70 % of it, a crop round the cup (a sixth more on each side) at
    the full INPUT, whose answer replaces the first one inside the crop; a handle output adds to
    the cup. images uint8 N×3×S×S at a size larger than INPUT, masks bool N×1×S×S."""
    net.eval()
    out = []
    with torch.no_grad():
        for i in range(0, len(images), batch):
            x, g = images[i:i + batch].float() / 255, masks[i:i + batch, :1].float()
            n, S = x.shape[0], x.shape[-1]
            cup = lambda logits: (torch.sigmoid(logits[:, :2]) > 0.5).any(1, keepdim=True).float() if logits.shape[1] > 1 else (torch.sigmoid(logits[:, :1]) > 0.5).float()  # noqa: E731
            first = cup(F.interpolate(net(F.interpolate(x, size=(INPUT, INPUT), mode="bilinear", align_corners=False)), size=(S, S), mode="bilinear", align_corners=False))
            grid, box, half, has = page_crop_grid(first, n, x.device, None, jitter=False)
            close = cup(net(F.grid_sample(x, grid, padding_mode="border", align_corners=False)))
            # back into the photo: each pixel inside the box reads the close answer where it fell
            ys, xs = torch.meshgrid(torch.linspace(-1 + 1 / S, 1 - 1 / S, S, device=x.device), torch.linspace(-1 + 1 / S, 1 - 1 / S, S, device=x.device), indexing="ij")
            cx, cy = ((box[:, 0] + box[:, 2]) / 2).view(n, 1, 1), ((box[:, 1] + box[:, 3]) / 2).view(n, 1, 1)
            back = torch.stack([(xs - cx) / half.view(n, 1, 1), (ys - cy) / half.view(n, 1, 1)], -1)
            near = (F.grid_sample(close, back, mode="nearest", align_corners=False) > 0.5).float()
            inside = ((xs >= box[:, 0].view(n, 1, 1)) & (xs <= box[:, 2].view(n, 1, 1)) & (ys >= box[:, 1].view(n, 1, 1)) & (ys <= box[:, 3].view(n, 1, 1))).unsqueeze(1)
            fills = (torch.maximum(box[:, 2] - box[:, 0], box[:, 3] - box[:, 1]) / 2 >= 0.7) | ~has
            use = inside & ~fills.view(n, 1, 1, 1)
            p = torch.where(use, near, first) > 0.5
            gg = g > 0.5
            out.append(((p & gg).sum((1, 2, 3)).float() / (p | gg).sum((1, 2, 3)).float().clamp(min=1)).cpu())
    net.train()
    return torch.cat(out).numpy()


def test_marks():
    """What names a photo the models are tested on (the gold sets, main, wide, refuse and extra, and the page's
    examples): their file names on Wikimedia Commons and their Flickr ids. A training photo
    named the same is left out, so a test never sees a photo it was trained on."""
    entries = json.loads((GOLD / "gold.json").read_text())
    entries = entries.get("mugs", []) + entries.get("wide", []) + entries.get("refuse", []) + entries.get("extra", [])
    entries += json.loads((HERE.parent / "app" / "examples" / "manifest.json").read_text())
    marks = set()
    for e in entries:
        src = unquote(e.get("source") or "")
        tail = src.rstrip("/").split("/")[-1].replace("File:", "")
        if "." in tail and len(tail) >= 8:
            marks |= {tail, tail.replace(" ", "_"), tail.replace("_", " ")}
        for part in src.split("/"):
            if part.isdigit() and len(part) >= 8:
                marks.add(part)
    return marks


def gold_band(images, masks):
    """The gold photos with the harness's band (eval/run-gold.mjs --occlude): 8 % of the mug's
    height, 55 % of the way down, from beyond its left side to 65 % across, tape yellow.
    uint8 images and bool masks in, the same out, the masks without the band."""
    images, masks = images.clone(), masks.clone()
    for i in range(images.shape[0]):
        ys, xs = torch.nonzero(masks[i, 0], as_tuple=True)
        y0, y1, x0, x1 = int(ys.min()), int(ys.max()), int(xs.min()), int(xs.max())
        h, w = y1 - y0, x1 - x0
        top = round(y0 + 0.55 * h)
        rows, cols = slice(top, round(top + 0.08 * h)), slice(max(0, round(x0 - 0.3 * w)), round(x0 + 0.65 * w))
        images[i, :, rows, cols] = torch.tensor([236, 200, 40], dtype=images.dtype, device=images.device).view(3, 1, 1)
        masks[i, :, rows, cols] = False
    return images, masks


def save(obj, path):
    """Write to a temporary file, then rename: a crash mid-save leaves the old file whole."""
    tmp = path.with_suffix(".tmp")
    torch.save(obj, tmp)
    os.replace(tmp, path)


def loss_fn(logits, target):
    bce = F.binary_cross_entropy_with_logits(logits, target)
    p = torch.sigmoid(logits)
    dice = 1 - (2 * (p * target).sum((1, 2, 3)) + 1) / (p.sum((1, 2, 3)) + target.sum((1, 2, 3)) + 1)
    return bce + dice.mean()


def handle_band(cup, handle, edge=5, near=21):
    """The cup's outline where the handle is: pixels within edge/2 of the cup mask's edge and
    within near/2 of the handle. The 3D handle is read from that outline (photo-reader.js
    readHandle: what sticks out beyond the fitted body), not from where the handle output
    stops and the body begins, which the labels draw arbitrarily."""
    ring = (F.max_pool2d(cup, edge, 1, edge // 2) + F.max_pool2d(-cup, edge, 1, edge // 2)) > 0
    return ring & (F.max_pool2d(handle, near, 1, near // 2) > 0)


@torch.no_grad()
def handle_outline_iou(net, images, masks, batch=16):
    """The cup's outline round the handle, on the held-out scenes where a handle shows: the cup
    (cup or handle output) against the true cup, inside the handle grown by a sixth of the input."""
    net.eval()
    out, grow = [], INPUT // 6 * 2 + 1
    for i in range(0, len(images), batch):
        x, m = images[i:i + batch].float() / 255, masks[i:i + batch].float()
        shown = m[:, 1].flatten(1).sum(1) > 50
        if not shown.any():
            continue
        p = (torch.sigmoid(net(x[shown])[:, :2]) > 0.5).any(1)
        area = F.max_pool2d(m[shown, 1:2], grow, 1, grow // 2)[:, 0] > 0
        t = m[shown, 0] > 0.5
        out.append(((p & t & area).sum((1, 2)).float() / ((p | t) & area).sum((1, 2)).float().clamp(min=1)).cpu())
    net.train()
    return torch.cat(out) if out else torch.zeros(0)


@torch.no_grad()
def gold_iou(net, images, masks, channel=0, batch=16):
    # In batches and without gradients: all the held-out scenes at once ran the Pro's GPU out of
    # memory (v18hoL, 2026-10-29, 16 GB by step 1,500).
    net.eval()
    out = []
    with torch.no_grad():
        for i in range(0, len(images), batch):
            x = F.interpolate(images[i:i + batch].float() / 255, size=(INPUT, INPUT), mode="bilinear", align_corners=False)
            p = torch.sigmoid(net(x)[:, channel:channel + 1]) > 0.5
            g = F.interpolate(masks[i:i + batch, channel:channel + 1].float(), size=(INPUT, INPUT), mode="nearest") > 0.5
            inter = (p & g).sum((1, 2, 3)).float()
            union = (p | g).sum((1, 2, 3)).float()
            out.append((inter / union.clamp(min=1)).cpu())
    net.train()
    return torch.cat(out).numpy()


def main():
    global INPUT
    ap = argparse.ArgumentParser()
    ap.add_argument("--name", required=True)
    ap.add_argument("--steps", type=int, default=4000)
    ap.add_argument("--batch", type=int, default=32)
    ap.add_argument("--lr", type=float, default=3e-3)
    ap.add_argument("--seed", type=int, default=7)
    ap.add_argument("--synth-share", type=float, default=0.5, help="share of each batch from the synthetic photos")
    ap.add_argument("--max-hidden", type=float, default=0.4, help="leave out synthetic mugs covered more than this")
    ap.add_argument("--max-synth", type=int, default=8000, help="an even sample of the synthetic photos, so they fit in memory")
    ap.add_argument("--labels", default="labels.jsonl", help="the real photos' labels (in training/); only status accepted is used")
    ap.add_argument("--recent-from", type=int, default=32000, help="the first seed --recent-share draws from")
    ap.add_argument("--recent-share", type=float, default=0.0, help="share of the synthetic sample from seeds at --recent-from and later")
    ap.add_argument("--contiguous", action="store_true", help="keep tensors in the plain layout: on macOS 14 (the MacBook Pro) MPS gets "
                    "the channels-last backward pass wrong, by up to 10^5 in the decoder, and the run collapses")
    ap.add_argument("--data-on-host", action="store_true", help="keep the training photos in main memory and send each batch to the "
                    "GPU (for a card with little memory, e.g. 12 GB, or a larger --max-synth); the gold and held-out sets stay on the GPU")
    ap.add_argument("--resample-every", type=int, default=0, help="every this many steps, a new sample of --max-synth synthetic "
                    "photos from all of them (the held-out ones never), so a long run sees them all at the same memory")
    ap.add_argument("--shade", type=float, default=0.0, help="share of each batch under hard side light (shade(): one side darkened, the mask kept)")
    ap.add_argument("--handle-edge", type=float, default=0.0, help="weight of an extra loss on the cup's outline round the "
                    "handle (handle_band), in the synthetic rows: that outline is what the 3D handle is read from")
    ap.add_argument("--amp", action="store_true", help="on CUDA, the forward pass in bfloat16 (autocast): faster on NVIDIA cards; ignored elsewhere")
    ap.add_argument("--occlude", type=float, default=0.0, help="share of each batch with something painted in front of the mug")
    ap.add_argument("--init", default="", help="start from this run's weights (runs/<name>/model-last.pt if it kept them, else model.pt)")
    ap.add_argument("--backbone", default="mnv3s", choices=["mnv3s", "mnv3l", "mnv4s", *TIMM_BACKBONES], help="the encoder (model.py BACKBONES, TIMM_BACKBONES); --init must have the same")
    ap.add_argument("--input", type=int, default=INPUT, help="the side the model sees, px (256; the photos are stored at PREP, 320)")
    ap.add_argument("--resume", action="store_true", help="carry on from runs/<name>/checkpoint.pt if there is one")
    ap.add_argument("--handles", type=float, default=0.0, help="also learn the handle's pixels (a second output), with this weight "
                    "on its loss: from the synthetic scenes' handle masks (synth/make-synth.mjs), so only scenes that have one are used")
    ap.add_argument("--openings", type=float, default=0.0, help="also learn the opening's pixels, what is seen through the rim (a third "
                    "output, after the handle's), with this weight on its loss: from the synthetic scenes' opening masks")
    ap.add_argument("--page-crop", type=float, default=0.0, help="this share of each batch framed as the page's second pass frames a cup")
    ap.add_argument("--keep-every", type=int, default=0, help="also keep the weights every this many steps (runs/<name>/steps/<step>.pt), to score each through the whole app afterwards")
    ap.add_argument("--two-pass", action="store_true", help="choose the checkpoint by gold read in the page's two passes")
    ap.add_argument("--read", type=float, default=0.0, help="also learn the reading (one model for both jobs), with this weight on its loss")
    ap.add_argument("--read-batch", type=int, default=32, help="with --read: reading photos per step, a quarter of them real")
    ap.add_argument("--read-scenes", type=int, default=6000, help="with --read: synthetic scenes with an exact reading, an even sample (scene_sample)")
    args = ap.parse_args()
    INPUT = args.input  # every function here reads it from the module
    timings, t0 = {}, time.time()
    torch.manual_seed(args.seed)
    dev = torch.device("cuda" if torch.cuda.is_available() else "mps" if torch.backends.mps.is_available() else "cpu")
    run = HERE / "runs" / args.name
    run.mkdir(parents=True, exist_ok=True)
    parts = 3 if args.openings else 2 if args.handles else 1

    # The real photos: every accepted label (labeling/build-labels.py), whatever its source.
    labels = [json.loads(l) for l in (HERE / args.labels).read_text().splitlines() if l.strip()]
    manifest = [r for r in labels if r["status"] == "accepted"]
    marks = test_marks()
    tested = [r for r in manifest if any(mk in unquote(json.dumps(r, ensure_ascii=False)) for mk in marks)]
    manifest = [r for r in manifest if r not in tested]
    print(f"{len(tested)} training photos left out: they are test photos ({', '.join(r['id'] for r in tested)})", flush=True)
    images, masks = load(manifest, lambda r: HERE / "data" / r["photo"], lambda r: HERE / "data" / r["mask"], PREP,
                         clean=lambda r: r["mask_from"].startswith("teacher"), parts=parts)
    synth_dir = HERE / "data" / "synth"
    scenes = [json.loads(l) for l in (synth_dir / "scenes.jsonl").read_text().splitlines()] if (synth_dir / "scenes.jsonl").exists() else []
    scenes = [sc for sc in scenes if sc.get("hidden", 0) <= args.max_hidden and sc["visible"] > 0.01]
    if args.handles or args.openings:
        need = ["handles"] + (["openings"] if args.openings else [])
        scenes = [sc for sc in scenes if all((synth_dir / d / f"{sc['id']}.png").exists() for d in need)]
    even = lambda xs, n: [xs[round(i * len(xs) / n)] for i in range(n)] if len(xs) > n else xs
    # --recent-share: that share of the sample from seeds at --recent-from and later (new kinds
    # of scenes, e.g. shadows and reflections from 32000), which an even sample would hardly hold.
    recent = [sc for sc in scenes if args.recent_share and sc["seed"] >= args.recent_from]
    older = [sc for sc in scenes if sc["seed"] < args.recent_from] if recent else scenes
    n_recent = min(len(recent), round(args.recent_share * args.max_synth)) if recent else 0
    scenes = even(recent, n_recent) + even(older, args.max_synth - n_recent)
    # Every 20th synthetic photo is held out: a check on clutter and occluders, which the
    # real gold set hardly has. (Gold still decides the best checkpoint.)
    held = [sc for sc in scenes if sc["seed"] % 20 == 0]
    scenes = [sc for sc in scenes if sc["seed"] % 20 != 0]

    def resample(k):
        """--resample-every's k-th sample: the same shares, drawn at random from every synthetic
        photo but the held-out kind (seed divisible by 20, never trained on)."""
        rng = random.Random(args.seed * 100003 + k)
        pool_recent, pool_older = [sc for sc in recent if sc["seed"] % 20], [sc for sc in older if sc["seed"] % 20]
        return rng.sample(pool_recent, min(n_recent, len(pool_recent))) + rng.sample(pool_older, min(args.max_synth - n_recent, len(pool_older)))
    synth_file = (lambda sc: synth_dir / "photos" / f"{sc['id']}.jpg"), (lambda sc: synth_dir / "masks" / f"{sc['id']}.png")
    handle_file = (lambda sc: synth_dir / "handles" / f"{sc['id']}.png") if parts >= 2 else None
    opening_file = (lambda sc: synth_dir / "openings" / f"{sc['id']}.png") if parts == 3 else None
    simages, smasks = load(scenes, *synth_file, PREP, handle_of=handle_file, parts=parts, opening_of=opening_file) if scenes else (None, None)
    vimages, vmasks = load(held, *synth_file, INPUT, handle_of=handle_file, parts=parts, opening_of=opening_file) if held else (None, None)
    gold = json.loads((GOLD / "gold.json").read_text())["mugs"]
    gimages, gmasks = load(gold, lambda g: GOLD / g["photo"], lambda g: GOLD / "masks" / f"{g['id']}.png", INPUT)
    g2images, g2masks = load(gold, lambda g: GOLD / g["photo"], lambda g: GOLD / "masks" / f"{g['id']}.png", 512)  # for the page's two passes
    # Training photos on the GPU, or with --data-on-host in (pinned) main memory, a batch at a time
    host = (lambda t: t.pin_memory() if dev.type == "cuda" else t) if args.data_on_host else (lambda t: t.to(dev))
    images, masks, gimages, gmasks = host(images), host(masks), gimages.to(dev), gmasks.to(dev)
    oimages, omasks = gold_band(gimages, gmasks)
    g2images, g2masks = g2images.to(dev), g2masks.to(dev)
    o2images, o2masks = gold_band(g2images, g2masks)
    if scenes:
        simages, smasks = host(simages), host(smasks)
    if held:
        vimages, vmasks = vimages.to(dev), vmasks.to(dev)
    n_synth = round(args.batch * args.synth_share) if scenes else 0
    if args.read:
        # the reading model's data and loss, as train-reading.py has them; the test photos left out here too
        spec = importlib.util.spec_from_file_location("train_reading", HERE / "train-reading.py")
        tr = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(tr)
        tr.INPUT = INPUT
        read_train, read_held = tr.scene_sample(args.read_scenes)
        rx, rm, ry = tr.load(read_train)
        rhx, rhm, rhy = (a.to(dev) for a in tr.load(read_held))
        real_labels = [json.loads(l) for l in (HERE / "labels.jsonl").read_text().splitlines() if l.strip()]
        real_labels = [r for r in real_labels if r["status"] == "accepted" and not any(mk in unquote(json.dumps(r, ensure_ascii=False)) for mk in marks)
                       and (HERE / "data" / r["photo"]).exists() and (HERE / "data" / r["mask"]).exists()]  # the M3 lacks the LVIS ones
        qx, qm, qy = tr.load_real([r for i, r in enumerate(real_labels) if i % 10])
        qhx, qhm, qhy = (a.to(dev) for a in tr.load_real([r for i, r in enumerate(real_labels) if not i % 10]))
        rx, rm, ry, qx, qm, qy = host(rx), host(rm), ry.to(dev), host(qx), host(qm), qy.to(dev)
        args.read_outputs = tr.N_OUT
        print(f"reading: {len(read_train)} scenes, {len(read_held)} held out; {qx.shape[0]} real photos, {qhx.shape[0]} held out", flush=True)
        read_history = []
    timings["data"] = round(time.time() - t0, 1)
    print(f"{len(manifest)} training photos, {len(scenes)} synthetic ({n_synth} per batch), {len(gold)} gold; data ready in {timings['data']} s on {dev}", flush=True)

    # with --init its weights replace ImageNet's, so those are not fetched (a machine whose download
    # cache is away, as the Pro's on the SSD, can still fine-tune)
    net = CutoutNet(pretrained=not args.init, backbone=args.backbone, parts=parts, read=args.read_outputs if args.read else 0)
    if args.init:
        # its last weights when it kept them (the best by gold may predate what it learnt last)
        start = HERE / "runs" / args.init / ("model-last.pt" if (HERE / "runs" / args.init / "model-last.pt").exists() else "model.pt")
        print(f"starting from {start.relative_to(HERE)}", flush=True)
        state = torch.load(start, map_location="cpu")
        if state["head.weight"].shape[0] < parts:
            # a model with fewer outputs: those it has carry over, a new one starts at zero, saying "not this part"
            had = state["head.weight"].shape[0]
            w, b = torch.zeros(parts, *state["head.weight"].shape[1:]), torch.full((parts,), -4.0)
            w[:had], b[:had] = state["head.weight"], state["head.bias"]
            state["head.weight"], state["head.bias"] = w, b
        net.load_state_dict(state)
    layout = torch.contiguous_format if args.contiguous else torch.channels_last
    net = net.to(dev).to(memory_format=layout)
    opt = torch.optim.AdamW(net.parameters(), lr=args.lr, weight_decay=1e-4)
    sched = torch.optim.lr_scheduler.OneCycleLR(opt, max_lr=args.lr, total_steps=args.steps, pct_start=0.1)
    gen = torch.Generator(device=dev).manual_seed(args.seed)
    history, best, best_gold, first, spent = [], -1.0, -1.0, 1, 0.0
    checkpoint = run / "checkpoint.pt"
    if args.resume and checkpoint.exists():
        c = torch.load(checkpoint, map_location="cpu", weights_only=False)
        net.load_state_dict(c["net"]); opt.load_state_dict(c["opt"]); sched.load_state_dict(c["sched"])
        gen.set_state(c["gen"])
        history, best, best_gold, first, spent = c["history"], c["best"], c["best_gold"], c["step"] + 1, c["seconds"]
        if args.read:
            read_history = c.get("read_history", [])
        print(f"resumed at step {first} (best so far {100 * best:.1f}%)", flush=True)

    def load_sample(k):
        """The k-th synthetic sample in place of the last (the caller drops its tensors first)."""
        if dev.type == "cuda":
            torch.cuda.empty_cache()
        elif dev.type == "mps":  # MPS keeps freed buffers too: on the MacBook Pro each sample grew the process (14 GB)
            torch.mps.empty_cache()
        picked = resample(k)
        si, sm = load(picked, *synth_file, PREP, handle_of=handle_file, parts=parts, opening_of=opening_file)
        print(f"synthetic sample {k}: {len(picked)} photos", flush=True)
        return host(si), host(sm)

    if args.resample_every and scenes and (first - 1) // args.resample_every:  # resumed inside a later sample
        simages = smasks = None
        simages, smasks = load_sample((first - 1) // args.resample_every)
    take = lambda t, i: t[i] if t.device == i.device else t[i.cpu()].to(dev, non_blocking=True)  # noqa: E731
    amp = torch.autocast("cuda", dtype=torch.bfloat16) if args.amp and dev.type == "cuda" else contextlib.nullcontext()

    def read_batch(x, m, y, n):
        """n reading photos, cropped and mirrored with their targets (train-reading.py batch): the photo only."""
        i = torch.randint(0, x.shape[0], (n,), device=dev, generator=gen)
        xb, yb = tr.batch(take(x, i), take(m, i), y[i], torch.arange(n, device=dev), gen)
        return xb[:, :3], yb

    class Reader:
        """The reading as train-reading.py's evaluate calls it: a 4-channel photo, the mask unused."""
        def __call__(self, xb):
            with amp:
                return net.read(xb[:, :3].contiguous(memory_format=layout)).float()

        def eval(self):
            net.eval()

        def train(self):
            net.train()
    t_train, t_beat = time.time() - spent, time.time()
    for step in range(first, args.steps + 1):
        if args.resample_every and n_synth and step > 1 and (step - 1) % args.resample_every == 0:
            simages = smasks = None
            simages, smasks = load_sample((step - 1) // args.resample_every)
        idx = torch.randint(0, images.shape[0], (args.batch - n_synth,), device=dev, generator=gen)
        x, m = augment(take(images, idx), take(masks, idx), gen, occlude_share=args.occlude, page_crop=args.page_crop, shade_share=args.shade)
        if n_synth:
            sidx = torch.randint(0, simages.shape[0], (n_synth,), device=dev, generator=gen)
            xs, ms = augment(take(simages, sidx), take(smasks, sidx), gen, paste_prob=0, occlude_share=args.occlude, page_crop=args.page_crop, shade_share=args.shade)
            x, m = torch.cat([x, xs]), torch.cat([m, ms])
        with amp:
            out = net(x.contiguous(memory_format=layout))
        out = out.float()
        loss = loss_fn(out[:, :1], m[:, :1])
        if args.handles and n_synth:  # the handle is known only in the synthetic rows, the last n_synth
            loss = loss + args.handles * loss_fn(out[-n_synth:, 1:2], m[-n_synth:, 1:2])
        if args.handle_edge and n_synth:  # the cup's outline round the handle, counted on its own
            cup_s, band = m[-n_synth:, :1], handle_band(m[-n_synth:, :1], m[-n_synth:, 1:2]).float()
            bce = F.binary_cross_entropy_with_logits(out[-n_synth:, :1], cup_s, reduction="none")
            loss = loss + args.handle_edge * (bce * band).sum() / band.sum().clamp(min=1)
        if args.openings and n_synth:  # and so is the opening
            loss = loss + args.openings * loss_fn(out[-n_synth:, 2:3], m[-n_synth:, 2:3])
        if args.read:  # the reading, on its own photos: synthetic with the exact answer, real with kind and side
            n_real = args.read_batch // 4
            xs, ys = read_batch(rx, rm, ry, args.read_batch - n_real)
            xq, yq = read_batch(qx, qm, qy, n_real)
            with amp:
                reading = net.read(torch.cat([xs, xq]).contiguous(memory_format=layout))
            loss = loss + args.read * tr.loss_fn(reading.float(), torch.cat([ys, yq]))
        opt.zero_grad(set_to_none=True)
        loss.backward()
        opt.step()
        sched.step()
        if step % 250 == 0 or step == args.steps:
            ious = gold_iou(net, gimages, gmasks)
            mean = float(ious.mean())
            banded = float(gold_iou(net, oimages, omasks).mean())
            # gold as the page reads it, two passes (what decides, with --two-pass)
            page = float(two_pass_iou(net, g2images, g2masks).mean())
            page_banded = float(two_pass_iou(net, o2images, o2masks).mean())
            held_iou = float(gold_iou(net, vimages, vmasks).mean()) if held else None
            # the handle, over the held-out scenes where one shows
            shown = vmasks[:, 1].flatten(1).sum(1) > 50 if held and args.handles else None
            handle_iou = float(gold_iou(net, vimages[shown], vmasks[shown], channel=1).mean()) if shown is not None and shown.any() else None
            outline = handle_outline_iou(net, vimages, vmasks) if held and args.handles else torch.zeros(0)
            outline_iou = float(outline.mean()) if len(outline) else None
            seen = vmasks[:, 2].flatten(1).sum(1) > 50 if held and args.openings else None
            opening_iou = float(gold_iou(net, vimages[seen], vmasks[seen], channel=2).mean()) if seen is not None and seen.any() else None
            history.append({"step": step, "loss": round(float(loss), 4), "goldIou": round(mean, 4), "goldBandIou": round(banded, 4), "goldPageIou": round(page, 4), "goldBandPageIou": round(page_banded, 4), "heldOutSynthIou": held_iou and round(held_iou, 4), "heldOutHandleIou": handle_iou and round(handle_iou, 4), "heldOutHandleOutlineIou": outline_iou and round(outline_iou, 4), "heldOutOpeningIou": opening_iou and round(opening_iou, 4), "seconds": round(time.time() - t_train, 1)})
            print(f"step {step:5d}  loss {float(loss):.3f}  gold IoU {100 * mean:.1f}%  with a band {100 * banded:.1f}%  as the page reads {100 * page:.1f}% / {100 * page_banded:.1f}%" + (f"  held-out synthetic {100 * held_iou:.1f}%" if held else "") + (f"  handle {100 * handle_iou:.1f}%" if handle_iou is not None else "") + (f" (outline {100 * outline_iou:.1f}%)" if outline_iou is not None else "") + (f"  opening {100 * opening_iou:.1f}%" if opening_iou is not None else "") + f"  ({time.time() - t_train:.0f} s)", flush=True)
            # the best on plain gold, or with --occlude on plain gold and gold with a band together;
            # with --handles the handle counts too (a tenth): the cup alone peaked before the
            # handle output had learnt anything (v15h kept its step-250 weights)
            score = (mean + banded) / 2 if args.occlude else mean
            if args.two_pass:
                score = (page + page_banded) / 2 if args.occlude else page
            if args.handles and handle_iou is not None:
                score += 0.1 * handle_iou
            if args.openings and opening_iou is not None:
                score += 0.1 * opening_iou
            if score > best:
                best, best_gold = score, mean
                save(net.state_dict(), run / "model.pt")
            if args.read and (step % 1000 == 0 or step == args.steps):
                e = tr.evaluate(Reader(), rhx, rhm, rhy, gen)
                e.update(tr.evaluate_real(Reader(), qhx, qhm, qhy, gen))
                read_history.append({"step": step, **e})
                print(f"step {step:5d}  reading: tilt ±{e['tilt_deg']:.1f}°  points {100 * e['points']:.1f}%  profile {100 * e['profile']:.1f}%  "
                      f"handle side {100 * (e['side'] or 0):.0f}%  kind {100 * (e['kind'] or 0):.0f}%  real: kind {100 * e['realKind']:.0f}%, side {100 * e['realSide']:.0f}%", flush=True)
            if args.keep_every and step % args.keep_every == 0:
                (run / "steps").mkdir(exist_ok=True)
                save(net.state_dict(), run / "steps" / f"{step}.pt")
        if step % 50 == 0:
            mps = (torch.mps.current_allocated_memory() if dev.type == "mps" else torch.cuda.memory_allocated() if dev.type == "cuda" else 0) / 1e9
            print(f"  step {step:5d}  {(time.time() - t_beat) / 50:.2f} s/step  loss {float(loss):.3f}  "
                  f"memory {resource.getrusage(resource.RUSAGE_SELF).ru_maxrss * (1 if sys.platform == "darwin" else 1024) / 1e9:.1f} GB peak, {mps:.1f} GB on the GPU", flush=True)
            t_beat = time.time()
        if step % 100 == 0 or step == args.steps:
            save({"net": net.state_dict(), "opt": opt.state_dict(), "sched": sched.state_dict(), "gen": gen.get_state(), "step": step,
                  "history": history, "best": best, "best_gold": best_gold, "seconds": time.time() - t_train,
                  **({"read_history": read_history} if args.read else {})}, checkpoint)
    timings["train"] = round(time.time() - t_train, 1)
    save(net.state_dict(), run / "model-last.pt")  # the last weights too, whatever the best was

    t_export = time.time()
    net.load_state_dict(torch.load(run / "model.pt", map_location=dev))
    net = net.to("cpu").eval().to(memory_format=torch.contiguous_format)
    torch.onnx.export(net, torch.zeros(1, 3, INPUT, INPUT), run / "model.onnx", input_names=["rgb"], output_names=["logits"], opset_version=17, dynamo=False)
    timings["export"] = round(time.time() - t_export, 1)
    timings["total"] = round(time.time() - t0, 1)
    per_gold = dict(zip([g["id"] for g in gold], [round(float(v), 4) for v in gold_iou(net.to(dev), gimages, gmasks)]))
    metrics = {"name": args.name, "args": vars(args), "trainingPhotos": len(manifest), "syntheticPhotos": len(scenes), "heldOutSynthetic": len(held), "bestGoldIou": round(best_gold, 4), "bestScore": round(best, 4), "bestScoreIs": "mean of gold and gold with a band" if args.occlude else "gold IoU", "perGold": per_gold,
               "history": history, **({"readHistory": read_history} if args.read else {}), "timings": timings, "onnxBytes": (run / "model.onnx").stat().st_size, "device": str(dev)}
    (run / "metrics.json").write_text(json.dumps(metrics, indent=1))
    print(f"best {'gold + band' if args.occlude else 'gold IoU'} {100 * best:.1f}%  onnx {metrics['onnxBytes'] / 1e6:.2f} MB  timings {timings}")


if __name__ == "__main__":
    main()
