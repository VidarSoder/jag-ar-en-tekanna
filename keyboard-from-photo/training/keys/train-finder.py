"""Train the key finder (finder.py) on pass-2 sets (every cap top labelled by the builder) and, as they are
trusted, real photos' key boxes (real-boxes.py). Scored as it goes on held-out fake boards (every 20th seed,
never trained on): key recall, precision, box IoU, how far the found keys' cap and legend colours are from the
true ones, and how well stickers are told (finder.py's own head for them). The true colours and stickers come from
the set's boards/<seed>.json (what the board was made of), so every pass-2 set has them; the real photos have
none, and teach only where keys are.

    python keyboard-from-photo/training/keys/train-finder.py --name f1 --keys <set> [<set> ...] \\
        [--real <real-boxes.jsonl>] [--share real=0.15] [--init <teacher run>/model.pt] [--input 1024] [--amp]

On several GPUs, launched by torchrun (one process per GPU; --batch stays each GPU's), as train-reader.py on the
multi-GPU branch: each rank draws its own part of the batches, only rank 0 scores and writes, and the weights
are saved without DDP's wrapper, so a run carries on with one GPU or several.

    torchrun --nproc_per_node=4 keyboard-from-photo/training/keys/train-finder.py --name f2 --batch 8 --lr-scale sqrt ...

Writes training/runs/<name>/ (or --runs): model.pt (best by held-out recall + precision + IoU), model-last.pt,
checkpoint.pt (every score, for --resume), metrics.json. --gpu-memory caps this process's share of the GPU
(GB), for a short test beside another run.
"""

import argparse
import io
import json
import math
import os
import random
import sys
import time
from pathlib import Path

import numpy as np
import torch
from PIL import Image, ImageFilter
from torch.utils.data import ConcatDataset, DataLoader, Dataset

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "reader"))
from finder import INPUT, SEEN, FinderNet, board_labels, colour_loss, decode, focal, letterbox, load_body, lr_lambda, quad_loss, score_photo, sticker_loss, summary, targets  # noqa: E402

RUNS = HERE.parent / "runs"
HELD_OUT = 20
LR_SCALES = {"none": lambda n: 1.0, "linear": lambda n: float(n), "sqrt": lambda n: math.sqrt(n)}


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


