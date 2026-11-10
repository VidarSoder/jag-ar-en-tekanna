"""The one real set the trainer reads (reader-studio.sh REAL=<folder>): every real keyboard photo that is fit to train on
(the owner, 2026-11-10: "all the photos we have of real keyboards for training"), from two kinds of source:

- the reviewed set (labelling/make-reviewed-set.py): photos kept by eye, each with its exact mask and the values a
  reviewer confirmed. Taken whole, first.
- judged folders (a real-photo folder after check-real.py: its train/ holds the photos both mask judges agreed on,
  t3 as the second since 2026-11-10, mask only, no names): each good photo joins unless the reviews know it (a kept one
  is already in through the reviewed set, with its exact mask; a dropped or unfixable one stays out), or it is the
  same picture as one already in (a difference hash within 4 bits, check-real.py's repeat rule, across folders).

Photos and masks are hard links where the folders share a disk (copies otherwise), so the set costs no space;
scenes.jsonl holds each row as its source wrote it, with "from" naming the source, and report.json the counts.

    python3 keyboard-from-photo/training/real/make-real-set.py --out <folder> --reviewed <real-reviewed-3> \
        --reviews <real-review/reviews.jsonl> --judged <real-photos-owner> --judged <real-photos-odd> --judged <real-photos-main>
"""

import argparse
import json
import os
import shutil
import sys
from pathlib import Path

import numpy as np
from PIL import Image

REPEAT = 4                                                   # check-real.py: the same picture as one before it


def dhash(photo, size=8):
    """check-real.py's difference hash."""
    g = np.asarray(photo.convert("L").resize((size + 1, size), Image.BILINEAR), np.int16)
    return int("".join("1" if b else "0" for b in (g[:, 1:] > g[:, :-1]).ravel()), 2)


def rows(path):
    return [json.loads(line) for line in path.read_text().splitlines() if line.strip()] if path.exists() else []


def place(src, dst):
    """A hard link where it can be, a copy where not."""
    try:
        os.link(src, dst)
    except OSError:
        shutil.copy2(src, dst)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--reviewed", type=Path, help="a set made by make-reviewed-set.py")
    ap.add_argument("--reviews", type=Path, help="the review desk's reviews.jsonl: photos it dropped stay out")
    ap.add_argument("--judged", type=Path, action="append", default=[], help="a real-photo folder check-real.py judged (its train/)")
    a = ap.parse_args()
    if (a.out / "scenes.jsonl").exists():
        sys.exit(f"{a.out} already holds a set: give a new folder")
    for d in ("photos", "masks"):
        (a.out / d).mkdir(parents=True, exist_ok=True)
    last = {}
    if a.reviews:
        for r in rows(a.reviews):                            # a later line of an id supersedes the earlier ones
            last[r["id"]] = r
    reviewed = set(last)
    scenes, seen, report = [], {}, {"sources": {}, "leftOut": {}}

    def add(folder, row, origin):
        name = row["id"]
        photo = folder / "photos" / f"{name}.jpg"
        h = dhash(Image.open(photo))
        if any(bin(h ^ g).count("1") <= REPEAT for g in seen.get(h >> 56, [])):
            report["leftOut"]["repeat"] = report["leftOut"].get("repeat", 0) + 1
            return
        seen.setdefault(h >> 56, []).append(h)
        place(photo, a.out / "photos" / f"{name}.jpg")
        place(folder / "masks" / f"{name}.png", a.out / "masks" / f"{name}.png")
        scenes.append({**row, "from": origin})
        report["sources"][origin] = report["sources"].get(origin, 0) + 1

    taken = set()
    if a.reviewed:
        for row in rows(a.reviewed / "scenes.jsonl"):
            add(a.reviewed, row, f"reviewed:{a.reviewed.name}")
            taken.add(row["id"])
    for root in a.judged:
        for row in rows(root / "train" / "scenes.jsonl"):
            if row["id"] in taken:
                continue
            if row["id"] in reviewed:                        # dropped, an unfixable mask, or kept after the reviewed set was made
                r = last[row["id"]]
                why = ("reviewed: dropped" if (r.get("usable") or {}).get("verdict") == "drop" else
                       "reviewed: mask unfixable" if (r.get("mask") or {}).get("verdict") == "unfixable" else
                       "reviewed: kept, not in the reviewed set yet (make it again)")
                report["leftOut"][why] = report["leftOut"].get(why, 0) + 1
                continue
            add(root / "train", row, f"judged:{root.name}")
            taken.add(row["id"])
    (a.out / "scenes.jsonl").write_text("".join(json.dumps(s, ensure_ascii=False) + "\n" for s in scenes))
    report["photos"] = len(scenes)
    (a.out / "report.json").write_text(json.dumps(report, indent=1) + "\n")
    print(json.dumps(report))


if __name__ == "__main__":
    main()
