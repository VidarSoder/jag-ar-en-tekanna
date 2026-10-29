"""The builder's layout library: standard key arrays a description can name instead of listing every
key (`layout.ref`, e.g. "qmk:tkl_iso"), and the legends each language prints on them. Writes:

  layouts.json   per layout: its keys (x, y, w, h in u, top-left origin, y down, as keyboard/1),
                 each with its ISO/IEC 9995 position (`iso`, alphanumeric zone: E00-E13, D00-D13,
                 C00-C13, B99-B10, A03 the space bar; K00-K12 the function row) or a name (`id`:
                 esc, lshift, ins, kp7 ...), its role (keyboard/1 key.role) and its OEM row
  legends.json   per language: the legends at each ISO position (main, shift, altgr) and the names
                 printed on the other keys

    python3 keyboard-from-photo/description/layouts/make-layouts.py

The geometry is the standard one (keyboard-layout-editor's ANSI 104 and ISO 105 presets, QMK's
community layouts of the same names): 1 u = 19.05 mm, gaps of 0.25 u between the function-row
blocks and 0.25 u before the navigation and number blocks (full size and TKL). Legends are the
national layouts as printed (Swedish SS 66 22 41, Norwegian, Danish, German DIN 2137, US, UK);
non-alphanumeric keys print English names on every one, as most Nordic boards do.
"""

import json
from pathlib import Path

HERE = Path(__file__).resolve().parent


# --- the alphanumeric zone --------------------------------------------------------------------

def number_row(y, x0=0.0, backspace=2.0):
    keys = [k("E00", x0, y, role="alpha")]
    keys += [k(f"E{n:02d}", x0 + n, y, role="alpha") for n in range(1, 13)]
    keys.append(k("bksp", x0 + 13, y, backspace, role="modifier"))
    return keys


def top_row(y, iso, x0=0.0, last=1.5):
    keys = [k("tab", x0, y, 1.5, role="modifier")]
    keys += [k(f"D{n:02d}", x0 + 1.5 + (n - 1), y, role="alpha") for n in range(1, 13)]
    if iso:                                                  # the ISO Enter: 1.25 u wide at the top, 1.5 u over two rows
        keys.append(k("enter", x0 + 13.75, y, 1.25, 2, role="modifier", x2=-0.25, y2=0, w2=1.5, h2=1))
    else:
        keys.append(k("D13", x0 + 13.5, y, last, role="alpha"))
    return keys


def home_row(y, iso, x0=0.0):
    keys = [k("caps", x0, y, 1.75, role="modifier")]
    keys += [k(f"C{n:02d}", x0 + 1.75 + (n - 1), y, role="alpha") for n in range(1, 12)]
    if iso:
        keys.append(k("C12", x0 + 12.75, y, role="alpha"))
    else:
        keys.append(k("enter", x0 + 12.75, y, 2.25, role="modifier"))
    return keys


def bottom_letters(y, iso, x0=0.0, rshift=2.75):
    keys = [k("lshift", x0, y, 1.25 if iso else 2.25, role="modifier")]
    if iso:
        keys.append(k("B00", x0 + 1.25, y, role="alpha"))
    start = x0 + 2.25
    keys += [k(f"B{n:02d}", start + (n - 1), y, role="alpha") for n in range(1, 11)]
    keys.append(k("rshift", start + 10, y, rshift, role="modifier"))
    return keys


def space_row(y, mods, x0=0.0, space=6.25, right=None):
    """The bottom row: left modifiers (widths), the space bar, right modifiers (name, width)."""
    keys, x = [], x0
    for name, w in mods:
        keys.append(k(name, x, y, w, role="modifier"))
        x += w
    keys.append(k("A03", x, y, space, role="space"))
    x += space
    for name, w in (right or []):
        keys.append(k(name, x, y, w, role="modifier"))
        x += w
    return keys


def k(name, x, y, w=1.0, h=1.0, role="alpha", **extra):
    key = {"x": round(x, 4), "y": round(y, 4), "w": w, "h": h, "role": role, **extra}
    if name[:1] in "ABCDEK" and name[1:].isdigit():
        key["iso"] = name
    else:
        key["id"] = name
    return key


ROWS = {"K": "R5", "E": "R1", "D": "R2", "C": "R3", "B": "R4", "A": "R4"}


def rows_named(keys, rows):
    """Each key's OEM row by the y of its row (rows: {y: 'R1'})."""
    for key in keys:
        key["profileRow"] = rows.get(key["y"], "R4")
    return keys


# --- the other blocks -------------------------------------------------------------------------

def function_row(y, x0=0.0, gaps=(1.0, 0.5, 0.5), extra=()):
    keys = [k("esc", x0, y, role="modifier")]
    x = x0 + 1 + gaps[0]
    for block in range(3):
        for n in range(4):
            keys.append(k(f"K{block * 4 + n + 1:02d}", x, y, role="function"))
            x += 1
        if block < 2:
            x += gaps[block + 1]
    for name in extra:
        keys.append(k(name, x, y, role="nav"))
        x += 1
    return keys


