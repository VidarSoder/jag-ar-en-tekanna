"""Train the reading model on this Mac (MPS): photo + cut-out mask in, the mug and its camera
out, in one pass, where the hand-written fit (app/src/reading/body-fit.js) takes seconds.

Learned from the synthetic photos, whose truth is exact (synth/targets.mjs): the camera
tilt, where the mug's base and rim centres are in the image, the 16-point profile, whether
there is a handle, its direction relative to the camera, its curve (6 points), thickness and
width, and the wall. Every 20th scene is held out. Masks are damaged on purpose (eroded,
dilated, holed, a shadow-like blob added) so it reads through an imperfect cut-out; crops
and mirroring move the target points with the image.

It also names the mug's kind (the catalog's types, catalog/types.json, or "other"): from the
synthetic photos drawn as a kind (version 3, synth/kinds-v3.json) and from the real photos'
labels (labels.jsonl: accepted photos with their reviewed type). Real photos have no exact
shape, so they teach only the kind and the handle's side (--real-share of each batch).

From version 6 (reading-r6) two more answers, for the gates the app reads with (photo-reader.js):
the tilt as a spread over 5-degree bins (the synthetic truth blurred a little), so "taken from
above" is a probability, not a line drawn through one guess; and whether the photo shows a cup
at all, learnt from the real photos (cups: the accepted ones; not cups: the teapots, jugs, vases,
bowls and jars in not-cups-manifest.json, collect-openverse.py --not-cups) and the synthetic
cups. Real photos are read through the shipped cut-out model's own masks where there are some
(--real-masks, made by cutout-masks.py), as the app reads them.

    time-tracking/bin/timelog run --activity "mug-from-photo: training reading <name>" -- \\
      mug-from-photo/training/.venv/bin/python mug-from-photo/training/train-reading.py --name <name> [--steps 6000]
"""

import argparse
import json
import os
import resource
import math
import time
from pathlib import Path

import numpy as np
import torch
import torch.nn as nn
import torch.nn.functional as F
from PIL import Image
from torchvision.models import MobileNet_V3_Small_Weights, mobilenet_v3_small

HERE = Path(__file__).resolve().parent
SYNTH = HERE / "data" / "synth"
INPUT = 256
PATH_POINTS = 6


def resample_path(path):
    """A handle path (4–6 [out, h] points, top to bottom) as PATH_POINTS points, evenly spaced along it."""
    p = np.array(path, dtype=np.float32)
    d = np.concatenate([[0], np.cumsum(np.hypot(*np.diff(p, axis=0).T))])
    t = np.linspace(0, d[-1], PATH_POINTS)
    return np.stack([np.interp(t, d, p[:, 0]), np.interp(t, d, p[:, 1])], 1)


def target_vector(t):
    """Everything to learn, flat: [tilt, base x,y, rim x,y, profile 16, wall, handle?, cos, sin, path 12, thickness, width]."""
    m, h = t["mug"], t["mug"].get("handle")
    v = [t["tilt"], *t["base"], *t["rim"], *m["body"]["profile"], m["body"]["wall"]]
    if h:
        v += [1.0, *t["handle"], *resample_path(h["path"]).ravel(), h["thickness"], h["width"]]
    else:
        v += [0.0, 0.0, 0.0] + [0.0] * (2 * PATH_POINTS) + [0.0, 0.0]
    return np.array(v, dtype=np.float32)


N_TARGET = 1 + 4 + 16 + 1 + 3 + 2 * PATH_POINTS + 2
# The kinds, in the catalog's order, and "other" last.
KINDS = [t["id"] for t in json.loads((HERE.parent / "catalog" / "types.json").read_text())["types"]] + ["other"]
N_KIND = len(KINDS)
# The tilt's spread: TILT_BINS bins of 5 degrees from 0 to 90 (r6 on).
TILT_BINS, BIN = 18, math.radians(5)
N_KINDED = N_TARGET + 4 + N_KIND  # plus the handle's side as a class (none, left, right, front or back), and the kind
N_OUT = R6_OUT = N_KINDED + TILT_BINS + 1  # plus the tilt's bins and the cup logit (main() sets N_OUT to an --init run's)
SLICES = {"tilt": slice(0, 1), "points": slice(1, 5), "profile": slice(5, 21), "wall": slice(21, 22), "has": slice(22, 23),
          "dir": slice(23, 25), "path": slice(25, 25 + 2 * PATH_POINTS), "size": slice(25 + 2 * PATH_POINTS, N_TARGET),
          "side": slice(N_TARGET, N_TARGET + 4), "kind": slice(N_TARGET + 4, N_KINDED),
          "bins": slice(N_KINDED, N_KINDED + TILT_BINS), "cup": slice(N_KINDED + TILT_BINS, N_OUT)}
