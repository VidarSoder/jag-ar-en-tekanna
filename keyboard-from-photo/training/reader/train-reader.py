"""Train the reader (model.py) on the synthetic photos (training/data/synth, made by synth/), scored
as it goes on held-out synthetic boards and on the gold photos' masks.

The gold set is only ever scored, never trained on: its photos are read from eval/gold/ for the
score alone, and a synthetic id (k<seed>-<view>) can never be a gold id (checked at start).

    mug-from-photo/training/.venv/bin/python keyboard-from-photo/training/reader/train-reader.py --name r1 [--steps 20000] [--batch 32]

Writes training/runs/<name>/: model.pt (best score), model-last.pt, metrics.json (args, the
held-out and gold scores over time), and with --keep-steps steps/<step>.pt at every score.

--real-held <folder> (2026-11-22): real photos never trained on (training/real/hold-out-real.py), scored at every score
(history rows' "real") and added to the score, so the step kept reads real photos best; the rendered held-out photos
sit at the ceiling and said nothing about real ones (the teacher audit, docs/handoff.md).

On several GPUs, launched by torchrun (one process per GPU; --batch stays the batch of each GPU):

    torchrun --nproc_per_node=4 keyboard-from-photo/training/reader/train-reader.py --name t2 --batch 16 --lr-scale sqrt ...

Each rank draws its own share of the batches (DistributedSampler, or DistributedWeightedSampler with
--balance/--share), runs the teacher on its own batch, and DDP averages the gradients. Only rank 0
scores, prints and writes the run folder; with --resume every rank loads the same checkpoint. The
weights are saved without DDP's wrapper, so a run carries on with one GPU or several either way.
Without torchrun (no LOCAL_RANK in the environment) nothing of this happens: the run is as before.

One model that knows it all (the owner's aim, 2026-11-02): with --keys the reader also gets the key finder's head
(model.py KeyHead: every key's cap top, its true colours and its sticker) on the same backbone, and learns from
pass-2 sets (every cap top, colour and sticker from the builder) in --key-share of the steps, at --key-input px
(keys need the pixels). A step is one kind of batch, alike on every rank: a scene batch (the main set and the
extras) teaches the first pass's heads; a key batch teaches the key head and, from the same view, the first pass's
heads too (its mask, corners, names and colours), real key boxes (--key-real) only where keys are. Scored on both,
the key head on each set's held-out boards as train-finder.py scores the finder.

    torchrun --nproc_per_node=4 keyboard-from-photo/training/reader/train-reader.py --name t2 --from-run t1-large-dinov3 \
        --backbone convnext_large_dinov3 --heads keyboard --input 512 --keys <sets> --key-input 1024 --key-batch 8 \
        --key-share 0.5 --checkpointing --amp --lr-scale sqrt ...
"""

import argparse
import contextlib
import datetime
import functools
import json
import math
import os
import random
import re
import signal
import sys
import time
from pathlib import Path

import numpy as np
import torch
import torch.nn.functional as F
from PIL import Image, ImageDraw, ImageFilter
from torch.utils.data import DataLoader, Dataset, Sampler

from model import INPUT, ReaderNet, bf16_layernorms, fit_vocab, load_run
from row_store import RowStore

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "keys"))
from finder import ANATOMY, anatomy_loss, colour_loss, focal, quad_loss, sticker_loss  # noqa: E402
from finder_data import FakeBoards, RealBoxes, SplitWeightedSampler, set_rows  # noqa: E402
from finder_data import score_held as score_keys  # noqa: E402

SIZE = INPUT                                                  # this run's input (--input)
from vocab import COLOURS, DRAWN_PROFILE_I, REAL_BUILD, SAME_PROFILE_I, VOCAB, build_seen

HERE = Path(__file__).resolve().parent
PART = HERE.parents[1]
SYNTH = HERE.parent / "data" / "synth"
GOLD = PART / "eval" / "gold"
RUNS = HERE.parent / "runs"
HELD_OUT = 20                                                 # every 20th board (by seed) is never trained on


def rgb(h):
    return [int(h[i:i + 2], 16) / 255 for i in (1, 3, 5)]


def square(im, size, fill):
    """The photo letterboxed into a size x size square (its longer side fills it). Returns the
    square and how a point in the photo (shares) maps into it."""
    w, h = im.size
    s = size / max(w, h)
    nw, nh = round(w * s), round(h * s)
    out = Image.new(im.mode, (size, size), fill)
    ox, oy = (size - nw) // 2, (size - nh) // 2
    out.paste(im.resize((nw, nh), Image.BILINEAR), (ox, oy))
    return out, (nw / size, nh / size, ox / size, oy / size)


class Scenes(Dataset):
    def __init__(self, rows, train, folder=None):
        self.rows, self.train, self.folder = rows, train, folder or SYNTH
        self.size = SIZE                                     # kept here: spawned workers import the module afresh
        self.builder = folder is None                        # the main synthetic set: every board labelled by the builder

    def __len__(self):
        return len(self.rows)

    def __getitem__(self, i):
        row = self.rows[i]
        photo = Image.open(self.folder / "photos" / f"{row['id']}.jpg").convert("RGB")
        mask = Image.open(self.folder / "masks" / f"{row['id']}.png").convert("L")
        corners = np.array(row.get("corners") or [[0.5, 0.5]] * 4, np.float32)   # a scene may have none
        rand = random.Random(f"{torch.initial_seed()}-{i}") if self.train else random.Random(i)   # seeded per worker, step and photo
        size = photo.size[0]
        if self.train:                                      # a zoom and shift: corners move with it
            s = rand.uniform(0.75, 1.15)
            cw = size / s
            x0, y0 = rand.uniform(min(0, size - cw), max(0, size - cw)), rand.uniform(min(0, size - cw), max(0, size - cw))
            box = (x0, y0, x0 + cw, y0 + cw)
            photo = photo.transform((self.size, self.size), Image.EXTENT, box, Image.BILINEAR, fillcolor=tuple(rand.randrange(256) for _ in range(3)))
            mask = mask.transform((self.size, self.size), Image.EXTENT, box, Image.NEAREST, fillcolor=0)
            corners = (corners * size - [x0, y0]) / cw
            if rand.random() < 0.3:
                photo = photo.filter(ImageFilter.GaussianBlur(rand.uniform(0.3, 1.4)))
        else:
            photo, mask = photo.resize((self.size, self.size), Image.BILINEAR), mask.resize((self.size, self.size), Image.NEAREST)
        x = torch.from_numpy(np.asarray(photo, np.float32) / 255).permute(2, 0, 1)
        if self.train:                                      # light colour change (the colours are labels: keep it mild)
            x = (x * rand.uniform(0.85, 1.15) + rand.uniform(-0.05, 0.05)).clamp(0, 1)
            if rand.random() < 0.3:
                x = (x + torch.randn_like(x) * rand.uniform(0.005, 0.03)).clamp(0, 1)
        m = torch.from_numpy(np.asarray(mask, np.float32) / 255)[None]
        names, colours, weight = labels_of(row, self.builder)
        inside = float(bool(row.get("corners")) and ((corners > -0.02) & (corners < 1.02)).all() and row["area"] > 0.02)
        return x, m, torch.from_numpy(corners.astype(np.float32)), torch.tensor(inside), names, colours, weight


