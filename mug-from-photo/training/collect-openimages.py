"""Mug photos with masks drawn by people: Open Images v7 ("Mug" and "Coffee cup" instance masks,
annotations CC BY 4.0) on Flickr photos that are all CC BY 2.0, read from a local copy (the
owner's MugData collection on an external disk, which keeps the images, the masks and the
per-image author and licence). For every cup that is big enough, not cut off by the frame and
not crowded by another cup: a square crop with that cup in the middle, and its mask alone.
Photos and masks go to data/openimages/ and data/openimages-masks/ (not in git), sources and
licences to openimages-manifest.json (in git).

    mug-from-photo/training/.venv/bin/python mug-from-photo/training/collect-openimages.py [--from /Volumes/SSD/MugData]
"""

import glob
import json
import sys
from pathlib import Path

import numpy as np
from PIL import Image

HERE = Path(__file__).resolve().parent
OUT, MASKS = HERE / "data" / "openimages", HERE / "data" / "openimages-masks"
CLASSES = {"/m/02jvh9": "mug", "/m/02p5f1q": "coffee cup"}
# As collect-lvis.py: the cup's box at least 2 % of the photo and 48 px a side, a crop 1.7 times
# its longer side, at most 640 px; another cup may cover at most 15 % of its own box in the crop.
MIN_SHARE, MIN_SIDE, CONTEXT, SIZE, CROWD = 0.02, 48, 1.7, 640, 0.15


def crop_box(box, W, H):
    x0, y0, x1, y1 = box
    side = min(max(x1 - x0, y1 - y0) * CONTEXT, W, H)
    cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
    left, top = min(max(cx - side / 2, 0), W - side), min(max(cy - side / 2, 0), H - side)
    return left, top, left + side, top + side


def overlap(a, b):
    """Share of box b inside box a."""
    w, h = min(a[2], b[2]) - max(a[0], b[0]), min(a[3], b[3]) - max(a[1], b[1])
    return max(w, 0) * max(h, 0) / max((b[2] - b[0]) * (b[3] - b[1]), 1e-9)


def main():
    root = Path(sys.argv[sys.argv.index("--from") + 1]) if "--from" in sys.argv else Path("/Volumes/SSD/MugData")
    src = root / "masks" / "openimages"
    images, masks = {}, []
    for f in sorted(glob.glob(str(src / "annotations_*.json"))):
        d = json.loads(Path(f).read_text())
        images.update(d["images"])
        masks += d["masks"]
    by_image = {}
    for m in masks:
        by_image.setdefault(m["ImageID"], []).append(m)
    OUT.mkdir(parents=True, exist_ok=True)
    MASKS.mkdir(parents=True, exist_ok=True)
    manifest, skipped = [], {}
    skip = lambda why: skipped.__setitem__(why, skipped.get(why, 0) + 1)  # noqa: E731
    for image_id, ms in sorted(by_image.items()):
        im = images.get(image_id)
        photo_path = src / "images" / f"{image_id}.jpg"
        if not im or not photo_path.exists():
            skip("no photo or metadata"); continue
        if im["License"] != "https://creativecommons.org/licenses/by/2.0/":
            skip("licence"); continue
        photo = None
        boxes = [(m, [float(m["BoxXMin"]), float(m["BoxYMin"]), float(m["BoxXMax"]), float(m["BoxYMax"])]) for m in ms]
        for m, b in boxes:
            if (b[2] - b[0]) * (b[3] - b[1]) < MIN_SHARE:
                skip("too small"); continue
            if b[0] < 0.004 or b[1] < 0.004 or b[2] > 0.996 or b[3] > 0.996:
                skip("cut off by the frame"); continue
            if photo is None:
                photo = Image.open(photo_path).convert("RGB")
            W, H = photo.size
            px = [b[0] * W, b[1] * H, b[2] * W, b[3] * H]
            if min(px[2] - px[0], px[3] - px[1]) < MIN_SIDE:
                skip("too small"); continue
            box = crop_box(px, W, H)
            others = [[o[0] * W, o[1] * H, o[2] * W, o[3] * H] for n, o in boxes if n is not m]
            if any(overlap(box, o) > CROWD for o in others):
                skip("another cup in the crop"); continue
            mask = Image.open(src / "masks" / m["MaskPath"]).convert("L").resize((W, H), Image.NEAREST)
            if np.array(mask.crop(box)).max() < 128:
                skip("empty mask"); continue
            pid = f"oi{image_id}{m['BoxID']}"
            p, k = photo.crop(box), mask.crop(box)
            if p.width > SIZE:
                p, k = p.resize((SIZE, SIZE), Image.LANCZOS), k.resize((SIZE, SIZE), Image.NEAREST)
            p.save(OUT / f"{pid}.jpg", quality=92)
            k.point(lambda v: 255 if v >= 128 else 0).save(MASKS / f"{pid}.png", optimize=True)
            manifest.append({"id": pid, "title": im.get("Title") or f"Open Images {image_id}", "source": im["OriginalLandingURL"],
                             "license": "CC BY 2.0", "credit": f"{im.get('Author') or 'unknown'} on Flickr (via Open Images); mask: Open Images v7 (CC BY 4.0)",
                             "openimages": {"image_id": image_id, "box_id": m["BoxID"], "class": CLASSES.get(m["LabelName"], m["LabelName"]),
                                            "subset": im.get("Subset"), "crop": [round(v, 1) for v in box]}})
        if len(manifest) % 200 == 0 and manifest:
            print(len(manifest), flush=True)
    (HERE / "openimages-manifest.json").write_text(json.dumps(manifest, indent=1, ensure_ascii=False))
    print(f"{len(manifest)} cups from {len(by_image)} photos; skipped: {skipped}")


if __name__ == "__main__":
    main()
