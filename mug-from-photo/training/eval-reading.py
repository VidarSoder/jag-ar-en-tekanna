"""Score a reading model (train-reading.py) on real photos with exact truth: the YCB rig
photos (eval/gold3d/ycb), whose camera tilt comes from the rig's calibration and whose
profile comes from the scanned mesh. The hand-written fit gets tilt within ±9° and the
profile within 9.3% there, and does not turn away the views from above; this says how the
model does on the same photos. -> runs/<name>/ycb.json A shared run (train-cutout.py --read: one
model for the cut-out and the reading) is scored the same way from the photo alone.

    mug-from-photo/training/.venv/bin/python mug-from-photo/training/eval-reading.py <run name>
"""

import importlib.util
import json
import math
import sys
from pathlib import Path

import numpy as np
import torch
from PIL import Image

HERE = Path(__file__).resolve().parent
YCB = HERE.parent / "eval" / "gold3d" / "ycb"
spec = importlib.util.spec_from_file_location("train_reading", HERE / "train-reading.py")
tr = importlib.util.module_from_spec(spec)
spec.loader.exec_module(tr)


def square(im, size, fill):
    """Pad to a square around the middle (like the synthetic photos), then scale."""
    w, h = im.size
    s = max(w, h)
    out = Image.new(im.mode, (s, s), fill)
    out.paste(im, ((s - w) // 2, (s - h) // 2))
    return out.resize((size, size), Image.BILINEAR if im.mode == "RGB" else Image.NEAREST)


def main():
    name = sys.argv[1]
    run = HERE / "runs" / name
    metrics = run / "metrics.json"  # missing when a run was stopped early; those predate --input
    size = json.loads(metrics.read_text())["args"].get("input", 224) if metrics.exists() else 224
    shared = metrics.exists() and json.loads(metrics.read_text())["args"].get("read")
    if shared:
        from model import load_run
        cutout = load_run(run).eval()
        net = lambda x: cutout.read(x[:, :3])  # noqa: E731
    else:
        state = torch.load(run / "model.pt", map_location="cpu")
        tr.N_OUT = state["head.3.weight"].shape[0]  # earlier runs had no side classes
        net = tr.ReadingNet(pretrained=False, backbone=json.loads(metrics.read_text())["args"].get("backbone", "mnv3s") if metrics.exists() else "mnv3s")
        net.load_state_dict(state)
        net.eval()
    rows = []
    for g in json.loads((YCB / "gold.json").read_text())["mugs"]:
        photo = Image.open(YCB / g["photo"]).convert("RGB")
        mask = Image.open(YCB / g["mask"]).convert("L")
        fill = tuple(int(v) for v in np.array(photo).reshape(-1, 3).mean(0))
        x = torch.from_numpy(np.array(square(photo, size, fill))).permute(2, 0, 1).float() / 255
        m = torch.from_numpy(np.array(square(mask, size, 0)) > 127).float()[None]
        with torch.no_grad():
            o = net(torch.cat([x, m])[None])[0].numpy()
        truth = g["truth"]
        tilt = math.degrees(o[0])
        profile = o[5:21]
        prof_err = float(np.mean(np.abs(profile - np.array(truth["profile"])) / np.array(truth["profile"])))
        rows.append({"id": g["id"], "expect": g["expect"], "tilt": round(tilt, 1), "truthTilt": truth["tilt_deg"], "tiltError": round(abs(tilt - truth["tilt_deg"]), 1),
                     "profileError": round(prof_err, 4)})
    side = [r for r in rows if r["expect"] == "read"]
    above = [r for r in rows if r["expect"] == "refuse"]
    summary = {"run": name, "sideViews": len(side), "tiltError": round(float(np.mean([r["tiltError"] for r in side])), 2),
               "profileError": round(float(np.mean([r["profileError"] for r in side])), 4),
               "fromAboveSeenAsAbove": sum(r["tilt"] > 50 for r in above), "fromAbove": len(above), "rows": rows}
    (run / "ycb.json").write_text(json.dumps(summary, indent=1))
    print(f"{name} on YCB: side views tilt ±{summary['tiltError']}°, profile {100 * summary['profileError']:.1f}% "
          f"(hand-written fit: ±9.2°, 9.3%); from above seen as above {summary['fromAboveSeenAsAbove']}/{summary['fromAbove']}")


if __name__ == "__main__":
    main()
