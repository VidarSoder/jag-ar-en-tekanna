"""Audit the reviews by eye (photo-review.py's reviews.jsonl) with checks a machine can make on every record, so a
person or Claude knows which photos to look at again. It changes nothing: corrections are new review lines (`add`).

    python audit-reviews.py --desk <training/data/real-review> --out <folder> [--sample 40] [--seed 1]

For the latest record of every id (the latest line counts):
- coverage: training photos (train/scenes.jsonl) with no review yet.
- the mask of a kept photo: a fixed mask that is missing or not the original's size; in pieces (the largest part under
  97 % of it, on a board not confirmed split); with holes (filling them adds over 1 %); under 2 % or over 95 % of the
  photo; touching an edge of the photo when the review says the board is not cut off; far from the auto mask (IoU
  under 0.9: a big edit by hand, right or wrong); a kept mask judged "good" rather than fixed edge by edge.
- labels: a confirmed value both machine readers (t1 and r6, step1-t1+r6.jsonl) read otherwise with at least 0.95;
  a confirmed language and standard that rarely go together (en-US with iso, a European language with ansi).
- the photo: two kept photos within the duplicate distance (photo-review.py's NEAR_BITS on its dHash cache); a kept
  photo whose reason reads like a drop (render, cut-out, mock-up).
- reviewers: per reviewer, the keep rate, confirmed fields per kept photo and the mask verdicts.
Writes <out>/audit.json (counts and reviewer table) and <out>/flags.jsonl (one line per photo with every reason), and
<out>/sample.txt: every flagged photo with a mask or label reason first, then a random sample of the other kept ones
(--sample), the list to look at by eye.
"""

import argparse
import collections
import json
import random
import re
from pathlib import Path

import numpy as np
from PIL import Image
from scipy import ndimage

NAMES = ("ref", "language", "standard", "size", "profile", "build", "exposure", "split", "model")
READERS = ("t1-large-dinov3", "r6-m11")
SURE = 0.95
NEAR_BITS = (2, 18)                       # photo-review.py: of 64 bits, or of 256
EUROPEAN = {"de-DE", "en-GB", "sv-SE", "da-DK", "nb-NO", "fi-FI", "fr-FR", "es-ES", "it-IT", "nl-NL", "pt-PT", "de-CH", "fr-CH"}
DROP_WORDS = re.compile(r"\b(render(ed)?|cut-?out|mock-?up|3d model|illustration|graphic)\b", re.I)
NEGATED = re.compile(r"\b(not|no|never|rather than)\b[^.;]{0,30}\b(render(ed)?|cut-?out|mock-?up|graphic)", re.I)


def jsonl(path):
    path = Path(path)
    return [json.loads(line) for line in path.read_text().splitlines() if line.strip()] if path.exists() else []


def latest(desk):
    out = {}
    for r in jsonl(desk / "reviews.jsonl"):
        out[r["id"]] = r
    return out


def mask_checks(rid, rec, desk, auto_dir):
    why = []
    verdict = rec["mask"]["verdict"]
    if verdict == "good":
        why.append("mask judged good, not fixed edge by edge")
        return why, None
    if verdict != "fixed":
        return why, None
    file = desk / "masks-fixed" / f"{rid}.png"
    if not file.exists():
        return ["fixed mask missing"], None
    m = np.asarray(Image.open(file).convert("L")) > 127
    originals = list((desk / "originals").glob(f"{rid}.*"))
    if originals:
        with Image.open(originals[0]) as im:
            if im.size != (m.shape[1], m.shape[0]):
                why.append(f"fixed mask {m.shape[1]}x{m.shape[0]}, photo {im.size[0]}x{im.size[1]}")
    area = m.mean()
    if area < 0.02 or area > 0.95:
        why.append(f"mask covers {area:.1%} of the photo")
    labels, n = ndimage.label(m)
    split = rec["fields"].get("split", {})
    if n > 1 and not (split.get("status") == "confirmed" and split.get("value") == "split"):
        sizes = np.bincount(labels.ravel())[1:]
        if sizes.max() / sizes.sum() < 0.97:
            why.append(f"mask in {n} pieces (largest {sizes.max() / sizes.sum():.0%})")
    filled = ndimage.binary_fill_holes(m)
    if m.sum() and (filled.sum() - m.sum()) / m.sum() > 0.01:
        why.append(f"holes: {(filled.sum() - m.sum()) / m.sum():.1%} of the mask")
    crop = (rec["usable"].get("quality") or {}).get("crop")
    edges = sum(bool(e.any()) for e in (m[0], m[-1], m[:, 0], m[:, -1]))
    if edges and crop in ("none", None):
        why.append(f"mask touches {edges} photo edge(s), crop '{crop}'")
    iou = None
    auto = auto_dir / f"{rid}.png"
    if auto.exists():
        a = np.asarray(Image.open(auto).convert("L")) > 127
        if a.shape == m.shape:
            iou = float((a & m).sum() / max(1, (a | m).sum()))
            if iou < 0.9:
                why.append(f"fixed mask far from the auto mask (IoU {iou:.3f})")
    return why, iou


