"""Review sheets for the gold masks: each photo with the mask's outline drawn on it and
the outside dimmed, labelled with its id. Wrong masks stand out at a glance.

    mug-from-photo/training/.venv/bin/python mug-from-photo/eval/gold/review-sheet.py <mask folder> <out prefix> [--set wide|extra]
"""

import json
import sys
from pathlib import Path

from PIL import Image, ImageChops, ImageDraw, ImageFilter, ImageFont

HERE = Path(__file__).resolve().parent
TILE = 360
PER_SHEET = 12


def tile(photo, mask, label):
    photo = photo.convert("RGB")
    mask = mask.convert("L").resize(photo.size)
    dim = Image.blend(photo, Image.new("RGB", photo.size, (0, 0, 0)), 0.55)
    out = Image.composite(photo, dim, mask)
    edge = ImageChops.subtract(mask.filter(ImageFilter.MaxFilter(5)), mask.filter(ImageFilter.MinFilter(5)))
    out.paste(Image.new("RGB", photo.size, (40, 255, 140)), mask=edge)
    out.thumbnail((TILE, TILE))
    canvas = Image.new("RGB", (TILE, TILE + 26), (24, 24, 24))
    canvas.paste(out, ((TILE - out.width) // 2, 26 + (TILE - out.height) // 2))
    ImageDraw.Draw(canvas).text((6, 4), label, fill=(255, 255, 255), font=ImageFont.truetype("/System/Library/Fonts/Supplemental/Arial.ttf", 17))
    return canvas


def main():
    masks, prefix = Path(sys.argv[1]), sys.argv[2]
    gold = json.loads((HERE / "gold.json").read_text())[sys.argv[4] if sys.argv[3:4] == ["--set"] else "mugs"]
    tiles = [tile(Image.open(HERE / g["photo"]), Image.open(masks / f"{g['id']}.png"), g["id"]) for g in gold if (masks / f"{g['id']}.png").exists()]
    for s in range(0, len(tiles), PER_SHEET):
        group = tiles[s:s + PER_SHEET]
        cols = 4
        sheet = Image.new("RGB", (cols * TILE, ((len(group) + cols - 1) // cols) * (TILE + 26)), (24, 24, 24))
        for i, t in enumerate(group):
            sheet.paste(t, ((i % cols) * TILE, (i // cols) * (TILE + 26)))
        sheet.save(f"{prefix}{s // PER_SHEET}.jpg", quality=85)
        print(f"{prefix}{s // PER_SHEET}.jpg")


if __name__ == "__main__":
    main()
