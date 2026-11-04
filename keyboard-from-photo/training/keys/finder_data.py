"""The key finder's data, shared by its own trainer (train-finder.py) and the one model's (reader/train-reader.py
with --keys): pass-2 sets' photos with every cap top (FakeBoards), real photos' trusted key boxes (RealBoxes), the
view the net sees (letterboxed, at times a part enlarged), the held-out score and a weighted sampler that splits
its draws across torchrun's ranks. With step1=True a fake board also gives what the first pass learns from the
same view: the keyboard's mask, the case top's corners, its names and colours (scenes.jsonl's labels).
"""

import io
import json
import math
from pathlib import Path

import numpy as np
import torch
from PIL import Image, ImageFilter
from torch.utils.data import Dataset

from finder import SEEN, board_labels, decode, letterbox, score_photo, summary, targets

HELD_OUT = 20


def jitter(img, rng):
    """A photo's light, blur and compression changed a little, as phones differ."""
    if rng.random() < 0.3:
        img = img.filter(ImageFilter.GaussianBlur(rng.uniform(0.3, 1.8)))
    if rng.random() < 0.3:
        buf = io.BytesIO()
        img.save(buf, "JPEG", quality=int(rng.uniform(35, 85)))
        img = Image.open(io.BytesIO(buf.getvalue())).convert("RGB")
    x = torch.from_numpy(np.asarray(img, np.float32) / 255).permute(2, 0, 1)
    x = x * torch.tensor(rng.uniform(0.9, 1.1, 3), dtype=torch.float32).view(3, 1, 1)       # white balance
    return ((x - 0.5) * rng.uniform(0.75, 1.3) + 0.5 + rng.uniform(-0.1, 0.1)).clamp(0, 1)


def view(photo, quads, rng, size, zoom, mask=None):
    """The photo as the net sees it: letterboxed to a square and, with zoom, a random part of it enlarged (keys
    of every size); each quad (photo px; any points) moved into the view, and a mask (PIL L) with it. Returns
    (image, [quads in input px]), and the mask's view third when one is given."""
    square, (s, ox, oy) = letterbox(photo, size * 2 if zoom else size)
    quads = [np.asarray(q, float) * s + [ox, oy] for q in quads]
    if mask is not None:
        mask, _ = letterbox(mask.resize(photo.size, Image.NEAREST), square.size[0], 0)
    if zoom:
        side = square.size[0]
        crop = side / rng.uniform(1.0, 2.2)
        x0, y0 = rng.uniform(0, side - crop), rng.uniform(0, side - crop)
        k = size / crop
        box = (round(x0), round(y0), round(x0 + crop), round(y0 + crop))
        square = square.crop(box).resize((size, size), Image.BILINEAR)
        mask = mask.crop(box).resize((size, size), Image.NEAREST) if mask is not None else None
        quads = [(q - [x0, y0]) * k for q in quads]
    return (square, quads) if mask is None else (square, quads, mask)


def split_in_view(quads, size):
    """Quads whose cap top lies in the view (keys), those cut by its edge (ignored), and the keys' places in quads."""
    keys, cut, kept = [], [], []
    for n, q in enumerate(quads):
        inside = ((q >= 0) & (q <= size)).all(1)
        if inside.all():
            keys.append(q)
            kept.append(n)
        elif inside.any() or (0 <= q.mean(0)).all() and (q.mean(0) <= size).all():
            cut.append(q)
    return keys, cut, kept


class FakeBoards(Dataset):
    """A pass-2 set's photos (photos/, scenes.jsonl): every key at least SEEN visible is one to find, the
    others are not judged; each key's true colours and sticker from the set's boards/. With step1 (a function of the
    scene row, the view's mask or None, the case top's corners in the view as shares or None) its answer is added to
    each item: what the first pass learns from the same view. With anatomy each item also carries what each key is
    (kind, state, role) and its place in the layout (finder.targets' anatomy), right after the sticker's.
    The case's controls (knobs, rollers, buttons: the rows' "controls") are found as keys are."""

    def __init__(self, folder, rows, size, train, step1=None, anatomy=False):
        self.folder, self.rows, self.size, self.train, self.step1, self.anatomy = Path(folder), rows, size, train, step1, anatomy

    def step1_of(self, i, w, h):
        """The photo's mask (PIL L, or None) and its case top's corners (photo px, or None)."""
        row = self.rows[i]
        file = self.folder / "masks" / f"{row['id']}.png"
        corners = np.asarray(row["corners"], float) * [w, h] if row.get("corners") else None
        return (Image.open(file).convert("L") if file.exists() else None), corners

    def __len__(self):
        return len(self.rows)

    def item(self, i, rng):
        row = compact(self.rows[i])
        photo = Image.open(self.folder / "photos" / f"{row['id']}.jpg").convert("RGB")
        w, h = photo.size
        tops = [(q.astype(float) * [w, h], seen >= SEEN) for q, seen in zip(row["tops"], row["seen"])]
        known = board_labels(self.folder, row["seed"])
        labels = [known.get(int(k), {"cap": None, "legend": None, "sticker": None, "anatomy": None}) for k, seen in zip(row["index"], row["seen"]) if seen >= SEEN] if known else None
        return photo, [q for q, ok in tops if ok], [q for q, ok in tops if not ok], False, labels

    def __getitem__(self, i):
        rng = np.random.default_rng([torch.initial_seed() % 2**32, i] if self.train else [i])
        photo, keys, hidden, partial, labels = self.item(i, rng)
        zoom = self.train and rng.random() < 0.5
        if self.step1 is None:
            img, quads = view(photo, keys + hidden, rng, self.size, zoom)
        else:
            mask, corners = self.step1_of(i, *photo.size)
            img, quads, seen = view(photo, keys + hidden + ([corners] if corners is not None else []), rng, self.size, zoom,
                                    mask=mask if mask is not None else Image.new("L", photo.size, 0))
            corners = quads.pop() / self.size if corners is not None else None
        found, cut, kept = split_in_view(quads[:len(keys)], self.size)
        ignore = cut + [q for q in quads[len(keys):]]
        mine = [labels[n] for n in kept] if labels else None
        made = targets(found, self.size, ignore, [(l["cap"], l["legend"]) for l in mine] if mine else None,
                       [l["sticker"] for l in mine] if mine else None,
                       ([l.get("anatomy") for l in mine] if mine else [None] * len(found)) if self.anatomy else None)
        heat, quad, qw, hw, col, cw, st, sw = made[:8]
        if partial:                                           # only round the labelled keys is anything judged
            near = np.zeros_like(hw)
            for q in found:
                q = q / 4
                pad = 0.3 * (q.max(0) - q.min(0)).min()
                x0, y0 = np.floor(q.min(0) - pad).astype(int)
                x1, y1 = np.ceil(q.max(0) + pad).astype(int)
                near[max(0, y0):max(0, y1 + 1), max(0, x0):max(0, x1 + 1)] = 1
            hw = hw * near
        x = jitter(img, rng) if self.train else torch.from_numpy(np.asarray(img, np.float32) / 255).permute(2, 0, 1)
        out = (x, torch.from_numpy(heat)[None], torch.from_numpy(quad), torch.from_numpy(qw)[None], torch.from_numpy(hw)[None],
               torch.from_numpy(col), torch.from_numpy(cw), torch.from_numpy(st), torch.from_numpy(sw))
        if self.anatomy:
            an, aw, gr, gw = made[8:]
            out += (torch.from_numpy(an), torch.from_numpy(aw)[None], torch.from_numpy(gr), torch.from_numpy(gw)[None])
        return out if self.step1 is None else out + tuple(self.step1(self.rows[i], seen if mask is not None else None, corners))


