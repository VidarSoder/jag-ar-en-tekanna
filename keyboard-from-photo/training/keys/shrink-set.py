"""A pass-2 set's copy for training the key finder at its input size: photos shrunk so their longer side is SIZE
px (a quarter of the bytes at 1024 from 2048, for a rented machine's upload), with the set's scenes.jsonl and
board files (their labels: cap tops as shares of the photo, so they hold at any size); no masks, no GLBs.
A restart carries on: a photo already shrunk is kept.

    python keyboard-from-photo/training/keys/shrink-set.py <set> <copy> [--size 1024] [--quality 90]

Plain PIL, one process: light enough to run beside a render.
"""

import argparse
import shutil
from pathlib import Path

from PIL import Image


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("set", type=Path)
    ap.add_argument("copy", type=Path)
    ap.add_argument("--size", type=int, default=1024)
    ap.add_argument("--quality", type=int, default=90)
    a = ap.parse_args()
    (a.copy / "photos").mkdir(parents=True, exist_ok=True)
    made = kept = 0
    for photo in sorted((a.set / "photos").glob("*.jpg")):
        out = a.copy / "photos" / photo.name
        if out.exists():
            kept += 1
            continue
        img = Image.open(photo).convert("RGB")
        s = a.size / max(img.size)
        if s < 1:
            img = img.resize((round(img.width * s), round(img.height * s)), Image.LANCZOS)
        img.save(out.with_suffix(".tmp"), "JPEG", quality=a.quality)
        out.with_suffix(".tmp").replace(out)
        made += 1
    if (a.set / "scenes.jsonl").exists():
        shutil.copy2(a.set / "scenes.jsonl", a.copy / "scenes.jsonl")
    if (a.set / "boards").is_dir():
        shutil.copytree(a.set / "boards", a.copy / "boards", dirs_exist_ok=True)
    print(f"{a.copy}: {made} photos shrunk to {a.size} px, {kept} already there")


if __name__ == "__main__":
    main()
