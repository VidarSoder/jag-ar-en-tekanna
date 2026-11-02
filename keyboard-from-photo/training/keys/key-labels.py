"""Each key's colour and sticker labels for a pass-2 set's photos, as a file to read or check (the finder's
loader reads the same from boards/ itself, finder.board_labels): per photo, per key at least half visible,

- cap: the cap's true colour (#rrggbb, the cap under any sticker), legend: its legend's (none when nothing is
  printed, or a whole-cap sticker hides it), and seen: the photo's own average inside the cap top, the legend
  left out (finder.measured_colour): against cap, what the light did;
- sticker: none, or its paper, ink, coverage of the top, what is on it (text or icon, and which) and whether it
  is clear film.

    python keyboard-from-photo/training/keys/key-labels.py <set> [<set> ...]

Writes <set>/key-labels.jsonl. Plain CPU work, light enough beside a render.
"""

import json
import sys
from pathlib import Path

import numpy as np
from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parent))
from finder import SEEN, board_labels, measured_colour, rgb_hex  # noqa: E402


def sticker_out(s):
    if s is None:
        return None
    if not s["on"]:
        return {"on": False}
    return {"on": True, "paper": rgb_hex(s["rgb"]), "ink": rgb_hex(s["ink"]), "cover": s["cover"], "content": s["content"],
            **{k: s[k] for k in ("text", "icon") if k in s}, "clear": s["clear"]}


def main():
    for folder in map(Path, sys.argv[1:]):
        rows = [json.loads(line) for line in (folder / "scenes.jsonl").read_text().splitlines() if line.strip()]
        n = 0
        with open(folder / "key-labels.jsonl", "w") as out:
            for r in rows:
                file = folder / "photos" / f"{r['id']}.jpg"
                labels = board_labels(folder, r["seed"])
                if not file.exists() or not labels or not r.get("keys"):
                    continue
                pixels = np.asarray(Image.open(file).convert("RGB"))
                h, w = pixels.shape[:2]
                keys = []
                for k in r["keys"]:
                    if k["seen"] < SEEN or k["i"] not in labels:
                        continue
                    lab = labels[k["i"]]
                    seen = measured_colour(pixels, np.asarray(k["top"], float) * [w, h])
                    keys.append({"i": k["i"], "cap": rgb_hex(lab["cap"]) if lab["cap"] else None,
                                 "legend": rgb_hex(lab["legend"]) if lab["legend"] else None,
                                 "seen": rgb_hex(seen) if seen is not None else None, "sticker": sticker_out(lab["sticker"])})
                out.write(json.dumps({"id": r["id"], "keys": keys}, ensure_ascii=False) + "\n")
                n += 1
        print(f"{folder}: {n} photos -> key-labels.jsonl")


if __name__ == "__main__":
    main()
