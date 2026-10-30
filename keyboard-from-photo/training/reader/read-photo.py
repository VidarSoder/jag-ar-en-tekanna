"""A photo in, a built keyboard out: the reader's outputs turned into a keyboard/1 description
(what it read, every other field marked assumed; describe() is the builder's, building/cli.mjs, the
same the page uses), validated, and built by the one builder into a GLB with its build animation.

    mug-from-photo/training/.venv/bin/python keyboard-from-photo/training/reader/read-photo.py <run> <photo> [<out dir>]

Writes <out dir>/description.json (keyboard/1), reading.json (the outline's corners in the photo,
how sure the reader was of each name) and model.glb.
"""

import json
import sys
from pathlib import Path

import numpy as np
import torch
from jsonschema import Draft202012Validator, FormatChecker
from PIL import Image

HERE = Path(__file__).resolve().parent
PART = HERE.parents[1]
sys.path.insert(0, str(PART / "building"))
from builder import Builder  # noqa: E402
from model import load_run  # noqa: E402
from vocab import COLOURS, VOCAB  # noqa: E402

SCHEMA = Draft202012Validator(json.loads((PART / "description" / "keyboard-1.schema.json").read_text()), format_checker=FormatChecker())


def hexof(c):
    return "#" + "".join(f"{round(float(v) * 255):02x}" for v in c)


def read(net, photo):
    """The reader's outputs for one photo (letterboxed as in training's gold score)."""
    size = net.input
    w, h = photo.size
    s = size / max(w, h)
    nw, nh = round(w * s), round(h * s)
    sq = Image.new("RGB", (size, size), (128, 128, 128))
    ox, oy = (size - nw) // 2, (size - nh) // 2
    sq.paste(photo.resize((nw, nh), Image.BILINEAR), (ox, oy))
    x = torch.from_numpy(np.asarray(sq, np.float32) / 255).permute(2, 0, 1)[None]
    with torch.no_grad():
        out = net(x)
    names = {k: torch.softmax(v[0], -1) for k, v in out["names"].items()}
    picked = {k: VOCAB[k][int(p.argmax())] for k, p in names.items()}
    sure = {k: round(float(p.max()), 3) for k, p in names.items()}
    colours = {k: hexof(c) for k, c in zip(COLOURS, out["colours"][0])}
    corners = [[round((float(cx) * size - ox) / nw, 4), round((float(cy) * size - oy) / nh, 4)] for cx, cy in out["corners"][0]]
    return picked, sure, colours, corners


def describe(builder, picked, colours, run):
    """The reading as keyboard/1 (the builder's describe(): what the reader names, the rest left to
    the builder's defaults), checked against the schema."""
    kb = builder.describe(picked, colours, run)
    errors = sorted(e.message for e in SCHEMA.iter_errors(kb))
    if errors:
        raise ValueError(f"the reading is not keyboard/1: {errors[:3]}")
    return kb


def main():
    run, photo_path = sys.argv[1], Path(sys.argv[2])
    out = Path(sys.argv[3]) if len(sys.argv) > 3 else HERE.parent / "runs" / run / "readings" / photo_path.stem
    out.mkdir(parents=True, exist_ok=True)
    net = load_run(HERE.parent / "runs" / run)
    picked, sure, colours, corners = read(net, Image.open(photo_path).convert("RGB"))
    with Builder() as builder:
        kb = describe(builder, picked, colours, run)
        (out / "model.glb").write_bytes(builder.build(kb).glb)
    (out / "description.json").write_text(json.dumps(kb, indent=1, ensure_ascii=False) + "\n")
    (out / "reading.json").write_text(json.dumps({"photo": str(photo_path), "corners": corners, "picked": picked, "sure": sure, "colours": colours}, indent=1, ensure_ascii=False) + "\n")
    print(json.dumps({"picked": picked, "sure": sure}, ensure_ascii=False))
    print(f"built: {out / 'model.glb'}")


if __name__ == "__main__":
    main()
