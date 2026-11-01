"""Train the aligner (aligner.py) on a pass-2 set: each photo straightened at 1024 px through its corners,
moved as the first pass moves them for most photos, and every visible cap top's centre marked. Scored as it
goes on held-out boards, end to end: the marks found, the layout fitted to them, and how far each key's
fitted centre lies from its cap top (in key pitches).

    python keyboard-from-photo/training/keys/train-aligner.py --name a1 --keys <set folder> [--steps 15000]

Writes training/runs/<name>/ as the readers do.
"""

import argparse
import json
import math
import random
import time
from pathlib import Path

import numpy as np
import torch
from PIL import Image, ImageFilter
from torch.utils.data import DataLoader, Dataset

from aligner import LONG_SIDE, PITCH_MM, STRIDE, AlignNet, _apply, fit, focal, heat_target, peaks
from keycrops import SEEN, straighten

HERE = Path(__file__).resolve().parent
RUNS = HERE.parent / "runs"
HELD_OUT = 20
PAD = (LONG_SIDE, 768)                                        # every straightened board padded (or shrunk) to this


def board_view(photo, row, board, rng, misplaced, wide=0.1):
    """The board straightened through (maybe misplaced) corners and padded to PAD; each visible key's
    cap-top centre in it (px); the case top's rect and px per mm in it; the homography used (photo px ->
    board px)."""
    w, h = photo.size
    corners = np.asarray(row["corners"], float) * [w, h]
    size, rect = straighten.target(board["sizeMm"], LONG_SIDE)
    shrink = min(1.0, PAD[1] / size[1])
    if shrink < 1:
        size, rect = straighten.target(board["sizeMm"], LONG_SIDE * shrink)
    used = straighten.misplace(corners, rng, 3.0 if rng.random() < wide else 1.0) if rng.random() < misplaced else corners
    hu = straighten.homography(used, rect)
    back = np.linalg.inv(hu)
    flat = photo.transform(size, Image.PERSPECTIVE, tuple((back / back[2, 2]).ravel()[:8]), Image.BILINEAR, fillcolor=(128, 128, 128))
    canvas = Image.new("RGB", PAD, (128, 128, 128))
    canvas.paste(flat, (0, 0))
    seen = {k["i"]: k for k in row["keys"] if k["seen"] >= SEEN}
    centres = {i: straighten.apply(hu, np.asarray(k["top"], float) * [w, h]).mean(0) for i, k in seen.items()}
    px_per_mm = (rect[1][0] - rect[0][0]) / board["sizeMm"][0]
    return canvas, centres, rect, px_per_mm, hu


