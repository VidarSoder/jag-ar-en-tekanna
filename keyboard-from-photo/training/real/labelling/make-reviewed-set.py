"""Make a training set from the reviews by eye (photo-review.py): the kept photos only, each with its checked mask and
only the values a reviewer confirmed. Anything else (dropped photos, unfixable masks, uncertain values, photos not
reviewed yet) stays out.

    python make-reviewed-set.py --desk <training/data/real-review> --vocab <training/reader/vocab.json> --out <folder> \
        [--leave-out <gold-leaks.txt>] [--side 768]

Before training on it, run training/real/gold-leak.py over the set on the Air (where the private gold is): a photo
that is a gold picture goes in --leave-out and the set is made again.

Writes the set train-reader.py reads as an --extra: photos/ (the review desk's 512 px letterboxed copies, as they
are), masks/ (a fixed mask put in the same letterbox, 0 / 255; a mask judged good is the desk's own), scenes.jsonl
(id, seed, labels as vocab indices, area, no corners: reviews hold verdicts on corners, never coordinates) and
report.json (the counts, and how far each new mask is from the old one, which also proves the letterbox lines up).
With --side, the photos are letterboxed at that side from the desk's originals (originals/, as check-real.py letterboxed
them at 512: grey, centred), and the masks with them: a fixed mask from its own full-size file, a good one (the desk's
512 px mask) scaled up; the mask check against the old one is still made at 512.
"""

import argparse
import collections
import json
import re
import shutil
from pathlib import Path

import numpy as np
from PIL import Image

HEX = re.compile(r"#[0-9a-fA-F]{6}")


def latest(path):
    """The reviews that count: a later line of an id supersedes the earlier ones."""
    last = {}
    for line in path.read_text().splitlines():
        if line.strip():
            row = json.loads(line)
            last[row["id"]] = row
    return last


