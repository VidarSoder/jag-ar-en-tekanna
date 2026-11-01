"""Keys' crops from a pass-2 photo (docs/pass-two-renders.md, "render once, straighten many times"): the
board straightened through its case top's four corners (true, or moved the way the first pass misplaces
them), and each key's crop cut where its cap top lies under the true corners. So a misplaced corner moves
the crop off its cap, as it will when the first pass reads a real photo.

A scene row (scenes.jsonl) gives the corners and every key's cap top in shares of the photo; its board
(boards/<seed>.json) gives the case top's size and what each key is.
"""

import importlib.util
from pathlib import Path

import numpy as np
from PIL import Image

HERE = Path(__file__).resolve().parent


def _synth(name):
    spec = importlib.util.spec_from_file_location(name, HERE.parent / "synth" / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


straighten = _synth("straighten")
legend_layouts = _synth("legend_layouts")

LEGENDS = ("main", "shift", "altgr")
LONG_SIDE = 1536                                              # the straightened board's long side, px (second-pass.md)
MARGIN = 1.25                                                 # a crop is its cap top's box and a quarter more
SEEN = 0.5                                                    # keys less visible than this are left out


CUSTOM = "<custom>"                                           # the main legend of a cap printed with its own words or picture


def legend_of(key, which):
    """The legend `which` as the cap shows it: "" where the key's layout does not print it (the default
    layout, centre, prints the main legend alone; sets A and B were drawn so throughout) or it is worn off
    (worn "all": every legend, "main": that one). A cap whose own print (custom_of) stands where the set's
    main legend would is CUSTOM as its main legend, as is one under a sticker with a picture (personalise.py
    lays those over the legend: the set's legends are hidden); a set's legend with a small picture beside
    it stays that legend."""
    legend = key["legend"] or {}
    if key.get("stickers"):
        return CUSTOM if which == "main" else ""
    if legend.get("worn") == "all" or (legend.get("worn") == "main" and which == "main"):
        return ""
    shown = (legend.get(which) or "") if legend_layouts.drawn(legend.get("layout"), which) else ""
    return CUSTOM if which == "main" and not shown and custom_of(key) else shown


def custom_of(key):
    """What a person's own print on the cap says, for a text reader: a sticker's picture over it (as the
    cap shows), else its texts in reading order (top to bottom, then left to right, as their places put
    them), each icon as ":name:", joined by spaces; "" when there is none or it is worn off. Boards
    before personalise.py have no "custom" or "stickers"."""
    if key.get("stickers"):
        return " ".join(s["text"] if "text" in s else f":{s['icon']}:" for s in key["stickers"])
    if (key["legend"] or {}).get("worn") == "all":
        return ""
    order = {"top": 0, "center": 1, "bottom": 2}, {"left": 0, "center": 1, "right": 2}
    def place(g):
        pos = g.get("pos", "center")
        row, _, col = pos.partition("-") if pos != "center" else ("center", "", "center")
        return order[0].get(row, 1), order[1].get(col or "center", 1)
    return " ".join(g["text"] if "text" in g else f":{g['icon']}:" for g in sorted(key.get("custom") or [], key=place))


def key_boxes(row, board, photo_size, long_side=LONG_SIDE):
    """The straightened board's size, the true corners' homography (photo px -> board px), and each
    visible key's (index, cap top's box in board px)."""
    w, h = photo_size
    corners = np.asarray(row["corners"], float) * [w, h]
    size, rect = straighten.target(board["sizeMm"], long_side)
    true = straighten.homography(corners, rect)
    boxes = []
    for k in row["keys"]:
        if k["seen"] < SEEN:
            continue
        q = straighten.apply(true, np.asarray(k["top"], float) * [w, h])
        boxes.append((k["i"], (*q.min(0), *q.max(0))))
    return size, corners, rect, boxes


def crops(photo, row, board, rng, misplaced=0.5, wide=0.05, jitter=0.0, keys=None, crop=96, long_side=LONG_SIDE):
    """Some or all of a photo's visible keys cut out: [(key index, crop image)]. A share `misplaced` of
    photos is straightened through corners moved as the first pass moves them (a share `wide` of those
    with 3x the error); `jitter` moves and sizes each crop by up to that share of its key; `keys`, if
    given, is how many keys to draw (all otherwise). Each crop is drawn straight from the photo through
    the straightening (cut below; no whole straightened board is made)."""
    size, corners, rect, boxes = key_boxes(row, board, photo.size, long_side)
    used = corners
    if rng.random() < misplaced:
        used = straighten.misplace(corners, rng, 3.0 if rng.random() < wide else 1.0)
    back = np.linalg.inv(straighten.homography(used, rect))   # board px -> photo px
    if keys is not None and len(boxes) > keys:
        boxes = [boxes[i] for i in rng.choice(len(boxes), keys, replace=False)]
    return cut(photo, back, boxes, rng, jitter, crop)


def cut(photo, back, boxes, rng=None, jitter=0.0, crop=96):
    """Each (key index, box in board px) cut from the photo through `back` (board px -> photo px), its box
    and a quarter more, from a half-size copy when the key is more than twice the crop there (no aliasing)."""
    half = None
    out = []
    for i, (x0, y0, x1, y1) in boxes:
        cx, cy, bw, bh = (x0 + x1) / 2, (y0 + y1) / 2, (x1 - x0) * MARGIN, (y1 - y0) * MARGIN
        if jitter:
            cx, cy = cx + rng.uniform(-jitter, jitter) * bw, cy + rng.uniform(-jitter, jitter) * bh
            s = rng.uniform(1 - jitter, 1 + jitter)
            bw, bh = bw * s, bh * s
        m = back @ np.array([[bw / crop, 0, cx - bw / 2], [0, bh / crop, cy - bh / 2], [0, 0, 1]])   # crop px -> photo px
        ends = straighten.apply(m, [[0, crop / 2], [crop, crop / 2]])
        source = photo
        if np.linalg.norm(ends[1] - ends[0]) > 2 * crop:
            half = half or photo.reduce(2)
            source, m = half, np.diag([0.5, 0.5, 1]) @ m
        out.append((i, source.transform((crop, crop), Image.PERSPECTIVE, tuple((m / m[2, 2]).ravel()[:8]), Image.BILINEAR, fillcolor=(128, 128, 128))))
    return out
