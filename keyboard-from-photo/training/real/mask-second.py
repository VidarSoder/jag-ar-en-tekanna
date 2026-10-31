"""A second mask teacher over the real photos, so check-real.py trains only on photos where two
independent teachers agree (the owner's rule; eval/teachers/: lite and BEN2 tie on the hand-fixed
gold photos and fail in different places, lite on close-ups and plain backgrounds, BEN2 in dark and
cluttered scenes). The teachers and their loading are eval/teachers/compare-teachers.py's; the mask
gets the same default clean-up as mask-real.py's.

Writes training/data/real/teacher-<name>/<id>.png (soft) and masks-<name>/<id>.png. Carries on where
it stopped. On CUDA where there is one (the RTX 5070: BEN2 in about a quarter of a second a photo).

    python keyboard-from-photo/training/real/mask-second.py ben2 [--ids <JSON list>] [--code <folder with BEN2.py>]
"""

import argparse
import importlib.util
import json
import sys
import time
from pathlib import Path

import numpy as np
from PIL import Image

HERE = Path(__file__).resolve().parent
PART = HERE.parents[1]
spec = importlib.util.spec_from_file_location("compare_teachers", PART / "eval" / "teachers" / "compare-teachers.py")
teachers = importlib.util.module_from_spec(spec)
spec.loader.exec_module(teachers)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("teacher", choices=[t for t in teachers.TEACHERS if t != "lite"])
    ap.add_argument("--ids", help="a JSON list of photo ids (default: every photo)")
    ap.add_argument("--code", default="", help="the folder holding BEN2.py")
    ap.add_argument("--root", default=str(PART / "training" / "data" / "real"))
    a = ap.parse_args()
    root = Path(a.root)
    soft, hard = root / f"teacher-{a.teacher}", root / f"masks-{a.teacher}"
    soft.mkdir(exist_ok=True)
    hard.mkdir(exist_ok=True)
    names = json.loads(Path(a.ids).read_text()) if a.ids else sorted(p.stem for p in (root / "photos").glob("*.jpg"))
    names = [n for n in names if (root / "photos" / f"{n}.jpg").exists() and not (hard / f"{n}.png").exists()]
    net, side = teachers.load(a.teacher, a.code)
    started = time.time()
    for k, name in enumerate(names):
        alpha = teachers.alpha_of(a.teacher, net, side, Image.open(root / "photos" / f"{name}.jpg").convert("RGB"))
        alpha.save(soft / f"{name}.png", optimize=True)
        mask = teachers.make_masks.apply_fixes(np.array(alpha) >= 128, {"id": name})
        Image.fromarray((mask * 255).astype(np.uint8)).save(hard / f"{name}.png", optimize=True)
        if (k + 1) % 100 == 0:
            print(f"{k + 1} of {len(names)}, {(time.time() - started) / (k + 1):.2f} s each", flush=True)
    print(len(names), f"masks by {a.teacher} in {hard}", flush=True)


if __name__ == "__main__":
    sys.exit(main())
