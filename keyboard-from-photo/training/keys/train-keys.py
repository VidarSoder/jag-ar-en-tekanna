"""Train the key reader (keynet.py) on pass-2 sets (each photos/, boards/, scenes.jsonl, made by
describe.py --variety keys and make-many.sh PURPOSE=keys): each photo straightened, some of its keys cut
out (keycrops.py), every key labelled by the builder. Scored as it goes on held-out boards, straightened
through misplaced corners as often as in training (a fixed draw, so scores compare).

    python keyboard-from-photo/training/keys/train-keys.py --name k1 --keys <set folder> [<set folder> ...] [--steps 20000] [--init k3]

Writes training/runs/<name>/ as the reader does: model.pt (best score), model-last.pt, metrics.json,
checkpoint.pt (for --resume).
"""

import argparse
import json
import math
import random
import time
from pathlib import Path

import numpy as np
import torch
import torch.nn.functional as F
from PIL import Image, ImageFilter
from torch.utils.data import DataLoader, Dataset

from keycrops import LEGENDS, SEEN, crops, legend_of
from keynet import CLASSES, CROP, VOCAB, KeyNet

HERE = Path(__file__).resolve().parent
RUNS = HERE.parent / "runs"
HELD_OUT = 20                                                 # every 20th board (by seed) is never trained on
LEGEND = {v: i for i, v in enumerate(VOCAB["legend"])}


def rgb(h):
    return [int(h[i:i + 2], 16) / 255 for i in (1, 3, 5)]


def labels(key):
    """One key's targets; -1 (or weight 0) where the photo cannot show it: no legends, marks or colours
    on a key without its cap. A real photo's key labelled by the chain (training/real/pseudo-labels.py)
    says what its cap shows itself ("shows": main, shift) and what is not known ("unsure": legends, pressed,
    worn, marks, cap, legendColour), which is left out as the cap-less key's are."""
    whole = key["state"] == "complete"
    unsure = set(key.get("unsure") or ())
    shows = key.get("shows")
    shown = (lambda k: shows.get(k)) if shows is not None else (lambda k: legend_of(key, k))   # noqa: E731
    legends = [LEGEND.get(shown(k), LEGEND["?"]) if whole and k not in unsure and (shows is None or k in shows) else -1 for k in LEGENDS]
    classes = [VOCAB["state"].index(key["state"]), VOCAB["kind"].index(key["kind"]), int(key["pressed"]) if "pressed" not in unsure else -1,
               int(bool((key["legend"] or {}).get("worn"))) if whole and (key["legend"] or {}).get("main") and "worn" not in unsure else -1]
    marks = [float(m in key["marks"]) for m in VOCAB["marks"]]
    ink = whole and bool(shown("main")) and bool(key["legendColour"]) and "legendColour" not in unsure
    colours = [*(rgb(key["cap"]) if whole and key["cap"] else [0] * 3), *(rgb(key["legendColour"]) if ink else [0] * 3)]
    weights = [float(whole and "marks" not in unsure), float(whole and bool(key["cap"]) and "cap" not in unsure), float(ink)]
    return legends, classes, marks, colours, weights


class Rows:
    """Scene rows packed in one byte buffer with their ends, each parsed when it is drawn (2026-11-18): k8's 100,000
    parsed rows (each with its key list) took about 10 GB in the trainer and again in every loader worker (the
    reference counts copy the pages on write), more than the RTX 5070 box's 23 GB, and the kernel killed it."""

    def __init__(self):
        self.parts, self.ends, self.folders, self.folder_of, self.size = [], [], [], [], 0

    def add(self, rows, folder):
        self.folders.append(folder)
        for r in rows:
            line = json.dumps({k: v for k, v in r.items() if k != "folder"}, separators=(",", ":")).encode()
            self.parts.append(line)
            self.size += len(line)
            self.ends.append(self.size)
            self.folder_of.append(len(self.folders) - 1)

    def pack(self):
        self.buf = np.frombuffer(b"".join(self.parts), np.uint8)
        self.ends, self.folder_of, self.parts = np.array(self.ends, np.int64), np.array(self.folder_of, np.int32), None
        return self

    def __len__(self):
        return len(self.ends)

    def __getitem__(self, i):
        start = int(self.ends[i - 1]) if i else 0
        row = json.loads(self.buf[start:int(self.ends[i])].tobytes())
        row["folder"] = self.folders[int(self.folder_of[i])]
        return row


