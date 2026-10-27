"""A token-free first check of masks drawn by people (Open Images): does the cut-out model see
the same cup? For each photo of a source, the model's mask beside the person's, and the
largest piece only one of them has (as a share of the cup): a person's mask often fills the
hole through the handle, and the model may miss a piece. Written to <source>-labels.json as
the automatic check; build-labels.py accepts close agreement without a review, rejects clear
disagreement, and leaves the rest for review.py (DeepSeek).

Runs on the CPU, so a training on the GPU can go on beside it.

    mug-from-photo/training/.venv/bin/python mug-from-photo/training/labeling/agreement.py --source openimages [--run v5-occlude]
"""

import argparse
import json
import sys
from pathlib import Path

import numpy as np
import torch
import torch.nn.functional as F
from PIL import Image
from scipy import ndimage

TRAINING = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(TRAINING))
from model import INPUT, CutoutNet  # noqa: E402

SOURCES = {"openimages": ("openimages-manifest.json", "openimages", "openimages-masks"), "lvis": ("lvis-manifest.json", "lvis/photos", "lvis/masks")}


def largest(mask):
    labels, n = ndimage.label(mask)
    return int(np.bincount(labels.ravel())[1:].max()) if n else 0


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--source", choices=sorted(SOURCES), required=True)
    ap.add_argument("--run", default="v5-occlude")
    args = ap.parse_args()
    manifest, photos, masks = SOURCES[args.source]
    torch.set_num_threads(4)
    net = CutoutNet(pretrained=False)
    net.load_state_dict(torch.load(TRAINING / "runs" / args.run / "model.pt", map_location="cpu"))
    net.eval()
    out = {}
    entries = json.loads((TRAINING / manifest).read_text())
    for i, e in enumerate(entries):
        photo = Image.open(TRAINING / "data" / photos / f"{e['id']}.jpg").convert("RGB")
        theirs = np.array(Image.open(TRAINING / "data" / masks / f"{e['id']}.png").resize((INPUT, INPUT), Image.NEAREST)) > 127
        x = torch.from_numpy(np.array(photo.resize((INPUT, INPUT), Image.BILINEAR))).permute(2, 0, 1).float()[None] / 255
        with torch.no_grad():
            ours = (torch.sigmoid(net(x))[0, 0] > 0.5).numpy()
        area = max(int(theirs.sum()), 1)
        iou = float((ours & theirs).sum() / max((ours | theirs).sum(), 1))
        out[e["id"]] = {"agreement": {"run": args.run, "iou": round(iou, 4), "onlyTheirs": round(largest(theirs & ~ours) / area, 4),
                                      "onlyOurs": round(largest(ours & ~theirs) / area, 4), "share": round(float(theirs.mean()), 4)}}
        if (i + 1) % 250 == 0:
            print(f"{i + 1}/{len(entries)}", flush=True)
    path = TRAINING / f"{args.source}-labels.json"
    labels = json.loads(path.read_text()) if path.exists() else {}
    for k, v in out.items():
        labels.setdefault(k, {}).update(v)
    path.write_text(json.dumps(labels, indent=1))
    ious = np.array([v["agreement"]["iou"] for v in out.values()])
    print(f"{len(out)} checked: IoU median {np.median(ious):.3f}, >= 0.9: {(ious >= 0.9).sum()}, 0.75-0.9: {((ious >= 0.75) & (ious < 0.9)).sum()}, < 0.75: {(ious < 0.75).sum()}")


if __name__ == "__main__":
    main()
