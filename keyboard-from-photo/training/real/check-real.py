"""Which real photos (fetch-real.py, mask-real.py) are clean enough to train the reader's mask on, and
the training set made from them.

Per photo, from its mask and the teacher's soft alpha:
- share: how much of the photo the keyboard covers (too little: a keyboard far off or a detail;
  nearly all: a close-up whose outline is not in the photo);
- pieces: the teacher's pieces larger than 1 % of the photo, and how much the largest holds;
- solidity: the mask's area over its convex hull's (a keyboard is a solid block, about 0.85 and up);
- edges: how much of the mask's outline lies on the photo's border (cut off by the frame);
- unsure: the share of the mask's pixels the teacher put between 0.25 and 0.75;
- agree: with --second <teacher> (the owner's rule: two independent judges), the IoU of the
  teacher's mask and a second teacher's (mask-second.py), good from --agree (0.95 for BEN2; the big
  teacher t1-large-dinov3 since 2026-11-02, its threshold measured on the gold photos), and with --trim the
  mask trained on is cut to the second's (cables and plugs at the case off); and our own reader (--reader, a run that
  beats r3 on gold) must see roughly the same thing (IoU from 0.5, "reader"): the teachers outline
  the most prominent object, so a whole computer, a monitor or a toy on the keys can satisfy both of
  them while the reader, which looks for a keyboard, does not agree (when the second teacher is the reader run
  itself, t3 since 2026-11-10, its mask is the reader's view and the measure is the agreement). Without it, how well the teacher's mask
  matches our own reader's (training/runs/<--reader>, IoU, both letterboxed), a weaker judge;
- kind: with training/data/real/kind.jsonl (judge-kind.py), a photo the image-text judge does not
  see as one computer keyboard (a switch, a keycap, a piano, an underside, several boards) is bad,
  whatever its mask;
- gold: the photo is the same picture as a gold photo, public or private (a difference hash within 6 bits), whatever
  its name; gold is never trained on. Repeats within the set keep their first.
A photo is `good` when every measure is in range, `doubtful` when one is near the edge of it (for
review sheets), else `bad`, with the reasons; `unjudged` when a judge has not seen it yet (never
trained on).

Writes training/data/real/checks.jsonl (every photo and its measures, verdict and reasons) and
the training set: train/photos/<id>.jpg and train/masks/<id>.png, the good photos letterboxed to
512 x 512 (grey round the photo, nothing round the mask), and train/scenes.jsonl, rows the
trainer reads with `--extra keyboard-from-photo/training/data/real/train` (mask only: no corners,
no names).

    mug-from-photo/training/.venv/bin/python keyboard-from-photo/training/real/check-real.py [--second ben2] [--reader r3]
"""

import json
import os
import sys
import argparse
from pathlib import Path

import numpy as np
import torch
from PIL import Image
from scipy import ndimage
from scipy.spatial import ConvexHull

HERE = Path(__file__).resolve().parent
PART = HERE.parents[1]
sys.path.insert(0, str(PART / "training" / "reader"))
from model import load_run  # noqa: E402
import photo_lists  # noqa: E402  (this folder)

REAL = Path(os.environ["KB_REAL"]) if os.environ.get("KB_REAL") else PART / "training" / "data" / "real"   # KB_REAL: another folder of photos (real-photos-odd)
GOLD = PART / "eval" / "gold"
SIDE = 512
RANGES = {"share": (0.04, 0.92), "largest": (0.9, 1.01), "solidity": (0.8, 1.01), "edges": (0.0, 0.03), "unsure": (0.0, 0.06),
          "agree": (0.75, 1.01)}
NEAR = {"share": (0.025, 0.96), "largest": (0.8, 1.01), "solidity": (0.7, 1.01), "edges": (0.0, 0.08), "unsure": (0.0, 0.12),
        "agree": (0.6, 1.01)}
SECOND = {"agree": (0.95, 1.01)}, {"agree": (0.9, 1.01)}   # RANGES and NEAR for agree when a second teacher judges
KIND = 0.5                                                 # judge-kind.py's keyboard share a photo needs
READER = 0.5                                               # with --second: our reader's IoU with the teachers' mask, a coarse check


def dhash(photo, size=8):
    g = np.asarray(photo.convert("L").resize((size + 1, size), Image.BILINEAR), np.int16)
    return int("".join("1" if b else "0" for b in (g[:, 1:] > g[:, :-1]).ravel()), 2)


