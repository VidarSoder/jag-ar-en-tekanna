"""Second opinion on every training mask: DeepSeek (v4.1 flash, deepseek.py) looks at the
photo beside the same photo with the mask outlined (outside dimmed) and answers in a fixed
JSON form. Reviews are appended to reviews.jsonl (in git), each tied to the exact mask it
saw (a hash), with its request ids, tokens and cost, so a changed mask is reviewed again
and every answer can be traced to the calls that made it.

    mug-from-photo/training/.venv/bin/python mug-from-photo/training/labeling/review.py --source real [--limit 20] [--workers 4] [--again accepted,needs-look]
        [--ids r0001,r0002] [--out trial.jsonl]
"""

import argparse
import hashlib
import json
import sys
import threading
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np
from PIL import Image
from scipy import ndimage

HERE = Path(__file__).resolve().parent
TRAINING = HERE.parent
sys.path.insert(0, str(HERE))
from deepseek import answer_json, ask  # noqa: E402
from kind_references import facts_text, kinds_table, shape_facts  # noqa: E402

REVIEWS = HERE / "reviews.jsonl"
CACHE = TRAINING / "data" / "review-images"
PROBLEMS = ["includes another object", "includes a saucer or plate", "includes background", "misses the handle", "misses part of the body",
            "includes a reflection or shadow", "the mug is cut off by the frame", "not a mug", "more than one mug outlined",
            "partly hidden behind something", "has a lid or two handles", "fills the hole in the handle"]
# The kinds of mug a photo can show, from the catalog (catalog/types.json): each review names one,
# so the training photos can be balanced by kind and the reader can assume a kind's shape.
TYPES = json.loads((TRAINING.parent / "catalog" / "types.json").read_text())["types"]
# Each kind with its shape ranges, handle, size and real products (kind_references.py), and per
# photo the outline's measured proportions: the reviewer names the kind by comparing, not guessing.
KINDS = kinds_table()
PROMPT_VERSION = "2026-10-27 kinds with references"
QUESTION = f"""Left: a photo. Right: the same photo with the region a cut-out model should learn outlined in green (outside it is dimmed).
The region should be exactly one mug: its body and its handle if it has one, nothing else (not a saucer, spoon, hand, other mug, shadow or background).
A mug here is a drinking mug or cup, with or without a handle (a handleless cup is a mug; its "handle" is "none", and that is not "misses the handle"): a jug, pitcher, vase, bowl, goblet, glass, figure or character jug is "not a mug", and so is a drawing or painting of one.
The whole mug must be visible: name any part cut off by the frame or hidden behind something.
Look closely at dark areas: a shadow on the wall or table beside the mug is not the mug, and the hole through the handle must stay open, even when it is in shade.
"view": "side" or "above at an angle" only if the body's profile is clearly visible; looking into the mug from above is "straight down".
Answer with this JSON object and nothing else:
{{"mugs_in_photo": <number of mugs you can see>,
  "outlined_is_one_mug": <true|false>,
  "outline": "exact" | "small errors" | "wrong",
  "problems": [<any of: {", ".join(json.dumps(p) for p in PROBLEMS)}>],
  "view": "side" | "above at an angle" | "straight down" | "below",
  "handle": "left" | "right" | "behind or in front" | "none",
  "type": "<the kind of the outlined mug: one id from the list below, or \"other\">",
  "note": "<at most 12 words>"}}
To name the kind, compare rather than guess: first the handle (a handleless cup is never a kind that always has one), then
the proportions (the measured ones below are as the photo shows them; real ones are close for a side view), then the
material and the size of things around it. The ranges and the real products below are the references.
Kinds (id: description; shape family, real height/rim and rim/base ranges; handle; size; materials; real products):
{KINDS}
{{facts}}"""

# Where each source keeps its photos and masks.
SOURCES = {
    "real": (TRAINING / "real-manifest.json", lambda e: TRAINING / "data" / "real" / f"{e['id']}.jpg", lambda e: TRAINING / "data" / "real-masks" / f"{e['id']}.png"),
    "openverse": (TRAINING / "openverse-manifest.json", lambda e: TRAINING / "data" / "openverse" / f"{e['id']}.jpg", lambda e: TRAINING / "data" / "openverse-masks" / f"{e['id']}.png"),
    "own": (TRAINING / "own-manifest.json", lambda e: TRAINING / "data" / "own" / f"{e['id']}.jpg", lambda e: TRAINING / "data" / "own-masks" / f"{e['id']}.png"),
    "lvis": (TRAINING / "lvis-manifest.json", lambda e: TRAINING / "data" / "lvis" / "photos" / f"{e['id']}.jpg", lambda e: TRAINING / "data" / "lvis" / "masks" / f"{e['id']}.png"),
    # Labelled by the two teachers (labeling/combine-teachers.py): their combined masks.
    "openimages": (TRAINING / "openimages-manifest.json", lambda e: TRAINING / "data" / "openimages" / f"{e['id']}.jpg", lambda e: TRAINING / "data" / "relabel" / "combined" / f"{e['id']}.png"),
    "mugdata": (TRAINING / "mugdata-manifest.json", lambda e: TRAINING / "data" / "mugdata" / f"{e['id']}.jpg", lambda e: TRAINING / "data" / "relabel" / "combined" / f"{e['id']}.png"),
}


