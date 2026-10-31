"""Masks for the references whose photos are not in eval/gold (photos/ -> masks/).

Step 1, the teacher: BiRefNet-lite (MIT) through rembg, offline, on the CPU, as
eval/gold/make-masks.py does it. Its cut-outs go to eval/out/handmade-teacher/ (not in git).
Step 2, the hand edits in masks/edits.json, read off gridded crops (measuring/grid.mjs) and
checked by eye on the check pictures. Each edit is one of, in photo pixels:
  {"keep": "largest"}             the largest connected piece only (drops a neighbour or reflection)
  {"cut": [[x, y], ...]}          clear a polygon (a saucer, a plate, a reflection, a neighbour)
  {"add": [[x, y], ...]}          fill a polygon (glass the teacher missed)
  {"below": y, "x": [x0, x1]}    clear every row from y down (between x0 and x1, default all):
                                  the saucer under a cup; the band is also not scored
                                  (reference photo.ignore)
  {"fill": "holes"}               fill holes (a dark opening the teacher left out)
The edits for each photo and why are in masks/edits.json.

    mug-from-photo/training/.venv/bin/python mug-from-photo/eval/handmade/measuring/make-masks.py [--edits-only] [ids...]
"""

import json
import os
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parents[1]
PART = HERE.parents[1]
os.environ.setdefault("U2NET_HOME", str(PART / "training" / "models"))

import numpy as np  # noqa: E402
from PIL import Image, ImageDraw  # noqa: E402
from scipy import ndimage  # noqa: E402

MODEL = "birefnet-general-lite"
TEACHER = PART / "eval" / "out" / "handmade-teacher"


def polygon(shape, points):
    img = Image.new("L", shape[::-1], 0)
    ImageDraw.Draw(img).polygon([tuple(p) for p in points], fill=1)
    return np.array(img) > 0


def apply(mask, edit):
    if edit.get("keep") == "largest":
        lab, n = ndimage.label(mask)
        return mask if n == 0 else lab == np.argmax(np.bincount(lab.ravel())[1:]) + 1
    if "cut" in edit:
        return mask & ~polygon(mask.shape, edit["cut"])
    if "add" in edit:
        return mask | polygon(mask.shape, edit["add"])
    if "below" in edit:
        x0, x1 = edit.get("x", [0, mask.shape[1]])
        mask[int(edit["below"]):, int(x0):int(x1)] = False
        return mask
    if edit.get("fill") == "holes":
        return ndimage.binary_fill_holes(mask)
    raise ValueError(f"unknown edit {edit}")


def main():
    ids = [a for a in sys.argv[1:] if not a.startswith("--")]
    edits = json.loads((HERE / "masks" / "edits.json").read_text())["photos"]
    ids = ids or sorted(p.stem for p in (HERE / "photos").glob("*.jpg"))
    TEACHER.mkdir(parents=True, exist_ok=True)
    session = None
    for id in ids:
        teacher = TEACHER / f"{id}.png"
        if "--edits-only" not in sys.argv or not teacher.exists():
            from rembg import new_session, remove
            session = session or new_session(MODEL)
            alpha = remove(Image.open(HERE / "photos" / f"{id}.jpg").convert("RGB"), session=session, only_mask=True)
            alpha.point(lambda v: 255 if v >= 128 else 0).convert("L").save(teacher, optimize=True)
        mask = np.array(Image.open(teacher)) > 127
        for edit in edits.get(id, {}).get("edits", []):
            mask = apply(mask, edit)
        Image.fromarray((mask * 255).astype(np.uint8)).save(HERE / "masks" / f"{id}.png", optimize=True)
        print(id, len(edits.get(id, {}).get("edits", [])), "edits")


if __name__ == "__main__":
    main()
