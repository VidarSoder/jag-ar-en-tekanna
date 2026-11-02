"""Language stickers, the stickers people put on their letter keys to type another language on a board bought
for one (the owner, 2026-11-02: "one for color and one for sticker things", Swedish å/ä/ö or Cyrillic stickers on
a US board), for the key finder's boards from FIRST_SEED. On SHARE of boards one sticker set over the letter keys:

- Cyrillic (ЙЦУКЕН), Greek, or the few keys a Swedish, Norwegian or German typist adds (å ä ö, æ ø å, ü ö ä ß);
- small in a corner beside the printed letter, on clear film (the cap shows through) or on opaque paper; or
  whole-cap stickers, opaque, showing the Latin letter and the other script's over the printed legend.

Every letter is a glyph of the builder's own faces (Noto Sans has Latin, Cyrillic and Greek). Hebrew and Arabic
stickers are not drawn: no face the stickers fall back on has them, and adding one would change earlier boards.

Its own random stream, and only from FIRST_SEED: every board drawn before redraws as it was. A key another patch
changed is left alone.
"""

import random

FIRST_SEED = 620000
SHARE = 0.22
ROWS = {"D": "QWERTYUIOP", "C": "ASDFGHJKL", "B": "ZXCVBNM"}
SCRIPTS = {   # ISO position -> the sticker's letter
    "cyrillic": {**dict(zip([f"D{n:02d}" for n in range(1, 13)], "ЙЦУКЕНГШЩЗХЪ")), **dict(zip([f"C{n:02d}" for n in range(1, 12)], "ФЫВАПРОЛДЖЭ")),
                 **dict(zip([f"B{n:02d}" for n in range(1, 10)], "ЯЧСМИТЬБЮ")), "E00": "Ё"},
    "greek": {**dict(zip([f"D{n:02d}" for n in range(2, 11)], "ςΕΡΤΥΘΙΟΠ")), **dict(zip([f"C{n:02d}" for n in range(1, 10)], "ΑΣΔΦΓΗΞΚΛ")),
              **dict(zip([f"B{n:02d}" for n in range(1, 8)], "ΖΧΨΩΒΝΜ"))},
    "swedish": {"D11": "Å", "C10": "Ö", "C11": "Ä"},
    "norwegian": {"D11": "Å", "C10": "Ø", "C11": "Æ"},
    "german": {"D11": "Ü", "C10": "Ö", "C11": "Ä", "E11": "ß", "D06": "Z", "B01": "Y"},
}
WEIGHTS = {"cyrillic": 40, "greek": 14, "swedish": 22, "norwegian": 8, "german": 16}
PAPERS = ["#ffffff", "#f4f1e8", "#202020", "#f0c020", "#3060c0"]
CLEAR_INKS = ["#ffffff", "#e83030", "#2070e0", "#f0c020", "#20a050"]


def latin(iso):
    """The Latin letter a US board prints at an ISO letter position, or ''."""
    row, n = iso[0], int(iso[1:]) if iso[1:].isdigit() else 0
    return ROWS[row][n - 1] if row in ROWS and 1 <= n <= len(ROWS[row]) else ""


def language_stickers(seed, keys, taken):
    """The board's language stickers: patch entries (marks) for keys. keys: the expanded keys; taken: the ISO
    positions and ids other patches already changed."""
    if seed < FIRST_SEED:
        return []
    rand = random.Random(f"language stickers {seed}")
    if rand.random() >= SHARE:
        return []
    script = rand.choices(list(WEIGHTS), list(WEIGHTS.values()))[0]
    letters = SCRIPTS[script]
    free = {k["iso"]: k for k in keys if k.get("iso") in letters and k["iso"] not in taken and not k.get("r")
            and k.get("kind", "key") == "key" and k.get("state", "complete") == "complete"}
    if not free:
        return []
    style = rand.choices(["corner-clear", "corner-paper", "whole"], [40, 30, 30])[0]
    corner = rand.choice([[0.72, 0.72], [0.72, 0.3], [0.3, 0.72]])
    paper = rand.choice(PAPERS)
    ink = rand.choice(CLEAR_INKS) if style == "corner-clear" else ("#f4f4f4" if paper in ("#202020", "#3060c0") else "#202020")
    size = rand.uniform(0.32, 0.45) if style != "whole" else rand.uniform(0.88, 1.02)
    out = []
    for n, (iso, k) in enumerate(sorted(free.items())):
        text = letters[iso] if style != "whole" or not latin(iso) else f"{latin(iso)} {letters[iso]}"
        at = corner if style != "whole" else [0.5, 0.5]
        mark = {"kind": "sticker", "at": [round(at[0] + rand.uniform(-0.03, 0.03), 2), round(at[1] + rand.uniform(-0.03, 0.03), 2)],
                "size": round(size * rand.uniform(0.95, 1.05), 2), "colour": paper, "ink": ink, "shape": "rect", "text": text,
                "seed": seed + 700 + n}
        if style == "corner-clear":
            mark["opacity"] = round(rand.uniform(0.08, 0.25), 2)
        out.append({"iso": iso, "marks": [mark]})
    return out
