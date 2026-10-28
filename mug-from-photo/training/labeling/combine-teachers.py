"""The two teachers' masks into one label per photo (data/relabel/combined/, teachers-labels.json).

The teachers (run on the MacBook Pro): SAM 3 asked for the cup ("mug"/"cup") finds the right
object but draws a coarse edge and leaves out what is in the cup; BiRefNet-lite draws a fine
edge around whatever stands out, often the saucer, the hand or the table too. So:

  - the edge is BiRefNet-lite's, kept inside SAM 3's cup (dilated a little), its largest piece;
  - a hole as wide as most of the cup and high in it is its opening (coffee, tea, foam seen over
    the rim) and is filled; the narrow gap in a handle stays (a saucer seen through it fools
    BiRefNet-lite, so its say does not count there);
  - the photo is flagged when BiRefNet-lite misses part of SAM 3's cup ("lite misses cup"), SAM 3
    found none, the cup is tiny or cut off by the frame. How much the two masks overlap is kept
    but is no flag: it is low whenever BiRefNet-lite takes in the saucer, and the label is
    right then.

    mug-from-photo/training/.venv/bin/python mug-from-photo/training/labeling/combine-teachers.py
"""

import json
from pathlib import Path

import numpy as np
from PIL import Image
from scipy import ndimage

HERE = Path(__file__).resolve().parents[1]
RELABEL = HERE / "data" / "relabel"
# The cup's opening (coffee, tea, foam over the rim) is a hole as wide as most of the cup and in
# its upper part; the gap in a handle is narrow and beside the body. (Measuring "the middle of
# the cup" instead was pulled toward the handle by the handle itself, and filled handle holes.)
OPENING_WIDTH = 0.35  # of the mask's width, handle included
OPENING_HIGH = 0.65  # the hole's centre within this share of the mask's height from its top
MIN_RECALL = 0.92  # BiRefNet-lite must cover this much of SAM 3's (filled) cup


def fill_opening(m):
    """Fill the holes that are the cup's opening (wide, and high in the cup); keep the others."""
    holes = ndimage.binary_fill_holes(m) & ~m
    lab, n = ndimage.label(holes)
    if not n:
        return m, 0
    xs, ys = np.nonzero(m.any(0))[0], np.nonzero(m.any(1))[0]
    width, top, height = xs[-1] - xs[0] + 1, ys[0], ys[-1] - ys[0] + 1
    out, filled = m.copy(), 0
    for k, (sy, sx) in enumerate(ndimage.find_objects(lab), 1):
        wide = (sx.stop - sx.start) >= OPENING_WIDTH * width
        high = ((sy.start + sy.stop) / 2 - top) <= OPENING_HIGH * height
        if wide and high:
            out |= lab == k
            filled += 1
    return out, filled


def main():
    items = json.loads((HERE / "teachers-labels.json").read_text())
    (RELABEL / "combined").mkdir(parents=True, exist_ok=True)
    flags = {}
    for pid, it in items.items():
        if not (RELABEL / "lite" / f"{pid}.png").exists() or not (RELABEL / "sam3" / f"{pid}.png").exists():
            it["flag"] = "no teacher mask"  # a teacher has not reached it (yet)
            flags[it["flag"]] = flags.get(it["flag"], 0) + 1
            continue
        lite = np.asarray(Image.open(RELABEL / "lite" / f"{pid}.png").convert("L")) > 127
        sam = np.asarray(Image.open(RELABEL / "sam3" / f"{pid}.png").convert("L").resize(lite.shape[::-1], Image.NEAREST)) > 127
        H, W = lite.shape
        sam_cup, opened = fill_opening(sam)
        m = (lite | (sam_cup & ~sam)) & ndimage.binary_dilation(sam_cup, iterations=max(2, H // 150))
        lab, n = ndimage.label(m)
        if n > 1:
            m = lab == (1 + int(np.argmax(ndimage.sum(m, lab, range(1, n + 1)))))
        m, filled = fill_opening(m)
        filled += opened
        recall = float((m & sam_cup).sum() / max(sam_cup.sum(), 1))
        share = float(m.mean())
        edges = int(m[0].any()) + int(m[-1].any()) + int(m[:, 0].any()) + int(m[:, -1].any())
        flag = ("no cup" if not sam.any() else "lite misses cup" if recall < MIN_RECALL else "tiny" if share < 0.02
                else "cut off" if edges >= 3 else None)
        Image.fromarray(m.astype(np.uint8) * 255).save(RELABEL / "combined" / f"{pid}.png", optimize=True)
        it.update({"agree": round(float((lite & sam).sum() / max((lite | sam).sum(), 1)), 4), "recall": round(recall, 4),
                   "share": round(share, 4), "edges": edges, "openings": filled, "flag": flag})
        flags[flag] = flags.get(flag, 0) + 1
    (HERE / "teachers-labels.json").write_text(json.dumps(items, indent=1) + "\n")
    print(len(items), "labelled;", flags)


if __name__ == "__main__":
    main()