def labels_of(row, builder=False):
    """A scene's names (vocab indices, -1 where not known) and colours with their weights."""
    lab = dict(row.get("labels") or {})                      # what a scene does not know is left out (-1, no colour)
    if builder:                                              # a builder's board drawn before the named boards came was none of them
        lab.setdefault("model", 0)
    if lab.get("model") in REAL_BUILD and "build" in lab:    # a Topre or buckling-spring board drawn with MX stems: its real build (vocab.py)
        lab["build"] = REAL_BUILD[lab["model"]]
    if "camera" in row and not build_seen(lab):              # a render whose build its picture does not show (vocab.py)
        lab.pop("build", None)
    if "camera" in row and lab.get("profile", -1) not in DRAWN_PROFILE_I:   # drawn as OEM caps, not as labelled (vocab.py)
        lab.pop("profile", None)
    if "profile" in lab:                                     # names a photo cannot tell apart are one name (vocab.SAME_PROFILE)
        lab["profile"] = SAME_PROFILE_I.get(lab["profile"], lab["profile"])
    names = torch.tensor([lab.get(k, -1) for k in VOCAB], dtype=torch.long)
    known = (lab.get("colours") or {})
    colours = torch.tensor([rgb(known[k]) if known.get(k) else [0, 0, 0] for k in COLOURS], dtype=torch.float32)
    weight = torch.tensor([float(bool(known.get(k))) for k in COLOURS])
    weight[COLOURS.index("accentCap")] *= float(lab.get("accent", False))
    return names, colours, weight


def key_step1(row, mask, corners, size):
    """What the first pass learns from a key batch's view (finder_data.FakeBoards step1): its mask (and whether one
    is known), the case top's corners as shares of the view, whether they are in it, the names and colours."""
    m = torch.from_numpy(np.asarray(mask, np.float32) / 255)[None] if mask is not None else torch.zeros(1, size, size)
    c = np.asarray(corners, np.float32) if corners is not None else np.full((4, 2), 0.5, np.float32)
    inside = float(corners is not None and ((c > -0.02) & (c < 1.02)).all() and row.get("area", 0) > 0.02)
    names, colours, weight = labels_of(row)
    return m, torch.from_numpy(c), torch.tensor(inside), names, colours, weight, torch.tensor(float(mask is not None))


def gold_entries():
    """The gold entries that have a mask (the ones scored)."""
    gold = json.loads((GOLD / "gold.json").read_text())
    return [e for e in gold["keyboards"] + gold["wide"] if (GOLD / "masks" / f"{e['id']}.png").exists()]


def gold_set():
    """The gold photos and masks, letterboxed: for the score only."""
    xs, ms, ids, keeps = [], [], [], []
    for e in gold_entries():
        mask_file = GOLD / "masks" / f"{e['id']}.png"
        photo, _ = square(Image.open(GOLD / e["photo"]).convert("RGB"), SIZE, (128, 128, 128))
        raw = Image.open(mask_file).convert("L")
        mask, _ = square(raw, SIZE, 0)
        keep = Image.new("L", raw.size, 255)                 # the entry's ignore boxes are left out on both sides
        for x0, y0, x1, y1 in e.get("ignore", []):
            ImageDraw.Draw(keep).rectangle([x0 * raw.width, y0 * raw.height, x1 * raw.width, y1 * raw.height], fill=0)
        keep, _ = square(keep, SIZE, 255)
        xs.append(torch.from_numpy(np.asarray(photo, np.float32) / 255).permute(2, 0, 1))
        ms.append(torch.from_numpy(np.asarray(mask, np.float32) / 255 > 0.5))
        keeps.append(torch.from_numpy(np.asarray(keep, np.float32) / 255 > 0.5))
        ids.append(e["id"])
    return torch.stack(xs), torch.stack(ms), ids, torch.stack(keeps)


def slim(row):
    """A scene row with only what training reads: pass 2's rows also carry every key, which every data
    worker would otherwise hold a copy of (k3 ran out of memory so with three sets)."""
    return {k: row[k] for k in ("id", "seed", "labels", "corners", "area") if k in row}


def losses(out, m, corners, inside, names, colours, weight, has_mask=None):
    logit = out["mask"]
    p = torch.sigmoid(logit)
    dice = 1 - (2 * (p * m).sum((1, 2, 3)) + 1) / (p.sum((1, 2, 3)) + m.sum((1, 2, 3)) + 1)
    if has_mask is None:
        mask = F.binary_cross_entropy_with_logits(logit, m) + dice.mean()
    else:                                                    # a key batch: real key photos have no mask here
        per = F.binary_cross_entropy_with_logits(logit, m, reduction="none").mean((1, 2, 3)) + dice
        mask = (per * has_mask).sum() / len(per)
    corner = ((out["corners"] - corners.clamp(0, 1)).abs().sum(-1).mean(-1) * inside).sum() / inside.sum().clamp(min=1)
    name = 0
    for j, k in enumerate(VOCAB):
        ce = F.cross_entropy(out["names"][k], names[:, j], reduction="none", ignore_index=-1)
        keep = (names[:, j] >= 0).float()
        if k == "language":                                 # only a standard layout's legends have a language
            keep = keep * (names[:, list(VOCAB).index("standard")] != VOCAB["standard"].index("none")).float()
        name = name + (ce * keep).sum() / len(ce)
    colour = ((out["colours"] - colours).abs().sum(-1) * weight).sum() / weight.sum().clamp(min=1)
    return {"mask": mask, "corner": 5 * corner, "name": name, "colour": 3 * colour}


def key_losses(keys, heat, quad, qw, hw, col, cw, st, sw, an, aw, gr, gw, a):
    """The key head's losses, as train-finder.py's: heat (focal), the corners, the colours and the sticker; and what each
    key is (kind, state, role) and its place in the layout (anatomy_loss)."""
    k = {n: v.float() for n, v in keys.items()}
    assert k["anatomy"].shape[1] == ANATOMY
    return {"keyHeat": a.key_weight * focal(k["heat"], heat, hw), "keyQuad": a.key_weight * a.quad_weight * quad_loss(k["quad"], quad, qw),
            "keyColour": a.key_weight * a.key_colour_weight * colour_loss(k["colour"], col, cw),
            "keySticker": a.key_weight * a.sticker_weight * sticker_loss(k["sticker"], st, sw),
            "keyAnatomy": a.key_weight * a.anatomy_weight * anatomy_loss(k["anatomy"], an, aw, k["grid"], gr, gw)}


