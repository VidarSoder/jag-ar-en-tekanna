"""Cut-out runs scored on every gold set the same way, read as the page reads (two passes), so
runs whose backbone the page cannot run yet (model.py TIMM_BACKBONES) compare on equal terms
with the shipped one (backbone-trial.md):

    mug-from-photo/training/.venv/bin/python mug-from-photo/training/score-cutout-sets.py <run> [<run> ...] [--last]

Scores the main, wide, extra and YCB sets and the main set with the harness's band, as mean mask
IoU (ignore regions skipped), plus how many photos fall under 80 %. The main set picks each run's
best checkpoint, so the other sets are the fair test; --last scores model-last.pt instead, which
no set chose. The cut-out alone: eval/run-gold.mjs scores the whole reading.
"""

import importlib.util
import json
import sys
from pathlib import Path

import numpy as np
import torch
import torch.nn.functional as F

HERE = Path(__file__).resolve().parent
EVAL = HERE.parent / "eval"
spec = importlib.util.spec_from_file_location("train_cutout", HERE / "train-cutout.py")
tc = importlib.util.module_from_spec(spec)
spec.loader.exec_module(tc)
from model import INPUT, load_run  # noqa: E402

SIZE = 512


def sets():
    gold = json.loads((EVAL / "gold" / "gold.json").read_text())
    ycb = json.loads((EVAL / "gold3d" / "ycb" / "gold.json").read_text())
    at = lambda root: (lambda e: root / e["photo"], lambda e: root / (e.get("mask") or f"masks/{e['id']}.png"))  # noqa: E731
    out = {name: (gold[key], *at(EVAL / "gold")) for name, key in (("main", "mugs"), ("wide", "wide"), ("extra", "extra"))}
    out["ycb"] = (ycb["mugs"], *at(EVAL / "gold3d" / "ycb"))
    return out


def scored_pixels(entries, photo_of):
    """Per photo, the pixels that count in the letterboxed SIZE×SIZE frame: all but its ignore boxes."""
    keep = np.ones((len(entries), SIZE, SIZE), bool)
    for k, e in enumerate(entries):
        from PIL import Image
        w, h = Image.open(photo_of(e)).size
        s = SIZE / max(w, h)
        nw, nh = round(w * s), round(h * s)
        px, py = (SIZE - nw) // 2, (SIZE - nh) // 2
        for x0, y0, x1, y1 in e.get("ignore", []):
            keep[k, py + int(y0 * nh):py + int(np.ceil(y1 * nh)), px + int(x0 * nw):px + int(np.ceil(x1 * nw))] = False
    return torch.from_numpy(keep)


def two_pass(net, images, batch=8):
    """The cup the page reads (train-cutout.py two_pass_iou, returning the masks)."""
    out = []
    with torch.no_grad():
        for i in range(0, len(images), batch):
            x = images[i:i + batch].float() / 255
            n, S = x.shape[0], x.shape[-1]
            cup = lambda logits: (torch.sigmoid(logits[:, :2]) > 0.5).any(1, keepdim=True).float() if logits.shape[1] > 1 else (torch.sigmoid(logits[:, :1]) > 0.5).float()  # noqa: E731
            first = cup(F.interpolate(net(F.interpolate(x, size=(INPUT, INPUT), mode="bilinear", align_corners=False)), size=(S, S), mode="bilinear", align_corners=False))
            grid, box, half, has = tc.page_crop_grid(first, n, x.device, None, jitter=False)
            close = cup(net(F.grid_sample(x, grid, padding_mode="border", align_corners=False)))
            ys, xs = torch.meshgrid(torch.linspace(-1 + 1 / S, 1 - 1 / S, S), torch.linspace(-1 + 1 / S, 1 - 1 / S, S), indexing="ij")
            cx, cy = ((box[:, 0] + box[:, 2]) / 2).view(n, 1, 1), ((box[:, 1] + box[:, 3]) / 2).view(n, 1, 1)
            back = torch.stack([(xs - cx) / half.view(n, 1, 1), (ys - cy) / half.view(n, 1, 1)], -1)
            near = (F.grid_sample(close, back, mode="nearest", align_corners=False) > 0.5).float()
            inside = ((xs >= box[:, 0].view(n, 1, 1)) & (xs <= box[:, 2].view(n, 1, 1)) & (ys >= box[:, 1].view(n, 1, 1)) & (ys <= box[:, 3].view(n, 1, 1))).unsqueeze(1)
            fills = (torch.maximum(box[:, 2] - box[:, 0], box[:, 3] - box[:, 1]) / 2 >= 0.7) | ~has
            out.append((torch.where(inside & ~fills.view(n, 1, 1, 1), near, first) > 0.5)[:, 0])
    return torch.cat(out)


def iou(pred, gold, keep):
    p, g = pred & keep, gold & keep
    return ((p & g).sum((1, 2)).float() / (p | g).sum((1, 2)).float().clamp(min=1)).numpy()


def main():
    last = "--last" in sys.argv
    runs = [a for a in sys.argv[1:] if not a.startswith("--")]
    data = {}
    for name, (entries, photo_of, mask_of) in sets().items():
        images, masks = tc.load(entries, photo_of, mask_of, SIZE)
        data[name] = (images, masks[:, 0], scored_pixels(entries, photo_of))
    images, masks, keep = data["main"]
    banded_images, banded_masks = tc.gold_band(images, masks[:, None])
    data["band"] = (banded_images, banded_masks[:, 0], keep)
    print(f"{'run':24s} " + "  ".join(f"{k:>12s}" for k in data) + "   (mean IoU %, photos under 80 %)")
    for run in runs:
        net = load_run(HERE / "runs" / run)
        if last:
            net.load_state_dict(torch.load(HERE / "runs" / run / "model-last.pt", map_location="cpu"))
        net.eval()
        cells = []
        for name, (images, masks, keep) in data.items():
            scores = iou(two_pass(net, images), masks, keep)
            cells.append(f"{100 * scores.mean():6.1f} ({(scores < 0.8).sum():2d})")
        print(f"{run + (' last' if last else ''):24s} " + "  ".join(f"{c:>12s}" for c in cells), flush=True)


if __name__ == "__main__":
    main()
