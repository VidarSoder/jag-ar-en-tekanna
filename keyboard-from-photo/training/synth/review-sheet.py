"""A review sheet of synthetic photos: one row per scene, one column per folder (e.g. the same boards
drawn in look v1 and v2), each photo with its mask's outline (green) and the case top's corners
(back-left red, then yellow, cyan, magenta), so photo, mask and corners can be checked to line up.
Labels on the sheet are for us, not the site: English.

    mug-from-photo/training/.venv/bin/python keyboard-from-photo/training/synth/review-sheet.py <folder> [<folder> ...] --out sheet.jpg [--rows 12] [--start 0] [--cell 320] [--no-marks] [--wrap 1]
"""

import argparse
import json
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFilter

COLOURS = [(255, 40, 40), (255, 220, 0), (0, 220, 255), (255, 0, 255)]


def scenes(folder):
    rows = [json.loads(line) for line in (folder / "scenes.jsonl").read_text().splitlines() if line.strip()]
    return {r["id"]: r for r in rows}


def cell(folder, row, size, marks):
    photo = Image.open(folder / "photos" / f"{row['id']}.jpg").convert("RGB")
    if marks:
        mask = Image.open(folder / "masks" / f"{row['id']}.png").convert("L")
        edge = np.asarray(mask.filter(ImageFilter.FIND_EDGES)) > 0
        a = np.asarray(photo).copy()
        a[edge] = (0, 255, 0)
        photo = Image.fromarray(a)
        d = ImageDraw.Draw(photo)
        w, h = photo.size
        for (x, y), c in zip(row.get("corners") or [], COLOURS):
            d.ellipse([x * w - 4, y * h - 4, x * w + 4, y * h + 4], outline=c, width=2)
    photo = photo.resize((size, size), Image.LANCZOS)
    d = ImageDraw.Draw(photo)
    cam = row.get("camera", {})
    fx = row.get("effects", {})
    text = f"{row['id']} {row.get('look', 'v1')} el {cam.get('elevationDeg')}"
    if fx:
        text += f" iso {fx.get('iso')} dof {fx.get('aperturePx')} k1 {fx.get('k1')}"
    d.rectangle([0, 0, size, 14], fill=(0, 0, 0))
    d.text((3, 1), text, fill=(255, 255, 255))
    return photo


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("folders", nargs="+", type=Path)
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--rows", type=int, default=12)
    ap.add_argument("--start", type=int, default=0)
    ap.add_argument("--cell", type=int, default=320)
    ap.add_argument("--no-marks", action="store_true", help="the photos alone, without mask outline and corners")
    ap.add_argument("--wrap", type=int, default=1, help="scenes side by side per sheet row (each with its folders)")
    a = ap.parse_args()
    found = [scenes(f) for f in a.folders]
    ids = sorted(set.intersection(*(set(s) for s in found)))[a.start:a.start + a.rows]
    across = len(a.folders) * a.wrap
    sheet = Image.new("RGB", (a.cell * across + 6 * (a.wrap - 1), a.cell * -(-len(ids) // a.wrap)), (40, 40, 40))
    for i, sid in enumerate(ids):
        row, group = divmod(i, a.wrap)
        for j, (folder, s) in enumerate(zip(a.folders, found)):
            sheet.paste(cell(folder, s[sid], a.cell, not a.no_marks), ((group * len(a.folders) + j) * a.cell + 6 * group, row * a.cell))
    sheet.save(a.out, quality=88)
    print(f"{len(ids)} scenes x {len(a.folders)} folders -> {a.out}")


if __name__ == "__main__":
    main()