# Five columns after the targets: the kind's index (-1 unknown), 1 for a real photo (no exact
# shape), a real photo's handle side as a class (-1 unknown), whether it shows a cup (1, 0), and
# a real photo's tilt in radians where the fit alone was sure of it (--real-tilts; -1 unknown).
KIND, REAL, REAL_SIDE, CUP, REAL_TILT = N_TARGET, N_TARGET + 1, N_TARGET + 2, N_TARGET + 3, N_TARGET + 4
REVIEW_SIDE = {"none": 0, "left": 1, "right": 2, "behind or in front": 3}


def side_class(y):
    """0 no handle, 1 left, 2 right, 3 towards or away from the camera (cos of its direction near 0)."""
    cos = y[:, 23]
    return torch.where(y[:, 22] < 0.5, 0, torch.where(cos < -0.3, 1, torch.where(cos > 0.3, 2, 3)))


# Backbones (ImageNet weights): torchvision's MobileNetV3-Small (BSD-3), timm's
# MobileNetV4-Conv-Small (Apache-2.0; convolutions and ReLU only, so the browser runs it as is), or
# timm's RepViT-M0.9 (Apache-2.0; the cut-out model's since Koppsax-26, reparameterised for export)
# on its first three stages, as the cut-out keeps them: the fourth would double the file (9.6 MB).
BACKBONES = {"mnv3s": 576, "mnv4s": 960, "repvit_m0_9": 192}  # -> channels into the head


def four_channel(first):
    """The first convolution with a fourth input channel (the mask), starting at zero."""
    conv = nn.Conv2d(4, first.out_channels, first.kernel_size, first.stride, first.padding, bias=False)
    with torch.no_grad():
        conv.weight[:, :3] = first.weight
        conv.weight[:, 3:] = 0
    return conv


class ReadingNet(nn.Module):
    """A MobileNet or RepViT backbone with a fourth input channel for the mask, and a small head."""

    def __init__(self, pretrained=True, backbone="mnv3s"):
        super().__init__()
        if backbone == "mnv4s":
            import timm
            net = timm.create_model("mobilenetv4_conv_small.e2400_r224_in1k", pretrained=pretrained)
            self.features = nn.Sequential(nn.Sequential(four_channel(net.conv_stem), net.bn1), *[b for stage in net.blocks for b in stage])
        elif backbone.startswith("repvit_"):
            import timm
            net = timm.create_model(f"{backbone}.dist_450e_in1k", pretrained=pretrained)
            net.stem.conv1.c = four_channel(net.stem.conv1.c)
            self.features = nn.Sequential(net.stem, *net.stages[:3])
        else:
            net = mobilenet_v3_small(weights=MobileNet_V3_Small_Weights.IMAGENET1K_V1 if pretrained else None)
            net.features[0][0] = four_channel(net.features[0][0])
            self.features = net.features
        self.head = nn.Sequential(nn.Linear(BACKBONES[backbone], 256), nn.Hardswish(), nn.Dropout(0.1), nn.Linear(256, N_OUT))
        self.register_buffer("mean", torch.tensor([0.485, 0.456, 0.406, 0.5]).view(1, 4, 1, 1))
        self.register_buffer("std", torch.tensor([0.229, 0.224, 0.225, 0.5]).view(1, 4, 1, 1))

    def forward(self, x):  # x: N×4×H×W in 0..1 (RGB, mask)
        f = self.features((x - self.mean) / self.std)
        return self.head(F.adaptive_avg_pool2d(f, 1).flatten(1))


def with_extra(v, kind, real, side, cup, tilt=-1.0):
    return np.concatenate([v, np.array([kind, real, side, cup, tilt], dtype=np.float32)])


