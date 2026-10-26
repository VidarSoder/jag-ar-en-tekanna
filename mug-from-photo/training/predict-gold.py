"""Cut-outs of the gold photos by a trained model, at each photo's own size, for the harness:

    mug-from-photo/training/.venv/bin/python mug-from-photo/training/predict-gold.py <run name>
    node mug-from-photo/eval/run-gold.mjs --cutout-dir mug-from-photo/eval/out/cutouts-<run name>
"""

import json
import sys
from pathlib import Path

import numpy as np
import torch
import torch.nn.functional as F
from PIL import Image

from model import INPUT, CutoutNet

HERE = Path(__file__).resolve().parent
GOLD = HERE.parent / "eval" / "gold"


def predict(net, img):
    """Letterbox to INPUT (edge padding), run, undo the letterbox, threshold."""
    w, h = img.size
    s = INPUT / max(w, h)
    nw, nh = max(1, round(w * s)), max(1, round(h * s))
    arr = np.array(img.convert("RGB").resize((nw, nh), Image.BILINEAR))
    py, px = (INPUT - nh) // 2, (INPUT - nw) // 2
    arr = np.pad(arr, ((py, INPUT - nh - py), (px, INPUT - nw - px), (0, 0)), mode="edge")
    with torch.no_grad():
        logits = net(torch.from_numpy(arr).permute(2, 0, 1)[None].float() / 255)
    logits = logits[:, :, py:py + nh, px:px + nw]
    prob = F.interpolate(logits, size=(h, w), mode="bilinear", align_corners=False).sigmoid()[0, 0].numpy()
    return Image.fromarray(((prob > 0.5) * 255).astype(np.uint8))


def main():
    name = sys.argv[1]
    net = CutoutNet(pretrained=False)
    net.load_state_dict(torch.load(HERE / "runs" / name / "model.pt", map_location="cpu"))
    net.eval()
    out = HERE.parent / "eval" / "out" / f"cutouts-{name}"
    out.mkdir(parents=True, exist_ok=True)
    for g in json.loads((GOLD / "gold.json").read_text())["mugs"]:
        predict(net, Image.open(GOLD / g["photo"])).save(out / f"{g['id']}.png")
    print(out)


if __name__ == "__main__":
    main()
