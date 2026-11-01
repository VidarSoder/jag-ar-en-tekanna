"""Review sheets for the gold keyboards: each photo with the mask's outline (green), the outside
dimmed, and the top face's corners (gold.json `corners` in yellow; the teacher's suggestion in
magenta where gold has none yet), labelled with its id. Wrong masks and corners stand out.

--grid draws a line every 5 % of width and height (labelled every 10 %), for reading off
corners by eye; one id makes one large picture instead of sheets.

    mug-from-photo/training/.venv/bin/python keyboard-from-photo/eval/gold/review-sheet.py <out prefix> [--set wide] [--grid] [ids...]
"""

import json
import sys
from pathlib import Path

from PIL import Image, ImageChops, ImageDraw, ImageFilter, ImageFont

HERE = Path(__file__).resolve().parent
FONT = "/System/Library/Fonts/Supplemental/Arial.ttf"
TILE_W, TILE_H, LABEL = 480, 360, 26
PER_SHEET = 12


def draw(photo, mask, corners, suggested, label, size, grid):
    photo = photo.convert("RGB")
    out = photo
    if mask is not None:
        mask = mask.convert("L").resize(photo.size)
        dim = Image.blend(photo, Image.new("RGB", photo.size, (0, 0, 0)), 0.55)
        out = Image.composite(photo, dim, mask)
        edge = ImageChops.subtract(mask.filter(ImageFilter.MaxFilter(5)), mask.filter(ImageFilter.MinFilter(5)))
        out.paste(Image.new("RGB", photo.size, (40, 255, 140)), mask=edge)
    out.thumbnail(size)
    w, h = out.size
    d = ImageDraw.Draw(out)
    font = ImageFont.truetype(FONT, 13)
    if grid:
        for i in range(1, 20):
            x, y = w * i / 20, h * i / 20
            d.line([(x, 0), (x, h)], fill=(255, 255, 255) if i % 2 == 0 else (110, 110, 110), width=1)
            d.line([(0, y), (w, y)], fill=(255, 255, 255) if i % 2 == 0 else (110, 110, 110), width=1)
            if i % 2 == 0:
                d.text((x + 2, 2), str(i * 5), fill=(255, 255, 0), font=font)
                d.text((2, y + 2), str(i * 5), fill=(255, 255, 0), font=font)
    quads = [(q, (255, 60, 255)) for q in suggested or []] + [(q, (255, 220, 0)) for q in corners or []]
    for quad, colour in quads:
        if quad:
            pts = [(x * w, y * h) for x, y in quad]
            d.line(pts + [pts[0]], fill=colour, width=2)
            for k, (x, y) in enumerate(pts):
                d.ellipse([x - 4, y - 4, x + 4, y + 4], outline=colour, width=2)
                d.text((x + 5, y + 3), "BL BR FR FL".split()[k], fill=colour, font=font)
    canvas = Image.new("RGB", (size[0], size[1] + LABEL), (24, 24, 24))
    canvas.paste(out, ((size[0] - w) // 2, LABEL + (size[1] - h) // 2))
    ImageDraw.Draw(canvas).text((6, 4), label, fill=(255, 255, 255), font=ImageFont.truetype(FONT, 17))
    return canvas


def main():
    flags = [a for a in sys.argv[2:] if a.startswith("--")]
    ids = [a for a in sys.argv[2:] if not a.startswith("--") and a != "wide"]
    prefix, grid = sys.argv[1], "--grid" in flags
    sets = json.loads((HERE / "gold.json").read_text())
    gold = sets["wide" if "--set" in flags else "keyboards"]
    if ids:
        gold = [g for g in sets["keyboards"] + sets["wide"] + sets.get("private", []) if g["id"] in ids]
    suggested = json.loads((HERE / "teacher-corners.json").read_text()) if (HERE / "teacher-corners.json").exists() else {}
    size = (1400, 1050) if len(ids) == 1 else (TILE_W, TILE_H)
    tiles = []
    for g in gold:
        m = HERE / "masks" / f"{g['id']}.png"
        m = m if m.exists() else HERE / "private" / "masks" / m.name   # a private photo's mask (README.md)
        corners = g.get("corners")
        tiles.append(draw(Image.open(HERE / g["photo"]), Image.open(m) if m.exists() else None, corners,
                          None if corners else suggested.get(g["id"]), g["id"], size, grid))
    for s in range(0, len(tiles), PER_SHEET):
        group, cols = tiles[s:s + PER_SHEET], min(3, len(tiles))
        tw, th = group[0].size
        sheet = Image.new("RGB", (cols * tw, ((len(group) + cols - 1) // cols) * th), (24, 24, 24))
        for i, t in enumerate(group):
            sheet.paste(t, ((i % cols) * tw, (i // cols) * th))
        sheet.save(f"{prefix}{s // PER_SHEET}.jpg", quality=85)
        print(f"{prefix}{s // PER_SHEET}.jpg")


if __name__ == "__main__":
    main()