class RealBoxes(FakeBoards):
    """Real photos with the keys whose boxes are trusted (real-boxes.jsonl: photo path, the keys' cap tops as
    shares of the photo): a photo's list is partial, so only round its keys is anything judged."""

    def __init__(self, path, size, anatomy=False):
        path = Path(path)
        self.base = path.parent
        rows = [json.loads(line) for line in path.read_text().splitlines() if line.strip()]
        super().__init__(path.parent, [r for r in rows if r["keys"]], size, True, anatomy=anatomy)

    def item(self, i, rng):
        row = self.rows[i]
        photo = Image.open(self.base / row["photo"]).convert("RGB")
        w, h = photo.size
        return photo, [np.asarray(q, float) * [w, h] for q in row["keys"]], [], True, None

    def step1_of(self, i, w, h):
        return None, None                                     # its mask and corners are not known here


def compact(row):
    """A pass-2 scene row with its keys as three arrays (cap tops n x 4 x 2, seen, the board's key index) and only
    what training reads: a list of dicts per key, in every data worker of every GPU, ran a machine out of memory."""
    if "tops" in row:
        return row
    keys = row["keys"] + (row.get("controls") or [])            # the case's controls are found as keys are
    return {**{k: row[k] for k in ("id", "seed", "labels", "corners", "area") if k in row},
            "tops": np.asarray([k["top"] for k in keys], np.float32).reshape(-1, 4, 2),
            "seen": np.asarray([k["seen"] for k in keys], np.float32), "index": np.asarray([k["i"] for k in keys], np.int32)}


def set_rows(folder):
    folder = Path(folder)
    rows = (json.loads(line) for line in (folder / "scenes.jsonl").read_text().splitlines() if line.strip())
    return [compact(r) for r in rows if r.get("keys") and (folder / "photos" / f"{r['id']}.jpg").exists()]


@torch.no_grad()
def score_held(net, sets, device, threshold=0.5):
    """Recall, precision and box IoU on the held-out fake boards, each set on its own and all together."""
    net.eval()
    out, every = {}, []
    for name, data in sets.items():
        rows = []
        for i in range(len(data)):
            photo, keys, hidden, _, labels = data.item(i, None)
            img, quads = view(photo, keys + hidden, None, data.size, False)
            x = torch.from_numpy(np.asarray(img, np.float32) / 255).permute(2, 0, 1)[None].to(device)
            heat, quad, colour, sticker, *more = net(x)       # a net with the anatomy and grid heads gives them too
            what = {"anatomy": more[0][0], "grid": more[1][0]} if more else {}
            rows.append(score_photo(decode(heat[0], quad[0], colour=colour[0], sticker=sticker[0], **what), quads[:len(keys)], quads[len(keys):], threshold, labels))
        out[name] = summary(rows)
        every += rows
    out["all"] = summary(every)
    net.train()
    return out


class SplitWeightedSampler(torch.utils.data.Sampler):
    """Draws with replacement by weight; under torchrun each rank takes every world-th draw of one draw made
    alike on every rank (seed and epoch), so the ranks see different photos in the shares asked for."""

    def __init__(self, weights, num_samples, rank=0, world=1, seed=0):
        self.weights, self.rank, self.world, self.seed, self.epoch = torch.as_tensor(weights, dtype=torch.double), rank, world, seed, 0
        self.per_rank = math.ceil(num_samples / world)

    def __len__(self):
        return self.per_rank

    def set_epoch(self, epoch):
        self.epoch = epoch

    def __iter__(self):
        g = torch.Generator().manual_seed(self.seed * 1000003 + self.epoch)
        draw = torch.multinomial(self.weights, self.per_rank * self.world, replacement=True, generator=g)
        return iter(draw[self.rank::self.world].tolist())