def nav_block(x, y_fn, y):
    keys = [k(n, x + i, y_fn, role="nav") for i, n in enumerate(("prtsc", "scrlk", "pause"))]
    keys += [k(n, x + i, y, role="nav") for i, n in enumerate(("ins", "home", "pgup"))]
    keys += [k(n, x + i, y + 1, role="nav") for i, n in enumerate(("del", "end", "pgdn"))]
    keys += [k("up", x + 1, y + 3, role="nav")] + [k(n, x + i, y + 4, role="nav") for i, n in enumerate(("left", "down", "right"))]
    return keys


def numpad(x, y):
    keys = [k(n, x + i, y, role="numpad") for i, n in enumerate(("numlk", "kpslash", "kpstar", "kpminus"))]
    keys += [k(n, x + i, y + 1, role="numpad") for i, n in enumerate(("kp7", "kp8", "kp9"))] + [k("kpplus", x + 3, y + 1, 1, 2, role="numpad")]
    keys += [k(n, x + i, y + 2, role="numpad") for i, n in enumerate(("kp4", "kp5", "kp6"))]
    keys += [k(n, x + i, y + 3, role="numpad") for i, n in enumerate(("kp1", "kp2", "kp3"))] + [k("kpenter", x + 3, y + 3, 1, 2, role="numpad")]
    keys += [k("kp0", x, y + 4, 2, role="numpad"), k("kpdot", x + 2, y + 4, role="numpad")]
    return keys


FULL_MODS = [("lctrl", 1.25), ("lgui", 1.25), ("lalt", 1.25)]
FULL_RIGHT = [("ralt", 1.25), ("rgui", 1.25), ("menu", 1.25), ("rctrl", 1.25)]
WKL_MODS, WKL_RIGHT = [("lctrl", 1.5), ("gap", 1.0), ("lalt", 1.5)], [("ralt", 1.5), ("gap", 1.0), ("rctrl", 1.5)]


def tkl(iso, wkl=False):
    keys = function_row(0) + number_row(1.25) + top_row(2.25, iso) + home_row(3.25, iso) + bottom_letters(4.25, iso)
    if wkl:
        keys += space_row(5.25, WKL_MODS, space=7, right=WKL_RIGHT)
    else:
        keys += space_row(5.25, FULL_MODS, right=FULL_RIGHT)
    keys += nav_block(15.25, 0, 1.25)
    return rows_named([q for q in keys if q.get("id") != "gap"], {0: "R5", 1.25: "R1", 2.25: "R2", 3.25: "R3", 4.25: "R4", 5.25: "R4", 6.25: "R4"})


def fullsize(iso):
    return rows_named(tkl(iso) + numpad(18.5, 1.25), {0: "R5", 1.25: "R1", 2.25: "R2", 3.25: "R3", 4.25: "R4", 5.25: "R4", 6.25: "R4"})


def seventy_five(iso):
    keys = function_row(0, gaps=(0.0, 0.0, 0.0), extra=("prtsc", "del")) + number_row(1) + [k("home", 15, 1, role="nav")]
    keys += top_row(2, iso) + [k("pgup", 15, 2, role="nav")] + home_row(3, iso) + [k("pgdn", 15, 3, role="nav")]
    keys += bottom_letters(4, iso, rshift=1.75) + [k("up", 14, 4, role="nav"), k("end", 15, 4, role="nav")]
    keys += space_row(5, FULL_MODS, right=[("ralt", 1), ("fn", 1), ("rctrl", 1)]) + [k(n, 13 + i, 5, role="nav") for i, n in enumerate(("left", "down", "right"))]
    return rows_named(keys, {0: "R5", 1: "R1", 2: "R2", 3: "R3", 4: "R4", 5: "R4"})


def sixty_five(iso, blocker=False):
    keys = number_row(0) + [k("del", 15, 0, role="nav")]
    keys += top_row(1, iso) + [k("pgup", 15, 1, role="nav")] + home_row(2, iso) + [k("pgdn", 15, 2, role="nav")]
    keys += bottom_letters(3, iso, rshift=1.75) + [k("up", 14, 3, role="nav"), k("end", 15, 3, role="nav")]
    right = [("ralt", 1.25), ("rctrl", 1.25)] if blocker else [("ralt", 1), ("fn", 1), ("rctrl", 1)]
    keys += space_row(4, FULL_MODS, right=right) + [k(n, 13 + i, 4, role="nav") for i, n in enumerate(("left", "down", "right"))]
    return rows_named(keys, {0: "R1", 1: "R2", 2: "R3", 3: "R4", 4: "R4"})


