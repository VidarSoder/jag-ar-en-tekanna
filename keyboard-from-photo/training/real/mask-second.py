"""A second mask teacher over the real photos, so check-real.py trains only on photos where two
independent teachers agree (the owner's rule). The teacher is one of eval/teachers/compare-teachers.py's
(BEN2, BiRefNet_HR) or a reading run of ours (training/runs/<name>): since 2026-11-02 the big teacher
t1-large-dinov3, which knows what a keyboard is. BEN2 and HR are cut-out models like lite and fail where
it fails: on the 112 hand-fixed gold photos half of lite's wrong masks (33 of 64) agreed with BEN2's, among
them whole museum computers outlined as the keyboard at 0.21 IoU; t1 is right on 31 of those 64 (mean IoU
0.880 there, lite 0.825, BEN2 0.825, HR 0.854), and reads a photo in well under a second on the Pro, where
BEN2 took 10 s. Measured again on the audited gold (2026-11-10, 322 photos, lite right on 250, wrong on 72): t3 at an
agreement of 0.96 keeps 78 % of lite's right masks and lets 1 wrong one through (0.95: 82 %, 4); BEN2 at 0.95 keeps 94 % but
lets 34 of 65 wrong ones through, so t3 judges the owner's collection (check-real.py --second t3 --agree 0.96). A run sees the photo letterboxed as check-real.py's reader does; its mask is cut back out of
the letterbox and scaled to the photo. Every mask gets mask-real.py's default clean-up.

Writes training/data/real/teacher-<name>/<id>.png (soft) and masks-<name>/<id>.png. Carries on where
it stopped. On CUDA where there is one (the RTX 5070: BEN2 in about a quarter of a second a photo).

    python keyboard-from-photo/training/real/mask-second.py t1-large-dinov3 [--ids <JSON list>]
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
RUNS = PART / "training" / "runs"


def run_alpha(net, photo):
    """A reading run's soft mask for the photo: letterboxed to its input on grey (check-real.py's letterbox),
    the mask's probability cut back out of the letterbox and scaled to the photo."""
    import torch
    w, h = photo.size
    side = net.input
    s = side / max(w, h)
    sw, sh = round(w * s), round(h * s)
    box = Image.new("RGB", (side, side), (128, 128, 128))
    box.paste(photo.resize((sw, sh), Image.BILINEAR), ((side - sw) // 2, (side - sh) // 2))
    x = torch.from_numpy(np.asarray(box, np.float32) / 255).permute(2, 0, 1)[None].to(teachers.device())
    with torch.no_grad():
        prob = net(x)["mask"][0, 0].sigmoid().float().cpu().numpy()
    x0, y0 = (side - sw) // 2, (side - sh) // 2
    return Image.fromarray((prob[y0:y0 + sh, x0:x0 + sw] * 255).astype(np.uint8)).resize((w, h), Image.BILINEAR)


def load(name, code):
    """(alpha function for a photo): a compare-teachers.py teacher, or a reading run's."""
    if name in teachers.TEACHERS:
        net, side = teachers.load(name, code)
        return lambda photo: teachers.alpha_of(name, net, side, photo)
    sys.path.insert(0, str(PART / "training" / "reader"))
    from model import load_run
    net = load_run(RUNS / name).to(teachers.device()).eval()
    return lambda photo: run_alpha(net, photo)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("teacher", help="ben2, hr, or a reading run (training/runs/<name>)")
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
    if a.teacher == "lite" or (a.teacher not in teachers.TEACHERS and not (RUNS / a.teacher / "model.pt").exists()):
        sys.exit(f"no second teacher {a.teacher}: one of {[t for t in teachers.TEACHERS if t != 'lite']} or a run in {RUNS}")
    alpha_for = load(a.teacher, a.code)
    started = time.time()
    for k, name in enumerate(names):
        alpha = alpha_for(Image.open(root / "photos" / f"{name}.jpg").convert("RGB"))
        alpha.save(soft / f"{name}.png", optimize=True)
        mask = teachers.make_masks.apply_fixes(np.array(alpha) >= 128, {"id": name})
        Image.fromarray((mask * 255).astype(np.uint8)).save(hard / f"{name}.png", optimize=True)
        if (k + 1) % 100 == 0:
            print(f"{k + 1} of {len(names)}, {(time.time() - started) / (k + 1):.2f} s each", flush=True)
    print(len(names), f"masks by {a.teacher} in {hard}", flush=True)


if __name__ == "__main__":
    sys.exit(main())
