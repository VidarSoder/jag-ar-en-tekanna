"""The cut-out model's own masks of the real photos, read as the page reads (two passes), for the
reading model to learn from what the app will hand it (train-reading.py --real-masks): the
accepted photos in labels.jsonl, the rejected ones that show one mug (rejected for their mask), the
not-a-cup photos (not-cups-manifest.json) and the Commons cups (commons-cups-manifest.json). A mask with
less than MIN_CUTOUT_FOR_OWN of the photo is not written: the app turns such a photo away before
the reading model sees it.

    mug-from-photo/training/.venv/bin/python mug-from-photo/training/cutout-masks.py <run> [--out data/<run>-masks]
"""

import json
import sys
from pathlib import Path

import numpy as np
import torch
from PIL import Image

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import importlib.util  # noqa: E402

spec = importlib.util.spec_from_file_location("score_cutout_sets", HERE / "score-cutout-sets.py")
sc = importlib.util.module_from_spec(spec)
spec.loader.exec_module(sc)

MIN_CUTOUT_FOR_OWN = 0.05  # app/src/reading/photo-reader.js


def one_mug(r):
    """A rejected label whose photo still shows exactly one mug (it was turned away for its mask)."""
    return r["status"] == "rejected" and (r.get("review") or {}).get("mugs_in_photo") == 1


def main():
    run = sys.argv[1]
    out = HERE / (sys.argv[sys.argv.index("--out") + 1] if "--out" in sys.argv else f"data/{run}-masks")
    out.mkdir(parents=True, exist_ok=True)
    labels = [json.loads(l) for l in (HERE / "labels.jsonl").read_text().splitlines()]
    photos = [(r["id"], HERE / "data" / r["photo"]) for r in labels if r["status"] == "accepted" or one_mug(r)]
    for kind in ("not-cups", "commons-cups"):
        if (HERE / f"{kind}-manifest.json").exists():
            photos += [(m["id"], HERE / "data" / kind / f"{m['id']}.jpg") for m in json.loads((HERE / f"{kind}-manifest.json").read_text())]
    photos = [(i, p) for i, p in photos if p.exists() and not (out / f"{i}.png").exists()]
    net = sc.load_run(HERE / "runs" / run).eval()
    dev = torch.device("cpu")  # two_pass builds its sampling grid on the CPU
    net = net.to(dev)
    S, kept, small = sc.SIZE, 0, 0
    for k in range(0, len(photos), 32):
        chunk = photos[k:k + 32]
        imgs = [Image.open(p).convert("RGB") for _, p in chunk]
        x = torch.from_numpy(np.stack([sc.tc.letterbox(im, S).transpose(2, 0, 1) for im in imgs])).to(dev)
        masks = sc.two_pass(net, x).cpu().numpy()
        for (pid, _), im, m in zip(chunk, imgs, masks):
            w, h = im.size
            s = S / max(w, h)
            nw, nh = max(1, round(w * s)), max(1, round(h * s))
            px, py = (S - nw) // 2, (S - nh) // 2
            m = m[py:py + nh, px:px + nw]
            if m.mean() < MIN_CUTOUT_FOR_OWN:
                small += 1
                continue
            Image.fromarray((m * 255).astype(np.uint8)).resize((w, h), Image.NEAREST).save(out / f"{pid}.png")
            kept += 1
        print(f"{k + len(chunk)}/{len(photos)}: {kept} masks, {small} too small to read", flush=True)


if __name__ == "__main__":
    main()