class KeysOnly(torch.nn.Module):
    """The one model as the finder's scoring wants it: heat, quad, colour, sticker, anatomy, grid."""

    def __init__(self, net):
        super().__init__()
        self.net = net

    def forward(self, x):
        k = self.net(x)["keys"]
        return k["heat"], k["quad"], k["colour"], k["sticker"], k["anatomy"], k["grid"]


def endless(loader, sampler, epoch):
    """A loader's batches without end, each pass a new order of draws (set_epoch where the sampler has it)."""
    while True:
        if hasattr(sampler, "set_epoch"):
            sampler.set_epoch(epoch)
        epoch += 1
        yield from loader


def teaching(out, taught, temperature=2.0):
    """What the student learns from a teacher (a bigger run, --teacher): its mask, corners and colours, and
    how sure it is of each name (softened by the temperature), on the same photo."""
    mask = F.binary_cross_entropy_with_logits(out["mask"], torch.sigmoid(taught["mask"]))
    corner = (out["corners"] - taught["corners"]).abs().sum(-1).mean()
    name = sum(F.kl_div(F.log_softmax(out["names"][k] / temperature, -1), F.softmax(taught["names"][k] / temperature, -1),
                        reduction="batchmean") * temperature ** 2 for k in VOCAB)
    colour = (out["colours"] - taught["colours"]).abs().sum(-1).mean()
    return {"teachMask": mask, "teachCorner": 5 * corner, "teachName": name, "teachColour": 3 * colour}


class TeacherEnsemble(torch.nn.Module):
    """Combines comma-separated teacher runs into one soft-target teacher, resizing inputs to each teacher's
    native resolution and using per-head weights when specialised teachers (t15, t18, t19-s4000) are paired."""

    def __init__(self, spec, device):
        super().__init__()
        self.names = [s.strip() for s in spec.split(",") if s.strip()]
        self.models = torch.nn.ModuleList([load_run(RUNS / n, map_location=device).to(device).eval() for n in self.names])
        for p in self.parameters():
            p.requires_grad_(False)
        self.head_weights = {}
        if set(self.names) == {"t15", "t18", "t19-s4000"}:
            pick = lambda a, b, c: [{"t15": a, "t18": b, "t19-s4000": c}[n] for n in self.names]
            self.head_weights = {
                "colours": pick(0.15, 0.50, 0.35),
                "corners": pick(0.50, 0.15, 0.35),
                "language": pick(0.25, 0.50, 0.25),
                "profile": pick(0.25, 0.50, 0.25),
                "exposure": pick(0.25, 0.50, 0.25),
                "split": pick(0.25, 0.50, 0.25),
            }

    @torch.no_grad()
    def forward(self, x):
        outs = []
        for m in self.models:
            xi = x if x.shape[-1] == m.input else F.interpolate(x, (m.input, m.input), mode="bilinear", align_corners=False)
            o = m(xi)
            mask = o["mask"]
            if mask.shape[-2:] != x.shape[-2:]:
                mask = F.interpolate(mask, x.shape[-2:], mode="bilinear", align_corners=False)
            outs.append({
                "mask": torch.sigmoid(mask.float()),
                "corners": o["corners"].float(),
                "colours": o["colours"].float(),
                "names": {k: v.float() for k, v in o["names"].items()},
            })
        eq = [1.0 / len(outs)] * len(outs)
        blend = lambda key, vals: sum(w * v for w, v in zip(self.head_weights.get(key, eq), vals))
        mask_p = blend("mask", [o["mask"] for o in outs]).clamp(1e-6, 1 - 1e-6)
        return {
            "mask": torch.logit(mask_p),
            "corners": blend("corners", [o["corners"] for o in outs]),
            "colours": blend("colours", [o["colours"] for o in outs]),
            "names": {k: blend(k, [o["names"][k] for o in outs]) for k in VOCAB},
        }


REAL_HEADS = ("ref", "language", "standard", "size", "profile", "build")   # the real hold-out's heads, pooled into its score


@torch.no_grad()
def score_held(net, loader, device, labelled=False):
    net.eval()
    hits, counts, n, iou, corner, colour = {k: 0 for k in VOCAB}, {k: 0 for k in VOCAB}, 0, 0.0, 0.0, 0.0
    for x, m, corners, inside, names, colours, weight in loader:
        x, m = x.to(device), m.to(device)
        out = net(x)
        p = (out["mask"] > 0).float()
        iou += ((p * m).sum((1, 2, 3)) / ((p + m).clamp(max=1).sum((1, 2, 3)) + 1e-6)).sum().item()
        corner += ((out["corners"].cpu() - corners).norm(dim=-1).mean(-1) * inside).sum().item() / max(1, inside.sum().item()) * len(x)
        colour += (out["colours"].cpu() - colours)[:, :4].abs().mean().item() * len(x)
        for j, k in enumerate(VOCAB):
            hits[k] += (out["names"][k].argmax(-1).cpu() == names[:, j]).sum().item()
            counts[k] += (names[:, j] >= 0).sum().item()
        n += len(x)
    net.train()
    return {"maskIoU": round(iou / n, 4), "cornerErr": round(corner / n, 4), "colourErr": round(colour / n, 4),
            **{f"{k}Acc": round(v / max(1, counts[k]), 4) for k, v in hits.items()}, **({"labelled": counts} if labelled else {})}


@torch.no_grad()
def score_gold(net, gold, device):
    net.eval()
    xs, ms, _, keeps = gold
    ious = []
    for i in range(0, len(xs), 16):                         # in batches, without gradients
        p = net(xs[i:i + 16].to(device))["mask"][:, 0] > 0
        m, k = ms[i:i + 16].to(device), keeps[i:i + 16].to(device)
        ious += ((p & m & k).sum((1, 2)) / (((p | m) & k).sum((1, 2)) + 1e-6)).tolist()
    net.train()
    return round(float(np.mean(ious)), 4)


