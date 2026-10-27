"""Label the training photos with the teacher (BiRefNet-lite, MIT), and flag likely junk.

For each photo in real-manifest.json without a mask yet: the teacher's mask to
data/real-masks/, and statistics to real-labels.json: the mask's share of the frame, its
number of pieces, and how many frame edges it touches. Photos that are probably not one
whole mug get a `flag` (e.g. "touches 3 edges"). Exclusions after review go in
real-review.json. (Separate files, so collecting and labelling can run at the same time.)

    mug-from-photo/training/.venv/bin/python mug-from-photo/training/label-teacher.py [--source openverse]

--source openverse labels only the Openverse photos DeepSeek's screening marked usable
(labeling/screen.py), into data/openverse-masks/ and openverse-labels.json.

The teacher runs in PyTorch on the GPU (MPS, half precision): ~9 s a photo in 0.5 GB. On
the CPU (onnxruntime via rembg) it needed ~12 GB a photo and swapped; its masks and these
agree to 99%+ IoU. Weights: ZhengPeng7/BiRefNet_lite, in models/hf (HF_HOME), used offline.
"""

import json
import os
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
os.environ.setdefault("HF_HOME", str(HERE / "models" / "hf"))
os.environ.setdefault("HF_HUB_OFFLINE", "1")

import numpy as np  # noqa: E402
import torch  # noqa: E402
from PIL import Image  # noqa: E402
from scipy import ndimage  # noqa: E402
from transformers import AutoModelForImageSegmentation  # noqa: E402

MEAN, STD = torch.tensor([0.485, 0.456, 0.406]).view(3, 1, 1), torch.tensor([0.229, 0.224, 0.225]).view(3, 1, 1)


def teacher():
    net = AutoModelForImageSegmentation.from_pretrained("ZhengPeng7/BiRefNet_lite", trust_remote_code=True)
    return net.to("mps").eval().half()


def mask_of(net, photo):
    """The teacher sees the photo at 1024 x 1024; its mask is scaled back to the photo's size."""
    x = (torch.from_numpy(np.array(photo.resize((1024, 1024), Image.BILINEAR))).permute(2, 0, 1).float() / 255 - MEAN) / STD
    with torch.no_grad():
        prob = net(x[None].to("mps").half())[-1].sigmoid().float().cpu()[0, 0].numpy()
    alpha = Image.fromarray((prob * 255).astype(np.uint8)).resize(photo.size, Image.BILINEAR)
    return alpha.point(lambda v: 255 if v >= 128 else 0).convert("L")


def stats(mask):
    h, w = mask.shape
    labels, n = ndimage.label(mask)
    sizes = np.bincount(labels.ravel())[1:] if n else np.array([0])
    big = int((sizes > 0.02 * h * w).sum())
    edges = int(mask[0].any()) + int(mask[-1].any()) + int(mask[:, 0].any()) + int(mask[:, -1].any())
    return {"share": round(float(mask.mean()), 3), "pieces": big, "edges": edges}


def flag(s):
    if s["share"] < 0.03:
        return "almost empty"
    if s["share"] > 0.85:
        return "fills the frame"
    if s["edges"] >= 3:
        return f"touches {s['edges']} edges"
    if s["pieces"] > 1:
        return f"{s['pieces']} objects"
    return None


def main():
    source = sys.argv[sys.argv.index("--source") + 1] if "--source" in sys.argv else "real"
    folder = {"real": "real", "openverse": "openverse"}[source]
    manifest = json.loads((HERE / f"{source}-manifest.json").read_text())
    if source == "openverse":  # only what the screening found usable
        screens = [json.loads(l) for l in (HERE / "labeling" / "screens.jsonl").read_text().splitlines()]
        usable = {r["id"] for r in screens if r["source"] == source and (r["answer"] or {}).get("usable")}
        manifest = [m for m in manifest if m["id"] in usable]
    labels_path = HERE / f"{source}-labels.json"
    labels = json.loads(labels_path.read_text()) if labels_path.exists() else {}
    masks = HERE / "data" / f"{folder}-masks"
    masks.mkdir(parents=True, exist_ok=True)
    net = teacher()
    for i, m in enumerate(manifest):
        out = masks / f"{m['id']}.png"
        if not out.exists():
            photo = Image.open(HERE / "data" / folder / f"{m['id']}.jpg").convert("RGB")
            mask_of(net, photo).save(out, optimize=True)
        if m["id"] not in labels:
            s = stats(np.array(Image.open(out)) > 127)
            labels[m["id"]] = {"teacher": s, "flag": flag(s)}
        if i % 25 == 0:
            labels_path.write_text(json.dumps(labels, indent=1))
            print(i, flush=True)
    labels_path.write_text(json.dumps(labels, indent=1))
    flagged = sum(1 for v in labels.values() if v["flag"])
    print(f"{len(labels)} labelled, {flagged} flagged")


if __name__ == "__main__":
    main()
