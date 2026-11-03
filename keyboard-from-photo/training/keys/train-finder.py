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
import json
import math
import os
import random
import sys
import time
from pathlib import Path

import numpy as np
import torch

from torch.utils.data import ConcatDataset, DataLoader

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "reader"))
from finder import INPUT, FinderNet, colour_loss, focal, load_body, lr_lambda, quad_loss, sticker_loss  # noqa: E402
from finder_data import HELD_OUT, FakeBoards, RealBoxes, SplitWeightedSampler, score_held, set_rows  # noqa: E402

RUNS = HERE.parent / "runs"
LR_SCALES = {"none": lambda n: 1.0, "linear": lambda n: ter(draw[self.rank::self.world].tolist())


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
