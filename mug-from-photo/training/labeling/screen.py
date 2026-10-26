"""First look at newly collected photos, before anyone draws a mask: DeepSeek (v4.1 flash,
deepseek.py) says whether a photo is a real photograph with one main mug that is whole and
seen from the side or a little above, so masking (the teacher) is only spent on usable
ones. Answers go to screens.jsonl (in git), with tokens and cost; every call is in the
token ledger.

    mug-from-photo/training/.venv/bin/python mug-from-photo/training/labeling/screen.py --source openverse [--limit 50] [--workers 6]
"""

import argparse
import json
import sys
import threading
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from PIL import Image

HERE = Path(__file__).resolve().parent
TRAINING = HERE.parent
sys.path.insert(0, str(HERE))
from deepseek import answer_json, ask  # noqa: E402

SCREENS = HERE / "screens.jsonl"
CACHE = TRAINING / "data" / "screen-images"
SOURCES = {"openverse": (TRAINING / "openverse-manifest.json", lambda e: TRAINING / "data" / "openverse" / f"{e['id']}.jpg"),
           "real": (TRAINING / "real-manifest.json", lambda e: TRAINING / "data" / "real" / f"{e['id']}.jpg")}
QUESTION = """This image may become training data for a model that cuts one mug out of a photo.
Answer with this JSON object and nothing else:
{"photograph": <true if a real photograph, false for drawings, renders, logos, collages>,
 "mugs": <number of mugs you can see>,
 "main_mug": "whole" | "cut off by the frame" | "mostly hidden" | "none",
 "view": "side" | "above at an angle" | "straight down" | "below" | "none",
 "usable": <true if there is one clear main mug, whole, photographed from the side or a little above>,
 "note": "<at most 10 words>"}"""


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--source", choices=sorted(SOURCES), required=True)
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--workers", type=int, default=6)
    args = ap.parse_args()
    manifest_path, photo_of = SOURCES[args.source]
    done = {(r["source"], r["id"]) for r in map(json.loads, SCREENS.read_text().splitlines())} if SCREENS.exists() else set()
    todo = [e for e in json.loads(manifest_path.read_text()) if photo_of(e).exists() and (args.source, e["id"]) not in done]
    todo = todo[: args.limit or None]
    CACHE.mkdir(parents=True, exist_ok=True)
    lock, totals = threading.Lock(), {"n": 0, "usable": 0, "cost": 0.0}

    def one(e):
        image = CACHE / f"{args.source}-{e['id']}.jpg"
        im = Image.open(photo_of(e)).convert("RGB")
        im.thumbnail((640, 640))
        im.save(image, quality=85)
        text, steps, cost = ask(QUESTION, image, f"screen {args.source}/{e['id']}")
        answer = answer_json(text)
        rec = {"source": args.source, "id": e["id"], "model": "opencode-go/deepseek-v4.1-flash", "answer": answer,
               "raw": None if answer else text[:300], "tokens": [sum(s[k] for s in steps) for k in ("input", "cache_read_input", "output")],
               "cost_usd": round(cost, 8)}
        with lock:
            with SCREENS.open("a") as f:
                f.write(json.dumps(rec, ensure_ascii=False) + "\n")
            totals["n"] += 1; totals["cost"] += cost; totals["usable"] += bool(answer and answer.get("usable"))
            print(f"{totals['n']}/{len(todo)} {e['id']}: usable={answer and answer.get('usable')} {answer and answer.get('note')}", flush=True)

    with ThreadPoolExecutor(args.workers) as pool:
        for f in [pool.submit(one, e) for e in todo]:
            try:
                f.result()
            except Exception as err:
                print("failed:", err, flush=True)
    print(f"{totals['n']} screened, {totals['usable']} usable, {totals['cost']:.4f} USD")


if __name__ == "__main__":
    main()
