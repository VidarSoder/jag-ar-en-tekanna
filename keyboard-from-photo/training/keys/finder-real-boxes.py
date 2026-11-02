"""Real photos' key boxes the key finder may learn from (train-finder.py --real): a key's cap top as the labels
fitted it (the end-to-end session's judged.jsonl, the layout fitted to the aligner's marks), kept only when it
is trusted:

- the aligner's mark lies on it (onMark), and, with --settled, its main legend is final in labels-settled.jsonl
  (the reader, the layout and the legend ladder agree: a box on the wrong key rarely reads as its own legend);
- SAM 3's keycap outlines agree (training/real/box-check-sam3.py: nearly all of the box inside one keycap, that
  keycap no other box's, its centre near the keycap's); a key SAM 3 has not judged yet is kept only without
  --need-sam3;
- the owner did not mark its outline wrong (human-labels.jsonl).

Never a gold or reference photo: a photo whose id is in gold.json, or whose dhash lies within 6 bits of a gold
photo's (public, and the private set's fingerprints), is left out, as check-real.py does.

    python keyboard-from-photo/training/keys/finder-real-boxes.py --judged <judged.jsonl> [--settled <labels-settled.jsonl>] \\
        --photos <real-photos folder> [--sam3 <box-check-sam3*.jsonl> ...] [--human <human-labels.jsonl>] \\
        [--private-hashes <private-gold-hashes.json>] --out <real-photos folder>/finder-boxes.jsonl

Writes one row per photo with any trusted key: {"id", "photo" (relative to the out file's folder), "keys": [cap
tops as shares of the photo]}, and prints what was kept and why the rest was not.
"""

import argparse
import json
import os
from collections import Counter
from pathlib import Path

import numpy as np
from PIL import Image

PART = Path(__file__).resolve().parents[2]
GOLD = PART / "eval" / "gold"
NEAR = 6                                                      # check-real.py: a dhash this close is the same photo


def dhash(photo, size=8):                                     # as check-real.py's
    g = np.asarray(photo.convert("L").resize((size + 1, size), Image.BILINEAR), np.int16)
    return int("".join("1" if b else "0" for b in (g[:, 1:] > g[:, :-1]).ravel()), 2)


def sam3_ok(v, inside, offset):
    return v["inside"] >= inside and not v.get("shared") and (v.get("offset") is None or v["offset"] <= offset)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--judged", type=Path, required=True)
    ap.add_argument("--settled", type=Path)
    ap.add_argument("--photos", type=Path, required=True, help="the folder whose photos/<id>.jpg the labels are of")
    ap.add_argument("--sam3", nargs="*", type=Path, default=[])
    ap.add_argument("--need-sam3", action="store_true")
    ap.add_argument("--inside", type=float, default=0.9)
    ap.add_argument("--offset", type=float, default=0.25, help="SAM 3: the box's centre from its keycap's, in box widths")
    ap.add_argument("--human", type=Path)
    ap.add_argument("--private-hashes", type=Path)
    ap.add_argument("--min-keys", type=int, default=5)
    ap.add_argument("--out", type=Path, required=True)
    a = ap.parse_args()
    gold = json.loads((GOLD / "gold.json").read_text())
    listed = [e for g in ("keyboards", "wide", "removed", "private") for e in gold.get(g, [])]
    entries = [e for e in listed if isinstance(e, dict)]
    gold_ids = {e["id"] if isinstance(e, dict) else e for e in listed}
    hashes = [dhash(Image.open(GOLD / e["photo"])) for e in entries if (GOLD / e.get("photo", "-")).is_file()]
    if a.private_hashes:
        hashes += list(json.loads(a.private_hashes.read_text()).values())
    settled = None
    if a.settled:
        settled = {}
        for line in a.settled.read_text().splitlines():
            if line.strip():
                r = json.loads(line)
                settled[r["id"]] = {k["i"] for k in r.get("keys") or []
                                    if ((k.get("legends") or {}).get("main") or {}).get("status") == "final"}
    verdicts = {}
    for f in a.sam3:
        for line in f.read_text().splitlines():
            if line.strip():
                v = json.loads(line)
                if not v.get("moved"):
                    verdicts[(v["photo"], v["key"])] = v
    wrong = set()
    if a.human:
        for line in a.human.read_text().splitlines():
            if line.strip():
                h = json.loads(line)
                if h.get("outlineWrong"):
                    wrong.add((h["photo"], h["key"]))
    why = Counter()
    rows = []
    for line in a.judged.read_text().splitlines():
        if not line.strip():
            continue
        r = json.loads(line)
        file = a.photos / "photos" / f"{r['id']}.jpg"
        if r["id"] in gold_ids:
            why["photo: in gold"] += 1
            continue
        if not file.exists():
            why["photo: missing"] += 1
            continue
        h = dhash(Image.open(file))
        if hashes and min(bin(h ^ g).count("1") for g in hashes) <= NEAR:
            why["photo: matches a gold photo"] += 1
            continue
        keep = []
        for k in r.get("keys") or []:
            if not k.get("top"):
                continue
            v = verdicts.get((r["id"], k["i"]))
            if not k.get("onMark"):
                why["key: no mark on it"] += 1
            elif settled is not None and k["i"] not in settled.get(r["id"], ()):
                why["key: legend not final"] += 1
            elif (r["id"], k["i"]) in wrong:
                why["key: the owner says its outline is wrong"] += 1
            elif v is None and a.need_sam3:
                why["key: SAM 3 has not judged it"] += 1
            elif v is not None and not sam3_ok(v, a.inside, a.offset):
                why["key: SAM 3 disagrees"] += 1
            else:
                keep.append(k["top"])
                why["key: kept" + (" (SAM 3 agrees)" if v else "")] += 1
        if len(keep) >= a.min_keys:
            rows.append({"id": r["id"], "photo": os.path.relpath(file, a.out.parent), "keys": keep})
        else:
            why["photo: too few trusted keys"] += 1
    a.out.write_text("".join(json.dumps(r) + "\n" for r in rows))
    print(f"{len(rows)} photos, {sum(len(r['keys']) for r in rows)} keys -> {a.out}")
    for k, n in sorted(why.items()):
        print(f"  {k}: {n}")


if __name__ == "__main__":
    main()