def sixty(iso):
    keys = number_row(0) + top_row(1, iso) + home_row(2, iso) + bottom_letters(3, iso) + space_row(4, FULL_MODS, right=FULL_RIGHT)
    return rows_named(keys, {0: "R1", 1: "R2", 2: "R3", 3: "R4", 4: "R4"})


def hhkb():
    r"""The Happy Hacking layout: Esc and \ ` on the number row, Delete where Backspace is, Control
    where Caps Lock is, no arrows, two GUI keys flanking a 6 u space bar."""
    keys = [k("esc", 0, 0, role="modifier")] + [k(f"E{n:02d}", n, 0, role="alpha") for n in range(1, 13)]
    keys += [k("E13", 13, 0, role="alpha"), k("E00", 14, 0, role="alpha")]
    keys += [k("tab", 0, 1, 1.5, role="modifier")] + [k(f"D{n:02d}", 1.5 + n - 1, 1, role="alpha") for n in range(1, 13)]
    keys += [k("bksp", 13.5, 1, 1.5, role="modifier")]
    keys += [k("lctrl", 0, 2, 1.75, role="modifier")] + [k(f"C{n:02d}", 1.75 + n - 1, 2, role="alpha") for n in range(1, 12)]
    keys += [k("enter", 12.75, 2, 2.25, role="modifier")]
    keys += bottom_letters(3, False, rshift=1.75) + [k("fn", 14, 3, role="modifier")]
    keys += [k("lalt", 1.5, 4, role="modifier"), k("lgui", 2.5, 4, 1.5, role="modifier"), k("A03", 4, 4, 6, role="space"),
             k("rgui", 10, 4, 1.5, role="modifier"), k("ralt", 11.5, 4, role="modifier")]
    return rows_named(keys, {0: "R1", 1: "R2", 2: "R3", 3: "R4", 4: "R4"})


def ortho_4x12():
    names = [["tab", "D01", "D02", "D03", "D04", "D05", "D06", "D07", "D08", "D09", "D10", "bksp"],
             ["esc", "C01", "C02", "C03", "C04", "C05", "C06", "C07", "C08", "C09", "C10", "C11"],
             ["lshift", "B01", "B02", "B03", "B04", "B05", "B06", "B07", "B08", "B09", "B10", "enter"],
             ["fn", "lctrl", "lalt", "lgui", "lower", "A03", "A03b", "raise", "left", "down", "up", "right"]]
    keys = []
    for y, row in enumerate(names):
        for x, n in enumerate(row):
            role = "alpha" if n[:1] in "BCD" and n[1:].isdigit() else ("space" if n.startswith("A03") else "modifier")
            keys.append(k(n if n != "A03b" else "space2", x, y, role=role))
    return rows_named(keys, {0: "R2", 1: "R3", 2: "R4", 3: "R4"})


LAYOUTS = {
    "qmk:fullsize_ansi": fullsize(False), "qmk:fullsize_iso": fullsize(True),
    "qmk:tkl_ansi": tkl(False), "qmk:tkl_iso": tkl(True), "qmk:tkl_ansi_wkl": tkl(False, wkl=True), "qmk:tkl_iso_wkl": tkl(True, wkl=True),
    "qmk:75_ansi": seventy_five(False), "qmk:75_iso": seventy_five(True),
    "qmk:65_ansi": sixty_five(False), "qmk:65_iso": sixty_five(True),
    "qmk:65_ansi_blocker": sixty_five(False, True), "qmk:65_iso_blocker": sixty_five(True, True),
    "qmk:60_ansi": sixty(False), "qmk:60_iso": sixty(True), "qmk:60_hhkb": hhkb(), "qmk:ortho_4x12": ortho_4x12(),
}


# --- the legends -----------------------------------------------------------------------------

LETTERS = {"D": "QWERTYUIOP", "C": "ASDFGHJKL", "B": "ZXCVBNM"}


def letters(qwertz=False):
    out = {}
    for row, chars in LETTERS.items():
        for n, c in enumerate(chars, start=1):
            out[f"{row}{n:02d}"] = {"main": c}
    if qwertz:
        out["D06"], out["B01"] = {"main": "Z"}, {"main": "Y"}
    return out


def table(rows):
    """{iso: 'main shift altgr'} -> legends (blank parts left out)."""
    out = {}
    for iso, text in rows.items():
        parts = text.split(" ")
        out[iso] = {k: v for k, v in zip(("main", "shift", "altgr"), parts) if v and v != "-"}
    return out


