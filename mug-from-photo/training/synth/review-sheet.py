"""A contact sheet of synthetic photos with their masks' outlines, to check them by eye.

    mug-from-photo/training/.venv/bin/python mug-from-photo/training/synth/review-sheet.py <out.jpg> [first] [count]
"""

import json
import sys
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw
from scipy import ndimage

SYNTH = Path(__file__).resolve().parents[1] / "data" / "synth"


def main():
    out, first, count = sys.argv[1], int(sys.argv[2]) if len(sys.argv) > 2 else 0, int(sys.argv[3]) if len(sys.argv) > 3 else 24
    scenes = {s["id"]: s for s in map(json.loads, (SYNTH / "scenes.jsonl").read_text().splitlines())}
    ids = sorted(scenes)[first:first + count]
    tile, cols = 200, 6
    sheet = Image.new("RGB", (tile * cols, tile * ((len(ids) + cols - 1) // cols)), (24, 24, 24))
    for i, name in enumerate(ids):
        photo = np.array(Image.open(SYNTH / "photos" / f"{name}.jpg").convert("RGB"))
        mask = np.array(Image.open(SYNTH / "masks" / f"{name}.png").convert("L")) > 127
        photo[mask ^ ndimage.binary_erosion(mask, iterations=2)] = [70, 255, 150]
        t = Image.fromarray(photo).resize((tile, tile))
        ImageDraw.Draw(t).text((4, 2), f"{name}  hidden {scenes[name].get('hidden', 0):.2f}", fill=(255, 255, 255))
        sheet.paste(t, (tile * (i % cols), tile * (i // cols)))
    sheet.save(out, quality=85)


if __name__ == "__main__":
    main()