def balanced(rows, spec, rounds=30):
    """Per row, how often to draw it (mean 1) so each group of heads in spec comes out tempered: a class's
    share becomes its count ** 0.5 over the sum, and with '/' each nested head is tempered within its parent
    (languages within each standard: ANSI boards are all en-US, so a flat language target would push ISO).
    Groups (',') are raked: fitted in turn until they all hold."""
    def targets(group, rows, share=1.0):
        counts = {}
        for r in rows:
            counts.setdefault(r["labels"].get(group[0], -1), []).append(r)
        total = sum(len(v) ** 0.5 for v in counts.values())
        out = {}
        for c, sub in counts.items():
            part = share * len(sub) ** 0.5 / total
            out.update({(c, *k): v for k, v in targets(group[1:], sub, part).items()} if len(group) > 1 else {(c,): part})
        return out
    weight, n = np.ones(len(rows)), len(rows)
    fits = []
    for group in (g.split("/") for g in spec.split(",")):
        where = {}
        for i, r in enumerate(rows):
            where.setdefault(tuple(r["labels"].get(h, -1) for h in group), []).append(i)
        goal = targets(group, rows)
        fits.append([(np.array(ii), goal[k] * n) for k, ii in where.items()])
    for _ in range(rounds):
        for fit in fits:
            for ii, want in fit:
                weight[ii] *= want / weight[ii].sum()
    return weight * n / weight.sum()


def favoured(rows, languages, share, cap, name=""):
    """Per row, how often to draw it (mean 1) so rows labelled one of languages (vocab indices) make share of a set's
    draws, each drawn at most cap times as often as the others; within them each language is tempered (its share of
    the favoured draws goes as its count ** 0.5), so sv-SE stays first and nb-NO and da-DK are not drowned. A set already
    above share is only tempered; a set without them is left."""
    lang = [(r.get("labels") or {}).get("language") for r in rows]
    hit = np.array([x in languages for x in lang], bool)
    n, part = len(hit), hit.mean() if len(hit) else 0.0
    weight = np.ones(n)
    if part > 0:
        counts = {x: sum(1 for y in lang if y == x) for x in languages}
        counts = {x: c for x, c in counts.items() if c}
        mass = hit.sum() if part >= share or part == 1 else share / (1 - share) * (n - hit.sum())   # the favoured rows' draws
        root = sum(c ** 0.5 for c in counts.values())
        for x, c in counts.items():
            weight[np.array([y == x for y in lang])] = min(cap, mass * c ** 0.5 / root / c)
        weight *= n / weight.sum()
    if name:
        per = {VOCAB["language"][x]: f"{weight[np.array([y == x for y in lang])].sum() / max(1, n):.1%}" for x in sorted(languages)}
        print(f"favoured in {name}: {part:.1%} of rows -> {weight[hit].sum() / max(1, n):.1%} of draws {per}", flush=True)
    return weight


def shared(weights, shares):
    """The sets' row weights joined into one, with each set in shares (index: fraction) drawn that fraction of the
    time; the other sets split the rest as their weights stand (by size, unless balanced). Keeps a small set, such
    as the real photos, from being drowned out when big synthetic sets join."""
    rest = 1 - sum(shares.values())
    assert 0 < rest <= 1 and all(f > 0 for f in shares.values()), f"shares must be positive and sum below 1: {shares}"
    free = sum(w.sum() for i, w in enumerate(weights) if i not in shares)
    return np.concatenate([w * (shares[i] * free / rest / w.sum()) if i in shares else w for i, w in enumerate(weights)])


class DistributedWeightedSampler(Sampler):
    """WeightedRandomSampler split across the ranks of a torchrun job: each epoch one draw of
    num_samples rows (with replacement, by weight) is made from a generator seeded by the seed and
    the epoch, alike on every rank, and rank r takes draws r, r + world, r + 2 world, ...: the ranks
    share the draws between them without overlap, and together they draw the weights' distribution
    as the one-GPU sampler does. Every rank gets the same count (the draw is padded up to a multiple
    of world), so no rank waits for a batch that never comes. Call set_epoch() before each epoch."""

    def __init__(self, weights, num_samples, rank, world, seed=0):
        self.weights = torch.as_tensor(np.asarray(weights), dtype=torch.double)
        self.rank, self.world, self.seed, self.epoch = rank, world, seed, 0
        self.per_rank = math.ceil(num_samples / world)

    def set_epoch(self, epoch):
        self.epoch = epoch

    def __len__(self):
        return self.per_rank

    def __iter__(self):
        draw = torch.multinomial(self.weights, self.per_rank * self.world, replacement=True,
                                 generator=torch.Generator().manual_seed(self.seed * 1_000_003 + self.epoch))
        return iter(draw[self.rank::self.world].tolist())


def distributed():
    """(rank, local rank, world size) under torchrun, else None: torchrun sets LOCAL_RANK for each process."""
    if "LOCAL_RANK" not in os.environ:
        return None
    return int(os.environ["RANK"]), int(os.environ["LOCAL_RANK"]), int(os.environ["WORLD_SIZE"])


