"""Label the training photos with the teacher (BiRefNet-lite via rembg), and flag likely junk.

For each photo in real-manifest.json without a mask yet: the teacher's mask to
data/real-masks/, and statistics to real-labels.json: the mask's share of the frame, its
number of pieces, and how many frame edges it touches. Photos that are probably not one
whole mug get a `flag` (e.g. "touches 3 edges"). Exclusions after review go in
real-review.json. (Separate files, so collecting and labelling can run at the same time.)

    mug-from-photo/training/.venv/bin/python mug-from-photo/training/label-teacher.py [--source openverse]

--source openverse labels only the Openverse photos DeepSeek's screening marked usable
(labeling/screen.py), into data/openverse-masks/ and openverse-labels.json.

The teacher's runtime keeps memory it does not give back (12 GB after ~280 photos), so a
fresh process labels each BATCH photos; photos are scaled to at most 2048 px first (the
teacher looks at 1024 px), and the mask back to the photo's size.
"""

import json
import os
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
BATCH = 25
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
    if "--batch" not in sys.argv:
        while subprocess.run([sys.executable, __file__, *sys.argv[1:], "--batch"]).returncode == 3:
            pass
        return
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
    session = new_session("birefnet-general-lite")
    made = 0
    for i, m in enumerate(manifest):
        out = masks / f"{m['id']}.png"
        if not out.exists():
            if made == BATCH:  # more to do: the parent starts a fresh process
                labels_path.write_text(json.dumps(labels, indent=1))
                sys.exit(3)
            made += 1
            photo = Image.open(HERE / "data" / folder / f"{m['id']}.jpg").convert("RGB")
            small = photo.copy()
            small.thumbnail((2048, 2048))
            alpha = remove(small, session=session, only_mask=True).resize(photo.size, Image.BILINEAR)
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
