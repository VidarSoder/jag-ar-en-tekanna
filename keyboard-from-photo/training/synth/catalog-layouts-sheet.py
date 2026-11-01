"""The contact sheet of the catalogue's layouts as the factory draws them: the boards check-catalog-layouts.py
--sheet described (seeds from 9,000,000) and make-synth.mjs drew, tiled with each board's name and form.
A review picture for people, not UI.

    node keyboard-from-photo/training/synth/make-synth.mjs --views 1 --size 512
    mug-from-photo/training/.venv/bin/python keyboard-from-photo/training/synth/catalog-layouts-sheet.py

Writes training/synth/review/catalog-layouts-sheet.jpg.
"""

import json
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

HERE = Path(__file__).resolve().parent
DATA = HERE.parent / "data" / "synth"
REPORT = HERE / "review" / "catalog-layouts.json"
OUT = HERE / "review" / "catalog-layouts-sheet.jpg"
TILE, COLUMNS, CAPTION = 384, 6, 44


def main():
    sheet = json.loads(REPORT.read_text())["sheet"]
    layouts = json.loads((HERE.parents[1] / "description" / "layouts" / "catalog-layouts.json").read_text())["layouts"]
    photos = {}
    for line in (DATA / "scenes.jsonl").read_text().splitlines():
        scene = json.loads(line)
        photos.setdefault(scene["seed"], DATA / "photos" / f"{scene['id']}.jpg")
    boards = [b for b in sheet if b["seed"] in photos]
    rows = (len(boards) + COLUMNS - 1) // COLUMNS
    out = Image.new("RGB", (COLUMNS * TILE, rows * (TILE + CAPTION)), "white")
    draw = ImageDraw.Draw(out)
    try:
        font = ImageFont.truetype("/System/Library/Fonts/Supplemental/Arial.ttf", 15)
    except OSError:
        font = ImageFont.load_default()
    for i, b in enumerate(boards):
        x, y = (i % COLUMNS) * TILE, (i // COLUMNS) * (TILE + CAPTION)
        out.paste(Image.open(photos[b["seed"]]).convert("RGB").resize((TILE, TILE)), (x, y))
        f = layouts[b["ref"]]["form"]
        draw.text((x + 6, y + TILE + 4), b["name"][:44], fill="black", font=font)
        draw.text((x + 6, y + TILE + 23), f"{f['size']} {f['standard']} {f['split']}, {f['keys']} keys", fill="#555555", font=font)
    out.save(OUT, quality=88)
    print(f"{len(boards)} boards -> {OUT}")


if __name__ == "__main__":
    main()
