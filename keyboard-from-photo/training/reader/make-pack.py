"""A scene set shrunk for training pass 1 elsewhere (a rented GPU): its photos and masks resized to a smaller
square (pass 2's sets are 2048 px; pass 1 reads 512), scenes.jsonl copied as it is (corners are shares of the
photo, so they hold). The pack is several times smaller to send.

    mug-from-photo/training/.venv/bin/python keyboard-from-photo/training/reader/make-pack.py <set folder> <out folder> [--side 768]
"""

import argparse
import shutil
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

from PIL import Image


def shrink(job):
    src, dst, side, resample = job
    if dst.exists():
        return
    im = Image.open(src)
    if max(im.size) > side:
        im = im.resize((side, side) if im.size[0] == im.size[1] else (side, round(im.size[1] * side / im.size[0])), resample)
    im.save(dst, quality=90) if dst.suffix == ".jpg" else im.save(dst)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("src", type=Path)
    ap.add_argument("out", type=Path)
    ap.add_argument("--side", type=int, default=768)
    a = ap.parse_args()
    jobs = []
    for sub, pattern, resample in (("photos", "*.jpg", Image.LANCZOS), ("masks", "*.png", Image.NEAREST)):
        (a.out / sub).mkdir(parents=True, exist_ok=True)
        jobs += [(p, a.out / sub / p.name, a.side, resample) for p in (a.src / sub).glob(pattern)]
    with ProcessPoolExecutor() as pool:
        list(pool.map(shrink, jobs, chunksize=64))
    shutil.copy(a.src / "scenes.jsonl", a.out / "scenes.jsonl")
    print(f"{a.out}: {len(jobs)} files at {a.side} px")


if __name__ == "__main__":
    main()