def view(photo, quads, rng, size, zoom):
    """The photo as the net sees it: letterboxed to a square and, with zoom, a random part of it enlarged (keys
    of every size); each quad (photo px) moved into the view. Returns (image, [quads in input px])."""
    square, (s, ox, oy) = letterbox(photo, size * 2 if zoom else size)
    quads = [np.asarray(q, float) * s + [ox, oy] for q in quads]
    if not zoom:
        return square, quads
    side = square.size[0]
    crop = side / rng.uniform(1.0, 2.2)
    x0, y0 = rng.uniform(0, side - crop), rng.uniform(0, side - crop)
    k = size / crop
    return square.crop((round(x0), round(y0), round(x0 + crop), round(y0 + crop))).resize((size, size), Image.BILINEAR), \
        [(q - [x0, y0]) * k for q in quads]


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
    others are not judged; each key's true colours and sticker from the set's boards/."""

    def __init__(self, folder, rows, size, train):
        self.folder, self.rows, self.size, self.train = Path(folder), rows, size, train

    def __len__(self):
        return len(self.rows)

    def item(self, i, rng):
        row = self.rows[i]
        photo = Image.open(self.folder / "photos" / f"{row['id']}.jpg").convert("RGB")
        w, h = photo.size
        tops = [(np.asarray(k["top"], float) * [w, h], k["seen"] >= SEEN) for k in row["keys"]]
        known = board_labels(self.folder, row["seed"])
        labels = [known.get(k["i"], {"cap": None, "legend": None, "sticker": None}) for k in row["keys"] if k["seen"] >= SEEN] if known else None
        return photo, [q for q, ok in tops if ok], [q for q, ok in tops if not ok], False, labels

    def __getitem__(self, i):
        rng = np.random.default_rng([torch.initial_seed() % 2**32, i] if self.train else [i])
        photo, keys, hidden, partial, labels = self.item(i, rng)
        img, quads = view(photo, keys + hidden, rng, self.size, self.train and rng.random() < 0.5)
        found, cut, kept = split_in_view(quads[:len(keys)], self.size)
        ignore = cut + [q for q in quads[len(keys):]]
        mine = [labels[n] for n in kept] if labels else None
        heat, quad, qw, hw, col, cw, st, sw = targets(found, self.size, ignore, [(l["cap"], l["legend"]) for l in mine] if mine else None,
                                                     [l["sticker"] for l in mine] if mine else None)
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
        return (x, torch.from_numpy(heat)[None], torch.from_numpy(quad), torch.from_numpy(qw)[None], torch.from_numpy(hw)[None],
                torch.from_numpy(col), torch.from_numpy(cw), torch.from_numpy(st), torch.from_numpy(sw))


class RealBoxes(FakeBoards):
    """Real photos with the keys whose boxes are trusted (real-boxes.jsonl: photo path, the keys' cap tops as
    shares of the photo): a photo's list is partial, so only round its keys is anything judged."""

    def __init__(self, path, size):
        path = Path(path)
        self.base = path.parent
        rows = [json.loads(line) for line in path.read_text().splitlines() if line.strip()]
        super().__init__(path.parent, [r for r in rows if r["keys"]], size, True)

    def item(self, i, rng):
        row = self.rows[i]
        photo = Image.open(self.base / row["photo"]).convert("RGB")
        w, h = photo.size
        return photo, [np.asarray(q, float) * [w, h] for q in row["keys"]], [], True, None