class Photos(Dataset):
    def __init__(self, rows, train, keys):
        self.rows, self.train, self.keys = rows, train, keys      # each row with its set's folder ("folder")

    def __len__(self):
        return len(self.rows)

    def __getitem__(self, i):
        row = self.rows[i]
        rng = np.random.default_rng([torch.initial_seed() % 2**32, i] if self.train else [i])   # seeded per worker, step and photo
        folder = row["folder"]
        photo = Image.open(folder / "photos" / f"{row['id']}.jpg").convert("RGB")
        board = json.loads((folder / "boards" / f"{row['seed']}.json").read_text())
        if self.train and rng.random() < 0.3:
            photo = photo.filter(ImageFilter.GaussianBlur(rng.uniform(0.3, 1.5)))
        cut = crops(photo, row, board, rng, jitter=0.12 if self.train else 0.0, keys=self.keys if self.train else None, crop=CROP)
        x = torch.from_numpy(np.stack([np.asarray(c, np.float32) for _, c in cut]) / 255).permute(0, 3, 1, 2)
        if self.train:                                      # light colour change (the colours are labels: keep it mild)
            x = (x * rng.uniform(0.85, 1.15) + rng.uniform(-0.05, 0.05)).clamp(0, 1)
            if rng.random() < 0.3:
                x = (x + torch.randn_like(x) * rng.uniform(0.005, 0.03)).clamp(0, 1)
        by_index = {key.get("index", n): key for n, key in enumerate(board["keys"])}   # a real set's board lists its confirmed keys only
        legends, classes, marks, colours, weights = zip(*(labels(by_index[k]) for k, _ in cut))
        return x, torch.tensor(legends), torch.tensor(classes), torch.tensor(marks), torch.tensor(colours, dtype=torch.float32), torch.tensor(weights)


def shared(weights, shares):
    """The sets' row weights joined into one, each set in shares (index: fraction) drawn that fraction of the
    time and the rest in proportion to their size (as train-reader.py's)."""
    rest = 1 - sum(shares.values())
    assert 0 < rest <= 1 and all(f > 0 for f in shares.values()), f"shares must be positive and sum below 1: {shares}"
    free = sum(w.sum() for i, w in enumerate(weights) if i not in shares)
    return np.concatenate([w * (shares[i] * free / rest / w.sum()) if i in shares else w for i, w in enumerate(weights)])


def joined(batch):
    return tuple(torch.cat(parts) for parts in zip(*batch))


def losses(out, legends, classes, marks, colours, weights, marks_weight=2.0, colour_weight=3.0):
    legend = sum(F.cross_entropy(out["legends"][k], legends[:, j], ignore_index=-1) for j, k in enumerate(LEGENDS) if (legends[:, j] >= 0).any())
    cls = sum(F.cross_entropy(out["classes"][k], classes[:, j], ignore_index=-1) for j, k in enumerate(CLASSES) if (classes[:, j] >= 0).any())
    mark = (F.binary_cross_entropy_with_logits(out["marks"], marks, reduction="none").sum(-1) * weights[:, 0]).sum() / weights[:, 0].sum().clamp(min=1)
    cap = ((out["cap"] - colours[:, :3]).abs().sum(-1) * weights[:, 1]).sum() / weights[:, 1].sum().clamp(min=1)
    ink = ((out["legendColour"] - colours[:, 3:]).abs().sum(-1) * weights[:, 2]).sum() / weights[:, 2].sum().clamp(min=1)
    return {"legend": legend, "class": cls, "marks": marks_weight * mark, "colour": colour_weight * (cap + ink)}