LR_SCALES = {"none": lambda world: 1.0, "linear": lambda world: float(world), "sqrt": lambda world: world ** 0.5}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--name", required=True)
    ap.add_argument("--backbone", default="mnv3l", help="mnv3s, mnv3l, repvit_m0_9 or repvit_m1_1")
    ap.add_argument("--heads", default="mean", help="mean, or keyboard: the names and colours also pooled over the model's own mask")
    ap.add_argument("--input", type=int, default=INPUT, help="the photos' side in pixels")
    ap.add_argument("--extra", action="append", default=[], help="another scene folder (photos/, masks/, scenes.jsonl) to train on too, e.g. the branded meshes")
    ap.add_argument("--steps", type=int, default=20000)
    ap.add_argument("--batch", type=int, default=32)
    ap.add_argument("--lr", type=float, default=1e-3)
    ap.add_argument("--lr-scale", default="none", choices=sorted(LR_SCALES),
                    help="under torchrun: the learning rate times the GPU count (linear) or its square root (sqrt), "
                    "as the global batch is --batch times the GPU count; none (the default) keeps --lr. One GPU: no change")
    ap.add_argument("--every", type=int, default=1000, help="score every this many steps")
    ap.add_argument("--workers", type=int, default=6)
    ap.add_argument("--from-run", help="start from this run's model.pt")
    ap.add_argument("--amp", action="store_true", help="16-bit autocast: bfloat16 on CUDA; float16 with a GradScaler on Apple GPUs (mps)")
    ap.add_argument("--teacher", help="a bigger run whose answers the student also learns to match (distillation)")
    ap.add_argument("--teach", type=float, default=1.0, help="the weight of the teacher's answers against the true ones")
    ap.add_argument("--device", default="auto")
    ap.add_argument("--synth", help="the main synthetic set (photos/, masks/, scenes.jsonl; held-out rows come from it), default training/data/synth")
    ap.add_argument("--seed", type=int, default=0, help="the run's seed: the same seed and arguments give the same run (equal-terms trials)")
    ap.add_argument("--resume", action="store_true", help="carry on from the run's checkpoint.pt (written at every score), if there is one")
    ap.add_argument("--balance", default="", help="the main set's rows drawn so each head's classes come out tempered (shares ** 0.5, normalised; no gold numbers), "
                    "e.g. standard/language,build: '/' nests (languages tempered within each standard), ',' rakes groups together")
    ap.add_argument("--share", action="append", default=[], metavar="FOLDER=FRACTION",
                    help="draw this --extra folder's photos this fraction of the time, whatever the other sets' sizes, e.g. "
                    "keyboard-from-photo/training/data/real/train=0.1; the other sets split the rest by size")
    ap.add_argument("--keys", nargs="*", default=[], help="pass-2 sets (photos/, masks/, scenes.jsonl, boards/): the key head joins and learns from them")
    ap.add_argument("--key-real", nargs="*", default=[], help="real photos' trusted key boxes (keys/finder-real-boxes.py's finder-boxes.jsonl)")
    ap.add_argument("--key-real-share", type=float, default=0.1, help="the real key boxes' share of the key batches' draws")
    ap.add_argument("--key-input", type=int, default=1024, help="the key batches' side in pixels")
    ap.add_argument("--key-batch", type=int, default=8, help="the key batches' size (each GPU's)")
    ap.add_argument("--key-share", type=float, default=0.5, help="the share of steps that are key batches")
    ap.add_argument("--key-weight", type=float, default=1.0, help="the key head's losses against the first pass's")
    ap.add_argument("--quad-weight", type=float, default=1.0)
    ap.add_argument("--key-colour-weight", type=float, default=0.5)
    ap.add_argument("--anatomy-weight", type=float, default=1.0, help="what each key is (kind, state, role) and its place in the layout")
    ap.add_argument("--sticker-weight", type=float, default=0.5)
    ap.add_argument("--key-held", type=int, default=100, help="held-out key photos per set")
    ap.add_argument("--checkpointing", action="store_true", help="recompute the backbone's activations (less memory)")
    ap.add_argument("--amp-dtype", default="auto", choices=("auto", "float16", "bfloat16"),
                    help="--amp's 16-bit type: auto is bfloat16 on CUDA, float16 (with a GradScaler) on Apple GPUs; bfloat16 never scales")
    ap.add_argument("--channels-last", action="store_true", help="the network and its inputs in channels-last memory order")
    ap.add_argument("--freeze-stages", type=int, default=0, help="keep the timm backbone's stem and first N stages as loaded (no gradients)")
    ap.add_argument("--compile", action="store_true", help="torch.compile the network for training (scoring uses it as is)")
    ap.add_argument("--fused-adamw", action="store_true", help="AdamW's fused kernel (one launch for every weight; CUDA and Apple GPUs)")
    ap.add_argument("--ln-bf16", action="store_true",
                    help="the ConvNeXt blocks' LayerNorm in bfloat16 under --amp-dtype bfloat16 (autocast runs it in float32): "
                    "8 %% faster blocks on the Mac Studio, the same outputs (docs/studio-speed.md); the weights load either way")
    ap.add_argument("--accum", type=int, default=1,
                    help="each step's batches (--batch, --key-batch) drawn in this many parts, their gradients added before the "
                    "update: the same learning in about 1/N of the activations' memory, a little slower (the network has no "
                    "batch statistics, so the parts add up to the whole)")
    ap.add_argument("--shared-rows", action=argparse.BooleanOptionalAction, default=True,
                    help="the training rows in one mapped file every data worker reads (row_store.py) instead of a copy each")
    ap.add_argument("--rows-dir", help="where --shared-rows writes them (default: a new temporary folder, removed at the end)")
    ap.add_argument("--save-every", type=int, default=0,
                    help="also write checkpoint.pt every this many steps, between the scores (0: only at a score); SIGTERM writes one too")
    ap.add_argument("--real-held", help="real photos never trained on (training/real/hold-out-real.py), scored at every score and added to it, "
                    "so the step kept is the one that reads real photos best, not only renders")
    ap.add_argument("--real-held-weight", type=float, default=4.0,
                    help="the weight of the real hold-out's pooled accuracy (right over labelled, REAL_HEADS together) in the score: "
                    "t18's score moved 0.025 over its run, so 4 makes a real point (0.04) outweigh the rendered parts")
    ap.add_argument("--favour-language", default="", help="languages (e.g. sv-SE,nb-NO,da-DK) whose rows are drawn --favour-share of "
                    "each set's draws (scene and key sets alike; the sets' shares against each other stay), so the owner's first boards are most of the training")
    ap.add_argument("--favour-share", type=float, default=0.55, help="the favoured languages' share of each set's draws (a set already above it is left)")
    ap.add_argument("--favour-cap", type=float, default=16.0, help="at most this many times a favoured row's draws against the others'")
    ap.add_argument("--favour-cap-for", action="append", default=[], metavar="FOLDER=CAP",
                    help="another cap for one set: a small real set's favoured photos repeated too often would be learnt by heart")
    ap.add_argument("--keep-steps", action="store_true", help="also keep the weights of every score, as steps/<step>.pt (several steps checked end to end)")
    a = ap.parse_args()
    assert a.accum >= 1 and a.batch % a.accum == 0 and a.key_batch % a.accum == 0, "--accum must divide --batch and --key-batch"
    ddp = distributed()                                      # (rank, local rank, world) under torchrun, else None
    rank, world = (ddp[0], ddp[2]) if ddp else (0, 1)
    lead = rank == 0                                         # the one process that scores, prints and writes
    torch.manual_seed(a.seed + rank)                         # rank 0 (and one GPU) as before; DDP copies rank 0's weights
    random.seed(a.seed + rank)                               # to the others, and their dropout and photo changes differ
    np.random.seed(a.seed + rank)
    global SIZE, SYNTH
    SIZE = a.input
    SYNTH = Path(a.synth) if a.synth else SYNTH
    if ddp:                                                  # one GPU per process; CPU (gloo) for a test run
        if a.device == "auto":
            a.device = "cuda" if torch.cuda.is_available() else "cpu"
        assert a.device in ("cuda", "cpu"), f"under torchrun --device is cuda or cpu, not {a.device}"
        device = f"cuda:{ddp[1]}" if a.device == "cuda" else "cpu"
        if a.device == "cuda":
            torch.cuda.set_device(ddp[1])
        torch.distributed.init_process_group("nccl" if a.device == "cuda" else "gloo", timeout=datetime.timedelta(minutes=30))
    else:
        device = a.device if a.device != "auto" else ("cuda" if torch.cuda.is_available() else "mps" if torch.backends.mps.is_available() else "cpu")
    cuda = torch.device(device).type == "cuda"
    # --amp: bfloat16 on CUDA (no scaling needed); float16 on Apple GPUs, measured 1.46x a ConvNeXt stage's fp32 step on an
    # M3 (bfloat16 there 1.26x), with a GradScaler so small gradients do not vanish. Off elsewhere (CPU).
    mps = torch.device(device).type == "mps"
    half = {"float16": torch.float16, "bfloat16": torch.bfloat16}.get(a.amp_dtype, torch.bfloat16 if cuda else torch.float16)
    amp = dict(device_type="cuda" if cuda else "mps" if mps else "cpu", dtype=half, enabled=a.amp and (cuda or mps))
    scaler = torch.amp.GradScaler(amp["device_type"], enabled=amp["enabled"] and half == torch.float16)
    rows = [slim(json.loads(line)) for line in (SYNTH / "scenes.jsonl").read_text().splitlines() if line.strip()]
    rows = [r for r in rows if (SYNTH / "photos" / f"{r['id']}.jpg").exists() and (SYNTH / "masks" / f"{r['id']}.png").exists()]
    gold = gold_set() if lead else None                      # the photos only where they are scored
    gold_ids = set(gold[2]) if lead else {e["id"] for e in gold_entries()}
    clash = gold_ids & {r["id"] for r in rows}
    assert not clash, f"gold photos among the training rows: {sorted(clash)[:5]}"
    train = [r for r in rows if r["seed"] % HELD_OUT]
    held = [r for r in rows if not r["seed"] % HELD_OUT][:1500]
    extra = []
    for folder in map(Path, a.extra):                      # other scenes, labelled as far as they are known
        found = [slim(json.loads(line)) for line in (folder / "scenes.jsonl").read_text().splitlines() if line.strip()]
        extra.append(Scenes([r for r in found if (folder / "photos" / f"{r['id']}.jpg").exists()   # a photo whose mask was lost
                             and (folder / "masks" / f"{r['id']}.png").exists()], True, folder))  # (an SSD drop) is left out
        assert not gold_ids & {r["id"] for r in extra[-1].rows}, "gold photos among the extra scenes"
    if lead:
        print(f"{len(train)} training photos, {len(held)} held out, {len(gold_ids)} gold; device {device}", flush=True)
    if ddp and lead:
        print(f"torchrun: {world} processes ({'nccl' if cuda else 'gloo'}), batch {a.batch} each, {a.batch * world} in all", flush=True)
    rows_dir = None
    if a.shared_rows:                                        # one copy of the rows for every data worker (row_store.py)
        import atexit
        import shutil
        import tempfile
        rows_dir = Path(a.rows_dir) if a.rows_dir else Path(tempfile.mkdtemp(prefix=f"reader-rows-{a.name}-"))
        if not a.rows_dir:
            atexit.register(shutil.rmtree, rows_dir, True)
        for n, e in enumerate(extra):
            e.rows = RowStore.write(e.rows, rows_dir / f"r{rank}-extra-{n}")
    sets = torch.utils.data.ConcatDataset([Scenes(RowStore.write(train, rows_dir / f"r{rank}-main") if rows_dir else train, True), *extra])
    sampler, shares = None, {}
    for spec in a.share:                                     # index into sets: the main set is 0, the extras follow
        folder, fraction = spec.rsplit("=", 1)
        found = [i for i, f in enumerate(a.extra) if Path(f).resolve() == Path(folder).resolve()]
        assert found, f"--share names a folder that is not an --extra: {folder}"
        shares[found[0] + 1] = float(fraction)
    favour = {VOCAB["language"].index(x) for x in a.favour_language.split(",") if x}
    caps = {Path(f).resolve(): float(c) for f, c in (spec.rsplit("=", 1) for spec in a.favour_cap_for)}

    def favour_weights(rows, folder):
        if not favour:
            return np.ones(len(rows))
        return favoured(rows, favour, a.favour_share, caps.get(Path(folder).resolve(), a.favour_cap), Path(folder).name if lead else "")
    if a.balance or shares or favour:
        weights = [balanced(train, a.balance) if a.balance else np.ones(len(train)), *(np.ones(len(e)) for e in extra)]
        if favour:
            weights = [w * f for w, f in zip(weights, [favour_weights(train, SYNTH), *(favour_weights(e.rows, d) for e, d in zip(extra, a.extra))])]
            weights = [w * len(w) / w.sum() for w in weights]
        weight = shared(weights, shares)
        if ddp:
            sampler = DistributedWeightedSampler(weight, len(sets), rank, world, seed=a.seed)
        else:
            sampler = torch.utils.data.WeightedRandomSampler(weight, len(sets), generator=torch.Generator().manual_seed(a.seed))
        ends = np.cumsum([0, *map(len, weights)])
        drawn = [round(float(weight[s:e].sum() / weight.sum()), 4) for s, e in zip(ends, ends[1:])]
        if lead:
            print(f"drawn per set (main, then extras): {drawn}", flush=True)
    elif ddp:                                                # shuffled, each rank its own part
        sampler = torch.utils.data.distributed.DistributedSampler(sets, num_replicas=world, rank=rank, shuffle=True, seed=a.seed)
    loader = DataLoader(sets, batch_size=a.batch // a.accum, shuffle=sampler is None, sampler=sampler, num_workers=a.workers, drop_last=True, persistent_workers=a.workers > 0)
    held_loader = DataLoader(Scenes(held, False), batch_size=32, num_workers=a.workers) if lead else None
    real_held_loader = None
    if a.real_held:                                          # never trained on: no id of it among the training rows
        folder = Path(a.real_held)
        real_rows = [slim(json.loads(line)) for line in (folder / "scenes.jsonl").read_text().splitlines() if line.strip()]
        trained = {r["id"] for r in train} | {r["id"] for e in extra for r in e.rows}
        assert not trained & {r["id"] for r in real_rows}, f"--real-held photos among the training rows: {sorted(trained & {r['id'] for r in real_rows})[:5]}"
        if lead:
            real_held_loader = DataLoader(Scenes(real_rows, False, folder), batch_size=32, num_workers=a.workers)
            print(f"{len(real_rows)} real photos held out ({folder.name})", flush=True)
    key_loader = key_sampler = None
    key_held = {}
    if a.keys:                                               # the key sets: every 20th board held out, as the finder's
        key_sets = []
        for folder in a.keys:
            rows = set_rows(folder)
            assert not gold_ids & {r["id"] for r in rows}, f"gold photos among the key set {folder}"
            kept = [r for r in rows if r["seed"] % HELD_OUT]
            if rows_dir:
                kept = RowStore.write(kept, rows_dir / f"r{rank}-keys-{len(key_sets)}")
            key_sets.append(FakeBoards(folder, kept, a.key_input, True,
                                       step1=functools.partial(key_step1, size=a.key_input), anatomy=True))
            key_held[Path(folder).name] = FakeBoards(folder, [r for r in rows if not r["seed"] % HELD_OUT][:a.key_held], a.key_input, False)
        real = []
        for path in a.key_real:
            real.append(RealBoxes(path, a.key_input, anatomy=True))   # no anatomy known: judged on nothing
            real[-1].step1 = functools.partial(key_step1, size=a.key_input)
        fake_n, real_n = sum(map(len, key_sets)), sum(map(len, real))
        share = a.key_real_share if real_n else 0.0
        key_weights = [(1 - share) / fake_n] * fake_n + ([share / real_n] * real_n if real_n else [])
        if favour:                                           # the fake boards' draws within each key set; the real boxes carry no language
            key_weights = list(np.concatenate([favour_weights(k.rows, f) for k, f in zip(key_sets, a.keys)])
                               * (1 - share) / fake_n) + key_weights[fake_n:]
        key_data = torch.utils.data.ConcatDataset(key_sets + real)
        key_sampler = SplitWeightedSampler(key_weights, len(key_data), rank, world, a.seed)
        key_loader = DataLoader(key_data, batch_size=a.key_batch // a.accum, sampler=key_sampler, num_workers=a.workers, drop_last=True, persistent_workers=a.workers > 0)
        if lead:
            print(f"keys: {fake_n} fake photos in {len(key_sets)} sets, {real_n} real ({share:.0%} of key draws), "
                  f"{sum(map(len, key_held.values()))} held out; {a.key_share:.0%} of steps at {a.key_input} px", flush=True)
    net = ReaderNet(pretrained=not a.from_run, backbone=a.backbone, input=a.input, heads=a.heads, keys=bool(a.keys)).to(device)
    if a.ln_bf16:                                            # before the freeze and the optimizer: the swap makes new weights
        assert amp["enabled"] and half == torch.bfloat16, "--ln-bf16 needs --amp with bfloat16"
        n = bf16_layernorms(net)
        assert n, "--ln-bf16: no ConvNeXt block found (a timm ConvNeXt backbone is needed)"
        if lead:
            print(f"bf16 LayerNorm in {n} ConvNeXt blocks", flush=True)
    if a.checkpointing:
        net.checkpointing()
    if a.from_run:
        state, grown = fit_vocab(net, torch.load(RUNS / a.from_run / "model.pt", map_location=device))
        net.load_state_dict(state)
        if lead:
            print(f"from {a.from_run}; heads grown since: {grown}", flush=True)   # names the vocab gained since
    if a.freeze_stages:                                      # the earliest features (edges, textures) kept as loaded
        frozen = re.compile(r"taps\.body\.(stem|stages[._](" + "|".join(map(str, range(a.freeze_stages))) + r"))[._]")
        held_still = [p for n, p in net.named_parameters() if frozen.match(n)]
        assert held_still, "--freeze-stages: no stem or stage found (a timm ConvNeXt backbone is needed)"
        for p in held_still:
            p.requires_grad_(False)
        if lead:
            print(f"frozen: the stem and stages 0-{a.freeze_stages - 1}, {sum(p.numel() for p in held_still):,} weights", flush=True)
    if a.channels_last:
        net = net.to(memory_format=torch.channels_last)
    teacher = None
    if a.teacher:                                            # one teacher or a comma-separated ensemble (distillation)
        if "," in a.teacher:
            teacher = TeacherEnsemble(a.teacher, device)
        else:
            teacher = load_run(RUNS / a.teacher, map_location=device).to(device).eval()
            for t in teacher.parameters():
                t.requires_grad_(False)
        if lead:
            print(f"taught by {a.teacher} (weight {a.teach})", flush=True)
    lr = a.lr * (LR_SCALES[a.lr_scale](world) if ddp else 1.0)
    if ddp and lead:
        print(f"learning rate {lr:g} (--lr {a.lr:g}, --lr-scale {a.lr_scale})", flush=True)
    opt = torch.optim.AdamW([p for p in net.parameters() if p.requires_grad], lr=lr, weight_decay=1e-4,
                            **({"fused": True} if a.fused_adamw else {}))
    sched = torch.optim.lr_scheduler.LambdaLR(opt, lambda s: min(1, (s + 1) / 500) * 0.5 * (1 + math.cos(math.pi * min(s, a.steps) / a.steps)))
    out_dir = RUNS / a.name
    if lead:
        out_dir.mkdir(parents=True, exist_ok=True)
    metrics = {"args": vars(a), "data": {"train": len(train), "extra": sum(len(e) for e in extra), "held": len(held), "gold": len(gold_ids),
                                         **({"realHeld": len(real_held_loader.dataset)} if real_held_loader else {}),
                                         **({"keys": len(key_loader.dataset), "keysHeld": {k: len(v) for k, v in key_held.items()}} if a.keys else {})}, "history": []}
    if ddp:
        metrics["distributed"] = {"world": world, "globalBatch": a.batch * world, "lr": lr}
    best, step, started, running = float("-inf"), 0, time.time(), {}   # a first score below -1 (an untrained net) is still kept
    checkpoint = out_dir / "checkpoint.pt"
    if a.resume and checkpoint.exists():                   # a machine that went down: on from the last score
        saved = torch.load(checkpoint, map_location=device, weights_only=False)
        net.load_state_dict(saved["net"])
        opt.load_state_dict(saved["opt"])
        sched.load_state_dict(saved["sched"])
        if saved.get("scaler"):                                 # a float16 run on an Apple GPU: its loss scale goes on too
            scaler.load_state_dict(saved["scaler"])
        best, step, running = saved["best"], saved["step"], saved["running"]
        metrics["history"], metrics["resumed"] = saved["history"], metrics.get("resumed", []) + [step]
        if saved["bestRow"]:
            metrics["best"] = saved["bestRow"]
        if lead:
            print(f"resumed at step {step}", flush=True)
    model = net                                              # the bare network: scored and saved (no "module." prefix)
    if ddp:                                                  # every head gets a gradient at every step (tests/test_reader_ddp.py),
        net = torch.nn.parallel.DistributedDataParallel(     # so no find_unused_parameters
            net, device_ids=[ddp[1]] if cuda else None, find_unused_parameters=False)
        torch.distributed.barrier()                          # everyone has read the checkpoint before rank 0 writes the next one
    if a.compile:
        net = torch.compile(net)
    first = step
    window = []                                              # this window's losses, still on the GPU

    def flush():                                             # the window's losses into the running means (one wait)
        for names_, values in [(n, v.tolist()) for n, v in window]:
            for k, v in zip(names_, values):
                running[k] = 0.98 * running.get(k, v) + 0.02 * v
        window.clear()

    def save():                                              # whole or not at all, even if the machine stops mid-write
        torch.save({"net": model.state_dict(), "opt": opt.state_dict(), "sched": sched.state_dict(), "scaler": scaler.state_dict(), "step": step, "best": best,
                    "bestRow": metrics.get("best"), "running": running, "history": metrics["history"]}, checkpoint.with_suffix(".tmp"))
        checkpoint.with_suffix(".tmp").replace(checkpoint)

    # SIGTERM (one process, not torchrun): finish the step, write the checkpoint, end with 0; `--resume` carries on
    stop = False
    if not ddp:
        def stopping(signum, frame):
            nonlocal stop
            stop = True
        signal.signal(signal.SIGTERM, stopping)
    per_epoch = lambda dl: max(1, len(dl) // a.accum)        # noqa: E731 - steps in one pass over a loader's draws
    scene_batches = endless(loader, sampler, step // per_epoch(loader))   # a resumed run goes on to a new order of draws
    key_batches = endless(key_loader, key_sampler, step // per_epoch(key_loader)) if a.keys else None
    while step < a.steps:
        # this step's kind, alike on every rank: a key batch in --key-share of the steps, spread evenly
        keyed = a.keys and math.floor((step + 1) * a.key_share) > math.floor(step * a.key_share)
        opt.zero_grad(set_to_none=True)
        summed = {}
        for part in range(a.accum):                          # --accum: the step's batch in parts, their gradients added up
            if keyed:
                x, heat, quad, qw, hw, col, cw, st, sw, an, aw, gr, gw, m, corners, inside, names, colours, weight, has_mask = (
                    t.to(device, non_blocking=True) for t in next(key_batches))
            else:
                x, m, corners, inside, names, colours, weight = (t.to(device) for t in next(scene_batches))
                heat = has_mask = None
            if a.channels_last:
                x = x.contiguous(memory_format=torch.channels_last)
            last = part == a.accum - 1
            with (net.no_sync() if ddp and not last else contextlib.nullcontext()):   # DDP shares the gradients once, after the last part
                with torch.autocast(**amp):
                    out = net(x)
                    if teacher is not None and heat is None:
                        with torch.no_grad():
                            taught = teacher(x)
                out = {k: ({n: t.float() for n, t in v.items()} if isinstance(v, dict) else v.float()) for k, v in out.items()}
                parts = losses(out, m, corners, inside, names, colours, weight, has_mask)
                if heat is not None:
                    parts.update(key_losses(out["keys"], heat, quad, qw, hw, col, cw, st, sw, an, aw, gr, gw, a))
                if teacher is not None and heat is None:
                    taught = {k: ({n: t.float() for n, t in v.items()} if isinstance(v, dict) else v.float()) for k, v in taught.items()}
                    parts.update({k: a.teach * v for k, v in teaching(out, taught).items()})
                loss = sum(parts.values())
                if a.keys and heat is None:                  # the key head unused on a scene batch: a zero gradient, so DDP
                    loss = loss + 0 * sum(v.sum() for v in out["keys"].values())   # finds every parameter in every step
                scaler.scale(loss / a.accum).backward()      # without float16 (CUDA, CPU) the scaler passes everything through
            for k, v in parts.items():                       # the step's losses: the parts' mean
                summed[k] = summed.get(k, 0) + v.detach().float() / a.accum
            del out, loss
        parts = summed
        scaler.unscale_(opt)
        torch.nn.utils.clip_grad_norm_(net.parameters(), 5.0)
        scaler.step(opt)                                     # a step whose gradients overflowed is skipped, and the scale lowered
        scaler.update()
        sched.step()
        step += 1
        window.append((tuple(parts), torch.stack([v.detach().float() for v in parts.values()])))   # read back every 50 steps
        scoring = (step % a.every == 0 or step == a.steps) and lead
        saving = lead and (scoring or stop or (a.save_every and step % a.save_every == 0))
        if step % 50 == 0 or saving:
            flush()                                          # one wait for the GPU per 50 steps, not one per loss and step
        if step % 50 == 0 and lead:
            print(f"step {step} {(time.time() - started) / (step - first):.2f} s/step " + " ".join(f"{k} {v:.3f}" for k, v in running.items()), flush=True)
        if saving and not scoring:                           # a checkpoint without a score: little lost when the run stops
            save()
        if stop and not scoring:
            if lead:
                print(f"stopped at step {step} (signal); checkpoint saved, --resume carries on from here", flush=True)
            break
        if scoring:                                          # the others go on and wait at the next gradient
            held_score = score_held(model, held_loader, device)
            gold_iou = score_gold(model, gold, device)
            score = gold_iou + held_score["refAcc"] + held_score["languageAcc"] - 2 * held_score["cornerErr"] - 2 * held_score["colourErr"]
            real = {}
            if real_held_loader is not None:             # the rendered held-out photos sit at the ceiling: the real ones choose
                real = score_held(model, real_held_loader, device, labelled=True)
                real = {k: v for k, v in real.items() if k != "colourErr"}   # unweighted over unlabelled colours: not a measure
                n_real = sum(real["labelled"][k] for k in REAL_HEADS)     # pooled: ref alone rests on ~40 photos
                real["pooled"] = round(sum(real[f"{k}Acc"] * real["labelled"][k] for k in REAL_HEADS) / max(1, n_real), 4)
                score += a.real_held_weight * real["pooled"]
            found = {}
            if a.keys:                                   # the key head as the finder is scored: recall, precision, IoU, colours, stickers
                found = score_keys(KeysOnly(model), key_held, device)
                score += found["all"]["recall"] + found["all"]["precision"] + (found["all"]["iou"] or 0)
            metrics["history"].append({"step": step, "goldMaskIoU": gold_iou, **held_score, **({"keys": found} if found else {}),
                                       **({"real": real} if real else {}), "score": round(score, 4), "minutes": round((time.time() - started) / 60, 1)})
            print(json.dumps(metrics["history"][-1]), flush=True)
            if score > best:
                best = score
                torch.save(model.state_dict(), out_dir / "model.pt")
                metrics["best"] = metrics["history"][-1]
            torch.save(model.state_dict(), out_dir / "model-last.pt")
            if a.keep_steps:
                (out_dir / "steps").mkdir(exist_ok=True)
                torch.save(model.state_dict(), out_dir / "steps" / f"{step}.pt")
            (out_dir / "metrics.json").write_text(json.dumps(metrics, indent=1) + "\n")
            save()
            if stop:
                print(f"stopped at step {step} (signal); checkpoint saved, --resume carries on from here", flush=True)
                break
    if ddp:
        torch.distributed.barrier()                          # rank 0 has written the last score
        torch.distributed.destroy_process_group()


if __name__ == "__main__":
    main()