DIGITS = {f"E{n:02d}": str(n % 10) for n in range(1, 11)}
US = table({"E13": "\\ |", "E00": "` ~", "E01": "1 !", "E02": "2 @", "E03": "3 #", "E04": "4 $", "E05": "5 %", "E06": "6 ^", "E07": "7 &", "E08": "8 *",
            "E09": "9 (", "E10": "0 )", "E11": "- _", "E12": "= +", "D11": "[ {", "D12": "] }", "D13": "\\ |", "C10": "; :", "C11": "' \"",
            "B08": ", <", "B09": ". >", "B10": "/ ?"})
GB = {**US, **table({"E00": "` ¬ ¦", "E02": "2 \"", "E03": "3 £", "C11": "' @", "C12": "# ~", "B00": "\\ |"})}
SV = table({"E00": "§ ½", "E01": "1 !", "E02": "2 \" @", "E03": "3 # £", "E04": "4 ¤ $", "E05": "5 % €", "E06": "6 &", "E07": "7 / {",
            "E08": "8 ( [", "E09": "9 ) ]", "E10": "0 = }", "E11": "+ ? \\", "E12": "´ `", "D11": "Å", "D12": "¨ ^ ~", "C10": "Ö", "C11": "Ä",
            "C12": "' *", "B00": "< > |", "B08": ", ;", "B09": ". :", "B10": "- _"})
NB = {**SV, **table({"E00": "| §", "E11": "+ ?", "E12": "\\ ` ´", "C10": "Ø", "C11": "Æ"})}
DA = {**SV, **table({"E00": "½ §", "E11": "+ ?", "E12": "´ ` |", "C10": "Æ", "C11": "Ø"})}
DE = table({"E00": "^ °", "E01": "1 !", "E02": "2 \" ²", "E03": "3 § ³", "E04": "4 $", "E05": "5 %", "E06": "6 &", "E07": "7 / {",
            "E08": "8 ( [", "E09": "9 ) ]", "E10": "0 = }", "E11": "ß ? \\", "E12": "´ `", "D11": "Ü", "D12": "+ * ~", "C10": "Ö", "C11": "Ä",
            "C12": "# '", "B00": "< > |", "B08": ", ;", "B09": ". :", "B10": "- _"})
for t in (SV, NB, DA, DE):
    t["D03"] = {"main": "E", "altgr": "€"}
SV["B07"] = NB["B07"] = DA["B07"] = {"main": "M", "altgr": "µ"}
NAMES = {"esc": "Esc", "bksp": "⟵", "tab": "Tab ↹", "caps": "Caps Lock", "enter": "Enter ↵", "lshift": "⇧ Shift", "rshift": "⇧ Shift",
         "lctrl": "Ctrl", "rctrl": "Ctrl", "lalt": "Alt", "ralt": "Alt Gr", "lgui": "⊞", "rgui": "⊞", "menu": "▤", "fn": "Fn",
         "prtsc": "PrtSc", "scrlk": "ScrLk", "pause": "Pause", "ins": "Ins", "home": "Home", "pgup": "PgUp", "del": "Del", "end": "End",
         "pgdn": "PgDn", "up": "↑", "left": "←", "down": "↓", "right": "→", "numlk": "Num", "kpslash": "/", "kpstar": "*", "kpminus": "-",
         "kpplus": "+", "kpenter": "Enter", "kpdot": ",", "kp0": "0", "kp1": "1", "kp2": "2", "kp3": "3", "kp4": "4", "kp5": "5",
         "kp6": "6", "kp7": "7", "kp8": "8", "kp9": "9", "lower": "Lower", "raise": "Raise", "space2": ""}
FUNCTION = {f"K{n:02d}": {"main": f"F{n}"} for n in range(1, 13)}
LEGENDS = {
    "en-US": {**letters(), **US, **FUNCTION}, "en-GB": {**letters(), **GB, **FUNCTION},
    "sv-SE": {**letters(), **SV, **FUNCTION}, "nb-NO": {**letters(), **NB, **FUNCTION}, "da-DK": {**letters(), **DA, **FUNCTION},
    "de-DE": {**letters(qwertz=True), **DE, **FUNCTION},
}
ALIASES = {"sv": "sv-SE", "fi": "sv-SE", "fi-FI": "sv-SE", "nb": "nb-NO", "no": "nb-NO", "nn-NO": "nb-NO", "da": "da-DK", "de": "de-DE",
           "en": "en-US", "nordic": "sv-SE"}


def main():
    (HERE / "layouts.json").write_text(json.dumps({"about": "Standard key arrays for layout.ref (make-layouts.py).", "layouts": LAYOUTS},
                                                  indent=1, ensure_ascii=False) + "\n")
    (HERE / "legends.json").write_text(json.dumps({"about": "Legends per language at ISO positions, and the names on the other keys (make-layouts.py).",
                                                   "byLanguage": LEGENDS, "aliases": ALIASES, "names": NAMES}, indent=1, ensure_ascii=False) + "\n")
    for name, keys in LAYOUTS.items():
        print(name, len(keys))


if __name__ == "__main__":
    main()
