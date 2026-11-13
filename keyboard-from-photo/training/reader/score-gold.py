"""Score a reader run on the gold photos: the mask against the gold mask, and, for every photo with
answers (eval/gold/answers/, read by eye), each name it reads, the case top's corners and the
colours. Gold is only scored here, never trained on.

    mug-from-photo/training/.venv/bin/python keyboard-from-photo/training/reader/score-gold.py <run>
    # an existing gold-scores.json judged again against today's answers and corners and summed (no model run), e.g. after
    # an answer or tag change; entries since removed drop out; a changed mask needs the full run for its maskIoU
    mug-from-photo/training/.venv/bin/python keyboard-from-photo/training/reader/score-gold.py <run> --rows

Writes training/runs/<run>/gold-scores.json: the totals and every photo's reading beside its answer.
Laptops (gold tag "laptop") are scored apart, in "laptops": the app is for keyboards, a laptop's built-in one
is a side case (the owner, 2026-11-03), so "summary" leaves them out. Runs scored before then counted them.
"""

import json
import sys
from pathlib import Path

import numpy as np
import torch
from PIL import Image

from model import load_run
from vocab import COLOURS, SAME_PROFILE, VOCAB

HERE = Path(__file__).resolve().parent
PART = HERE.parents[1]
GOLD = PART / "eval" / "gold"


def scored(e, size):
    """Where the mask is scored: everywhere but the entry's ignore boxes (a hand, a wrist rest hiding
    the case: shares of width and height), which gold leaves out on both sides."""
    from PIL import ImageDraw
    w, h = size
    keep = Image.new("L", size, 255)
    for x0, y0, x1, y1 in e.get("ignore", []):
        ImageDraw.Draw(keep).rectangle([x0 * w, y0 * h, x1 * w, y1 * h], fill=0)
    return keep


def rgb(h):
    return np.array([int(h[i:i + 2], 16) / 255 for i in (1, 3, 5)])


def letterbox(im, fill, size):
    w, h = im.size
    s = size / max(w, h)
    nw, nh = round(w * s), round(h * s)
    out = Image.new(im.mode, (size, size), fill)
    ox, oy = (size - nw) // 2, (size - nh) // 2
    out.paste(im.resize((nw, nh), Image.BILINEAR if im.mode == "RGB" else Image.NEAREST), (ox, oy))
    return out, (nw, nh, ox, oy)


# Layouts that are the same keys under two names: a reading of either is right for both (the Model M 101 is
# qmk:fullsize_ansi_wkl key for key, with a wider gap under the F-row).
SAME_KEYS = {"catalog:ibm-model-m-101": "qmk:fullsize_ansi_wkl"}


def same(k, read, want):
    if k == "ref":
        return SAME_KEYS.get(read, read) == SAME_KEYS.get(want, want)
    if k == "profile":                                       # names a photo cannot tell apart (vocab.SAME_PROFILE)
        return SAME_PROFILE.get(read, read) == SAME_PROFILE.get(want, want)
    return read == want


def judge(read, want):
    return {k: same(k, read[k], want[k]) for k in VOCAB if want.get(k) is not None}


def summarise(rows, laptops):
    """The means over the photos' rows: (the summary without the laptops, the laptops')."""
    groups = {g: {"maskIoU": [], "cornerErr": [], "colourErr": [], **{k: [] for k in VOCAB}} for g in (False, True)}
    for row in rows:
        totals = groups[row["id"] in laptops]
        totals["maskIoU"].append(row["maskIoU"])
        for k, ok in row.get("right", {}).items():
            totals[k].append(ok)
        for k in ("cornerErr", "colourErr"):
            if k in row:
                totals[k].append(row[k])
    return tuple({k: {"mean": round(float(np.mean(v)), 4), "n": len(v)} for k, v in groups[g].items() if v} for g in (False, True))


