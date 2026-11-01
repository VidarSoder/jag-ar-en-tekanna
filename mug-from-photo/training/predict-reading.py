"""A reading model's (train-reading.py) reading of every gold photo, for the harness: the
camera tilt, the base and rim centres (as fractions of the upright photo), the profile and
the handle, from the photo and a cut-out of it.

    mug-from-photo/training/.venv/bin/python mug-from-photo/training/predict-reading.py <run name> [--set ycb] [--cutout-dir <dir>]
    node mug-from-photo/eval/run-gold.mjs --reading mug-from-photo/eval/out/reading-<run name>-<cut-out>.json

The cut-out is the gold mask unless --cutout-dir names one made elsewhere (predict-gold.py,
one <id>.png per mug at the photo's size). Runs on the CPU, so it can go beside a training.
"""

import argparse
import importlib.util
import json
import time
from pathlib import Path

import numpy as np
import torch
from PIL import Image, ImageOps

HERE = Path(__file__).resolve().parent
EVAL = HERE.parent / "eval"
spec = importlib.util.spec_from_file_location("eval_reading", HERE / "eval-reading.py")
ev = importlib.util.module_from_spec(spec)
spec.loader.exec_module(ev)
tr = ev.tr


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("run")
    ap.add_argument("--set", default="main")
    ap.add_argument("--cutout-dir")
    args = ap.parse_args()
    gold_dir = EVAL / "gold" if args.set == "main" else EVAL / "gold3d" / args.set
    run = HERE / "runs" / args.run
    metrics = run / "metrics.json"
    size = json.loads(metrics.read_text())["args"].get("input", 224) if metrics.exists() else 224
    state = torch.load(run / "model.pt", map_location="cpu")
    tr.N_OUT = state["head.3.weight"].shape[0]
    net = tr.ReadingNet(pretrained=False, backbone=json.loads(metrics.read_text())["args"].get("backbone", "mnv3s") if metrics.exists() else "mnv3s")
    net.load_state_dict(state)
    net.eval()
    S = tr.SLICES
    out = {}
    for g in json.loads((gold_dir / "gold.json").read_text())["mugs"]:
        photo = ImageOps.exif_transpose(Image.open(gold_dir / g["photo"])).convert("RGB")
        mask_path = Path(args.cutout_dir) / f"{g['id']}.png" if args.cutout_dir else gold_dir / g.get("mask", f"masks/{g['id']}.png")
        mask = Image.open(mask_path).convert("L").resize(photo.size, Image.NEAREST)
        fill = tuple(int(v) for v in np.array(photo).reshape(-1, 3).mean(0))
        t0 = time.perf_counter()
        x = torch.from_numpy(np.array(ev.square(photo, size, fill))).permute(2, 0, 1).float() / 255
        m = torch.from_numpy(np.array(ev.square(mask, size, 0)) > 127).float()[None]
        with torch.no_grad():
            o = net(torch.cat([x, m])[None])[0].numpy().astype(float)
        ms = (time.perf_counter() - t0) * 1000
        # Points come as fractions of the padded square; back to fractions of the photo.
        w, h = photo.size
        s = max(w, h)
        unpad = lambda p: [(p[0] * s - (s - w) // 2) / w, (p[1] * s - (s - h) // 2) / h]  # noqa: E731
        pts = o[S["points"]]
        side = None
        if tr.N_OUT > tr.N_TARGET:
            side = ["none", "left", "right", "front"][int(np.argmax(o[S["side"]]))]
        out[g["id"]] = {"tilt": o[0], "base": unpad(pts[0:2]), "rim": unpad(pts[2:4]), "profile": o[S["profile"]].tolist(),
                        "wall": o[S["wall"]][0], "handle": o[S["has"]][0], "dir": o[S["dir"]].tolist(),
                        "path": o[S["path"]].reshape(-1, 2).tolist(), "thickness": o[S["size"]][0], "width": o[S["size"]][1],
                        "side": side, "ms": round(ms, 1)}
    name = f"reading-{args.run}-{Path(args.cutout_dir).name if args.cutout_dir else 'gold-cutout'}{'' if args.set == 'main' else '@' + args.set}"
    dest = EVAL / "out" / f"{name}.json"
    dest.parent.mkdir(exist_ok=True)
    dest.write_text(json.dumps({"run": args.run, "set": args.set, "cutout": args.cutout_dir or "gold", "input": size, "mugs": out}, indent=1))
    print(len(out), "readings ->", dest)


if __name__ == "__main__":
    main()