def label_checks(rec, readers):
    why = []
    f = rec["fields"]
    for name in NAMES:
        v = f.get(name) or {}
        if v.get("status") != "confirmed" or v.get("value") is None or not readers:
            continue
        others = []
        for r in READERS:
            got = readers.get(r)
            if got and got["picked"].get(name) != v["value"] and got["sure"].get(name, 0) >= SURE:
                others.append(f"{r} {got['picked'][name]} {got['sure'][name]:.2f}")
        if len(others) == len(READERS):
            why.append(f"{name} confirmed {v['value']}, both readers sure otherwise ({'; '.join(others)})")
    lang, std = f.get("language") or {}, f.get("standard") or {}
    if lang.get("status") == std.get("status") == "confirmed":
        if lang.get("value") == "en-US" and std.get("value") == "iso":
            why.append("confirmed en-US with iso")
        if lang.get("value") in EUROPEAN and std.get("value") == "ansi":
            why.append(f"confirmed {lang['value']} with ansi")
    return why


def bits(a, b):
    return bin(a ^ b).count("1")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--desk", type=Path, required=True)
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--sample", type=int, default=40)
    ap.add_argument("--seed", type=int, default=1)
    a = ap.parse_args()
    a.out.mkdir(parents=True, exist_ok=True)
    desk = a.desk
    recs = latest(desk)
    scenes = [r["id"] for r in jsonl(desk / "train" / "scenes.jsonl")]
    step1 = {r["id"]: r["readers"] for r in jsonl(desk / "witness" / "step1-t1+r6.jsonl")}
    hashes = json.loads((desk / "cache" / "train-dhash.json").read_text())
    flags = collections.defaultdict(list)
    ious = []

    kept = {i: r for i, r in recs.items() if r["usable"]["verdict"] == "keep"}
    for rid, rec in kept.items():
        why, iou = mask_checks(rid, rec, desk, desk / "masks-auto")
        flags[rid] += [("mask", w) for w in why]
        if iou is not None:
            ious.append(iou)
        flags[rid] += [("label", w) for w in label_checks(rec, step1.get(rid))]
        reason = rec["usable"].get("why", "")
        if DROP_WORDS.search(reason) and not NEGATED.search(reason):
            flags[rid].append(("photo", f"kept, but its reason says: {reason[:160]}"))

    ids = [i for i in kept if i in hashes]
    for x in range(len(ids)):
        hx = hashes[ids[x]]
        for y in range(x + 1, len(ids)):
            hy = hashes[ids[y]]
            if bits(hx[0], hy[0]) <= NEAR_BITS[0] or bits(hx[1], hy[1]) <= NEAR_BITS[1]:
                flags[ids[x]].append(("photo", f"near duplicate of kept {ids[y]}"))
                flags[ids[y]].append(("photo", f"near duplicate of kept {ids[x]}"))

    table = {}
    for reviewer, group in sorted(collections.Counter(r["reviewer"] for r in recs.values()).items()):
        rs = [r for r in recs.values() if r["reviewer"] == reviewer]
        ks = [r for r in rs if r["usable"]["verdict"] == "keep"]
        conf = sum(sum((r["fields"].get(n) or {}).get("status") == "confirmed" for n in NAMES) for r in ks)
        table[reviewer] = {"records": len(rs), "kept": len(ks), "keepRate": round(len(ks) / len(rs), 3),
                           "confirmedPerKept": round(conf / max(1, len(ks)), 2),
                           "masks": dict(collections.Counter(r["mask"]["verdict"] for r in ks))}

    flagged = {i: v for i, v in flags.items() if v}
    by_reason = collections.Counter(re.sub(r"[0-9.,%x]+|\(.*?\)|: .*| of kept .*", "", w).strip() for v in flagged.values() for _, w in v)
    report = {"trainPhotos": len(scenes), "reviewed": len(recs), "notReviewed": len([i for i in scenes if i not in recs]),
              "kept": len(kept), "dropped": len(recs) - len(kept), "flaggedPhotos": len(flagged),
              "flagsByReason": dict(by_reason.most_common()),
              "fixedVsAutoIoU": {"n": len(ious), "median": round(float(np.median(ious)), 4) if ious else None,
                                 "under0.9": int(sum(i < 0.9 for i in ious))},
              "reviewers": table}
    (a.out / "audit.json").write_text(json.dumps(report, indent=1) + "\n")
    with open(a.out / "flags.jsonl", "w") as fh:
        for rid, v in sorted(flagged.items()):
            fh.write(json.dumps({"id": rid, "reviewer": recs[rid]["reviewer"], "at": recs[rid]["at"],
                                 "flags": [{"kind": k, "why": w} for k, w in v]}) + "\n")
    serious = [i for i, v in sorted(flagged.items()) if any(k in ("mask", "label") and "judged good" not in w for k, w in v)
               or any(k == "photo" for k, _ in v)]
    rest = sorted(i for i in kept if i not in serious)
    random.Random(a.seed).shuffle(rest)
    (a.out / "sample.txt").write_text("".join(f"{i}\tflagged\n" for i in serious) + "".join(f"{i}\trandom\n" for i in rest[:a.sample]))
    print(json.dumps(report, indent=1))


if __name__ == "__main__":
    main()
