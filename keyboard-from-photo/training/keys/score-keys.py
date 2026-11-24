"""Pass 2 end to end on a set's held-out photos (seed % 20 == 0): each board straightened through corners
moved as the first pass moves them, its keys found, cut and read. How the keys are found is the question:

    true      each crop where its cap top lies under the true corners (the reader's ceiling)
    corners   each crop where the misplaced corners put it (no aligner)
    ideal     the layout fitted to the true cap centres, jittered, 5 % dropped, a few false (the fit's ceiling)
    <run>     the layout fitted to the marks an aligner run finds (training/runs/<run>/model.pt)

    python keyboard-from-photo/training/keys/score-keys.py --keys <set folder> --reader k1 --find a1 corners [--photos 150]

Prints, per way: how far each key's centre lies from its cap top's (key pitches; not for true and corners)
and the share of complete keys whose main and shift legends k1 reads right.
"""

import argparse
import importlib.util
import json
import time
from pathlib import Path

import numpy as np
import torch
from PIL import Image

from aligner import PITCH_MM, AlignNet, _apply, cap_boxes, fit, peaks, snap
from keycrops import SEEN, cut, legend_of, straighten
from keynet import VOCAB, KeyNet

HERE = Path(__file__).resolve().parent
RUNS = HERE.parent / "runs"
spec = importlib.util.spec_from_file_location("train_aligner", HERE / "train-aligner.py")
train_aligner = importlib.util.module_from_spec(spec)
spec.loader.exec_module(train_aligner)


def ideal_marks(centres, pitch, rect, rng):
    marks = np.array([c for c in centres.values() if rng.random() > 0.05]) + rng.normal(0, 0.05 * pitch, (1, 2))
    return np.concatenate([marks, rng.uniform(rect[0], rect[2], (max(1, len(marks) // 30), 2))])


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--keys", required=True, help="the pass-2 set: photos/, boards/, scenes.jsonl")
    ap.add_argument("--reader", default="k1")
    ap.add_argument("--find", nargs="+", default=["true", "corners", "ideal"])
    ap.add_argument("--photos", type=int, default=150)
    ap.add_argument("--wide", type=float, default=0.1, help="share of photos with 3x the corner error")
    ap.add_argument("--device", default="auto")
    ap.add_argument("--only", help="count only keys whose main legend is one of these (comma-separated, e.g. the media icons), and list what was read on them")
    a = ap.parse_args()
    device = a.device if a.device != "auto" else ("cuda" if torch.cuda.is_available() else "mps" if torch.backends.mps.is_available() else "cpu")
    folder = Path(a.keys)
    rows = []
    with open(folder / "scenes.jsonl") as f:                    # the held-out rows are spread through a big file
        for line in f:
            row = json.loads(line)
            if not row["seed"] % train_aligner.HELD_OUT and row.get("corners") and row.get("keys") and (folder / "photos" / f"{row['id']}.jpg").exists():
                rows.append(row)
                if len(rows) >= a.photos:
                    break
    reader_args = json.loads((RUNS / a.reader / "metrics.json").read_text())["args"]
    reader = KeyNet(reader_args.get("backbone", "repvit_m0_9"), pretrained=False)
    reader.load(torch.load(RUNS / a.reader / "model.pt", map_location="cpu"))
    reader.to(device).eval()
    finders = {}
    for way in a.find:
        if way not in ("true", "corners", "ideal"):
            net = AlignNet(pretrained=False)
            net.load_state_dict(torch.load(RUNS / way / "model.pt", map_location="cpu"))
            finders[way] = net.to(device).eval()
    legends = VOCAB["legend"]
    only = set(a.only.split(",")) if a.only else None
    report = {}
    for way in a.find:
        errs, right, count, lost, started = [], {"main": 0, "shift": 0}, {"main": 0, "shift": 0}, 0, time.time()
        reads = {}                                              # --only: what was read on those keys
        for i, row in enumerate(rows):
            rng = np.random.default_rng([i])                    # every way sees the same misplaced corners
            board = json.loads((folder / "boards" / f"{row['seed']}.json").read_text())
            photo = Image.open(folder / "photos" / f"{row['id']}.jpg").convert("RGB")
            canvas, centres, rect, px_per_mm, hu = train_aligner.board_view(photo, row, board, rng, 1.0, a.wide)
            pitch = PITCH_MM * px_per_mm
            keys = [k for k in board["keys"] if k["index"] in centres]
            u = [[k["u"][0] + k["u"][2] / 2, k["u"][1] + k["u"][3] / 2] for k in keys]
            w, h = photo.size
            if way in ("true", "corners"):
                h_box = straighten.homography(np.asarray(row["corners"], float) * [w, h], rect)
                tops = {k["i"]: straighten.apply(h_box, np.asarray(k["top"], float) * [w, h]) for k in row["keys"] if k["seen"] >= SEEN}
                boxes = [(k["index"], (*tops[k["index"]].min(0), *tops[k["index"]].max(0))) for k in keys]
                back = np.linalg.inv(h_box if way == "true" else hu)
            else:
                if way == "ideal":
                    marks = ideal_marks(centres, pitch, rect, rng)
                else:
                    x = torch.from_numpy(np.asarray(canvas, np.float32) / 255).permute(2, 0, 1)[None].to(device)
                    with torch.no_grad():
                        marks, _ = peaks(torch.sigmoid(finders[way](x))[0, 0].float().cpu())
                g, _ = fit(marks, u, px_per_mm)
                if g is None:                                   # no fit: its keys count as read wrong
                    lost += 1
                    for which in count:
                        count[which] += sum(k["state"] == "complete" for k in keys)
                    continue
                offsets = snap(g, u, marks, px_per_mm)
                errs += (np.linalg.norm(_apply(g, u) + offsets - np.array([centres[k["index"]] for k in keys]), axis=1) / pitch).tolist()
                boxes = list(zip([k["index"] for k in keys], cap_boxes(g, [k["u"] for k in keys], offsets)))
                back = np.linalg.inv(hu)
            crops = cut(photo, back, boxes)
            x = torch.from_numpy(np.stack([np.asarray(c, np.float32) for _, c in crops]) / 255).permute(0, 3, 1, 2).to(device)
            with torch.no_grad():
                out = reader(x)["legends"]
            for which in ("main", "shift"):
                for (k, _), q in zip(crops, out[which].argmax(-1).tolist()):
                    key = board["keys"][k]
                    if key["state"] != "complete":
                        continue
                    if only is not None and legend_of(key, "main") not in only:
                        continue
                    want = legend_of(key, which)
                    if only is not None and which == "main":
                        reads[legends[q]] = reads.get(legends[q], 0) + 1
                    count[which] += 1
                    right[which] += legends[q] == (want if want in legends else "?")
        e = np.array(errs)
        report[way] = {"photos": len(rows), "noFit": lost, **({"keyErr": round(float(np.median(e)), 4), "within25": round(float((e < 0.25).mean()), 4),
                       "within50": round(float((e < 0.5).mean()), 4)} if len(e) else {}),
                       **{which: round(right[which] / max(1, count[which]), 4) for which in right}, "seconds": round(time.time() - started)}
        if only is not None:
            report[way]["reads"] = dict(sorted(reads.items(), key=lambda kv: -kv[1])[:15])
        print(way, json.dumps(report[way], ensure_ascii=False), flush=True)


if __name__ == "__main__":
    main()
