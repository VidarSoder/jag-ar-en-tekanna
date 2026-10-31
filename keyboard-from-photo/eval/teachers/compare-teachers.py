"""Which mask teacher to label the real training photos with (training/real/mask-real.py), tried on
the gold photos. The candidates are offline teachers that never ship, so size does not matter:

- lite: BiRefNet-lite at 1024 px (MIT), the teacher the gold masks and the real photos' masks came from;
- hr:   BiRefNet_HR at 2048 px (MIT), the same family trained for high resolution;
- ben2: BEN2 base at 1024 px (MIT, PramaLLC), strong on fine edges; its model code is BEN2.py from
        the model's repository (in --code, read before use), with cv2 stubbed (used only for video).

A gold mask is the lite teacher's mask after the default clean-up (cable dropped, holes filled)
and, for 112 of the 302 photos, the fixes recorded in gold.json, all checked by eye. So:
- on the fixed photos, each teacher's mask after the default clean-up only (what a real photo gets)
  is scored against gold: a better teacher needs fewer fixes, so it lands nearer gold;
- on the unfixed photos gold is lite itself, so a difference there is not an error by itself:
  the sheet shows where the teachers differ, side by side, to judge by eye.

    python compare-teachers.py run <teacher> [--out DIR] [--code DIR]   alphas for every gold photo (carries on)
    python compare-teachers.py score [--out DIR]                        eval/teachers/results.json
    python compare-teachers.py sheet [--out DIR] [--count 24]           DIR/sheet-*.jpg: the photos the teachers
                                                                        differ most on, cropped to where they differ

Run with mug-from-photo's training venv (or the MacBook Pro's, with HF_HOME set to a writable cache).
"""

import argparse
import importlib.util
import json
import os
import sys
import time
import types
from pathlib import Path

import numpy as np
from PIL import Image

HERE = Path(__file__).resolve().parent
PART = HERE.parents[1]
GOLD = PART / "eval" / "gold"
OUT = PART / "training" / "data" / "teachers"
DEVICE = os.environ.get("TEACHER_DEVICE", "")              # cuda where there is one, else the Mac's GPU
TEACHERS = {"lite": ("ZhengPeng7/BiRefNet_lite", 1024), "hr": ("ZhengPeng7/BiRefNet_HR", 2048), "ben2": ("PramaLLC/BEN2", 1024)}

spec = importlib.util.spec_from_file_location("make_masks", GOLD / "make-masks.py")
make_masks = importlib.util.module_from_spec(spec)
spec.loader.exec_module(make_masks)


def gold_entries():
    sets = json.loads((GOLD / "gold.json").read_text())
    return sets["keyboards"] + sets.get("wide", [])


def device():
    import torch
    return DEVICE or ("cuda" if torch.cuda.is_available() else "mps")


def load(name, code):
    import torch
    repo, side = TEACHERS[name]
    if name == "ben2":
        sys.modules.setdefault("cv2", types.ModuleType("cv2"))
        spec = importlib.util.spec_from_file_location("BEN2", Path(code) / "BEN2.py")
        ben2 = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(ben2)
        from huggingface_hub import hf_hub_download
        from safetensors.torch import load_file
        net = ben2.BEN_Base()
        net.load_state_dict(load_file(hf_hub_download(repo, "model.safetensors")), strict=True)
    else:
        from transformers import AutoModelForImageSegmentation
        net = AutoModelForImageSegmentation.from_pretrained(repo, trust_remote_code=True)
    net = net.to(device()).eval()
    return (net if name == "ben2" else net.half()), side    # BEN2 mixes its own float32 tensors in: run it in float32


