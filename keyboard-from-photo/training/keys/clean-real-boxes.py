"""Clean the real photos' key boxes (finder-boxes.jsonl, finder-real-boxes.py) with what is now known about them. The input
file is only read; the result is a new file in the same format.

    python clean-real-boxes.py prepare --boxes <finder-boxes.jsonl> --judged <judged.jsonl>
    HF_HOME=~/julhus-run/hf python training/real/box-check-sam3.py run --judged <judged.jsonl> --photos <real-photos>/photos --out <scores.jsonl>
    python clean-real-boxes.py clean --boxes <finder-boxes.jsonl> --scores <scores.jsonl> --desk <real-review> --out <clean.jsonl>

A photo goes when the review dropped it or found its mask unfixable, when over 10 % of its boxes lie off its exact mask
(the fit is wrong, not one box), when over 90 % of its boxes fail SAM 3's check (a whole layout moved; good photos lose a third on average, and the share does not separate them below that), or when fewer than 5
boxes are left. A box goes when it lies off the exact mask, when SAM 3 did not judge it, or when it fails SAM 3's check:
at least 90 % inside one keycap outline, centred within a quarter of a box width, that keycap no other box's (the
thresholds finder-real-boxes.py uses). SAM 3 sees each cap's edges; a trained key model would not be independent, since
t2 and f1 learned from these same boxes. Writes <clean.jsonl>, and <clean.jsonl>.report.json with what went and why.
"""

import argparse
import collections
import json
from pathlib import Path

import numpy as np
from PIL import Image

INSIDE, OFFSET = 0.9, 0.25
MAX_OFF_MASK, MAX_FAILED, MIN_KEYS = 0.1, 0.9, 5


def read(path):
    return [json.loads(line) for line in path.read_text().splitlines() if line.strip()]


def on_mask(quad, mask):
    """At least four of the box's four corners and centre lie on the mask."""
    h, w = mask.shape
    points = np.array(quad, float)
    points = np.vstack([points, points.mean(0)])
    return sum(bool(mask[min(h - 1, max(0, int(y * h))), min(w - 1, max(0, int(x * w)))]) for x, y in points) >= 4


def sam_ok(score):
    return score["inside"] >= INSIDE and not score.get("shared") and (score.get("offset") is None or score["offset"] <= OFFSET)


def prepare(a):
    """The boxes in the form box-check-sam3.py reads."""
    rows = [{"id": r["id"], "keys": [{"i": i, "top": q} for i, q in enumerate(r["keys"])]} for r in read(a.boxes)]
    a.judged.write_text("".join(json.dumps(r) + "\n" for r in rows))
    print(f"{len(rows)} photos, {sum(len(r['keys']) for r in rows)} boxes")


def clean(a):
    reviews = {r["id"]: r for r in read(a.desk / "reviews.jsonl")}                # the latest line of an id counts
    scores = {(s["photo"], s["key"]): s for s in read(a.scores)}
    gone_photos, gone_boxes, out, examples = collections.Counter(), collections.Counter(), [], collections.defaultdict(list)
    boxes_in = kept_reviewed = 0

    def drop_photo(row, why):
        gone_photos[why] += 1
        gone_boxes[f"on photos removed: {why}"] += len(row["keys"])
        examples[why].append(row["id"])

    for row in read(a.boxes):
        boxes_in += len(row["keys"])
        review = reviews.get(row["id"])
        if review and review["usable"]["verdict"] == "drop":
            drop_photo(row, "dropped by the review")
            continue
        if review and review["mask"]["verdict"] == "unfixable":
            drop_photo(row, "mask unfixable")
            continue
        file = a.desk / "masks-fixed" / f"{row['id']}.png"
        mask = np.asarray(Image.open(file).convert("L")) > 127 if review and file.exists() else None
        keep, off_mask, failed, unjudged = [], 0, 0, 0
        for i, quad in enumerate(row["keys"]):
            if mask is not None and not on_mask(quad, mask):
                off_mask += 1
                continue
            score = scores.get((row["id"], i))
            if score is None:
                unjudged += 1
            elif sam_ok(score):
                keep.append(quad)
            else:
                failed += 1
        total = len(row["keys"])
        if off_mask / total > MAX_OFF_MASK:
            drop_photo(row, "over 10% of boxes off the exact mask")
        elif failed / total > MAX_FAILED:
            drop_photo(row, "over 90% of boxes fail SAM 3")
        elif len(keep) < MIN_KEYS:
            drop_photo(row, "fewer than 5 boxes left")
        else:
            gone_boxes["off the exact mask"] += off_mask
            gone_boxes["failed SAM 3"] += failed
            gone_boxes["not judged by SAM 3"] += unjudged
            kept_reviewed += bool(review)
            out.append({**row, "keys": keep})

    a.out.write_text("".join(json.dumps(r) + "\n" for r in out))
    report = {"photosIn": len(read(a.boxes)), "boxesIn": boxes_in, "photosOut": len(out), "boxesOut": sum(len(r["keys"]) for r in out),
              "photosOutReviewed": kept_reviewed, "photosGone": dict(gone_photos), "boxesGone": dict(gone_boxes), "examples": dict(examples)}
    Path(f"{a.out}.report.json").write_text(json.dumps(report, indent=1) + "\n")
    print(json.dumps({k: v for k, v in report.items() if k != "examples"}, indent=1))


def main():
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="mode", required=True)
    p = sub.add_parser("prepare")
    p.add_argument("--boxes", type=Path, required=True)
    p.add_argument("--judged", type=Path, required=True)
    c = sub.add_parser("clean")
    c.add_argument("--boxes", type=Path, required=True)
    c.add_argument("--scores", type=Path, required=True)
    c.add_argument("--desk", type=Path, required=True)
    c.add_argument("--out", type=Path, required=True)
    a = ap.parse_args()
    (prepare if a.mode == "prepare" else clean)(a)


if __name__ == "__main__":
    main()
