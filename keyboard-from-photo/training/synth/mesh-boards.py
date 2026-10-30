"""The branded keyboard models (training/sources/sketchfab-keyboards.json, fetched to the MacBook
Pro's SSD) as boards for make-synth.mjs --meshes: the ones judged good (a whole keyboard, lying
flat, nothing else in the file), each scaled to a width a board of its size has, labelled only with
what is known of it (its size, when the list gives one). Several views of each are drawn under
seeds of their own (900000 up), so the same model lands in several scenes.

Writes training/data/meshes/boards.json; the models are served from training/data/meshes/files/
(a link to the folder that holds them).

    mug-from-photo/training/.venv/bin/python keyboard-from-photo/training/synth/mesh-boards.py [--copies 30]
"""

import argparse
import json
import random
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "reader"))
from vocab import VOCAB  # noqa: E402

LIST = HERE.parent / "sources" / "sketchfab-keyboards.json"
OUT = HERE.parent / "data" / "meshes"
# The list's layout names -> the reader's size, and a typical case width (m) for that size.
SIZES = {"Full": ("100", 0.44), "TKL": ("tkl", 0.36), "75%": ("75", 0.32), "65%": ("65", 0.31), "60%": ("60", 0.29)}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--copies", type=int, default=30, help="seeds per model (each drawn from make-synth's views)")
    a = ap.parse_args()
    models = [m for m in json.loads(LIST.read_text())["models"]
              if m.get("status") == "fetched" and m["looks"].get("testRender") == "good" and m["glb"].get("thinAxisGl") == "y"]
    rand = random.Random(7)
    boards = []
    for i, m in enumerate(models):
        size, width = SIZES.get(m.get("layout") or "", (None, None))
        for c in range(a.copies):
            boards.append({"seed": 900000 + i * 1000 + c, "mesh": f"/training/data/meshes/files/{m['file']}",
                           "widthM": round((width or 0.40) * rand.uniform(0.92, 1.08) if width else rand.uniform(0.30, 0.46), 3),
                           "labels": {"size": VOCAB["size"].index(size)} if size else {}, "model": f"{m['brand']} {m['model']}", "uid": m["uid"]})
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "boards.json").write_text(json.dumps(boards, indent=1, ensure_ascii=False) + "\n")
    print(f"{len(models)} models, {len(boards)} boards in {OUT / 'boards.json'}")


if __name__ == "__main__":
    main()