def alpha_of(name, net, side, photo):
    """The teacher sees the photo squashed to side x side; its soft mask is scaled back."""
    import torch
    mean, std = torch.tensor([0.485, 0.456, 0.406]).view(3, 1, 1), torch.tensor([0.229, 0.224, 0.225]).view(3, 1, 1)
    resample = Image.LANCZOS if name == "ben2" else Image.BILINEAR       # as each model's own loader does
    x = (torch.from_numpy(np.array(photo.resize((side, side), resample))).permute(2, 0, 1).float() / 255 - mean) / std
    with torch.no_grad():
        out = net(x[None].to(device(), dtype=next(net.parameters()).dtype))
        if name == "ben2":                                   # already a sigmoid; its own post-processing stretches it to 0..1
            prob = out.float().cpu()[0, 0]
            prob = (prob - prob.min()) / (prob.max() - prob.min() + 1e-6)
        else:
            prob = out[-1].sigmoid().float().cpu()[0, 0]
    return Image.fromarray((prob.numpy() * 255).astype(np.uint8)).resize(photo.size, Image.BILINEAR)


def run(name, out, code):
    (out / name).mkdir(parents=True, exist_ok=True)
    net, side = load(name, code)
    made, started = 0, time.time()
    for g in gold_entries():
        file = out / name / f"{g['id']}.png"
        if file.exists():
            continue
        alpha_of(name, net, side, Image.open(GOLD / g["photo"]).convert("RGB")).save(file, optimize=True)
        made += 1
        if made % 25 == 0:
            print(f"{name}: {made} photos, {(time.time() - started) / made:.1f} s each", flush=True)
    print(f"{name}: {made} made in {time.time() - started:.0f} s", flush=True)


def cleaned(out, name, g):
    """A teacher's mask as a real photo gets it: the default clean-up, no fixes; the entry's
    ignored regions (a hand, a mug) are cut out as gold's are."""
    alpha = np.array(Image.open(out / name / f"{g['id']}.png").convert("L"))
    return make_masks.apply_fixes(alpha >= 128, {"id": g["id"], "ignore": g.get("ignore", [])})


def at_training_size(m, side=512):
    """A mask as the reader trains on it: the longer side at 512 px (check-real.py's letterbox), so
    a teacher's sharper edge counts only where it survives that size."""
    h, w = m.shape
    s = side / max(h, w)
    return np.array(Image.fromarray((m * 255).astype(np.uint8)).resize((round(w * s), round(h * s)), Image.BILINEAR)) > 127


def iou(a, b):
    union = (a | b).sum()
    return float((a & b).sum() / union) if union else 1.0


def score(out):
    names = [n for n in TEACHERS if (out / n).is_dir()]
    rows = []
    for g in gold_entries():
        if not all((out / n / f"{g['id']}.png").exists() for n in names):
            continue
        gold = np.array(Image.open(GOLD / "masks" / f"{g['id']}.png").convert("L")) > 127
        masks = {n: cleaned(out, n, g) for n in names}
        row = {"id": g["id"], "fixes": g.get("fixes", []), "gold": {n: round(iou(m, gold), 4) for n, m in masks.items()},
               "gold512": {n: round(iou(at_training_size(m), at_training_size(gold)), 4) for n, m in masks.items()}}
        row["pairs"] = {f"{a}-{b}": round(iou(masks[a], masks[b]), 4) for i, a in enumerate(names) for b in names[i + 1:]}
        rows.append(row)
    summary = {}
    for group, keep in (("fixed", lambda r: r["fixes"]), ("unfixed", lambda r: not r["fixes"]), ("all", lambda r: True)):
        sel = [r for r in rows if keep(r)]
        summary[group] = {"photos": len(sel), **{n: {"meanIoU": round(float(np.mean([r["gold"][n] for r in sel])), 4),
                                                       "meanIoU512": round(float(np.mean([r["gold512"][n] for r in sel])), 4),
                                                       "under95": sum(r["gold"][n] < 0.95 for r in sel)} for n in names}}
    summary["pairs"] = {p: {"meanIoU": round(float(np.mean([r["pairs"][p] for r in rows])), 4), "under97": sum(r["pairs"][p] < 0.97 for r in rows)}
                        for p in (rows[0]["pairs"] if rows else {})}
    (HERE / "results.json").write_text(json.dumps({"teachers": {n: {"repo": TEACHERS[n][0], "side": TEACHERS[n][1]} for n in names},
                                                   "summary": summary, "photos": rows}, indent=1) + "\n")
    print(json.dumps(summary, indent=1))