@torch.no_grad()
def score_held(net, loader, device):
    """Per head: accuracy on the keys that show it; for the rare answers (a key not complete, a mark),
    how many of them were found (recall) and how many found were right (precision)."""
    net.eval()
    hit, count = {}, {}
    def tally(name, right, keep):
        hit[name] = hit.get(name, 0) + (right & keep).sum().item()
        count[name] = count.get(name, 0) + keep.sum().item()
    cap = ink = caps = inks = 0.0
    for x, legends, classes, marks, colours, weights in loader:
        out = net(x.to(device))
        for j, k in enumerate(LEGENDS):
            tally(k, out["legends"][k].argmax(-1).cpu() == legends[:, j], legends[:, j] >= 0)
        for j, k in enumerate(CLASSES):
            tally(k, out["classes"][k].argmax(-1).cpu() == classes[:, j], classes[:, j] >= 0)
        state = out["classes"]["state"].argmax(-1).cpu()
        tally("notCompleteRecall", state == classes[:, 0], classes[:, 0] > 0)
        tally("notCompletePrecision", state == classes[:, 0], state > 0)
        said = (out["marks"].cpu() > 0) & (weights[:, :1] > 0)
        tally("marksRecall", said, (marks > 0) & (weights[:, :1] > 0))
        tally("marksPrecision", marks > 0, said)
        cap += ((out["cap"].cpu() - colours[:, :3]).abs().mean(-1) * weights[:, 1]).sum().item()
        ink += ((out["legendColour"].cpu() - colours[:, 3:]).abs().mean(-1) * weights[:, 2]).sum().item()
        caps, inks = caps + weights[:, 1].sum().item(), inks + weights[:, 2].sum().item()
    net.train()
    return {**{f"{k}Acc" if k in LEGENDS or k in CLASSES else k: round(hit[k] / max(1, count[k]), 4) for k in hit},
            "capColourErr": round(cap / max(1, caps), 4), "legendColourErr": round(ink / max(1, inks), 4), "keys": count["state"]}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--name", required=True)
    ap.add_argument("--keys", required=True, nargs="+", help="the pass-2 sets: each photos/, boards/, scenes.jsonl")
    ap.add_argument("--backbone", default="repvit_m0_9", help="repvit_m0_9, repvit_m1_1 or convnext_large_dinov3 (with --backbone-from)")
    ap.add_argument("--body-lr", type=float, default=1.0, help="the backbone's learning rate as a share of --lr (0.1: a pretrained backbone "
                                                                    "moves ten times slower than the new heads)")
    ap.add_argument("--backbone-from", help="a reader run (e.g. t13) whose backbone starts this one's (keynet.TAPPED backbones; nothing "
                                            "is downloaded)")
    ap.add_argument("--steps", type=int, default=20000)
    ap.add_argument("--batch", type=int, default=8, help="photos a step")
    ap.add_argument("--per-photo", type=int, default=32, help="keys drawn from each photo")
    ap.add_argument("--lr", type=float, default=1e-3)
    ap.add_argument("--every", type=int, default=1000, help="score every this many steps")
    ap.add_argument("--held", type=int, default=200, help="held-out photos scored")
    ap.add_argument("--workers", type=int, default=8)
    ap.add_argument("--amp", action="store_true", help="bfloat16 autocast (CUDA, or the Studio's MPS)")
    ap.add_argument("--device", default="auto")
    ap.add_argument("--seed", type=int, default=0, help="the run's seed: the same seed and arguments give the same run")
    ap.add_argument("--resume", action="store_true", help="carry on from the run's checkpoint.pt, if there is one")
    ap.add_argument("--init", help="start from this run's model.pt (e.g. k3): its heads keep what they learned, the legends added to "
                                   "vocab.json since start fresh (KeyNet.load)")
    ap.add_argument("--marks-weight", type=float, default=2.0)
    ap.add_argument("--colour-weight", type=float, default=3.0)
    ap.add_argument("--personal-score", action="store_true", help="include marksRecall & wornAcc in best checkpoint selection")
    ap.add_argument("--share", action="append", default=[], metavar="FOLDER=FRACTION",
                    help="draw this --keys set's photos this fraction of the time, whatever the other sets' sizes (e.g. the real photos the "
                         "chain labelled, training/real/pseudo-labels.py); a shared set is trained on only, not held out")
    a = ap.parse_args()
    torch.manual_seed(a.seed)
    random.seed(a.seed)
    np.random.seed(a.seed)
    device = a.device if a.device != "auto" else ("cuda" if torch.cuda.is_available() else "mps" if torch.backends.mps.is_available() else "cpu")
    shares = {Path(f).resolve(): float(x) for f, x in (spec.rsplit("=", 1) for spec in a.share)}
    assert set(shares) <= {Path(f).resolve() for f in a.keys}, f"--share names a folder that is not a --keys set: {a.share}"
    train, held_by_set, set_of = Rows(), [], []
    for n, folder in enumerate(map(Path, a.keys)):
        rows = [{**json.loads(line), "folder": folder} for line in (folder / "scenes.jsonl").read_text().splitlines() if line.strip()]
        rows = [r for r in rows if (folder / "photos" / f"{r['id']}.jpg").exists() and r.get("corners")
                and any(k["seen"] >= SEEN for k in r.get("keys") or ())]    # a photo with no key in view (13 of keys D and sp1's) has nothing to cut
        if folder.resolve() in shares:                       # a shared set: trained on only, so the held score keeps its meaning
            mine = rows
        else:
            mine = [r for r in rows if r["seed"] % HELD_OUT]
            held_by_set.append([r for r in rows if not r["seed"] % HELD_OUT][:a.held])   # zip below takes at most a.held of a set
        train.add(mine, folder)
        set_of += [n] * len(mine)
    train.pack()
    held = [r for group in zip(*held_by_set) for r in group][:a.held]   # the sets in turn (a set's own look is scored too)
    print(f"{len(train)} training photos, {len(held)} held out; device {device}", flush=True)
    sampler = None
    if shares:
        weight = shared([np.ones(set_of.count(n)) for n in range(len(a.keys))],
                        {n: shares[Path(f).resolve()] for n, f in enumerate(a.keys) if Path(f).resolve() in shares})
        sampler = torch.utils.data.WeightedRandomSampler(weight, len(train), generator=torch.Generator().manual_seed(a.seed))
        print("drawn per set:", [round(float(weight[np.array(set_of) == n].sum() / weight.sum()), 4) for n in range(len(a.keys))], flush=True)
    loader = DataLoader(Photos(train, True, a.per_photo), batch_size=a.batch, shuffle=sampler is None, sampler=sampler, num_workers=a.workers,
                        drop_last=True, persistent_workers=a.workers > 0, collate_fn=joined)
    held_loader = DataLoader(Photos(held, False, None), batch_size=2, num_workers=a.workers, collate_fn=joined)
    net = KeyNet(a.backbone, pretrained=not a.backbone_from)
    if a.backbone_from:
        n = net.load_backbone(torch.load(RUNS / a.backbone_from / "model.pt", map_location="cpu"))
        print(f"backbone from {a.backbone_from} ({n} tensors)", flush=True)
    if a.init:
        net.load(torch.load(RUNS / a.init / "model.pt", map_location="cpu"), new="fresh")
        print(f"started from {a.init}", flush=True)
    net = net.to(device)
    body = [p for n, p in net.named_parameters() if n.startswith("body.")]
    rest = [p for n, p in net.named_parameters() if not n.startswith("body.")]
    opt = torch.optim.AdamW([{"params": body, "lr": a.lr * a.body_lr}, {"params": rest, "lr": a.lr}], weight_decay=1e-4)
    sched = torch.optim.lr_scheduler.LambdaLR(opt, lambda s: min(1, (s + 1) / 500) * 0.5 * (1 + math.cos(math.pi * min(s, a.steps) / a.steps)))
    out_dir = RUNS / a.name
    out_dir.mkdir(parents=True, exist_ok=True)
    metrics = {"args": vars(a), "data": {"train": len(train), "held": len(held), "vocab": {k: len(v) for k, v in VOCAB.items()}}, "history": []}
    best, step, started, running = -1, 0, time.time(), {}
    checkpoint = out_dir / "checkpoint.pt"
    if a.resume and checkpoint.exists():                   # a machine that went down: on from the last score
        saved = torch.load(checkpoint, map_location=device, weights_only=False)
        net.load_state_dict(saved["net"])
        opt.load_state_dict(saved["opt"])
        sched.load_state_dict(saved["sched"])
        best, step, running = saved["best"], saved["step"], saved["running"]
        metrics["history"], metrics["resumed"] = saved["history"], [step]
        if saved["bestRow"]:
            metrics["best"] = saved["bestRow"]
        print(f"resumed at step {step}", flush=True)
    first = step
    while step < a.steps:
        for x, legends, classes, marks, colours, weights in loader:
            x, legends, classes, marks, colours, weights = (t.to(device) for t in (x, legends, classes, marks, colours, weights))
            with torch.autocast(device if device in ("cuda", "mps") else "cpu", dtype=torch.bfloat16, enabled=a.amp and device in ("cuda", "mps")):
                out = net(x)
            out = {k: ({n: t.float() for n, t in v.items()} if isinstance(v, dict) else v.float()) for k, v in out.items()}
            parts = losses(out, legends, classes, marks, colours, weights, a.marks_weight, a.colour_weight)
            loss = sum(parts.values())
            opt.zero_grad(set_to_none=True)
            loss.backward()
            torch.nn.utils.clip_grad_norm_(net.parameters(), 5.0)
            opt.step()
            sched.step()
            step += 1
            for k, v in parts.items():
                running[k] = 0.98 * running.get(k, v.item()) + 0.02 * v.item()
            if step % 50 == 0:
                print(f"step {step} {(time.time() - started) / (step - first):.2f} s/step " + " ".join(f"{k} {v:.3f}" for k, v in running.items()), flush=True)
            if step % a.every == 0 or step == a.steps:
                held_score = score_held(net, held_loader, device)
                score = held_score["mainAcc"] + held_score["shiftAcc"] + held_score["stateAcc"] + held_score["notCompleteRecall"] - 2 * held_score["capColourErr"]
                if a.personal_score:
                    score += 0.5 * held_score.get("marksRecall", 0) + 0.5 * held_score.get("wornAcc", 0) - held_score.get("legendColourErr", 0)
                metrics["history"].append({"step": step, **held_score, "score": round(score, 4), "minutes": round((time.time() - started) / 60, 1)})
                print(json.dumps(metrics["history"][-1]), flush=True)
                if score > best:
                    best = score
                    torch.save(net.state_dict(), out_dir / "model.pt")
                    metrics["best"] = metrics["history"][-1]
                torch.save(net.state_dict(), out_dir / "model-last.pt")
                (out_dir / "metrics.json").write_text(json.dumps(metrics, indent=1) + "\n")
                torch.save({"net": net.state_dict(), "opt": opt.state_dict(), "sched": sched.state_dict(), "step": step, "best": best,
                            "bestRow": metrics.get("best"), "running": running, "history": metrics["history"]}, checkpoint.with_suffix(".tmp"))
                checkpoint.with_suffix(".tmp").replace(checkpoint)  # whole or not at all, even if the machine stops mid-write
            if step >= a.steps:
                break


if __name__ == "__main__":
    main()
