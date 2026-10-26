"""Label the training photos with the teacher (BiRefNet-lite via rembg), and flag likely junk.

For each photo in real-manifest.json without a mask yet: the teacher's mask to
data/real-masks/, and statistics to real-labels.json: the mask's share of the frame, its
number of pieces, and how many frame edges it touches. Photos that are probably not one
whole mug get a `flag` (e.g. "touches 3 edges"). Exclusions after review go in
real-review.json. (Separate files, so collecting and labelling can run at the same time.)

    mug-from-photo/training/.venv/bin/python mug-from-photo/training/label-teacher.py
"""

import json
import os
from pathlib import Path

HERE = Path(__file__).resolve().parent
os.environ.setdefault("U2NET_HOME", str(HERE / "models"))

import numpy as np  # noqa: E402
from PIL import Image  # noqa: E402
from rembg import new_session, remove  # noqa: E402
from scipy import ndimage  # noqa: E402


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
    manifest = json.loads((HERE / "real-manifest.json").read_text())
    labels_path = HERE / "real-labels.json"
    labels = json.loads(labels_path.read_text()) if labels_path.exists() else {}
    masks = HERE / "data" / "real-masks"
    masks.mkdir(parents=True, exist_ok=True)
    session = new_session("birefnet-general-lite")
    for i, m in enumerate(manifest):
        out = masks / f"{m['id']}.png"
        if not out.exists():
            photo = Image.open(HERE / "data" / "real" / f"{m['id']}.jpg").convert("RGB")
            alpha = remove(photo, session=session, only_mask=True)
            alpha.point(lambda v: 255 if v >= 128 else 0).convert("L").save(out, optimize=True)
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
