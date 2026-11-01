"""A crop sheet of the keys people made their own (personalise.py) in a pass-2 set: each key cut as the key
reader sees it (keycrops.crops through the true corners, view 0 of each board), captioned with what it
learns: the main legend (keycrops.legend_of: "<custom>" for a cap with its own print), what the print
says (custom_of), and the typeface, artisan form, profile, sticker and cap swap. So the labels can be
checked by eye against the caps. Labels on the sheet are for us, not the site: English.

    mug-from-photo/training/.venv/bin/python keyboard-from-photo/training/synth/personal-sheet.py <set folder> --out sheet.jpg [--cells 120] [--columns 10]
"""

import argparse
import importlib.util
import json
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFont

HERE = Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location("keycrops", HERE.parent / "keys" / "keycrops.py")
keycrops = importlib.util.module_from_spec(spec)
spec.loader.exec_module(keycrops)
FONT_FILE = "/System/Library/Fonts/Supplemental/Arial Unicode.ttf"   # as key-sheet.py
CROP = 128


def personal(key):
    return any(key.get(f) for f in ("custom", "font", "stickers", "artisan", "profile")) or key["capSwap"] in ("other-set", "artisan")


def caption(seed, key):
    lines = [f"{seed} {key.get('iso') or key.get('id')}", f"main {keycrops.legend_of(key, 'main')!r}"]
    if keycrops.custom_of(key):
        lines.append(f"says {keycrops.custom_of(key)}")
    lines += [f"{f} {key[f]}" for f in ("font", "artisan", "profile") if key.get(f)]
    if key.get("stickers"):
        lines.append("sticker")
    if key["capSwap"] and not key.get("artisan"):
        lines.append(f"swap {key['capSwap']}")
    return lines


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("set", type=Path, help="a pass-2 set: scenes.jsonl, photos/, boards/")
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--cells", type=int, default=120)
    ap.add_argument("--columns", type=int, default=10)
    a = ap.parse_args()
    font = ImageFont.truetype(FONT_FILE, 12)
    cells = []
    for line in (a.set / "scenes.jsonl").read_text().splitlines():
        row = json.loads(line)
        if not row["id"].endswith("-0") or len(cells) >= a.cells:
            continue
        board = json.loads((a.set / "boards" / f"{row['seed']}.json").read_text())
        keys = {k["index"]: k for k in board["keys"]}
        photo = Image.open(a.set / "photos" / f"{row['id']}.jpg").convert("RGB")
        for i, crop in keycrops.crops(photo, row, board, np.random.default_rng(0), misplaced=0.0, crop=CROP):
            if personal(keys[i]):
                cells.append((crop, caption(row["seed"], keys[i])))
    cells = cells[:a.cells]
    cw, ch = CROP + 8, CROP + 6 + 14 * 5
    sheet = Image.new("RGB", (a.columns * cw, max(1, (len(cells) + a.columns - 1) // a.columns) * ch), (24, 24, 24))
    draw = ImageDraw.Draw(sheet)
    for n, (crop, lines) in enumerate(cells):
        x, y = (n % a.columns) * cw + 4, (n // a.columns) * ch + 4
        sheet.paste(crop, (x, y))
        for j, text in enumerate(lines[:5]):
            draw.text((x, y + CROP + 2 + 14 * j), text[:22], font=font, fill=(150, 200, 255) if j == 0 else (230, 230, 230))
    a.out.parent.mkdir(parents=True, exist_ok=True)
    sheet.save(a.out, quality=88)
    print(f"{len(cells)} keys -> {a.out}")


if __name__ == "__main__":
    main()
