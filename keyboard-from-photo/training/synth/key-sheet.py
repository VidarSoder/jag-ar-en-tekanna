"""A review sheet of the second pass's photos (make-synth.mjs --purpose keys): one row per photo, the
photo with its case top's corners, then the board straightened with the true corners, then with corners
misplaced as the first pass misplaces them (straighten.py), each with every key's cap top drawn where
its label puts it, and its legend. So the labels can be checked to land on their caps.
Box colours: green a key as the set has it, yellow a key that differs (marks, worn, swapped, pressed, a
knob), orange a pulled cap or switch, red a key hidden in the photo (under half of its top shows).
Labels on the sheet are for us, not the site: English.

    mug-from-photo/training/.venv/bin/python keyboard-from-photo/training/synth/key-sheet.py <photos folder> --out sheet.jpg [--boards <folder>] [--rows 12] [--start 0 | --ids <id> ...] [--width 900] [--seed 0]
"""

import argparse
import json
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFont

from straighten import apply, misplace, straighten

HERE = Path(__file__).resolve().parent
CORNERS = [(255, 40, 40), (255, 220, 0), (0, 220, 255), (255, 0, 255)]
FONT_FILE = "/System/Library/Fonts/Supplemental/Arial Unicode.ttf"   # has the Nordic letters and the arrows


def font(size):
    try:
        return ImageFont.truetype(FONT_FILE, size)
    except OSError:
        return ImageFont.load_default(size)


def colour(key, seen):
    if seen < 0.5:
        return (255, 40, 40)
    if key["state"] != "complete":
        return (255, 140, 0)
    if key["marks"] or key["capSwap"] or key["pressed"] or key["kind"] != "key" or key["legend"].get("worn"):
        return (255, 230, 0)
    return (0, 230, 90)


def drawn(photo, row, board, corners, width, seed=None):
    """The board straightened by `corners` (px), every key's top on it; misplaced first when seed is given."""
    if seed is not None:
        corners = misplace(corners, np.random.default_rng(seed))
    flat, h = straighten(photo, corners, board["sizeMm"], long_side=width)
    d = ImageDraw.Draw(flat)
    labels = {k["index"]: k for k in board["keys"]}
    small = font(max(9, round(width / 75)))
    for k in row["keys"]:
        key = labels[k["i"]]
        quad = apply(h, np.asarray(k["top"]) * photo.size[0])
        c = colour(key, k["seen"])
        d.polygon([tuple(p) for p in quad], outline=c, width=2)
        text = key["legend"].get("main", "")
        text = {"cap-missing": "no cap", "switch-missing": "no sw"}.get(key["state"], "blank" if key["capSwap"] == "blank" else text)
        if key["kind"] == "encoder":
            text = "knob"
        x, y = quad.mean(0)
        d.text((x, y), text[:6], fill=c, font=small, anchor="mm", stroke_width=2, stroke_fill=(0, 0, 0))
    return flat


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("folder", type=Path)
    ap.add_argument("--boards", type=Path, default=HERE.parent / "data" / "keys")
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--rows", type=int, default=12)
    ap.add_argument("--start", type=int, default=0)
    ap.add_argument("--ids", nargs="+", help="these photos instead")
    ap.add_argument("--width", type=int, default=900, help="the straightened board's long side on the sheet")
    ap.add_argument("--seed", type=int, default=0, help="for the misplaced corners")
    a = ap.parse_args()
    rows = [json.loads(line) for line in (a.folder / "scenes.jsonl").read_text().splitlines() if line.strip()]
    rows = [r for i in a.ids for r in rows if r["id"] == i] if a.ids else rows[a.start:a.start + a.rows]
    thumb, gap, label = 360, 12, font(16)
    cells = []
    for n, row in enumerate(rows):
        board = json.loads((a.boards / "boards" / f"{row['seed']}.json").read_text())
        photo = Image.open(a.folder / "photos" / f"{row['id']}.jpg").convert("RGB")
        corners = np.asarray(row["corners"]) * photo.size[0]
        true = drawn(photo, row, board, corners, a.width)
        off = drawn(photo, row, board, corners, a.width, seed=a.seed * 1000 + n)
        small = photo.copy()
        d = ImageDraw.Draw(small)
        for (x, y), c in zip(corners, CORNERS):
            d.ellipse([x - 14, y - 14, x + 14, y + 14], outline=c, width=6)
        small = small.resize((thumb, thumb), Image.LANCZOS)
        cells.append((row, board, small, true, off))
    height = sum(max(thumb, c[3].height, c[4].height) + 26 + gap for c in cells)
    sheet = Image.new("RGB", (thumb + 2 * a.width + 4 * gap, height), (24, 24, 24))
    d = ImageDraw.Draw(sheet)
    y = 0
    for row, board, small, true, off in cells:
        cam, seen = row["camera"], [k["seen"] for k in row["keys"]]
        d.text((gap, y + 4), f"{row['id']}  {board['keyboard']['layout']['ref']}  {board['keyboard']['keycaps']['profile']}  elevation {cam['elevationDeg']}  "
               f"key top {np.median([k['px'] for k in row['keys']]):.0f} px  hidden {sum(s < 0.5 for s in seen)}/{len(seen)}   "
               "left: the photo; middle: true corners; right: corners misplaced as pass 1 does", fill=(230, 230, 230), font=label)
        y += 26
        sheet.paste(small, (gap, y))
        sheet.paste(true, (thumb + 2 * gap, y))
        sheet.paste(off, (thumb + a.width + 3 * gap, y))
        y += max(thumb, true.height, off.height) + gap
    sheet.save(a.out, quality=88)
    print(f"{len(cells)} photos on {a.out} ({sheet.size[0]} x {sheet.size[1]})")


if __name__ == "__main__":
    main()
