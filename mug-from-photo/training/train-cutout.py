"""Train the cut-out model on this Mac (MPS), scored on the gold set it never trains on.

Data: the accepted real photos (labels.jsonl: teacher or LVIS masks, each reviewed), and the
synthetic photos (synth/: exact masks of the middle mug among clutter and occluders),
letterboxed once into uint8 arrays that live on the GPU. Every batch is a mix of both
(--synth-share), augmented on the GPU: random scale and crop, flips, colour jitter, blur;
real photos are also sometimes pasted onto a generated background (copy-paste), so the
model learns the mug, not the setting. Synthetic ones never are: their clutter is the point.

Each run writes runs/<name>/: model.pt (best on gold), model.onnx, metrics.json with the
gold IoU over time and the time spent per stage. Run it through the time log:

    time-tracking/bin/timelog run --activity "mug-from-photo: training <name>" -- \\
      mug-from-photo/training/.venv/bin/python mug-from-photo/training/train-cutout.py --name <name> [--steps 4000]
"""

import argparse
import json
import math
import time
from pathlib import Path

import numpy as np
import torch
import torch.nn.functional as F
from PIL import Image
from scipy import ndimage

from model import INPUT, CutoutNet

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


def load(entries, photo_of, mask_of, size, clean=lambda e: False):
    images, masks = [], []
    for e in entries:
        images.append(letterbox(Image.open(photo_of(e)).convert("RGB"), size))
        mask = letterbox(Image.open(mask_of(e)).convert("L"), size, fill=0) > 127
        masks.append(largest_piece(mask) if clean(e) else mask)
    return torch.from_numpy(np.stack(images)).permute(0, 3, 1, 2).contiguous(), torch.from_numpy(np.stack(masks)).unsqueeze(1).contiguous()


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


def augment(images, masks, gen, paste_prob=0.5):
    """images uint8 N×3×PREP×PREP, masks bool N×1×PREP×PREP, on the GPU -> float batch at INPUT."""
    n, dev = images.shape[0], images.device
    x, m = images.float() / 255, masks.float()
    # random scale and crop via an affine grid (zoom 0.75–1.25, shift, small rotation)
    s = 0.75 + 0.5 * torch.rand(n, device=dev, generator=gen)
    r = (torch.rand(n, device=dev, generator=gen) - 0.5) * 0.2
    tx, ty = (torch.rand(n, device=dev, generator=gen) - 0.5) * 0.3, (torch.rand(n, device=dev, generator=gen) - 0.5) * 0.3
    flip = torch.where(torch.rand(n, device=dev, generator=gen) < 0.5, -1.0, 1.0)
    theta = torch.stack([torch.stack([s * torch.cos(r) * flip, -s * torch.sin(r), tx], 1), torch.stack([s * torch.sin(r) * flip, s * torch.cos(r), ty], 1)], 1)
    grid = F.affine_grid(theta, (n, 3, INPUT, INPUT), align_corners=False)
    x = F.grid_sample(x, grid, padding_mode="border", align_corners=False)
    m = (F.grid_sample(m, grid, padding_mode="zeros", align_corners=False) > 0.5).float()
    # copy-paste onto a generated background
    paste = (torch.rand(n, 1, 1, 1, device=dev, generator=gen) < paste_prob).float()
    bg = backgrounds(n, INPUT, dev, gen)
    soft = F.avg_pool2d(m, 3, 1, 1)
    x = paste * (x * soft + bg * (1 - soft)) + (1 - paste) * x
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


def loss_fn(logits, target):
    bce = F.binary_cross_entropy_with_logits(logits, target)
    p = torch.sigmoid(logits)
    dice = 1 - (2 * (p * target).sum((1, 2, 3)) + 1) / (p.sum((1, 2, 3)) + target.sum((1, 2, 3)) + 1)
    return bce + dice.mean()


