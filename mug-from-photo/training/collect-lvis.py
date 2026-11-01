"""Mug photos with masks drawn by people: LVIS v1 (annotations CC BY 4.0) on COCO photos,
only those whose own licence lets us use them (CC BY, CC BY-SA, no known copyright, US
government work). For every mug that is big enough and not cut off by the frame: a square
crop with that mug in the middle, and its mask alone (other mugs in the crop are
background: the model finds the mug in the middle). Photos and masks go to data/lvis/
(not in git), sources and licences to lvis-manifest.json (in git).

The annotation files (lvis_v1_train.json, lvis_v1_val.json from https://www.lvisdataset.org)
go in data/lvis/; they are read as a stream, so their size does not matter.

    mug-from-photo/training/.venv/bin/python mug-from-photo/training/collect-lvis.py [--limit 2000]

--from <MugData> instead reads the owner's local copy (masks/coco_lvis: the LVIS annotations of
cups, mugs and teacups and their COCO photos), with the same licences and rules and the same
ids, so a mug already collected is not collected twice.

    mug-from-photo/training/.venv/bin/python mug-from-photo/training/collect-lvis.py --from /Volumes/SSD/MugData

--not-cups instead collects things a cup photo could be mistaken for (NOT_CUPS: teapots, jugs,
vases, bowls, jars, ...), at most --per-kind of each, cropped the same way but larger in the
frame and with no cup, mug or teacup in the crop, for the reading model's cup check: photos to
data/not-cups/ (no masks: the reading model reads them through the cut-out model's, cutout-masks.py),
sources and licences to not-cups-manifest.json (ids nl<annotation id>).

    mug-from-photo/training/.venv/bin/python mug-from-photo/training/collect-lvis.py --not-cups [--per-kind 200]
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


CUPS = {344: "cup", 708: "mug", 1068: "teacup"}  # LVIS categories in the local copy
# Not cups (LVIS v1 category ids): what the reader took for cups in the refusal set and its
# neighbours. Drinking glasses and wine glasses are left out: some glass cups are cups.
NOT_CUPS = {1070: "teapot", 604: "kettle", 1069: "teakettle", 286: "coffeepot", 814: "pitcher", 326: "cream pitcher",
            1166: "water jug", 1139: "vase", 139: "bowl", 1031: "sugar bowl", 591: "jar", 199: "canister", 934: "shaker",
            910: "saltshaker", 837: "flowerpot", 836: "pot", 329: "crock pot", 840: "pottery", 1137: "urn", 513: "gravy boat",
            133: "bottle", 1188: "wine bottle", 194: "candle", 195: "candle holder", 1171: "watering can", 818: "plate"}


def not_cups(per_kind):
    """Every usable not-a-cup, at most per_kind of each kind, with no cup in its crop."""
    picked, have = [], set()
    manifest_path = HERE / "not-cups-manifest.json"
    manifest = json.loads(manifest_path.read_text()) if manifest_path.exists() else []
    have = {m["id"] for m in manifest}
    counts = {}
    for m in manifest:
        counts[m.get("lvis", {}).get("category")] = counts.get(m.get("lvis", {}).get("category"), 0) + 1
    for split in ("train", "val"):
        path = LVIS / f"lvis_v1_{split}.json"
        with path.open("rb") as f:
            anns = [a for a in ijson.items(f, "annotations.item", use_float=True) if a["category_id"] in NOT_CUPS or a["category_id"] in CUPS]
        cups_on = {}
        for a in anns:
            if a["category_id"] in CUPS:
                cups_on.setdefault(a["image_id"], []).append(a["bbox"])
        wanted = {a["image_id"] for a in anns if a["category_id"] in NOT_CUPS}
        images = {}
        with path.open("rb") as f:
            for im in ijson.items(f, "images.item", use_float=True):
                if im["id"] in wanted:
                    images[im["id"]] = {k: im[k] for k in ("id", "license", "width", "height", "coco_url", "flickr_url")}
        for a in anns:
            kind, im = NOT_CUPS.get(a["category_id"]), images.get(a["image_id"])
            if not kind or not im or f"nl{a['id']}" in have or counts.get(kind, 0) >= per_kind or not usable(a, im):
                continue
            x, y, w, h = a["bbox"]
            if w * h < 0.04 * im["width"] * im["height"] or min(w, h) < 80:  # big enough to be the photo's subject
                continue
            x0, y0, x1, y1 = crop_box(a, im["width"], im["height"])
            if any(bx < x1 and bx + bw > x0 and by < y1 and by + bh > y0 for bx, by, bw, bh in cups_on.get(a["image_id"], [])):
                continue  # a cup in the crop: the cut-out would find it
            counts[kind] = counts.get(kind, 0) + 1
            have.add(f"nl{a['id']}")
            picked.append((a, im, split, kind))
        print(f"{split}: {len(picked)} picked so far: {dict(sorted(counts.items()))}", flush=True)

    out = HERE / "data" / "not-cups"
    out.mkdir(parents=True, exist_ok=True)

    def one(item):
        a, im, split, kind = item
        data = fetch(im["coco_url"])
        if not data:
            return None
        box = crop_box(a, im["width"], im["height"])
        photo = Image.open(io.BytesIO(data)).convert("RGB").crop(box)
        if photo.width > SIZE:
            photo = photo.resize((SIZE, SIZE), Image.LANCZOS)
        pid = f"nl{a['id']}"
        photo.save(out / f"{pid}.jpg", quality=92)
        return {"id": pid, "title": f"LVIS v1 {split} {kind} {a['id']} on COCO image {im['id']}", "source": im["flickr_url"],
                "license": LICENCES[im["license"]], "credit": "the photographer on Flickr (via COCO); category: LVIS (CC BY 4.0)",
                "lvis": {"split": split, "category": kind, "image_id": im["id"], "annotation_id": a["id"], "crop": [round(v, 1) for v in box]}}

    with ThreadPoolExecutor(8) as pool:
        for i, rec in enumerate(pool.map(one, picked), 1):
            if rec:
                manifest.append(rec)
            if i % 100 == 0 or i == len(picked):
                manifest_path.write_text(json.dumps(manifest, indent=1, ensure_ascii=False))
                print(f"{i}/{len(picked)} -> {len(manifest)}", flush=True)
    print(len(manifest), "not-a-cup photos")


def local(root, manifest, have):
    """The local copy: every usable cup, mug or teacup not collected yet, cropped as main() does."""
    src = root / "masks" / "coco_lvis"
    d = json.loads((src / "annotations_lvis_v1_cups.json").read_text())
    images = {im["id"]: im for im in d["images"]}
    added = 0
    for a in d["annotations"]:
        im = images.get(a["image_id"])
        pid = f"l{a['id']}"
        if a["category_id"] not in CUPS or not im or pid in have or not usable(a, im) or not (src / "images" / im["file_name"]).exists():
            continue
        photo = Image.open(src / "images" / im["file_name"]).convert("RGB")
        mask = Image.new("L", photo.size, 0)
        for poly in a["segmentation"]:
            ImageDraw.Draw(mask).polygon([tuple(poly[i:i + 2]) for i in range(0, len(poly), 2)], fill=255)
        box = crop_box(a, *photo.size)
        photo, mask = photo.crop(box), mask.crop(box)
        if photo.width > SIZE:
            photo, mask = photo.resize((SIZE, SIZE), Image.LANCZOS), mask.resize((SIZE, SIZE), Image.NEAREST)
        photo.save(LVIS / "photos" / f"{pid}.jpg", quality=92)
        mask.save(LVIS / "masks" / f"{pid}.png", optimize=True)
        manifest.append({"id": pid, "title": f"LVIS v1 {CUPS[a['category_id']]} {a['id']} on COCO image {im['id']}", "source": im.get("flickr_url") or im["coco_url"],
                         "license": LICENCES[im["license"]], "credit": "the photographer on Flickr (via COCO); mask: LVIS (CC BY 4.0)",
                         "lvis": {"category": CUPS[a["category_id"]], "image_id": im["id"], "annotation_id": a["id"], "crop": [round(v, 1) for v in box]}})
        have.add(pid)
        added += 1
    return added


def main():
    if "--not-cups" in sys.argv:
        return not_cups(int(sys.argv[sys.argv.index("--per-kind") + 1]) if "--per-kind" in sys.argv else 200)
    if "--from" in sys.argv:
        (LVIS / "photos").mkdir(parents=True, exist_ok=True)
        (LVIS / "masks").mkdir(parents=True, exist_ok=True)
        manifest_path = HERE / "lvis-manifest.json"
        manifest = json.loads(manifest_path.read_text()) if manifest_path.exists() else []
        added = local(Path(sys.argv[sys.argv.index("--from") + 1]), manifest, {m["id"] for m in manifest})
        manifest_path.write_text(json.dumps(manifest, indent=1, ensure_ascii=False))
        print(f"{added} added from the local copy; {len(manifest)} LVIS photos")
        return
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
