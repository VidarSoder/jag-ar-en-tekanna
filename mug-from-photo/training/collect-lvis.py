"""Mug photos with masks drawn by people: LVIS v1 (annotations CC BY 4.0) on COCO photos,
only those whose own licence lets us use them (CC BY, CC BY-SA, no known copyright, US
government work). For every mug that is big enough and not cut off by the frame: a square
crop with that mug in the middle, and its mask alone (other mugs in the crop are
background: the model finds the mug in the middle). Photos and masks go to data/lvis/
(not in git), sources and licences to lvis-manifest.json (in git).

The annotation files (lvis_v1_train.json, lvis_v1_val.json from https://www.lvisdataset.org)
go in data/lvis/; they are read as a stream, so their size does not matter.

    mug-from-photo/training/.venv/bin/python mug-from-photo/training/collect-lvis.py [--limit 2000]
"""

import io
import json
import sys
import time
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import ijson
import numpy as np
from PIL import Image, ImageDraw

HERE = Path(__file__).resolve().parent
LVIS = HERE / "data" / "lvis"
MUG = 708
LICENCES = {4: "CC BY 2.0", 5: "CC BY-SA 2.0", 7: "No known copyright restrictions", 8: "United States Government Work"}
MIN_SHARE, MIN_SIDE, CONTEXT, SIZE = 0.02, 48, 1.7, 640


def mugs_in(path):
    """(the mug annotations, the images they are on), streamed: two passes over the file."""
    with path.open("rb") as f:
        anns = [a for a in ijson.items(f, "annotations.item", use_float=True) if a["category_id"] == MUG]
    wanted = {a["image_id"] for a in anns}
    images = {}
    with path.open("rb") as f:
        for im in ijson.items(f, "images.item", use_float=True):
            if im["id"] in wanted:
                images[im["id"]] = {k: im[k] for k in ("id", "license", "width", "height", "coco_url", "flickr_url")}
    return anns, images


def usable(a, im):
    x, y, w, h = a["bbox"]
    W, H = im["width"], im["height"]
    return (im["license"] in LICENCES and w * h >= MIN_SHARE * W * H and min(w, h) >= MIN_SIDE
            and x > 2 and y > 2 and x + w < W - 2 and y + h < H - 2)  # not cut off by the frame


def crop_box(a, W, H):
    x, y, w, h = a["bbox"]
    side = min(max(w, h) * CONTEXT, W, H)
    cx, cy = x + w / 2, y + h / 2
    x0 = min(max(cx - side / 2, 0), W - side)
    y0 = min(max(cy - side / 2, 0), H - side)
    return x0, y0, x0 + side, y0 + side


def fetch(url):
    for attempt in range(4):
        try:
            return urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "mug-from-photo-dev/0.1"}), timeout=30).read()
        except Exception:
            time.sleep(2 + 3 * attempt)
    return None


def main():
    limit = int(sys.argv[sys.argv.index("--limit") + 1]) if "--limit" in sys.argv else 2000
    (LVIS / "photos").mkdir(parents=True, exist_ok=True)
    (LVIS / "masks").mkdir(parents=True, exist_ok=True)
    manifest_path = HERE / "lvis-manifest.json"
    manifest = json.loads(manifest_path.read_text()) if manifest_path.exists() else []
    have = {m["id"] for m in manifest}
    todo = []
    for split in ("train", "val"):
        anns, images = mugs_in(LVIS / f"lvis_v1_{split}.json")
        good = [(a, images[a["image_id"]], split) for a in anns if usable(a, images[a["image_id"]])]
        print(f"{split}: {len(anns)} mugs, {len(good)} usable (licence, size, inside the frame)", flush=True)
        todo += [g for g in good if f"l{g[0]['id']}" not in have]
    todo = todo[: max(0, limit - len(manifest))]

    def one(item):
        a, im, split = item
        data = fetch(im["coco_url"])
        if not data:
            return None
        photo = Image.open(io.BytesIO(data)).convert("RGB")
        mask = Image.new("L", photo.size, 0)
        for poly in a["segmentation"]:
            ImageDraw.Draw(mask).polygon([tuple(poly[i:i + 2]) for i in range(0, len(poly), 2)], fill=255)
        box = crop_box(a, *photo.size)
        photo, mask = photo.crop(box), mask.crop(box)
        if photo.width > SIZE:
            photo, mask = photo.resize((SIZE, SIZE), Image.LANCZOS), mask.resize((SIZE, SIZE), Image.NEAREST)
        pid = f"l{a['id']}"
        photo.save(LVIS / "photos" / f"{pid}.jpg", quality=92)
        mask.save(LVIS / "masks" / f"{pid}.png", optimize=True)
        return {"id": pid, "title": f"LVIS v1 {split} mug {a['id']} on COCO image {im['id']}", "source": im["flickr_url"],
                "license": LICENCES[im["license"]], "credit": "the photographer on Flickr (via COCO); mask: LVIS (CC BY 4.0)",
                "lvis": {"split": split, "image_id": im["id"], "annotation_id": a["id"], "crop": [round(v, 1) for v in crop_box(a, im["width"], im["height"])]}}

    with ThreadPoolExecutor(6) as pool:
        for i, rec in enumerate(pool.map(one, todo), 1):
            if rec:
                manifest.append(rec)
            if i % 50 == 0 or i == len(todo):
                manifest_path.write_text(json.dumps(manifest, indent=1, ensure_ascii=False))
                print(f"{i}/{len(todo)} -> {len(manifest)}", flush=True)
    manifest_path.write_text(json.dumps(manifest, indent=1, ensure_ascii=False))
    print(len(manifest), "LVIS mug photos")


if __name__ == "__main__":
    main()
