"""Is each key's box on its key? SigLIP so400m (google/siglip-so400m-patch14-384, Apache-2.0, offline, zero-shot; the
kind judge's model) compares the photo inside a key's box with descriptions of a whole key and of what a misplaced
box shows (a gap, parts of two keys, a key's edge and the case, bare case); a box's score is the share on the
whole-key side.

    # test: boxes the aligner confirmed (a mark on the key and the layout and reader agreeing) against the same boxes
    # moved half a key left, right, up or down; reports how well the score parts them, and the threshold to use
    python keyboard-from-photo/training/real/box-check.py test --judged <judged.jsonl> --photos <photos dir> --out <scores.jsonl> [--n 600]
    # every key box in judged.jsonl
    python keyboard-from-photo/training/real/box-check.py run --judged <judged.jsonl> --photos <photos dir> --out <scores.jsonl>

judged.jsonl is pseudo-labels.py's: per photo its keys, each with its cap top `top` (four corners, shares of the
photo: back-left, back-right, front-right, front-left). Writes one row per box: photo, key, moved (test), onKey.
"""

import argparse
import json
import random
import sys
import time
from pathlib import Path

import numpy as np
import torch
from PIL import Image

MODEL = "google/siglip-so400m-patch14-384"
ON = ["a close-up photo of one whole keyboard key", "a single keycap seen from above, filling the picture"]
OFF = ["the gap between two keyboard keys", "parts of two different keyboard keys", "the edge of a keyboard key and the plastic case",
       "the plastic case of a keyboard, no key"]
MARGIN = 0.12                                                # the crop: the box's bounds grown by this share of its size


def crop(photo, quad):
    """The photo inside the box (its bounds, grown by MARGIN); quad in photo pixels."""
    xs, ys = quad[:, 0], quad[:, 1]
    w, h = xs.max() - xs.min(), ys.max() - ys.min()
    box = (xs.min() - MARGIN * w, ys.min() - MARGIN * h, xs.max() + MARGIN * w, ys.max() + MARGIN * h)
    return photo.crop(tuple(int(round(v)) for v in box))


def moves(quad):
    """The box moved half a key along its own rows and columns: a box that missed its key."""
    across, down = quad[1] - quad[0], quad[3] - quad[0]
    return {"left": quad - across / 2, "right": quad + across / 2, "up": quad - down / 2, "down": quad + down / 2}


def confirmed(k):
    lm = (k.get("legends") or {}).get("main") or {}
    return k.get("onMark") and lm.get("status") == "confirmed"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("mode", choices=["test", "run"])
    ap.add_argument("--judged", type=Path, required=True)
    ap.add_argument("--photos", type=Path, required=True)
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--n", type=int, default=600, help="test: how many confirmed boxes (each with its 4 moved copies)")
    ap.add_argument("--batch", type=int, default=48)
    a = ap.parse_args()
    from transformers import AutoModel, AutoProcessor
    device = "cuda" if torch.cuda.is_available() else "mps" if torch.backends.mps.is_available() else "cpu"
    model = AutoModel.from_pretrained(MODEL, torch_dtype=torch.float16).to(device).eval()
    processor = AutoProcessor.from_pretrained(MODEL)
    text = processor(text=ON + OFF, padding="max_length", return_tensors="pt").to(device)
    with torch.no_grad():
        t = model.get_text_features(**text)
        t = (t if torch.is_tensor(t) else t.pooler_output)
        t = t / t.norm(dim=-1, keepdim=True)

    jobs = []                                                # (photo id, key index, moved, quad in shares)
    rows = [json.loads(line) for line in a.judged.open()]
    if a.mode == "test":
        pool = [(r["id"], k) for r in rows for k in r.get("keys", []) if k.get("top") and confirmed(k)]
        for pid, k in random.Random(7).sample(pool, min(a.n, len(pool))):
            q = np.array(k["top"], float)
            jobs.append((pid, k["i"], "", q))
            jobs += [(pid, k["i"], m, mq) for m, mq in moves(q).items()]
    else:
        done = set()
        if a.out.exists():
            done = {(r["photo"], r["key"]) for r in map(json.loads, a.out.open())}
        jobs = [(r["id"], k["i"], "", np.array(k["top"], float)) for r in rows for k in r.get("keys", [])
                if k.get("top") and (r["id"], k["i"]) not in done]
    jobs.sort(key=lambda j: j[0])
    print(f"{len(jobs)} boxes on {len({j[0] for j in jobs})} photos; {device}", flush=True)

    started, photo, pid_open = time.time(), None, None
    with a.out.open("a") as f:
        for i in range(0, len(jobs), a.batch):
            part = jobs[i:i + a.batch]
            crops = []
            for pid, _, _, q in part:
                if pid != pid_open:
                    photo, pid_open = Image.open(a.photos / f"{pid}.jpg").convert("RGB"), pid
                crops.append(crop(photo, q * np.array(photo.size, float)))
            pixels = processor(images=crops, return_tensors="pt")["pixel_values"].to(device, torch.float16)
            with torch.no_grad():
                v = model.get_image_features(pixel_values=pixels)
                v = (v if torch.is_tensor(v) else v.pooler_output)
                v = v / v.norm(dim=-1, keepdim=True)
                logits = ((v @ t.T) * model.logit_scale.exp() + model.logit_bias).float().cpu()
            share = logits.softmax(-1)[:, :len(ON)].sum(-1)
            for (pid, key, moved, _), s in zip(part, share.tolist()):
                f.write(json.dumps({"photo": pid, "key": key, **({"moved": moved} if a.mode == "test" else {}), "onKey": round(s, 4)}) + "\n")
            f.flush()
            if (i // a.batch) % 20 == 0:
                print(f"{i + len(part)} of {len(jobs)}, {(time.time() - started) / (i + len(part)) * 1000:.0f} ms a box", flush=True)

    if a.mode == "test":
        res = [json.loads(line) for line in a.out.open()]
        on = np.array([r["onKey"] for r in res if not r.get("moved")])
        off = np.array([r["onKey"] for r in res if r.get("moved")])
        auc = float((on[:, None] > off[None, :]).mean() + 0.5 * (on[:, None] == off[None, :]).mean())
        print(f"on the key: {len(on)}, median {np.median(on):.3f}; moved half a key: {len(off)}, median {np.median(off):.3f}; AUC {auc:.3f}")
        for th in (0.3, 0.5, 0.7, 0.8, 0.9):
            print(f"  onKey >= {th}: keeps {np.mean(on >= th):.1%} of boxes on keys, lets {np.mean(off >= th):.1%} of moved ones through")


if __name__ == "__main__":
    sys.exit(main())