def write(run, rows, laptops):
    summary, lap = summarise(rows, laptops)
    (HERE.parent / "runs" / run / "gold-scores.json").write_text(json.dumps({"run": run, "summary": summary, "laptops": lap, "photos": rows}, indent=1, ensure_ascii=False) + "\n")
    for k, v in summary.items():
        print(f"{k:10} {v['mean']:.3f}  (n {v['n']})" + (f"   laptops {lap[k]['mean']:.3f} (n {lap[k]['n']})" if k in lap else ""))


def main():
    run = sys.argv[1]
    gold = json.loads((GOLD / "gold.json").read_text())
    laptops = {e["id"] for e in gold["keyboards"] + gold["wide"] if "laptop" in e.get("tags", [])}
    if "--rows" in sys.argv:
        scored_ids = {e["id"] for e in gold["keyboards"] + gold["wide"]}
        rows = [r for r in json.loads((HERE.parent / "runs" / run / "gold-scores.json").read_text())["photos"]
                if r["id"] in scored_ids]                            # an entry since removed from gold drops out
        for row in rows:
            row["laptop"] = row["id"] in laptops
            answer_file = GOLD / "answers" / f"{row['id']}.json"
            if "read" in row and answer_file.exists():               # judged again against today's answers
                answer = json.loads(answer_file.read_text())
                row["answer"] = answer["reading"]
                row["right"] = judge(row["read"], row["answer"])
                if row.get("corners"):                               # against today's corners; maskIoU needs a model run
                    row["cornerErr"] = round(float(np.mean(np.linalg.norm(np.array(row["corners"]) - np.array(answer["corners"]), axis=1))), 4)
        return write(run, rows, laptops)
    net = load_run(HERE.parent / "runs" / run)
    size = net.input
    rows = []
    for e in gold["keyboards"] + gold["wide"]:
        mask_file = GOLD / "masks" / f"{e['id']}.png"
        if not mask_file.exists():
            continue
        photo, (nw, nh, ox, oy) = letterbox(Image.open(GOLD / e["photo"]).convert("RGB"), (128, 128, 128), size)
        mask, _ = letterbox(Image.open(mask_file).convert("L"), 0, size)
        keep, _ = letterbox(scored(e, Image.open(mask_file).size), 255, size)
        x = torch.from_numpy(np.asarray(photo, np.float32) / 255).permute(2, 0, 1)[None]
        with torch.no_grad():
            out = net(x)
        p, m, k = out["mask"][0, 0].numpy() > 0, np.asarray(mask) > 127, np.asarray(keep) > 127
        row = {"id": e["id"], "set": "keyboards" if e in gold["keyboards"] else "wide", "laptop": e["id"] in laptops, "maskIoU": round(float((p & m & k).sum() / max(1, ((p | m) & k).sum())), 4)}
        read = {k: VOCAB[k][int(v[0].argmax())] for k, v in out["names"].items()}
        corners = [[(float(cx) * size - ox) / nw, (float(cy) * size - oy) / nh] for cx, cy in out["corners"][0]]
        colours = {k: "#" + "".join(f"{round(float(c) * 255):02x}" for c in v) for k, v in zip(COLOURS, out["colours"][0])}
        row.update(read=read, corners=[[round(a, 4) for a in c] for c in corners], colours=colours)
        answer_file = GOLD / "answers" / f"{e['id']}.json"
        if answer_file.exists():
            answer = json.loads(answer_file.read_text())
            want = answer["reading"]
            row["answer"] = want
            row["right"] = judge(read, want)
            row["cornerErr"] = round(float(np.mean(np.linalg.norm(np.array(corners) - np.array(answer["corners"]), axis=1))), 4)
            errs = [np.abs(rgb(colours[k]) - rgb(want["colours"][k])).mean() for k in COLOURS if (want.get("colours") or {}).get(k)]
            row["colourErr"] = round(float(np.mean(errs)), 4)
        rows.append(row)
    write(run, rows, laptops)


if __name__ == "__main__":
    main()