class Boards(Dataset):
    def __init__(self, rows, folder, train):
        self.rows, self.folder, self.train = rows, folder, train

    def __len__(self):
        return len(self.rows)

    def __getitem__(self, i):
        row = self.rows[i]
        rng = np.random.default_rng([torch.initial_seed() % 2**32, i] if self.train else [i])
        photo = Image.open(self.folder / "photos" / f"{row['id']}.jpg").convert("RGB")
        board = json.loads((self.folder / "boards" / f"{row['seed']}.json").read_text())
        if self.train and rng.random() < 0.3:
            photo = photo.filter(ImageFilter.GaussianBlur(rng.uniform(0.3, 2.0)))
        canvas, centres, rect, px_per_mm, _ = board_view(photo, row, board, rng, 0.7 if self.train else 0.8)
        x = torch.from_numpy(np.asarray(canvas, np.float32) / 255).permute(2, 0, 1)
        if self.train:
            x = (x * rng.uniform(0.8, 1.2) + rng.uniform(-0.08, 0.08)).clamp(0, 1)
        heat = heat_target(list(centres.values()), (PAD[1] // STRIDE, PAD[0] // STRIDE), PITCH_MM * px_per_mm)
        return x, torch.from_numpy(heat)[None], i


@torch.no_grad()
def score_held(net, data, device):
    """End to end on held-out boards: the fitted layout's key centres against the cap tops' (key pitches)."""
    net.eval()
    errs, matched, lost = [], [], 0
    for i in range(len(data)):
        x, _, _ = data[i]
        heat = torch.sigmoid(net(x[None].to(device)))[0, 0].float().cpu()
        marks, _ = peaks(heat)
        row = data.rows[i]
        board = json.loads((data.folder / "boards" / f"{row['seed']}.json").read_text())
        size = Image.open(data.folder / "photos" / f"{row['id']}.jpg").size           # the same draw as data[i] made
        _, centres, rect, px_per_mm, _ = board_view(Image.new("RGB", size), row, board, np.random.default_rng([i]), 0.8)
        keys = [k for k in board["keys"] if k["index"] in centres]
        u = [[k["u"][0] + k["u"][2] / 2, k["u"][1] + k["u"][3] / 2] for k in keys]
        g, share = fit(marks, u, px_per_mm)
        if g is None:
            lost += 1
            continue
        pitch = PITCH_MM * px_per_mm
        d = np.linalg.norm(_apply(g, u) - np.array([centres[k["index"]] for k in keys]), axis=1) / pitch
        errs += d.tolist()
        matched.append(share)
    net.train()
    e = np.array(errs)
    return {"keyErr": round(float(np.median(e)), 4), "within25": round(float((e < 0.25).mean()), 4), "within50": round(float((e < 0.5).mean()), 4),
            "matched": round(float(np.mean(matched)), 4), "noFit": lost}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--name", required=True)
    ap.add_argument("--keys", required=True, help="the pass-2 set: photos/, boards/, scenes.jsonl")
    ap.add_argument("--steps", type=int, default=15000)
    ap.add_argument("--batch", type=int, default=8)
    ap.add_argument("--lr", type=float, default=1e-3)
    ap.add_argument("--every", type=int, default=1500)
    ap.add_argument("--held", type=int, default=150)
    ap.add_argument("--workers", type=int, default=8)
    ap.add_argument("--amp", action="store_true")
    ap.add_argument("--device", default="auto")
    ap.add_argument("--seed", type=int, default=0)
    ap.add_argument("--resume", action="store_true")
    a = ap.parse_args()
    torch.manual_seed(a.seed)
    random.seed(a.seed)
    np.random.seed(a.seed)
    device = a.device if a.device != "auto" else ("cuda" if torch.cuda.is_available() else "mps" if torch.backends.mps.is_available() else "cpu")
    folder = Path(a.keys)
    rows = [json.loads(line) for line in (folder / "scenes.jsonl").read_text().splitlines() if line.strip()]
    rows = [r for r in rows if (folder / "photos" / f"{r['id']}.jpg").exists() and r.get("corners") and r.get("keys")]
    train = [r for r in rows if r["seed"] % HELD_OUT]
    held = Boards([r for r in rows if not r["seed"] % HELD_OUT][:a.held], folder, False)
    print(f"{len(train)} training photos, {len(held)} held out; device {device}", flush=True)
    loader = DataLoader(Boards(train, folder, True), batch_size=a.batch, shuffle=True, num_workers=a.workers, drop_last=True, persistent_workers=a.workers > 0)
    net = AlignNet().to(device)
    opt = torch.optim.AdamW(net.parameters(), lr=a.lr, weight_decay=1e-4)
    sched = torch.optim.lr_scheduler.LambdaLR(opt, lambda s: min(1, (s + 1) / 500) * 0.5 * (1 + math.cos(math.pi * min(s, a.steps) / a.steps)))
    out_dir = RUNS / a.name
    out_dir.mkdir(parents=True, exist_ok=True)
    metrics = {"args": vars(a), "data": {"train": len(train), "held": len(held)}, "history": []}
    best, step, started, running = -1, 0, time.time(), None
    checkpoint = out_dir / "checkpoint.pt"
    if a.resume and checkpoint.exists():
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
        for x, heat, _ in loader:
            x, heat = x.to(device), heat.to(device)
            with torch.autocast("cuda", dtype=torch.bfloat16, enabled=a.amp and device == "cuda"):
                out = net(x)
            loss = focal(out.float(), heat)
            opt.zero_grad(set_to_none=True)
            loss.backward()
            torch.nn.utils.clip_grad_norm_(net.parameters(), 5.0)
            opt.step()
            sched.step()
            step += 1
            running = loss.item() if running is None else 0.98 * running + 0.02 * loss.item()
            if step % 50 == 0:
                print(f"step {step} {(time.time() - started) / (step - first):.2f} s/step loss {running:.3f}", flush=True)
            if step % a.every == 0 or step == a.steps:
                held_score = score_held(net, held, device)
                score = held_score["within25"] + held_score["within50"]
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
                checkpoint.with_suffix(".tmp").replace(checkpoint)
            if step >= a.steps:
                break


if __name__ == "__main__":
    main()
