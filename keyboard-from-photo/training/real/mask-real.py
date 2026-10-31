"""Masks for the real training photos (fetch-real.py), made with the gold set's teacher, BiRefNet-lite
(MIT). Here it runs in PyTorch on the GPU (MPS, half precision), as mug-from-photo's
label-teacher.py does: about 9 s a photo on the M3 Air, faster on the MacBook Pro, in 0.5 GB,
where rembg on the CPU took 18 s and much more memory; the two agree to 99 %+ IoU. The weights
are the mug part's (ZhengPeng7/BiRefNet_lite in mug-from-photo/training/models/hf), used offline.
The gold masks' default clean-up follows (cable dropped, holes filled: eval/gold/make-masks.py
apply_fixes with no fixes), so real photos and gold are masked the same way. The teacher's soft
alpha is kept too (teacher/), which check-real.py reads for how sure it was.

--part i/n takes the photos whose name hashes to i of n, so two machines can share the work (photos/,
teacher/ and masks/ under --root, default training/data/real). Run it again to carry on.

    mug-from-photo/training/.venv/bin/python keyboard-from-photo/training/real/mask-real.py [--part 0/2] [--root DIR] [--watch]
"""

import argparse
import hashlib
import importlib.util
import json
import os
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
PART = HERE.parents[1]
os.environ.setdefault("HF_HOME", str(PART.parent / "mug-from-photo" / "training" / "models" / "hf"))
os.environ.setdefault("HF_HUB_OFFLINE", "1")

import numpy as np  # noqa: E402
import torch  # noqa: E402
from PIL import Image  # noqa: E402

spec = importlib.util.spec_from_file_location("make_masks", PART / "eval" / "gold" / "make-masks.py")
make_masks = importlib.util.module_from_spec(spec)
spec.loader.exec_module(make_masks)

MEAN, STD = torch.tensor([0.485, 0.456, 0.406]).view(3, 1, 1), torch.tensor([0.229, 0.224, 0.225]).view(3, 1, 1)


def teacher():
    from transformers import AutoModelForImageSegmentation
    net = AutoModelForImageSegmentation.from_pretrained("ZhengPeng7/BiRefNet_lite", trust_remote_code=True)
    return net.to("mps").eval().half()


def alpha_of(net, photo):
    """The teacher sees the photo at 1024 x 1024; its soft mask is scaled back to the photo's size."""
    x = (torch.from_numpy(np.array(photo.resize((1024, 1024), Image.BILINEAR))).permute(2, 0, 1).float() / 255 - MEAN) / STD
    with torch.no_grad():
        prob = net(x[None].to("mps").half())[-1].sigmoid().float().cpu()[0, 0].numpy()
    return Image.fromarray((prob * 255).astype(np.uint8)).resize(photo.size, Image.BILINEAR)


def todo(root, i, n):
    """This part's photos without a mask: by a hash of the name, so the split stays the same while
    photos are still arriving."""
    names = sorted(p.stem for p in (root / "photos").glob("*.jpg"))
    return [s for s in names if int(hashlib.sha1(s.encode()).hexdigest(), 16) % n == i and not (root / "masks" / f"{s}.png").exists()]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--part", default="0/1", help="i/n: the photos whose name hashes to i of n")
    ap.add_argument("--root", default=str(PART / "training" / "data" / "real"))
    ap.add_argument("--watch", action="store_true", help="keep going while fetch-real.py still adds photos")
    ap.add_argument("--reverse", action="store_true", help="from the last photo backwards: a second machine on the same part meets the first")
    a = ap.parse_args()
    i, n = map(int, a.part.split("/"))
    root = Path(a.root)
    (root / "teacher").mkdir(exist_ok=True)
    (root / "masks").mkdir(exist_ok=True)
    net = teacher()
    made, quiet, started = 0, 0, time.time()
    while True:
        names = todo(root, i, n)[::-1 if a.reverse else 1]
        for name in names:
            if (root / "masks" / f"{name}.png").exists():    # made meanwhile by the other machine (synced in)
                continue
            try:
                alpha = alpha_of(net, Image.open(root / "photos" / f"{name}.jpg").convert("RGB"))
            except Exception as err:                         # noqa: BLE001 - a photo the teacher cannot read: said, skipped
                print(name, "teacher failed:", err, flush=True)
                continue
            alpha.save(root / "teacher" / f"{name}.png", optimize=True)          # soft: how sure it was
            mask = make_masks.apply_fixes(np.array(alpha) >= 128, {"id": name})
            Image.fromarray((mask * 255).astype(np.uint8)).save(root / "masks" / f"{name}.png", optimize=True)
            made += 1
            if made % 50 == 0:
                print(f"{made} masks, {(time.time() - started) / made:.1f} s each", flush=True)
        if not a.watch:
            break
        quiet = quiet + 1 if not names else 0
        if quiet > 20:                                       # ten minutes with nothing new: the fetch is done
            break
        time.sleep(30)
    print(made, "masks made", flush=True)


if __name__ == "__main__":
    sys.exit(main())