def sheet(out, count):
    """One row per photo: the crop round where the teachers differ most, once per teacher with its
    outline (and gold's, thin, in white); the photos in order of how much the teachers differ."""
    from PIL import ImageDraw
    from scipy import ndimage
    results = json.loads((HERE / "results.json").read_text())
    names = list(results["teachers"])
    rows = sorted(results["photos"], key=lambda r: min(r["pairs"].values()))[:count]
    entries = {g["id"]: g for g in gold_entries()}
    T, colours = 300, {"lite": (255, 60, 60), "hr": (40, 200, 255), "ben2": (255, 200, 0)}
    for page in range(0, len(rows), 8):
        part = rows[page:page + 8]
        canvas = Image.new("RGB", (T * (len(names) + 1), (T + 16) * len(part)), "white")
        draw = ImageDraw.Draw(canvas)
        for k, r in enumerate(part):
            g = entries[r["id"]]
            photo = Image.open(GOLD / g["photo"]).convert("RGB")
            gold = np.array(Image.open(GOLD / "masks" / f"{g['id']}.png").convert("L")) > 127
            masks = {n: cleaned(out, n, g) for n in names}
            differ = np.zeros_like(gold)
            for i, a in enumerate(names):
                for b in names[i + 1:]:
                    differ |= masks[a] ^ masks[b]
            lab, n = ndimage.label(differ)
            if n:                                            # the largest place they differ, padded
                big = np.argmax(np.bincount(lab.ravel())[1:]) + 1
                ys, xs = np.nonzero(lab == big)
                cx, cy, half = (xs.min() + xs.max()) // 2, (ys.min() + ys.max()) // 2, max(np.ptp(xs), np.ptp(ys), 60) * 0.7
            else:
                cx, cy, half = photo.width // 2, photo.height // 2, max(photo.size) / 2
            box = (int(cx - half), int(cy - half), int(cx + half), int(cy + half))
            line = max(1, int(2 * half / T))
            for j, name in enumerate(["photo"] + names):
                a = np.array(photo).copy()
                if name != "photo":
                    m = masks[name]
                    a[m & ~ndimage.binary_erosion(m, iterations=line)] = colours[name]
                    a[gold & ~ndimage.binary_erosion(gold, iterations=1)] = (255, 255, 255)
                crop = Image.fromarray(a).crop(box).resize((T, T), Image.LANCZOS)
                canvas.paste(crop, (j * T, k * (T + 16)))
                label = r["id"][:30] if name == "photo" else f"{name} {r['gold'][name]:.3f}"
                draw.text((j * T + 3, k * (T + 16) + T + 2), label, fill="black")
        canvas.save(out / f"sheet-{page // 8 + 1}.jpg", quality=88)
    print(f"{len(rows)} photos on {(len(rows) + 7) // 8} sheets in {out}")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("what", choices=["run", "score", "sheet"])
    ap.add_argument("--count", type=int, default=24)
    ap.add_argument("teacher", nargs="?", choices=list(TEACHERS))
    ap.add_argument("--out", default=str(OUT))
    ap.add_argument("--code", default=os.environ.get("BEN2_CODE", ""), help="the folder holding BEN2.py")
    a = ap.parse_args()
    if a.what == "run":
        run(a.teacher, Path(a.out), a.code)
    elif a.what == "score":
        score(Path(a.out))
    else:
        sheet(Path(a.out), a.count)


if __name__ == "__main__":
    sys.exit(main())
