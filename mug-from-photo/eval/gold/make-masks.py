"""Gold masks, step 1: a teacher model's cut-out of each gold photo.

The teacher is BiRefNet-lite (MIT) run through rembg, offline. Its masks are the starting
point only: every one is checked by eye against its photo (review-sheet.py), and fixed
where it is wrong (`fixes` per mug in gold.json). The final masks in masks/ are the gold.

    mug-from-photo/training/.venv/bin/python mug-from-photo/eval/gold/make-masks.py [--fixes-only] [ids...]
"""

import json
import os
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
os.environ.setdefault("U2NET_HOME", str(HERE.parents[1] / "training" / "models"))

import numpy as np  # noqa: E402
from PIL import Image  # noqa: E402
from scipy import ndimage  # noqa: E402

MODEL = "birefnet-general-lite"


FIXES = {
    # keep only the largest connected piece (drops a second object the teacher included)
    "largest-component": lambda m: m if m.max() == 0 else (lambda lab: lab == np.argmax(np.bincount(lab.ravel())[1:]) + 1)(ndimage.label(m)[0]),
}


def main():
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    fixes_only = "--fixes-only" in sys.argv
    gold = json.loads((HERE / "gold.json").read_text())["mugs"]
    wanted = set(args)
    (HERE / "teacher").mkdir(exist_ok=True)
    (HERE / "masks").mkdir(exist_ok=True)
    session = None
    for g in gold:
        if wanted and g["id"] not in wanted:
            continue
        if not fixes_only:
            from rembg import new_session, remove
            session = session or new_session(MODEL)
            photo = Image.open(HERE / g["photo"]).convert("RGB")
            alpha = remove(photo, session=session, only_mask=True)
            alpha.point(lambda v: 255 if v >= 128 else 0).convert("L").save(HERE / "teacher" / f"{g['id']}.png", optimize=True)
        mask = np.array(Image.open(HERE / "teacher" / f"{g['id']}.png")) > 127
        for fix in g.get("fixes", []):
            mask = FIXES[fix](mask)
        # Regions where something else hides the mug: cut out of the mask, and not scored
        # (the harness skips `ignore` rectangles, given as shares of width and height).
        h, w = mask.shape
        for x0, y0, x1, y1 in g.get("ignore", []):
            mask[int(y0 * h):int(y1 * h), int(x0 * w):int(x1 * w)] = False
        Image.fromarray((mask * 255).astype(np.uint8)).save(HERE / "masks" / f"{g['id']}.png", optimize=True)
        print(g["id"], "fixes:", ", ".join(g.get("fixes", [])) or "none")


if __name__ == "__main__":
    main()