def load(entries):
    imgs, masks = [], []
    for e in entries:
        imgs.append(np.array(Image.open(SYNTH / "photos" / f"{e['id']}.jpg").convert("RGB").resize((INPUT + 32, INPUT + 32), Image.BILINEAR)))
        masks.append(np.array(Image.open(SYNTH / "masks" / f"{e['id']}.png").convert("L").resize((INPUT + 32, INPUT + 32), Image.NEAREST)) > 127)
    x = torch.from_numpy(np.stack(imgs)).permute(0, 3, 1, 2).contiguous()
    m = torch.from_numpy(np.stack(masks)).unsqueeze(1).contiguous()
    y = torch.from_numpy(np.stack([with_extra(target_vector(e), KINDS.index(e["kind"]) if e.get("kind") in KINDS else -1, 0, -1, 1) for e in entries]))
    return x, m, y


def square(im, fill):
    """Pad to a square around the middle, as the page and eval-reading.py do."""
    w, h = im.size
    s = max(w, h)
    out = Image.new(im.mode, (s, s), fill)
    out.paste(im, ((s - w) // 2, (s - h) // 2))
    return out


def load_real(labels, real_masks=None, tilts=None):
    """Real photos with their masks (the cut-out model's from real_masks/<id>.png where there is
    one, else the label's); targets the kind, the handle's side, whether it is a cup and, where
    tilts (id -> degrees, label-tilts) has one, the tilt."""
    imgs, masks, ys = [], [], []
    for r in labels:
        photo = Image.open(HERE / "data" / r["photo"]).convert("RGB")
        own = real_masks / f"{r['id']}.png" if real_masks else None
        mask = Image.open(own if own and own.exists() else HERE / "data" / r["mask"]).convert("L").resize(photo.size, Image.NEAREST)
        fill = tuple(int(v) for v in np.array(photo).reshape(-1, 3).mean(0))
        imgs.append(np.array(square(photo, fill).resize((INPUT + 32, INPUT + 32), Image.BILINEAR)))
        masks.append(np.array(square(mask, 0).resize((INPUT + 32, INPUT + 32), Image.NEAREST)) > 127)
        kind = r.get("type") if r.get("type") in KINDS else ("other" if (r.get("review") or {}).get("type") == "other" else None)
        side = REVIEW_SIDE.get((r.get("review") or {}).get("handle"), -1)
        tilt = math.radians(tilts[r["id"]]) if tilts and r["id"] in tilts else -1.0
        ys.append(with_extra(np.zeros(N_TARGET, np.float32), KINDS.index(kind) if kind else -1, 1, side, 0 if r.get("notCup") else 1, tilt))
    x = torch.from_numpy(np.stack(imgs)).permute(0, 3, 1, 2).contiguous()
    m = torch.from_numpy(np.stack(masks)).unsqueeze(1).contiguous()
    return x, m, torch.from_numpy(np.stack(ys))


def damage(m, gen):
    """Make an exact mask look like a model's: thinner or fatter edges, holes, a shadow-like blob."""
    n, dev = m.shape[0], m.device
    r = torch.rand(n, 4, device=dev, generator=gen)
    k = 3 + 2 * torch.randint(0, 3, (1,), device=dev, generator=gen).item()
    fat = F.max_pool2d(m, k, 1, k // 2)
    thin = -F.max_pool2d(-m, k, 1, k // 2)
    m = torch.where((r[:, 0] < 0.25).view(-1, 1, 1, 1), fat, torch.where((r[:, 0] > 0.75).view(-1, 1, 1, 1), thin, m))
    H = m.shape[-1]
    yy, xx = torch.meshgrid(torch.arange(H, device=dev), torch.arange(H, device=dev), indexing="ij")
    cy, cx, rad = torch.rand(n, 1, 1, device=dev, generator=gen) * H, torch.rand(n, 1, 1, device=dev, generator=gen) * H, 4 + torch.rand(n, 1, 1, device=dev, generator=gen) * H * 0.12
    blob = (((yy - cy) ** 2 + (xx - cx) ** 2) < rad ** 2).float().unsqueeze(1)
    m = torch.where((r[:, 1] < 0.2).view(-1, 1, 1, 1), m * (1 - blob), m)            # a hole
    m = torch.where((r[:, 2] < 0.15).view(-1, 1, 1, 1), torch.maximum(m, blob), m)    # an extra blob
    return m


def batch(x, m, y, idx, gen, train=True):
    """Crop (and mirror) photo, mask and targets together; INPUT×INPUT out."""
    xb, mb, yb = x[idx].float() / 255, m[idx].float(), y[idx].clone()
    n, S = xb.shape[0], xb.shape[-1]
    if train:
        s = INPUT + (torch.rand(n, generator=gen, device=xb.device) * (S - INPUT)).long()
        ox = (torch.rand(n, generator=gen, device=xb.device) * (S - s + 1)).long()
        oy = (torch.rand(n, generator=gen, device=xb.device) * (S - s + 1)).long()
    else:
        s = torch.full((n,), S, device=xb.device); ox = oy = torch.zeros(n, dtype=torch.long, device=xb.device)
    theta = torch.zeros(n, 2, 3, device=xb.device)
    theta[:, 0, 0] = s / S; theta[:, 1, 1] = s / S
    theta[:, 0, 2] = (2 * ox + s) / S - 1; theta[:, 1, 2] = (2 * oy + s) / S - 1
    flip = (torch.rand(n, generator=gen, device=xb.device) < 0.5) if train else torch.zeros(n, dtype=torch.bool, device=xb.device)
    theta[:, 0, 0] = torch.where(flip, -theta[:, 0, 0], theta[:, 0, 0])
    grid = F.affine_grid(theta, (n, 4, INPUT, INPUT), align_corners=False)
    xb = F.grid_sample(xb, grid, align_corners=False)
    mb = (F.grid_sample(mb, grid, align_corners=False) > 0.5).float()
    # the image points follow the crop (and the mirror)
    for k in (1, 3):
        px = (yb[:, k] * S - ox) / s
        yb[:, k] = torch.where(flip, 1 - px, px)
        yb[:, k + 1] = (yb[:, k + 1] * S - oy) / s
    yb[:, 23] = torch.where(flip, -yb[:, 23], yb[:, 23])  # the handle's side swaps; towards the camera stays
    rs = yb[:, REAL_SIDE]
    yb[:, REAL_SIDE] = torch.where(flip & (rs == 1), 2.0, torch.where(flip & (rs == 2), 1.0, rs))  # and a real photo's
    if train:
        mb = damage(mb, gen)
        b = 0.75 + 0.5 * torch.rand(n, 1, 1, 1, generator=gen, device=xb.device)
        xb = (xb * b).clamp(0, 1)
    return torch.cat([xb, mb], 1), yb


def save(obj, path):
    """Write to a temporary file, then rename: a crash mid-save leaves the old file whole."""
    tmp = path.with_suffix(".tmp")
    torch.save(obj, tmp)
    os.replace(tmp, path)


REAL_TILT_WEIGHT = 1.0  # main() sets it from --real-tilt-weight


def loss_fn(out, y):
    # MPS wants contiguous inputs for these losses
    out, y = out.contiguous(), y.contiguous()
    part = lambda t, k: t[:, SLICES[k]].contiguous()
    synth = (y[:, REAL] < 0.5).float()  # the exact shape is known only for synthetic photos
    n = synth.sum().clamp(min=1)
    sm = synth.unsqueeze(1)
    geo = lambda k, beta: (F.smooth_l1_loss(part(out, k), part(y, k), beta=beta, reduction="none") * sm).sum() / n / (SLICES[k].stop - SLICES[k].start)
    has = y[:, 22].contiguous()
    l = geo("tilt", 0.02) * 4 + geo("points", 0.01) * 4 + geo("profile", 0.01) * 4 + geo("wall", 0.01)
    l = l + (F.binary_cross_entropy_with_logits(out[:, 22].contiguous(), has, reduction="none") * synth).sum() / n
    side = torch.where(synth > 0.5, side_class(y), y[:, REAL_SIDE].long())
    if out.shape[1] > N_TARGET and (side >= 0).any():  # a model with the side classes (not r1)
        l = l + F.cross_entropy(part(out, "side"), side, ignore_index=-1) * 2
    kind = y[:, KIND].long()
    if out.shape[1] > N_TARGET + 4 and (kind >= 0).any():  # and with the kinds
        l = l + F.cross_entropy(part(out, "kind"), kind, ignore_index=-1)
    if out.shape[1] >= R6_OUT:  # r6 on: the tilt's bins (synthetic photos), and cup or not (all photos; the real ones weigh most)
        centres = (torch.arange(TILT_BINS, device=y.device) + 0.5) * BIN
        soft = torch.softmax(-((y[:, :1] - centres) / BIN) ** 2 * 2, 1)  # the truth blurred over about a bin
        l = l + (-(soft * F.log_softmax(part(out, "bins"), 1)).sum(1) * synth).sum() / n * 2
        cup_weight = 0.25 + 2.75 * y[:, REAL]  # the synthetic cups are three quarters of a batch
        l = l + (F.binary_cross_entropy_with_logits(out[:, SLICES["cup"].start].contiguous(), y[:, CUP].contiguous(), reduction="none") * cup_weight).sum() / cup_weight.sum()
        # A real photo's tilt where the fit alone was sure (--real-tilts): the regression and the
        # bins, as for a synthetic photo, so the network learns to read the angle off real photos.
        rt = (y[:, REAL_TILT] >= 0).float()
        if rt.sum() > 0:
            nr = rt.sum()
            l = l + (F.smooth_l1_loss(out[:, 0], y[:, REAL_TILT], beta=0.02, reduction="none") * rt).sum() / nr * 4 * REAL_TILT_WEIGHT
            soft_r = torch.softmax(-((y[:, REAL_TILT:REAL_TILT + 1] - centres) / BIN) ** 2 * 2, 1)
            l = l + (-(soft_r * F.log_softmax(part(out, "bins"), 1)).sum(1) * rt).sum() / nr * 2 * REAL_TILT_WEIGHT
    hm = (has * synth).unsqueeze(1)
    for k, w in (("dir", 2), ("path", 3), ("size", 2)):
        l = l + (F.smooth_l1_loss(part(out, k), part(y, k), beta=0.01, reduction="none") * hm).sum() / hm.sum().clamp(min=1) / (SLICES[k].stop - SLICES[k].start) * w
    return l


ABOVE = math.radians(65)  # photo-reader.js FROM_ABOVE


def above_share(o):
    """How much of the tilt's spread lies above ABOVE (bins from 65 degrees up: 13 of 18)."""
    return torch.softmax(o[:, SLICES["bins"]], 1)[:, round(ABOVE / BIN):].sum(1)


@torch.no_grad()
def evaluate(net, x, m, y, gen):
    net.eval()
    errs = {"tilt_deg": [], "points": [], "profile": [], "side": [], "kind": [], "above": []}
    for i in range(0, x.shape[0], 64):
        idx = torch.arange(i, min(i + 64, x.shape[0]), device=x.device)
        xb, yb = batch(x, m, y, idx, gen, train=False)
        o = net(xb)
        errs["tilt_deg"].append((o[:, 0] - yb[:, 0]).abs() * 180 / math.pi)
        errs["points"].append((o[:, 1:5] - yb[:, 1:5]).abs().mean(1))
        errs["profile"].append(((o[:, 5:21] - yb[:, 5:21]).abs() / yb[:, 5:21].clamp(min=0.05)).mean(1))
        if o.shape[1] > N_TARGET:
            errs["side"].append((o[:, SLICES["side"]].argmax(1) == side_class(yb)).float())
        if o.shape[1] >= R6_OUT:  # the bins' call on "from above" (over 65 degrees) against the truth
            errs["above"].append(((above_share(o) > 0.5) == (yb[:, 0] > ABOVE)).float())
        known = yb[:, KIND] >= 0
        if o.shape[1] > N_TARGET + 4 and known.any():
            errs["kind"].append((o[known][:, SLICES["kind"]].argmax(1) == yb[known][:, KIND].long()).float())
    net.train()
    return {k: round(float(torch.cat(v).mean()), 4) if v else None for k, v in errs.items()}


@torch.no_grad()
def evaluate_real(net, x, m, y, gen):
    """Held-out real photos: how often the kind, the handle's side and cup or not are right."""
    net.eval()
    kinds, sides, cups, not_cups, tilts = [], [], [], [], []
    for i in range(0, x.shape[0], 64):
        idx = torch.arange(i, min(i + 64, x.shape[0]), device=x.device)
        xb, yb = batch(x, m, y, idx, gen, train=False)
        o = net(xb)
        k, s = yb[:, KIND] >= 0, yb[:, REAL_SIDE] >= 0
        kinds.append((o[k][:, SLICES["kind"]].argmax(1) == yb[k][:, KIND].long()).float())
        sides.append((o[s][:, SLICES["side"]].argmax(1) == yb[s][:, REAL_SIDE].long()).float())
        if o.shape[1] >= R6_OUT:
            said = o[:, SLICES["cup"].start] > 0
            cups.append(said[yb[:, CUP] == 1].float()); not_cups.append((~said[yb[:, CUP] == 0]).float())
        t = yb[:, REAL_TILT] >= 0
        tilts.append((o[t][:, 0] - yb[t][:, REAL_TILT]).abs() * 180 / math.pi)
    net.train()
    rate = lambda v: round(float(torch.cat(v).mean()), 4) if v and torch.cat(v).numel() else None  # noqa: E731
    return {"realKind": rate(kinds), "realSide": rate(sides), "realCup": rate(cups), "realNotCup": rate(not_cups), "realTilt": rate(tilts)}


# The high views, 40 to 65 degrees: a twentieth of the pool (three in four scenes are at 25° or
# less), and reading-r7 read high views of real mugs (40-50°) as low ones.
STEEP = (math.radians(40), math.radians(65))


def scene_sample(max_scenes, max_hidden=0.35, kinds_share=0.5, bank_share=0.0, close_share=0.0, steep_share=0.0):
    """The synthetic scenes to learn from (targets.jsonl): an even sample of max_scenes, the
    high views (STEEP) up to steep_share, the catalog-kind scenes up to kinds_share, the close
    shots and real-wall mugs up to theirs; every 20th held out. Also used by train-cutout.py --read."""
    targets = [json.loads(l) for l in (SYNTH / "targets.jsonl").read_text().splitlines()]
    targets = [t for t in targets if t["hidden"] <= max_hidden and (SYNTH / "photos" / f"{t['id']}.jpg").exists()]  # a scene whose drawing failed has a target but no photo
    even = lambda ts, k: ts if len(ts) <= k else [ts[round(i * len(ts) / k)] for i in range(k)]  # noqa: E731
    steep = [t for t in targets if STEEP[0] <= t["tilt"] < STEEP[1]] if steep_share else []
    targets = [t for t in targets if not (steep_share and STEEP[0] <= t["tilt"] < STEEP[1])]
    n_steep = min(len(steep), round(max_scenes * steep_share))
    max_scenes -= n_steep
    close = [t for t in targets if t.get("close")] if close_share else []
    targets = [t for t in targets if not (close_share and t.get("close"))]
    n_close = min(len(close), round(max_scenes * close_share))
    rest_scenes = max_scenes - n_close
    bank = [t for t in targets if t.get("bank") is not None] if bank_share else []
    targets = [t for t in targets if not (bank_share and t.get("bank") is not None)]
    n_bank = min(len(bank), round(rest_scenes * bank_share))
    rest_scenes -= n_bank
    kinds, rest = [t for t in targets if t.get("kind")], [t for t in targets if not t.get("kind")]
    if kinds:  # the catalog-kind scenes first, up to their share; the rest from the earlier families
        k = min(len(kinds), round(rest_scenes * kinds_share))
        targets = even(kinds, k) + even(rest, rest_scenes - k)
    else:
        targets = even(targets, rest_scenes)
    targets += even(close, n_close) + even(bank, n_bank) + even(steep, n_steep)
    return [t for t in targets if int(t["id"][1:]) % 20 != 0], [t for t in targets if int(t["id"][1:]) % 20 == 0]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--name", required=True)
    ap.add_argument("--steps", type=int, default=6000)
    ap.add_argument("--batch", type=int, default=48)
    ap.add_argument("--lr", type=float, default=2e-3)
    ap.add_argument("--seed", type=int, default=7)
    ap.add_argument("--max-hidden", type=float, default=0.35)
    ap.add_argument("--input", type=int, default=256, help="input size in pixels")
    ap.add_argument("--max-scenes", type=int, default=10000, help="an even sample of the scenes, so they fit in memory")
    ap.add_argument("--real-share", type=float, default=0.25, help="share of each batch from the real photos (kind and handle side only)")
    ap.add_argument("--kinds-share", type=float, default=0.5, help="share of the synthetic sample drawn from the catalog-kind scenes (version 3)")
    ap.add_argument("--bank-share", type=float, default=0.0, help="share of the synthetic sample from the mugs with a real cup's wall (scenes from seed 28000 with a bank profile)")
    ap.add_argument("--close-share", type=float, default=0.0, help="share of the synthetic sample from the close phone shots (scenes from seed 24000 marked close)")
    ap.add_argument("--steep-share", type=float, default=0.0, help="share of the synthetic sample from the high views (40-65 degrees), which the pool has few of")
    ap.add_argument("--backbone", default="mnv3s", choices=sorted(BACKBONES), help="mnv3s: MobileNetV3-Small; mnv4s: MobileNetV4-Conv-Small; repvit_m0_9: RepViT-M0.9 (timm)")
    ap.add_argument("--not-cups", action="store_true", help="add the not-a-cup photos (not-cups-manifest.json) to the real ones")
    ap.add_argument("--more-cups", action="store_true", help="for the cup check also the Commons cups (commons-cups-manifest.json) and the rejected labels that show one mug, as cups only")
    ap.add_argument("--real-masks", default="", help="read the real photos through these masks (data/<dir>/<id>.png, cutout-masks.py) where there are some")
    ap.add_argument("--real-tilts", default="", help="real photos' tilts where the fit alone was sure (label-tilts.mjs, a JSON {id: degrees}): learnt like a synthetic tilt")
    ap.add_argument("--real-tilt-weight", type=float, default=1.0, help="how much a real photo's tilt counts against a synthetic one's")
    ap.add_argument("--init", default="", help="start from this run's weights (runs/<name>/model.pt); its number of outputs is kept")
    ap.add_argument("--resume", action="store_true", help="carry on from runs/<name>/checkpoint.pt if there is one")
    args = ap.parse_args()
    global INPUT, REAL_TILT_WEIGHT
    INPUT = args.input
    REAL_TILT_WEIGHT = args.real_tilt_weight
    torch.manual_seed(args.seed)
    dev = torch.device("cuda" if torch.cuda.is_available() else "mps" if torch.backends.mps.is_available() else "cpu")
    run = HERE / "runs" / args.name
    run.mkdir(parents=True, exist_ok=True)
    t0 = time.time()
    train, held = scene_sample(args.max_scenes, args.max_hidden, args.kinds_share, args.bank_share, args.close_share, args.steep_share)
    x, m, y = (a.to(dev) for a in load(train))
    hx, hm, hy = (a.to(dev) for a in load(held))
    labels = [json.loads(l) for l in (HERE / "labels.jsonl").read_text().splitlines()]
    real = [r for r in labels if r["status"] == "accepted"]
    if args.not_cups and not args.real_masks:
        raise SystemExit("--not-cups needs --real-masks: a not-a-cup photo is read through the cut-out model's mask")
    if args.not_cups:  # spread among the cups, so a tenth of each is held out
        nc = [{"id": m["id"], "photo": f"not-cups/{m['id']}.jpg", "notCup": True} for m in json.loads((HERE / "not-cups-manifest.json").read_text())]
        nc = [r for r in nc if (HERE / "data" / args.real_masks / f"{r['id']}.png").exists()]  # those the cut-out finds something in
        real = sorted(real + nc, key=lambda r: r["id"])
    if args.more_cups:  # cups from the not-a-cup photos' own sources, so their look does not decide; kind and side unknown
        more = [{"id": m["id"], "photo": f"commons-cups/{m['id']}.jpg"} for m in json.loads((HERE / "commons-cups-manifest.json").read_text())]
        more += [{"id": r["id"], "photo": r["photo"]} for r in labels if r["status"] == "rejected" and (r.get("review") or {}).get("mugs_in_photo") == 1]
        more = [r for r in more if (HERE / "data" / args.real_masks / f"{r['id']}.png").exists() and (HERE / "data" / r["photo"]).exists()]
        real = sorted(real + more, key=lambda r: r["id"])
    real_train = [r for i, r in enumerate(real) if i % 10]
    real_held = [r for i, r in enumerate(real) if not i % 10]
    masks_dir = HERE / "data" / args.real_masks if args.real_masks else None
    tilts = json.loads(Path(args.real_tilts).read_text()) if args.real_tilts else None
    rx, rm, ry = (a.to(dev) for a in load_real(real_train, masks_dir, tilts)) if args.real_share and real_train else (None, None, None)
    rhx, rhm, rhy = (a.to(dev) for a in load_real(real_held, masks_dir, tilts)) if args.real_share and real_held else (None, None, None)
    print(f"{len(train)} training scenes ({sum(1 for t in train if t.get('kind'))} of catalog kinds), {len(held)} held out; "
          f"{len(real_train)} real photos, {len(real_held)} held out ({sum(1 for r in real if tilts and r['id'] in tilts)} with a tilt); data ready in {time.time() - t0:.0f} s on {dev}", flush=True)

    global N_OUT
    start = torch.load(HERE / "runs" / args.init / "model.pt", map_location="cpu") if args.init else None
    if start is not None:
        N_OUT = start["head.3.weight"].shape[0]  # r1 has only the shape outputs
    net = ReadingNet(pretrained=start is None, backbone=args.backbone)
    if start is not None:
        net.load_state_dict(start)
    net = net.to(dev)
    opt = torch.optim.AdamW(net.parameters(), lr=args.lr, weight_decay=1e-4)
    sched = torch.optim.lr_scheduler.OneCycleLR(opt, max_lr=args.lr, total_steps=args.steps, pct_start=0.08)
    gen = torch.Generator(device=dev).manual_seed(args.seed)
    history, best, first, spent = [], None, 1, 0.0
    checkpoint = run / "checkpoint.pt"
    if args.resume and checkpoint.exists():  # the whole state, as train-cutout.py keeps it
        c = torch.load(checkpoint, map_location="cpu", weights_only=False)
        net.load_state_dict(c["net"]); opt.load_state_dict(c["opt"]); sched.load_state_dict(c["sched"]); gen.set_state(c["gen"])
        history, best, first, spent = c["history"], c["best"], c["step"] + 1, c["seconds"]
        print(f"resumed at step {first}", flush=True)
    t_train, t_beat = time.time() - spent, time.time()
    for step in range(first, args.steps + 1):
        n_real = round(args.batch * args.real_share) if rx is not None else 0
        idx = torch.randint(0, x.shape[0], (args.batch - n_real,), device=dev, generator=gen)
        xb, yb = batch(x, m, y, idx, gen)
        if n_real:
            rxb, ryb = batch(rx, rm, ry, torch.randint(0, rx.shape[0], (n_real,), device=dev, generator=gen), gen)
            xb, yb = torch.cat([xb, rxb]), torch.cat([yb, ryb])
        loss = loss_fn(net(xb), yb)
        opt.zero_grad(set_to_none=True)
        loss.backward()
        opt.step()
        sched.step()
        if step % 500 == 0 or step == args.steps:
            e = evaluate(net, hx, hm, hy, gen)
            if rhx is not None:
                e.update(evaluate_real(net, rhx, rhm, rhy, gen))
            history.append({"step": step, "loss": round(float(loss), 4), **e, "seconds": round(time.time() - t_train)})
            print(f"step {step:5d}  loss {float(loss):.3f}  tilt ±{e['tilt_deg']:.1f}°  points {100 * e['points']:.1f}%  profile {100 * e['profile']:.1f}%  handle side {100 * (e['side'] or 0):.0f}%  kind {100 * (e['kind'] or 0):.0f}%  above {100 * (e['above'] or 0):.0f}%  real: kind {100 * (e.get('realKind') or 0):.0f}%, side {100 * (e.get('realSide') or 0):.0f}%, cups {100 * (e.get('realCup') or 0):.0f}%, not cups {100 * (e.get('realNotCup') or 0):.0f}%, tilt ±{e.get('realTilt') or 0:.1f}°  ({time.time() - t_train:.0f} s)", flush=True)
            # with real tilts, the held-out real photos' tilt counts too: it is what the page reads
            score = e["tilt_deg"] + 100 * e["profile"] + (e.get("realTilt") or 0)
            if best is None or score < best:
                best = score
                save(net.state_dict(), run / "model.pt")
        if step % 50 == 0:
            mps = torch.mps.current_allocated_memory() / 1e9 if dev.type == "mps" else torch.cuda.memory_allocated() / 1e9 if dev.type == "cuda" else 0
            print(f"  step {step:5d}  {(time.time() - t_beat) / 50:.2f} s/step  loss {float(loss):.3f}  "
                  f"memory {resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1e9:.1f} GB peak, {mps:.1f} GB on the GPU", flush=True)
            t_beat = time.time()
        if step % 100 == 0 or step == args.steps:
            save({"net": net.state_dict(), "opt": opt.state_dict(), "sched": sched.state_dict(), "gen": gen.get_state(), "step": step,
                  "history": history, "best": best, "seconds": time.time() - t_train}, checkpoint)
    metrics = {"name": args.name, "kind": "reading", "args": vars(args), "trainingScenes": len(train), "heldOut": len(held), "history": history,
               "seconds": round(time.time() - t0), "device": str(dev), "parameters": sum(p.numel() for p in net.parameters())}
    (run / "metrics.json").write_text(json.dumps(metrics, indent=1))
    print("done", metrics["parameters"], "parameters")


if __name__ == "__main__":
    main()