def letterbox(mask, side):
    """A mask at the original photo's size in the side x side square the 512 px photos are (check-real.py's frame)."""
    w, h = mask.size
    scale = side / max(w, h)
    nw, nh = round(w * scale), round(h * scale)
    out = Image.new("L", (side, side), 0)
    out.paste(mask.resize((nw, nh), Image.BILINEAR), ((side - nw) // 2, (side - nh) // 2))
    return Image.fromarray(((np.asarray(out) > 127) * 255).astype(np.uint8))


def letterbox_photo(im, side):
    """A photo in the side x side grey square, as check-real.py letterboxes the desk's 512 px copies."""
    w, h = im.size
    scale = side / max(w, h)
    nw, nh = round(w * scale), round(h * scale)
    out = Image.new("RGB", (side, side), (128, 128, 128))
    out.paste(im.resize((nw, nh), Image.BILINEAR), ((side - nw) // 2, (side - nh) // 2))
    return out


def labels_of(review, lists, tally):
    """The confirmed values as train-reader.py's labels; what is not confirmed is simply absent (-1 when trained)."""
    labels = {}
    for name, field in (review.get("fields") or {}).items():
        if name in lists and field.get("status") == "confirmed" and field.get("value") is not None:
            labels[name] = lists[name].index(field["value"])          # photo-review.py add refused values outside the vocab
            tally[name][field["value"]] += 1
    colours = {k: c["value"] for k, c in (review.get("colours") or {}).items()
               if c.get("status") == "confirmed" and isinstance(c.get("value"), str) and HEX.fullmatch(c["value"])}
    if colours:
        labels["colours"] = colours
        tally["colours"]["photos"] += 1
    classes = {k: c["class"] for k, c in (review.get("colours") or {}).items()     # the class by eye (since 2026-11-13)
               if k in colours and c.get("class")}
    if classes:
        labels["colourClasses"] = classes
    accent = review.get("accent") or {}
    if accent.get("status") == "confirmed" and accent.get("value") is not None:
        labels["accent"] = bool(accent["value"])
    return labels


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--desk", type=Path, required=True, help="the review desk (reviews.jsonl, train/, masks-fixed/)")
    ap.add_argument("--vocab", type=Path, required=True, help="the reader's vocab.json")
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--leave-out", type=Path, action="append", default=[],
                    help="a file of ids (the first word of each line) never to put in the set: gold-leak.py --ids-out's gold "
                         "pictures, made on the Air where the private gold is; may be given more than once")
    ap.add_argument("--side", type=int, help="photos and masks at this side from the desk's originals (e.g. 768); "
                    "default: the desk's 512 px copies as they are")
    a = ap.parse_args()
    never = {line.split()[0] for f in a.leave_out for line in f.read_text().splitlines() if line.strip() and not line.startswith("#")}

    lists = json.loads(a.vocab.read_text())["lists"]
    seeds = {}
    for line in (a.desk / "train" / "scenes.jsonl").read_text().splitlines():
        if line.strip():
            row = json.loads(line)
            seeds[row["id"]] = row["seed"]
    reviews = latest(a.desk / "reviews.jsonl")

    (a.out / "photos").mkdir(parents=True, exist_ok=True)
    (a.out / "masks").mkdir(exist_ok=True)
    tally = collections.defaultdict(collections.Counter)
    left_out = collections.Counter()
    rows, ious = [], {}
    for pid, review in sorted(reviews.items()):
        if pid in never:
            left_out["the same picture as a gold photo (--leave-out)"] += 1
            continue
        verdict = (review.get("mask") or {}).get("verdict")
        if (review.get("usable") or {}).get("verdict") != "keep":
            left_out["dropped"] += 1
            continue
        if verdict not in ("good", "fixed"):
            left_out[f"mask {verdict}"] += 1
            continue
        if pid not in seeds:
            left_out["not in train/scenes.jsonl"] += 1
            continue
        old = Image.open(a.desk / "train" / "masks" / f"{pid}.png").convert("L")
        if verdict == "fixed":
            mask = letterbox(Image.open(a.desk / "masks-fixed" / f"{pid}.png").convert("L"), old.size[0])
        else:
            mask = old
        new_on, old_on = np.asarray(mask) > 127, np.asarray(old) > 127
        ious[pid] = float((new_on & old_on).sum() / max(1, (new_on | old_on).sum()))
        if a.side:
            original = a.desk / "originals" / f"{pid}.jpg"
            if not original.exists():
                left_out["no original for --side"] += 1
                ious.pop(pid)
                continue
            letterbox_photo(Image.open(original).convert("RGB"), a.side).save(a.out / "photos" / f"{pid}.jpg", quality=92)
            if verdict == "fixed":
                big = letterbox(Image.open(a.desk / "masks-fixed" / f"{pid}.png").convert("L"), a.side)
            else:
                big = Image.fromarray(((np.asarray(mask.resize((a.side, a.side), Image.BILINEAR)) > 127) * 255).astype(np.uint8))
            big.save(a.out / "masks" / f"{pid}.png")
        else:
            shutil.copyfile(a.desk / "train" / "photos" / f"{pid}.jpg", a.out / "photos" / f"{pid}.jpg")
            mask.save(a.out / "masks" / f"{pid}.png")
        labels = labels_of(review, lists, tally)
        tally["labels per photo"][len([k for k in labels if k in lists])] += 1
        rows.append({"id": pid, "seed": seeds[pid], "labels": labels, "area": round(float(new_on.mean()), 4), "corners": None})

    (a.out / "scenes.jsonl").write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows))
    values = np.array(list(ious.values()))
    report = {"photos": len(rows), "reviewedIds": len(reviews), "leftOut": dict(left_out),
              "maskIoUAgainstOld": {"median": round(float(np.median(values)), 4), "under0.8": int((values < 0.8).sum()),
                                    "lowest": sorted((round(v, 3), k) for k, v in ious.items())[:10]},
              "confirmed": {k: dict(v.most_common(12)) for k, v in sorted(tally.items(), key=lambda kv: str(kv[0]))}}
    (a.out / "report.json").write_text(json.dumps(report, indent=1, ensure_ascii=False) + "\n")
    print(json.dumps(report, indent=1, ensure_ascii=False))


if __name__ == "__main__":
    main()