@torch.no_grad()
def gold_iou(net, images, masks):
    net.eval()
    x = F.interpolate(images.float() / 255, size=(INPUT, INPUT), mode="bilinear", align_corners=False)
    p = torch.sigmoid(net(x)) > 0.5
    g = F.interpolate(masks.float(), size=(INPUT, INPUT), mode="nearest") > 0.5
    inter = (p & g).sum((1, 2, 3)).float()
    union = (p | g).sum((1, 2, 3)).float()
    net.train()
    return (inter / union.clamp(min=1)).cpu().numpy()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--name", required=True)
    ap.add_argument("--steps", type=int, default=4000)
    ap.add_argument("--batch", type=int, default=32)
    ap.add_argument("--lr", type=float, default=3e-3)
    ap.add_argument("--seed", type=int, default=7)
    ap.add_argument("--synth-share", type=float, default=0.5, help="share of each batch from the synthetic photos")
    ap.add_argument("--max-hidden", type=float, default=0.4, help="leave out synthetic mugs covered more than this")
    ap.add_argument("--max-synth", type=int, default=8000, help="an even sample of the synthetic photos, so they fit in memory")
    args = ap.parse_args()
    timings, t0 = {}, time.time()
    torch.manual_seed(args.seed)
    dev = torch.device("mps" if torch.backends.mps.is_available() else "cpu")
    run = HERE / "runs" / args.name
    run.mkdir(parents=True, exist_ok=True)

    # The real photos: every accepted label (labeling/build-labels.py), whatever its source.
    labels = [json.loads(l) for l in (HERE / "labels.jsonl").read_text().splitlines() if l.strip()]
    manifest = [r for r in labels if r["status"] == "accepted"]
    images, masks = load(manifest, lambda r: HERE / "data" / r["photo"], lambda r: HERE / "data" / r["mask"], PREP,
                         clean=lambda r: r["mask_from"].startswith("teacher"))
    synth_dir = HERE / "data" / "synth"
    scenes = [json.loads(l) for l in (synth_dir / "scenes.jsonl").read_text().splitlines()] if (synth_dir / "scenes.jsonl").exists() else []
    scenes = [sc for sc in scenes if sc.get("hidden", 0) <= args.max_hidden and sc["visible"] > 0.01]
    if len(scenes) > args.max_synth:
        scenes = [scenes[round(i * len(scenes) / args.max_synth)] for i in range(args.max_synth)]
    # Every 20th synthetic photo is held out: a check on clutter and occluders, which the
    # real gold set hardly has. (Gold still decides the best checkpoint.)
    held = [sc for sc in scenes if sc["seed"] % 20 == 0]
    scenes = [sc for sc in scenes if sc["seed"] % 20 != 0]
    synth_file = (lambda sc: synth_dir / "photos" / f"{sc['id']}.jpg"), (lambda sc: synth_dir / "masks" / f"{sc['id']}.png")
    simages, smasks = load(scenes, *synth_file, PREP) if scenes else (None, None)
    vimages, vmasks = load(held, *synth_file, INPUT) if held else (None, None)
    gold = json.loads((GOLD / "gold.json").read_text())["mugs"]
    gimages, gmasks = load(gold, lambda g: GOLD / g["photo"], lambda g: GOLD / "masks" / f"{g['id']}.png", INPUT)
    images, masks, gimages, gmasks = images.to(dev), masks.to(dev), gimages.to(dev), gmasks.to(dev)
    if scenes:
        simages, smasks = simages.to(dev), smasks.to(dev)
    if held:
        vimages, vmasks = vimages.to(dev), vmasks.to(dev)
    n_synth = round(args.batch * args.synth_share) if scenes else 0
    timings["data"] = round(time.time() - t0, 1)
    print(f"{len(manifest)} training photos, {len(scenes)} synthetic ({n_synth} per batch), {len(gold)} gold; data ready in {timings['data']} s on {dev}", flush=True)

    net = CutoutNet().to(dev).to(memory_format=torch.channels_last)
    opt = torch.optim.AdamW(net.parameters(), lr=args.lr, weight_decay=1e-4)
    sched = torch.optim.lr_scheduler.OneCycleLR(opt, max_lr=args.lr, total_steps=args.steps, pct_start=0.1)
    gen = torch.Generator(device=dev).manual_seed(args.seed)
    history, best = [], -1.0
    t_train = time.time()
    for step in range(1, args.steps + 1):
        idx = torch.randint(0, images.shape[0], (args.batch - n_synth,), device=dev, generator=gen)
        x, m = augment(images[idx], masks[idx], gen)
        if n_synth:
            sidx = torch.randint(0, simages.shape[0], (n_synth,), device=dev, generator=gen)
            xs, ms = augment(simages[sidx], smasks[sidx], gen, paste_prob=0)
            x, m = torch.cat([x, xs]), torch.cat([m, ms])
        loss = loss_fn(net(x.contiguous(memory_format=torch.channels_last)), m)
        opt.zero_grad(set_to_none=True)
        loss.backward()
        opt.step()
        sched.step()
        if step % 250 == 0 or step == args.steps:
            ious = gold_iou(net, gimages, gmasks)
            mean = float(ious.mean())
            held_iou = float(gold_iou(net, vimages, vmasks).mean()) if held else None
            history.append({"step": step, "loss": round(float(loss), 4), "goldIou": round(mean, 4), "heldOutSynthIou": held_iou and round(held_iou, 4), "seconds": round(time.time() - t_train, 1)})
            print(f"step {step:5d}  loss {float(loss):.3f}  gold IoU {100 * mean:.1f}%" + (f"  held-out synthetic {100 * held_iou:.1f}%" if held else "") + f"  ({time.time() - t_train:.0f} s)", flush=True)
            if mean > best:
                best = mean
                torch.save(net.state_dict(), run / "model.pt")
    timings["train"] = round(time.time() - t_train, 1)

    t_export = time.time()
    net.load_state_dict(torch.load(run / "model.pt", map_location=dev))
    net = net.to("cpu").eval().to(memory_format=torch.contiguous_format)
    torch.onnx.export(net, torch.zeros(1, 3, INPUT, INPUT), run / "model.onnx", input_names=["rgb"], output_names=["logits"], opset_version=17, dynamo=False)
    timings["export"] = round(time.time() - t_export, 1)
    timings["total"] = round(time.time() - t0, 1)
    per_gold = dict(zip([g["id"] for g in gold], [round(float(v), 4) for v in gold_iou(net.to(dev), gimages, gmasks)]))
    metrics = {"name": args.name, "args": vars(args), "trainingPhotos": len(manifest), "syntheticPhotos": len(scenes), "heldOutSynthetic": len(held), "bestGoldIou": round(best, 4), "perGold": per_gold,
               "history": history, "timings": timings, "onnxBytes": (run / "model.onnx").stat().st_size, "device": str(dev)}
    (run / "metrics.json").write_text(json.dumps(metrics, indent=1))
    print(f"best gold IoU {100 * best:.1f}%  onnx {metrics['onnxBytes'] / 1e6:.2f} MB  timings {timings}")


if __name__ == "__main__":
    main()