def set_rows(folder):
    folder = Path(folder)
    rows = [json.loads(line) for line in (folder / "scenes.jsonl").read_text().splitlines() if line.strip()]
    return [r for r in rows if r.get("keys") and (folder / "photos" / f"{r['id']}.jpg").exists()]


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
            heat, quad, colour, sticker = net(x)
            rows.append(score_photo(decode(heat[0], quad[0], colour=colour[0], sticker=sticker[0]), quads[:len(keys)], quads[len(keys):], threshold, labels))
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


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--name", required=True)
    ap.add_argument("--keys", nargs="+", required=True, help="pass-2 sets: photos/, scenes.jsonl")
    ap.add_argument("--real", nargs="*", default=[], help="real-boxes.jsonl files (real-boxes.py)")
    ap.add_argument("--share", nargs="*", default=[], help="real=FRACTION: the real photos' share of what is drawn")
    ap.add_argument("--backbone", default="convnext_large_dinov3")
    ap.add_argument("--init", help="a model.pt to take the backbone from (the teacher's run, or a finder's)")
    ap.add_argument("--freeze-body", action="store_true", help="train only the pyramid and heads (a test beside another run)")
    ap.add_argument("--input", type=int, default=INPUT)
    ap.add_argument("--steps", type=int, default=40000)
    ap.add_argument("--batch", type=int, default=8)
    ap.add_argument("--lr", type=float, default=2e-4)
    ap.add_argument("--body-lr", type=float, default=0.25, help="the backbone's learning rate, a share of --lr")
    ap.add_argument("--lr-scale", default="none", choices=sorted(LR_SCALES))
    ap.add_argument("--quad-weight", type=float, default=1.0)
    ap.add_argument("--colour-weight", type=float, default=0.5, help="the cap and legend colour loss's weight")
    ap.add_argument("--sticker-weight", type=float, default=0.5, help="the sticker head's loss's weight")
    ap.add_argument("--every", type=int, default=2000)
    ap.add_argument("--held", type=int, default=100, help="held-out photos per set")
    ap.add_argument("--workers", type=int, default=8)
    ap.add_argument("--amp", action="store_true")
    ap.add_argument("--checkpointing", action="store_true", help="recompute the backbone's activations (less memory)")
    ap.add_argument("--device", default="auto")
    ap.add_argument("--gpu-memory", type=float, help="cap this process's GPU memory (GB)")
    ap.add_argument("--seed", type=int, default=0)
    ap.add_argument("--resume", action="store_true")
    ap.add_argument("--runs", type=Path, default=RUNS)
    a = ap.parse_args()
    ddp = "LOCAL_RANK" in os.environ
    rank, local, world = (int(os.environ["RANK"]), int(os.environ["LOCAL_RANK"]), int(os.environ["WORLD_SIZE"])) if ddp else (0, 0, 1)
    lead = rank == 0
    torch.manual_seed(a.seed + rank)
    random.seed(a.seed + rank)
    np.random.seed(a.seed + rank)
    device = a.device if a.device != "auto" else ("cuda" if torch.cuda.is_available() else "mps" if torch.backends.mps.is_available() else "cpu")
    if ddp:
        torch.distributed.init_process_group("nccl" if device == "cuda" else "gloo")
        if device == "cuda":
            torch.cuda.set_device(local)
            device = f"cuda:{local}"
    if a.gpu_memory and device.startswith("cuda"):
        torch.cuda.set_per_process_memory_fraction(a.gpu_memory * 2**30 / torch.cuda.get_device_properties(device).total_memory)

    train_sets, held = [], {}
    for folder in a.keys:
        rows = set_rows(folder)
        train_sets.append(FakeBoards(folder, [r for r in rows if r["seed"] % HELD_OUT], a.input, True))
        held[Path(folder).name] = FakeBoards(folder, [r for r in rows if not r["seed"] % HELD_OUT][:a.held], a.input, False)
    real = [RealBoxes(p, a.input) for p in a.real]
    shares = dict(s.split("=") for s in a.share)
    fake_n, real_n = sum(len(d) for d in train_sets), sum(len(d) for d in real)
    real_share = float(shares.get("real", real_n / max(1, fake_n + real_n))) if real_n else 0.0
    weights = [(1 - real_share) / fake_n] * fake_n + ([real_share / real_n] * real_n if real_n else [])
    data = ConcatDataset(train_sets + real)
    sampler = SplitWeightedSampler(weights, len(data), rank, world, a.seed)
    loader = DataLoader(data, batch_size=a.batch, sampler=sampler, num_workers=a.workers, drop_last=True, persistent_workers=a.workers > 0)
    if lead:
        print(f"{fake_n} fake photos in {len(train_sets)} sets, {real_n} real ({real_share:.0%} of draws); "
              f"{sum(len(d) for d in held.values())} held out; device {device}, {world} process(es)", flush=True)

    net = FinderNet(a.backbone, pretrained=not a.init)
    if a.init:
        n = load_body(net, a.init)
        if lead:
            print(f"backbone: {n} tensors from {a.init}", flush=True)
    if a.checkpointing:
        net.body.set_grad_checkpointing(True)
    if a.freeze_body:
        net.body.requires_grad_(False)
    net.to(device)
    body = [p for p in net.body.parameters() if p.requires_grad]
    rest = [p for n, p in net.named_parameters() if not n.startswith("body.")]
    lr = a.lr * (LR_SCALES[a.lr_scale](world) if ddp else 1.0)
    opt = torch.optim.AdamW([{"params": rest, "lr": lr}] + ([{"params": body, "lr": lr * a.body_lr}] if body else []), weight_decay=1e-4)
    sched = torch.optim.lr_scheduler.LambdaLR(opt, lr_lambda(a.steps))
    model = torch.nn.parallel.DistributedDataParallel(net, device_ids=[local] if device.startswith("cuda") else None) if ddp else net
    out_dir = a.runs / a.name
    checkpoint = out_dir / "checkpoint.pt"
    metrics = {"args": {**vars(a), "runs": str(a.runs)}, "data": {"fake": fake_n, "real": real_n, "realShare": real_share,
                                                                    "held": {k: len(v) for k, v in held.items()}}, "history": []}
    best, step, running = -1.0, 0, None
    if a.resume and checkpoint.exists():
        saved = torch.load(checkpoint, map_location=device, weights_only=False)
        net.load_state_dict(saved["net"])
        opt.load_state_dict(saved["opt"])
        sched.load_state_dict(saved["sched"])
        best, step, running = saved["best"], saved["step"], saved["running"]
        metrics["history"], metrics["resumed"] = saved["history"], saved.get("resumed", []) + [step]
        if saved.get("bestRow"):
            metrics["best"] = saved["bestRow"]
        if lead:
            print(f"resumed at step {step}", flush=True)
    if lead:
        out_dir.mkdir(parents=True, exist_ok=True)
    started, first, epoch = time.time(), step, step // max(1, len(loader))
    while step < a.steps:
        sampler.set_epoch(epoch)
        epoch += 1
        for batch in loader:
            x, heat, quad, qw, hw, col, cw, st, sw = (t.to(device, non_blocking=True) for t in batch)
            with torch.autocast("cuda", dtype=torch.bfloat16, enabled=a.amp and device.startswith("cuda")):
                out_heat, out_quad, out_colour, out_sticker = model(x)
            lh, lq, lc = focal(out_heat.float(), heat, hw), quad_loss(out_quad.float(), quad, qw), colour_loss(out_colour.float(), col, cw)
            ls = sticker_loss(out_sticker.float(), st, sw)
            loss = lh + a.quad_weight * lq + a.colour_weight * lc + a.sticker_weight * ls
            opt.zero_grad(set_to_none=True)
            loss.backward()
            torch.nn.utils.clip_grad_norm_(net.parameters(), 5.0)
            opt.step()
            sched.step()
            step += 1
            now = np.array([loss.item(), lh.item(), lq.item(), lc.item(), ls.item()])
            running = now if running is None or len(running) != len(now) else 0.98 * np.asarray(running) + 0.02 * now
            if lead and step % 50 == 0:
                mem = f" {torch.cuda.max_memory_allocated(device) / 2**30:.1f} GB" if device.startswith("cuda") else ""
                print(f"step {step} {(time.time() - started) / (step - first):.2f} s/step loss {running[0]:.3f} "
                      f"(heat {running[1]:.3f} quad {running[2]:.3f} colour {running[3]:.3f} sticker {running[4]:.3f}){mem}", flush=True)
            if lead and (step % a.every == 0 or step == a.steps):
                scores = score_held(net, held, device)
                s = scores["all"]
                score = s["recall"] + s["precision"] + (s["iou"] or 0)
                metrics["history"].append({"step": step, **scores, "score": round(score, 4), "minutes": round((time.time() - started) / 60, 1)})
                print(json.dumps({"step": step, **s}), flush=True)
                if score > best:
                    best = score
                    torch.save(net.state_dict(), out_dir / "model.pt")
                    metrics["best"] = metrics["history"][-1]
                torch.save(net.state_dict(), out_dir / "model-last.pt")
                (out_dir / "metrics.json").write_text(json.dumps(metrics, indent=1) + "\n")
                torch.save({"net": net.state_dict(), "opt": opt.state_dict(), "sched": sched.state_dict(), "step": step, "best": best,
                            "bestRow": metrics.get("best"), "running": running.tolist(), "history": metrics["history"],
                            "resumed": metrics.get("resumed", [])}, checkpoint.with_suffix(".tmp"))
                checkpoint.with_suffix(".tmp").replace(checkpoint)
            if step >= a.steps:
                break
    if ddp:
        torch.distributed.destroy_process_group()


if __name__ == "__main__":
    main()
