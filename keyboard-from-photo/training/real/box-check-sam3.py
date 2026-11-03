"""Is each key's box on its key? SAM 3 (mlx-community/sam3-8bit through mlx_vlm, offline; SAM License, as the mug part's
mask teacher) asked for "keycap" outlines every keycap in the photo; a box is on its key when nearly all of it lies inside
one keycap's outline (`inside`). SigLIP could not part good boxes from boxes moved half a key (box-check.py: AUC 0.84);
SAM 3 sees the keys' own edges.

    # test: confirmed boxes (a mark on the key, layout and reader agreeing) against the same boxes moved half a key
    python box-check-sam3.py test --judged <judged.jsonl> --photos <photos dir> --out <scores.jsonl> [--photos-n 40]
    # every key box in judged.jsonl (resumes)
    python box-check-sam3.py run --judged <judged.jsonl> --photos <photos dir> --out <scores-i.jsonl> --shard i/n   # n at once

Runs on the MacBook Pro: HF_HOME=~/julhus-run/hf ~/julhus-run/mlx-venv/bin/python (mlx_vlm). One SAM pass a photo
(about 5 s at 1008 px), every box of the photo scored from it. Writes per box: photo, key, moved (test), inside (the
share of the box inside its best keycap), cap (that keycap's index), shared (another box of the photo has the same cap).
"""

import argparse
import json
import random
import sys
import time
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw

RES = 1008                                                   # SAM 3's input side: keys need the pixels
KEYCAP = (0.8, 4.0)                                          # a keycap outline's area over the box's, for it to count
COMPARE = 800                                                # boxes and keycaps compared with the photo's longer side at this


def quad_mask(q, size):
    img = Image.new("L", size, 0)
    ImageDraw.Draw(img).polygon([(x * size[0], y * size[1]) for x, y in q], fill=255)
    return np.asarray(img) > 127


def moves(q):
    """The box moved half a key along its own rows and columns: a box that missed its key."""
    q = np.array(q, float)
    across, down = q[1] - q[0], q[3] - q[0]
    return {"left": q - across / 2, "right": q + across / 2, "up": q - down / 2, "down": q + down / 2}


def confirmed(k):
    lm = (k.get("legends") or {}).get("main") or {}
    return k.get("onMark") and lm.get("status") == "confirmed"


def keycaps(predictor, photo, size):
    """SAM 3's keycap outlines, at `size` (the comparison's resolution, not the photo's: a box's share inside a
    keycap barely moves, and the work drops with the square of the scale)."""
    from mlx_vlm.models.sam3.generate import predict_multi
    r = predict_multi(predictor, photo, ["keycap"])
    caps = []
    for i in range(len(r.scores)):
        m = np.asarray(r.masks[i]).astype(bool)
        if m.shape != (size[1], size[0]):
            m = np.asarray(Image.fromarray(m.astype(np.uint8) * 255).resize(size, Image.NEAREST)) > 127
        caps.append(m)
    return caps


