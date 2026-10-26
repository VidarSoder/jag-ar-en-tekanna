"""Sharpen the YCB gold masks: keep the teacher's mask (BiRefNet: precise edges, but it also
takes the calibration board, the mug's reflection and stray specks) only where the rig's
own mask (rough edges, but only the mug) agrees, widened a little to allow for its
roughness; then keep the largest piece. Writes ycb/masks/ in place and a review sheet.

    mug-from-photo/training/.venv/bin/python mug-from-photo/eval/gold3d/refine-ycb-masks.py [review.jpg]
"""

import importlib.util
import json
import sys
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw
from scipy import ndimage

HERE = Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location("make_ycb", HERE / "make-ycb.py")
make_ycb = importlib.util.module_from_spec(spec)
spec.loader.exec_module(make_ycb)


def rig_mask(cam, angle, size):
    """The rig's mask, cropped and scaled exactly as make-ycb.py crops the photo."""
    mug = np.array(Image.open(make_ycb.SRC / "masks" / f"{cam}_{angle}_mask.pbm").convert("L")) < 128
    ys, xs = np.nonzero(mug)
    y0, y1, x0, x1 = ys.min(), ys.max(), xs.min(), xs.max()
    half = max(y1 - y0, x1 - x0) * 1.1
    cy, cx = (y0 + y1) / 2, (x0 + x1) / 2
    box = [int(max(cx - half * 1.2, 0)), int(max(cy - half, 0)), int(min(cx + half * 1.2, mug.shape[1])), int(min(cy + half, mug.shape[0]))]
    return np.array(Image.fromarray((mug * 255).astype(np.uint8)).crop(box).resize(size, Image.NEAREST)) > 127


def main():
    out = HERE / "ycb"
    gold = json.loads((out / "gold.json").read_text())
    tiles = []
    for g in gold["mugs"]:
        cam, angle = g["tags"][1], int(g["id"].split("-")[-1])
        teacher = np.array(Image.open(out / g["mask"]).convert("L")) > 127
        rig = rig_mask(cam, angle, teacher.shape[::-1])
        widened = ndimage.binary_dilation(rig, iterations=max(2, round(0.015 * max(teacher.shape))))
        mask = teacher & widened
        labels, n = ndimage.label(mask)
        if n > 1:
            mask = labels == (np.argmax(np.bincount(labels.ravel())[1:]) + 1)
        Image.fromarray((mask * 255).astype(np.uint8)).save(out / g["mask"], optimize=True)
        photo = Image.open(out / g["photo"]).convert("RGB")
        edge = mask ^ ndimage.binary_erosion(mask, iterations=2)
        tile = np.array(photo) // 2
        tile[edge] = [80, 230, 170]
        tile = Image.fromarray(tile)
        tile.thumbnail((240, 240))
        ImageDraw.Draw(tile).text((4, 2), g["id"], fill=(255, 255, 255))
        tiles.append(tile)
    gold["about"] = ("YCB mug (025_mug) photos from a calibrated rig: masks from the teacher model (BiRefNet-lite) kept only where the "
                     "rig's own mask agrees (refine-ycb-masks.py), true camera tilt from the calibration, true profile from the mesh. "
                     "Handle side is not scored (the handle turns with the turntable and is often hidden).")
    (out / "gold.json").write_text(json.dumps(gold, indent=1))
    if len(sys.argv) > 1:
        sheet = Image.new("RGB", (240 * 6, 240 * ((len(tiles) + 5) // 6)), (24, 24, 24))
        for i, t in enumerate(tiles):
            sheet.paste(t, (240 * (i % 6), 240 * (i // 6)))
        sheet.save(sys.argv[1], quality=85)
    print(f"{len(tiles)} masks refined")


if __name__ == "__main__":
    main()
