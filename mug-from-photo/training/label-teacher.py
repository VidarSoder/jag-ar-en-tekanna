"""Label the training photos with the teacher (BiRefNet-lite, MIT), and flag likely junk.

For each photo in real-manifest.json without a mask yet: the teacher's mask to
data/real-masks/, and statistics to real-labels.json: the mask's share of the frame, its
number of pieces, and how many frame edges it touches. Photos that are probably not one
whole mug get a `flag` (e.g. "touches 3 edges"). Exclusions after review go in
real-review.json. (Separate files, so collecting and labelling can run at the same time.)

    mug-from-photo/training/.venv/bin/python mug-from-photo/training/label-teacher.py [--source openverse]

--source openverse labels only the Openverse photos DeepSeek's screening marked usable
(labeling/screen.py), into data/openverse-masks/ and openverse-labels.json; --source own the
owner's own photos (own-manifest.json), into data/own-masks/ and own-labels.json; --source
openimages the Open Images crops (their people's masks stay; the teacher's go to
data/openimages-teacher-masks/); --source mugdata the owner's MugData photos (collect-mugdata.py).
--part i/n labels every n-th photo from the i-th, into <source>-labels.part<i>.json.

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


def main_piece(mask):
    """The mug alone when the teacher joined it to something behind it (a tap, a shelf) by a thin
    bridge: open the mask with a disc of 2 % of the image's short side, keep the largest piece
    (the body), and grow it back inside the original mask, but not above the body's rim, and
    up to 60 % of its width to each side: room for a handle, not for a tap above the rim. Used
    on the owner's own kitchen photos."""
    m = np.array(mask) > 127
    r = max(2, round(0.02 * min(m.shape)))
    disc = np.hypot(*np.mgrid[-r:r + 1, -r:r + 1]) <= r
    opened = ndimage.binary_opening(m, structure=disc)
    labels, n = ndimage.label(opened)
    if n == 0:
        return mask
    keep = labels == 1 + int(np.argmax(ndimage.sum(opened, labels, range(1, n + 1))))
    rows, cols = np.flatnonzero(keep.any(1)), np.flatnonzero(keep.any(0))
    pad_y, pad_x = round(0.03 * (rows[-1] - rows[0])), round(0.6 * (cols[-1] - cols[0]))
    box = np.zeros_like(m)
    box[max(0, rows[0] - 2):rows[-1] + pad_y + 1, max(0, cols[0] - pad_x):cols[-1] + pad_x + 1] = True  # nothing above the rim: opening keeps a rim whole
    # Above the rim nothing belongs to the mug: in the body's columns, nothing higher than the
    # rim's top edge there, smoothed with a running median over a fifth of the width (a rim is a
    # smooth curve; where the tap met it is a bump), with a few pixels' grace.
    tops = np.array([np.flatnonzero(keep[:, x])[0] if keep[:, x].any() else m.shape[0] for x in range(cols[0], cols[-1] + 1)])
    rim = ndimage.median_filter(tops, size=max(3, round(0.2 * len(tops))), mode="nearest")
    for x, y in zip(range(cols[0], cols[-1] + 1), rim):
        box[: max(0, y - 3), x] = False
    keep &= box
    keep = ndimage.binary_propagation(keep, mask=m & box)  # back to the full outline, handle and all
    return Image.fromarray((keep * 255).astype(np.uint8))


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
    folder = {"real": "real", "openverse": "openverse", "own": "own", "openimages": "openimages", "mugdata": "mugdata"}[source]
    manifest = json.loads((HERE / f"{source}-manifest.json").read_text())
    if source == "openverse":  # only what the screening found usable
        screens = [json.loads(l) for l in (HERE / "labeling" / "screens.jsonl").read_text().splitlines()]
        usable = {r["id"] for r in screens if r["source"] == source and (r["answer"] or {}).get("usable")}
        manifest = [m for m in manifest if m["id"] in usable]
    labels_path = HERE / f"{source}-labels.json"
    # Open Images already has people's masks (coarse polygons) in openimages-masks/: the
    # teacher's own go beside them, to replace them where the two agree.
    masks = HERE / "data" / (f"{folder}-teacher-masks" if source == "openimages" else f"{folder}-masks")
    # --part i/n: every n-th photo from the i-th, so two machines can share a source.
    part = [int(v) for v in sys.argv[sys.argv.index("--part") + 1].split("/")] if "--part" in sys.argv else None
    if part:
        manifest = manifest[part[0]::part[1]]
        labels_path = labels_path.with_name(f"{labels_path.stem}.part{part[0]}.json")
    labels = json.loads(labels_path.read_text()) if labels_path.exists() else {}
    masks.mkdir(parents=True, exist_ok=True)
    if source == "own" and "--clean" in sys.argv:  # the masks made before main_piece existed
        for m in manifest:
            out = masks / f"{m['id']}.png"
            if out.exists():
                main_piece(Image.open(out)).save(out, optimize=True)
                labels.pop(m["id"], None)
    net = teacher()
    for i, m in enumerate(manifest):
        out = masks / f"{m['id']}.png"
        if not out.exists():
            photo = Image.open(HERE / "data" / folder / f"{m['id']}.jpg").convert("RGB")
            mask = mask_of(net, photo)
            (main_piece(mask) if source == "own" else mask).save(out, optimize=True)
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