def score(boxes, caps, size):
    """Per box (key, moved, quad): the share inside its best keycap and that keycap."""
    out = []
    areas = [int(c.sum()) for c in caps]
    for key, moved, q in boxes:
        b = quad_mask(q, size)
        n = max(1, b.sum())
        # only keycap-sized outlines count: the box is the flat cap top, the outline the whole key (top and sides); an
        # outline of a block of keys or the whole board would take in any box nearby (the first test: 63 % of boxes
        # moved half a key still lay inside one)
        inside = [float((b & c).sum() / n) if KEYCAP[0] <= a / n <= KEYCAP[1] else 0.0 for c, a in zip(caps, areas)]
        j = int(np.argmax(inside)) if inside else -1
        off = None
        if inside and inside[j] > 0:                          # how far the box's centre is from its keycap's, in box widths
            by, bx = np.nonzero(b); cy, cx = np.nonzero(caps[j])
            off = round(float(np.hypot(bx.mean() - cx.mean(), by.mean() - cy.mean()) / np.sqrt(n)), 3)
        out.append({"key": key, "moved": moved, "inside": round(inside[j], 4) if inside else 0.0, "cap": j,
                    "capToBox": round(areas[j] / n, 2) if inside else None, "offset": off})
    held = [o["cap"] for o in out if not o["moved"] and o["inside"] >= 0.8]
    for o in out:
        o["shared"] = not o["moved"] and o["inside"] >= 0.8 and held.count(o["cap"]) > 1
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("mode", choices=["test", "run"])
    ap.add_argument("--judged", type=Path, required=True)
    ap.add_argument("--photos", type=Path, required=True)
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--photos-n", type=int, default=40, help="test: how many photos")
    ap.add_argument("--shard", default="0/1", help="i/n: this process takes every n-th photo from the i-th (several at once)")
    a = ap.parse_args()
    from mlx_vlm.models.sam3.generate import _load_predictor
    predictor = _load_predictor("mlx-community/sam3-8bit", 0.3, RES)
    rows = [json.loads(line) for line in a.judged.open()]
    rows = [r for r in rows if r.get("keys") and any(k.get("top") for k in r["keys"])]
    if a.mode == "test":
        rows = random.Random(7).sample([r for r in rows if sum(1 for k in r["keys"] if k.get("top") and confirmed(k)) >= 20], a.photos_n)
    done = {json.loads(line)["photo"] for line in a.out.open()} if a.out.exists() and a.mode == "run" else set()
    i, n_shards = (int(v) for v in a.shard.split("/"))
    rows = rows[i::n_shards]
    started = time.time()
    with a.out.open("a") as f:
        for n, r in enumerate(x for x in rows if x["id"] not in done):
            photo = Image.open(a.photos / f"{r['id']}.jpg").convert("RGB")
            s = min(1.0, COMPARE / max(photo.size))
            size = (max(1, round(photo.width * s)), max(1, round(photo.height * s)))
            if a.mode == "test":
                boxes = [(k["i"], "", k["top"]) for k in r["keys"] if k.get("top") and confirmed(k)]
                boxes += [(k["i"], m, mq) for k in r["keys"] if k.get("top") and confirmed(k) for m, mq in moves(k["top"]).items()]
            else:
                boxes = [(k["i"], "", k["top"]) for k in r["keys"] if k.get("top")]
            for o in score(boxes, keycaps(predictor, photo, size), size):
                f.write(json.dumps({"photo": r["id"], **{k: v for k, v in o.items() if k != "moved" or v}}) + "\n")
            f.flush()
            if n % 10 == 0:
                print(f"{n + 1} photos, {(time.time() - started) / (n + 1):.1f} s each", flush=True)
    if a.mode == "test":
        res = [json.loads(line) for line in a.out.open()]
        on = np.array([x["inside"] for x in res if not x.get("moved")]); off = np.array([x["inside"] for x in res if x.get("moved")])
        print(f"on the key: {len(on)}, median {np.median(on):.3f}; moved half a key: {len(off)}, median {np.median(off):.3f}")
        for th in (0.6, 0.7, 0.8, 0.85, 0.9):
            print(f"  inside >= {th}: keeps {np.mean(on >= th):.1%} of boxes on keys, lets {np.mean(off >= th):.1%} of moved ones through")
        big = lambda x: x if x is not None else 9.9
        for th, oth in ((0.8, 0.15), (0.8, 0.2), (0.85, 0.15), (0.85, 0.2), (0.7, 0.15)):
            k_on = np.mean([x["inside"] >= th and big(x.get("offset")) <= oth for x in res if not x.get("moved")])
            k_off = np.mean([x["inside"] >= th and big(x.get("offset")) <= oth for x in res if x.get("moved")])
            print(f"  inside >= {th} and centred within {oth}: keeps {k_on:.1%} of boxes on keys, lets {k_off:.2%} of moved ones through")


if __name__ == "__main__":
    sys.exit(main())
