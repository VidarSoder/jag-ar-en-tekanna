"""The keycaps' faces as one texture: a cell per keycap top, filled with the cap's colour and its
legends drawn where the board prints them, in Noto Sans (OFL, fonts/; Noto Sans Symbols 2 and
Noto Sans Math for the keys' symbols and arrows, chosen per character). Sides of a cap sample a plain spot of its own cell, so one texture carries
every cap colour and every legend.

A key's drawing comes from its legend (keyboard/1: main, shift, extra) and a style:
  center     main large, centred in the upper part (letters, arrows)
  small      main small, centred (F-keys, Esc, nav and modifier names); "\n" breaks lines
  stack      shift above, main below, centred (number row, punctuation)
  numpad     main large on top, extra[0] small below (numpad keys with a second function)
  left       main large, at the left (a backspace arrow)
  left-small main small at the left, vertically centred (Caps Lock, Shift)
  tab        main small at the left, extra stacked at the right (Tab with its arrows)
Worn legends (the reference's `worn`: "all" or "main") are left out, as the board looks.
"""

from functools import lru_cache
from pathlib import Path

from fontTools.ttLib import TTFont
from PIL import Image, ImageDraw, ImageFont

FONTS = Path(__file__).resolve().parent / "fonts"
# In order of preference: text, then symbols (⇧ ▤ ⏎ ⌫), then math (arrows, ⊞). All OFL.
FAMILY = [FONTS / "NotoSans-SemiBold.ttf", FONTS / "NotoSansSymbols2-Regular.ttf", FONTS / "NotoSansMath-Regular.ttf"]
CMAPS = [set(TTFont(str(f)).getBestCmap()) for f in FAMILY]
PX_PER_MM = 12
PAD = 6                                                     # px of plain cap colour round each cell


@lru_cache(maxsize=None)
def _font(i, size):
    return ImageFont.truetype(str(FAMILY[i]), size)


def _runs(line):
    """The line cut into runs that one font draws, chosen per character by the fonts' own
    character maps (a font's missing-glyph box would otherwise print as a legend)."""
    runs = []
    for ch in line:
        i = next((k for k, cmap in enumerate(CMAPS) if ord(ch) in cmap or ch == " "), 0)
        if runs and runs[-1][0] == i:
            runs[-1][1] += ch
        else:
            runs.append([i, ch])
    return runs


def _text(d, xy, text, size, fill, anchor):
    lines = text.split("\n")
    lh = size * 1.05
    x, y = xy
    y -= (len(lines) - 1) * lh / 2 if anchor[1] == "m" else 0
    for i, line in enumerate(lines):
        runs = _runs(line)
        width = sum(_font(f, size).getlength(t) for f, t in runs)
        cx = x - width / 2 if anchor[0] == "m" else (x - width if anchor[0] == "r" else x)
        for f, t in runs:
            d.text((cx, y + i * lh), t, font=_font(f, size), fill=fill, anchor="l" + anchor[1])
            cx += _font(f, size).getlength(t)


def draw_cell(img, box, cap_rgb, legend, style, colour, worn):
    """box: (x0, y0, x1, y1) px of the cap's top face in the atlas."""
    x0, y0, x1, y1 = box
    d = ImageDraw.Draw(img)
    d.rectangle([x0 - PAD, y0 - PAD, x1 + PAD, y1 + PAD], fill=cap_rgb)
    if worn == "all" or not legend:
        return
    w, h = x1 - x0, y1 - y0
    u = min(w, h)                                           # the size legends scale with: a 1 u cap's top
    main = "" if worn == "main" else legend.get("main", "")
    big, mid, small = round(0.42 * u), round(0.30 * u), round(0.21 * u)
    cx = (x0 + x1) / 2
    if style == "center":
        _text(d, (cx, y0 + 0.40 * h), main, big, colour, "mm")
    elif style == "small":
        _text(d, (cx, y0 + 0.45 * h), main, small, colour, "mm")
    elif style == "stack":
        _text(d, (cx, y0 + 0.28 * h), legend.get("shift", ""), mid, colour, "mm")
        _text(d, (cx, y0 + 0.70 * h), main, mid, colour, "mm")
    elif style == "numpad":
        _text(d, (cx, y0 + 0.32 * h), main, big, colour, "mm")
        for extra in legend.get("extra", [])[:1]:
            _text(d, (cx, y0 + 0.76 * h), extra, small, colour, "mm")
    elif style == "left":
        _text(d, (x0 + 0.12 * u, y0 + 0.45 * h), main, big, colour, "lm")
    elif style == "left-small":
        _text(d, (x0 + 0.12 * u, y0 + 0.5 * h), main, small, colour, "lm")
    elif style == "tab":
        _text(d, (x0 + 0.12 * u, y0 + 0.55 * h), main, small, colour, "lm")
        for i, extra in enumerate(legend.get("extra", [])[:2]):
            _text(d, (x1 - 0.25 * u, y0 + (0.3 + 0.4 * i) * h), extra, small, colour, "mm")


def make_atlas(faces):
    """faces: list of dicts with w_mm, h_mm (the cap top), cap_rgb, legend, style, colour, worn.
    Returns the atlas image and, per face, its (u0, v0, u1, v1) in 0..1 (v down, as glTF) and a
    plain spot (u, v) for the cap's sides."""
    sizes = [(round(f["w_mm"] * PX_PER_MM), round(f["h_mm"] * PX_PER_MM)) for f in faces]
    width = 2048
    while True:                                             # shelf packing; grow the height to fit
        x = y = row_h = 0
        places = []
        for (w, h) in sizes:
            cw, ch = w + 2 * PAD, h + 2 * PAD
            if x + cw > width:
                x, y, row_h = 0, y + row_h, 0
            places.append((x + PAD, y + PAD))
            x += cw
            row_h = max(row_h, ch)
        height = y + row_h
        if height <= width:
            break
        width *= 2
    side = 1 << (max(width, height) - 1).bit_length()
    img = Image.new("RGB", (side, side), (128, 128, 128))
    out = []
    for f, (w, h), (px, py) in zip(faces, sizes, places):
        draw_cell(img, (px, py, px + w, py + h), f["cap_rgb"], f.get("legend"), f.get("style", "center"),
                  f.get("colour", (230, 230, 230)), f.get("worn"))
        out.append({"rect": (px / side, py / side, (px + w) / side, (py + h) / side),
                    "plain": ((px - PAD / 2) / side, (py - PAD / 2) / side)})
    return img, out