def measures(mask, alpha):
    h, w = mask.shape
    share = mask.mean()
    lab, n = ndimage.label(np.asarray(alpha) >= 128)
    sizes = np.bincount(lab.ravel())[1:] if n else np.array([0])
    big = sizes[sizes > 0.01 * h * w]
    largest = float(big.max() / big.sum()) if len(big) else 0.0
    ys, xs = np.nonzero(mask)
    solidity = 0.0
    if len(xs) > 20:
        pts = np.stack([xs, ys], 1)[:: max(1, len(xs) // 20000)]
        try:
            solidity = float(mask.sum() / ConvexHull(pts).volume)
        except Exception:                                     # noqa: BLE001 - a degenerate mask: not solid
            solidity = 0.0
    edge = mask & ~ndimage.binary_erosion(mask)
    border = np.zeros_like(mask)
    border[0, :] = border[-1, :] = border[:, 0] = border[:, -1] = True
    edges = float((edge & border).sum() / max(1, edge.sum()))
    a = np.asarray(alpha, np.float32) / 255
    unsure = float(((a > 0.25) & (a < 0.75)).sum() / max(1, mask.sum()))
    return {"share": round(float(share), 4), "largest": round(largest, 4), "solidity": round(min(solidity, 1.0), 4),
            "edges": round(edges, 4), "unsure": round(unsure, 4)}


def verdict(m):
    out = [k for k, (lo, hi) in RANGES.items() if not lo <= m[k] <= hi]
    if not out:
        return "good", []
    far = [k for k in out if not NEAR[k][0] <= m[k] <= NEAR[k][1]]
    return ("bad" if far or len(out) > 1 else "doubtful"), out


def agreement(net, photo, mask):
    """IoU of the teacher's mask and the reader's, both letterboxed to the reader's input."""
    x = torch.from_numpy(np.asarray(letterbox(photo, (128, 128, 128), net.input), np.float32) / 255).permute(2, 0, 1)[None]
    with torch.no_grad():
        mine = net(x)["mask"][0, 0].numpy() > 0
    theirs = np.asarray(letterbox(Image.fromarray((mask * 255).astype(np.uint8)), 0, net.input)) > 127
    return round(float((mine & theirs).sum() / max(1, (mine | theirs).sum())), 4)


def letterbox(im, fill, side=SIDE):
    w, h = im.size
    s = side / max(w, h)
    out = Image.new(im.mode, (side, side), fill)
    out.paste(im.resize((round(w * s), round(h * s)), Image.BILINEAR if im.mode == "RGB" else Image.NEAREST),
              ((side - round(w * s)) // 2, (side - round(h * s)) // 2))
    return out


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--second")
    parser.add_argument("--agree", type=float, default=SECOND[0]["agree"][0],
                        help="the IoU the second teacher must reach with the first (good; near the edge from 0.05 under): "
                        "0.95 for BEN2, measured per teacher on the gold photos")
    parser.add_argument("--reader", default="r3")
    parser.add_argument("--labels", type=Path)
    parser.add_argument("--trim", type=float, default=0.0,
                        help="with --second: the mask trained on is the first teacher's cut to the second's grown by this share of "
                        "the photo's longer side (what the second does not see as keyboard, a cable or a plug at the case, is cut "
                        "off; lite's sharper edge kept); the checks are made on the first teacher's mask as it is")
    parser.add_argument("--write-private-hashes", type=Path, help="write the private gold photos' hashes (JSON) here and stop: "
                        "made where the photos are, so the check can run on a machine that never gets them")
    parser.add_argument("--private-hashes", type=Path, help="the private gold photos' hashes from --write-private-hashes, "
                        "used in place of the photos")
    args, _ = parser.parse_known_args()
    second = args.second
    if second:
        RANGES.update({"agree": (args.agree, 1.01)})
        NEAR.update({"agree": (args.agree - 0.05, 1.01)})
    gold = json.loads((GOLD / "gold.json").read_text())
    if args.private_hashes:
        made = json.loads(args.private_hashes.read_text())
        if sorted(made) != sorted(e["id"] for e in gold.get("private", [])):
            sys.exit(f"{args.private_hashes} does not hash every private gold entry: make it again with --write-private-hashes")
        private_hashes = list(made.values())
    else:
        private = [e for e in gold.get("private", []) if (GOLD / e["photo"]).exists()]   # on the owner's Air only (eval/gold/private)
        if len(private) < len(gold.get("private", [])):
            sys.exit(f"only {len(private)} of {len(gold['private'])} private gold photos found (eval/gold/private): "
                     "without them a private reference could reach training")
        private_hashes = [dhash(Image.open(GOLD / e["photo"])) for e in private]
        if args.write_private_hashes:
            args.write_private_hashes.write_text(json.dumps({e["id"]: h for e, h in zip(private, private_hashes)}) + "\n")
            print(f"{len(private_hashes)} private hashes written to {args.write_private_hashes}")
            return
    gold_hashes = [dhash(Image.open(GOLD / e["photo"])) for e in gold["keyboards"] + gold["wide"]] + private_hashes
    reader = args.reader
    # The reader run as the second teacher too (t3, 2026-11-10): its own mask (masks-<second>, mask-second.py) is what the
    # reader sees, so the reader measure is that agreement, not the run read again here (on the CPU: hours for a big run).
    same = bool(second) and reader == second
    net = None if same else load_run(PART / "training" / "runs" / reader)
    kinds = {}
    if (REAL / "kind.jsonl").exists():
        kinds = {r["id"]: r for r in map(json.loads, (REAL / "kind.jsonl").open())}
    seen, rows = {}, []
    for d in ("photos", "masks"):
        (REAL / "train" / d).mkdir(parents=True, exist_ok=True)
    # only photos still on the owner's list: one taken off it is left out, whatever was fetched
    listed = {r["id"] for r in photo_lists.rows()}
    catalog_labels = {}
    if args.labels:
        catalog_labels = {r["id"]: r["labels"] for r in map(json.loads, args.labels.open())}
    fetched = [json.loads(line) for line in (REAL / "fetched.jsonl").open()]
    # the labels are keyed by the list's id (catalog:<id>), the training rows by the photo's file
    catalog_labels = {Path(r["file"]).stem: catalog_labels[r["id"]] for r in fetched if r.get("file") and r["id"] in catalog_labels}
    keep = {Path(r["file"]).stem for r in fetched if r["id"] in listed and r.get("file")}
    names = sorted(p.stem for p in (REAL / "masks").glob("*.png") if p.stem in keep)
    for k, name in enumerate(names):
        photo = Image.open(REAL / "photos" / f"{name}.jpg").convert("RGB")
        mask = np.asarray(Image.open(REAL / "masks" / f"{name}.png").convert("L")) > 127
        alpha = Image.open(REAL / "teacher" / f"{name}.png").convert("L")
        other = REAL / f"masks-{second}" / f"{name}.png" if second else None
        if (other and not other.exists()) or (kinds and name not in kinds):
            rows.append({"id": name, "verdict": "unjudged", "why": ["no second mask" if other and not other.exists() else "no kind"]})
            continue
        trained = mask
        if other:
            theirs = np.asarray(Image.open(other).convert("L")) > 127
            agree = round(float((mask & theirs).sum() / max(1, (mask | theirs).sum())), 4)
            if args.trim > 0:
                grown = ndimage.binary_dilation(theirs, structure=np.ones((3, 3), bool), iterations=max(1, round(args.trim * max(mask.shape))))
                trained = mask & grown
        else:
            agree = agreement(net, photo, mask)
        m = {**measures(mask, alpha), "agree": agree}
        v, why = verdict(m)
        if other:
            m["reader"] = agree if same else agreement(net, photo, mask)
            if m["reader"] < READER:
                v, why = "bad", why + ["reader"]
        if kinds:
            m["keyboard"] = kinds[name]["keyboard"]
            if m["keyboard"] < KIND:
                v, why = "bad", why + [f"kind:{kinds[name]['kind']}"]
        h = dhash(photo)
        if min(bin(h ^ g).count("1") for g in gold_hashes) <= 6:
            v, why = "gold", ["the same picture as a gold photo"]
        elif any(bin(h ^ s).count("1") <= 4 for s in seen.get(h >> 56, [])):
            v, why = "repeat", ["the same picture as one before it"]
        seen.setdefault(h >> 56, []).append(h)
        rows.append({"id": name, **m, "verdict": v, "why": why})
        if v == "good":
            letterbox(photo, (128, 128, 128)).save(REAL / "train" / "photos" / f"{name}.jpg", quality=90)
            letterbox(Image.fromarray((trained * 255).astype(np.uint8)), 0).save(REAL / "train" / "masks" / f"{name}.png", optimize=True)
        if (k + 1) % 500 == 0:
            print(k + 1, "checked", flush=True)
    (REAL / "checks.jsonl").write_text("".join(json.dumps(r) + "\n" for r in rows))
    good = [r for r in rows if r["verdict"] == "good"]
    (REAL / "train" / "scenes.jsonl").write_text("".join(json.dumps({"id": r["id"], "seed": int(r["id"].rsplit("-", 1)[1], 16), "labels": catalog_labels.get(r["id"], {}),
                                                                       "area": r["share"], "corners": None}) + "\n" for r in good))
    counts = {v: sum(1 for r in rows if r["verdict"] == v) for v in ("good", "doubtful", "bad", "gold", "repeat", "unjudged")}
    print(json.dumps(counts), f"of {len(rows)}; training set: {len(good)} in {REAL / 'train'}")


if __name__ == "__main__":
    sys.exit(main())