def mask_hash(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()[:16]


def review_image(photo, mask, out):
    """The photo and the photo with the mask outlined, side by side, 384 px high."""
    p = Image.open(photo).convert("RGB")
    m = Image.open(mask).convert("L").resize(p.size, Image.NEAREST)
    s = 384 / p.height
    p, m = p.resize((round(p.width * s), 384)), m.resize((round(p.width * s), 384), Image.NEAREST)
    a, inside = np.array(p), np.array(m) > 127
    b = (a * np.where(inside[..., None], 1.0, 0.35)).astype(np.uint8)
    b[inside ^ ndimage.binary_erosion(inside, iterations=2)] = [40, 255, 90]
    Image.fromarray(np.concatenate([a, np.full((384, 8, 3), 255, np.uint8), b], 1)).save(out, quality=88)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--source", choices=sorted(SOURCES), required=True)
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--workers", type=int, default=4)
    ap.add_argument("--out", type=Path, default=REVIEWS, help="where the reviews go: another file for a trial of a new question (default reviews.jsonl)")
    ap.add_argument("--ids", default="", help="only these photos (comma-separated ids)")
    ap.add_argument("--again", default="", help="review again the photos whose label has one of these statuses (comma-separated, from ../labels.jsonl), even if this mask was reviewed")
    args = ap.parse_args()
    again = set(filter(None, args.again.split(",")))
    relabel = {r["id"] for r in map(json.loads, (TRAINING / "labels.jsonl").read_text().splitlines()) if r["source"] == args.source and r["status"] in again} if again else set()
    manifest_path, photo_of, mask_of = SOURCES[args.source]
    done = {(r["source"], r["id"], r["mask"]) for r in map(json.loads, REVIEWS.read_text().splitlines())} if REVIEWS.exists() else set()
    todo = []
    for e in json.loads(manifest_path.read_text()):
        if photo_of(e).exists() and mask_of(e).exists() and (e["id"] in relabel or (args.source, e["id"], mask_hash(mask_of(e))) not in done):
            todo.append(e)
    if args.ids:
        todo = [e for e in json.loads(manifest_path.read_text()) if e["id"] in set(args.ids.split(","))]
    todo = todo[: args.limit or None]
    CACHE.mkdir(parents=True, exist_ok=True)
    lock, totals = threading.Lock(), {"n": 0, "cost": 0.0, "tokens": 0}

    def one(e):
        image = CACHE / f"{args.source}-{e['id']}.jpg"
        review_image(photo_of(e), mask_of(e), image)
        facts = shape_facts(np.array(Image.open(mask_of(e))) > 127)
        text, steps, cost = ask(QUESTION.replace("{facts}", facts_text(facts)), image, f"review {args.source}/{e['id']}")
        rec = {"source": args.source, "id": e["id"], "mask": mask_hash(mask_of(e)), "model": "opencode-go/deepseek-v4.1-flash", "prompt": PROMPT_VERSION,
               "facts": facts, "answer": answer_json(text), "raw": None if answer_json(text) else text[:400],
               "tokens": [sum(s[k] for s in steps) for k in ("input", "cache_read_input", "output")], "cost_usd": round(cost, 8)}
        with lock:
            with args.out.open("a") as f:
                f.write(json.dumps(rec, ensure_ascii=False) + "\n")
            totals["n"] += 1; totals["cost"] += cost; totals["tokens"] += sum(rec["tokens"])
            print(f"{totals['n']}/{len(todo)} {e['id']}: {rec['answer'] and rec['answer'].get('outline')} {rec['answer'] and rec['answer'].get('problems')}", flush=True)

    with ThreadPoolExecutor(args.workers) as pool:
        for f in [pool.submit(one, e) for e in todo]:
            try:
                f.result()
            except Exception as err:  # one bad call must not lose the others
                print("failed:", err, flush=True)
    print(f"{totals['n']} reviewed, {totals['tokens']} tokens, {totals['cost']:.4f} USD")


if __name__ == "__main__":
    main()
