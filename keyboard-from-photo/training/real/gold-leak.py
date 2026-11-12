"""Is any training photo a gold photo? Gold is never trained on, but it grows (2026-11-11: 311 -> 322 photos), and a
photo judged before it joined gold passed check-real.py's gold test then. Run this over every real set before it is
trained on, and again whenever gold grows; it exits 1 when it finds one, listing the pairs to take out of training
(never out of gold).

    python gold-leak.py <set or photos folder> [...] [--ids-out <file>]   # a set's photos/ is used when it has one

--ids-out writes the training ids found (with their gold id) for make-reviewed-set.py --leave-out.

A pair is the same picture when the difference hashes (check-real.py's, 64 bits) are within 10 bits, the pixel
correlation of small grey copies is 0.9 or more and a finer hash (16 x 16, 256 bits) is within 28 bits. No one test
is enough: keyboards from above all look alike at 8 x 8 (real-reviewed-4: 938 pairs within 10 bits, 35 within 6, only
8 the same picture, all at a correlation of 0.9 or more, the closest different photo at 0.87), and two different
boards on plain white correlate over 0.9 by their background (0.93, 0.91) while their fine hashes lie 35 and 48 bits
apart; the 8 real copies, crops among them, lie 4 to 21 bits apart. Training photos are the 512 px letterboxed copies; their bars are cut
off before hashing. The private gold photos count where they are (eval/gold/private, the owner's Air only).
"""

import json
import sys
from pathlib import Path

import numpy as np
from PIL import Image

GOLD = Path(__file__).resolve().parents[2] / "eval" / "gold"
HASH_BITS, SAME, FINE_BITS = 10, 0.9, 28


def dhash(im, size=8):
    g = np.asarray(im.convert("L").resize((size + 1, size), Image.BILINEAR), np.int16)
    return int("".join("1" if b else "0" for b in (g[:, 1:] > g[:, :-1]).ravel()), 2)


def unbox(im):
    """The photo without the letterbox's bars (the corner pixel's colour, rows and columns of it only)."""
    a = np.asarray(im.convert("RGB"), np.int16)
    off = np.abs(a - a[0, 0]).sum(2) > 6
    rows, cols = np.where(off.any(1))[0], np.where(off.any(0))[0]
    return im.crop((cols.min(), rows.min(), cols.max() + 1, rows.max() + 1)) if len(rows) and len(cols) else im


def grey(im):
    a = np.asarray(unbox(im).convert("L").resize((96, 48), Image.BILINEAR), np.float32).ravel()
    return (a - a.mean()) / (a.std() + 1e-6)


def main():
    args = sys.argv[1:]
    ids_out = None
    if "--ids-out" in args:
        i = args.index("--ids-out")
        ids_out, args = Path(args[i + 1]), args[:i] + args[i + 2:]
    if not args:
        sys.exit(__doc__)
    g = json.loads((GOLD / "gold.json").read_text())
    entries = g["keyboards"] + g["wide"] + g.get("private", [])
    gold = [(e["id"], GOLD / e["photo"]) for e in entries if (GOLD / e["photo"]).exists()]
    missing = len(entries) - len(gold)
    hashes = [(gid, p, dhash(Image.open(p)), dhash(unbox(Image.open(p)))) for gid, p in gold]
    print(f"{len(gold)} gold photos" + (f" ({missing} private ones not on this Mac: not checked)" if missing else ""))
    found = []
    for arg in args:
        folder = Path(arg) / "photos" if (Path(arg) / "photos").is_dir() else Path(arg)
        photos = sorted(p for p in folder.iterdir() if p.suffix.lower() in (".jpg", ".jpeg", ".png", ".webp"))
        pairs = []
        for p in photos:
            im = Image.open(p)
            h1, h2 = dhash(unbox(im)), dhash(im)
            near = [(gid, gp) for gid, gp, a, b in hashes
                    if min(bin(h1 ^ a).count("1"), bin(h1 ^ b).count("1"), bin(h2 ^ a).count("1")) <= HASH_BITS]
            if near:
                mine, fine = grey(im), dhash(unbox(im), 16)
                for gid, gp in near:
                    theirs = Image.open(gp)
                    c = float((mine * grey(theirs)).mean())
                    if c >= SAME and bin(fine ^ dhash(unbox(theirs), 16)).count("1") <= FINE_BITS:
                        pairs.append((round(c, 3), p.stem, gid))
        print(f"{folder}: {len(photos)} photos, {len(pairs)} the same picture as a gold photo")
        for c, tid, gid in sorted(pairs, reverse=True):
            print(f"  {tid}\t{gid}\t{c}")
        found += pairs
    if ids_out:
        ids_out.write_text("# made by gold-leak.py: training id, the gold photo it is\n" + "".join(f"{t}\t{g}\n" for t, g in sorted({(t, g) for _, t, g in found})))
    sys.exit(1 if found else 0)


if __name__ == "__main__":
    main()
