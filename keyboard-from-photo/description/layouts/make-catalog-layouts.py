"""The owner's keyboard catalogue (training/sources/keyboard-catalog-2026-11-01.csv) as layouts the
builder can draw: catalog-layouts.json, for the synthetic photos (training/synth/catalog_layouts.py).

The catalogue names a QMK folder (`variant`) for 3,402 custom boards. For each, QMK's own data (the
keyboard.json / info.json files from keyboards/ down to the folder, merged as QMK merges them, GPL-2.0)
gives the physical layouts: every key's place, size and rotation in u. The board's default keymap gives
what each key does, and from that its ISO/IEC 9995 position or name (`iso`, `id`) as layouts.json has
them, so the builder prints the legends of the description's language on it as on the standard layouts
(a Swedish ISO board gets Å Ä Ö); a key with no standard place keeps the keymap's own legend (Lower,
F13, a macro: blank). Where no keymap is found, the layout's `label` fields are read the same way.

Per board, at most two layouts: its ANSI one and, where the board has it, its ISO one (QMK's layout
names first, the key shapes second). A layout whose keys overlap (a superset "LAYOUT_all" drawing two
options in one place) is never taken. Identical key arrays are kept once, with every board that has
them. A keymap is sometimes another option's (an ANSI keymap on the ISO layout): ISO Enter, ISO # and
the key by left Shift are then put right by their shapes (iso_shapes). Each layout's form comes from its
keys (ANSI or ISO by the key shapes alone; the size by the F-row, number row, navigation and number
blocks and the width; a gap between halves) and its size is checked against two witnesses, the
catalogue's form_factor and QMK's layout name: all are written, and the factory labels a size only where
the keys and a witness agree.

    git clone (sparse, pinned): see QMK_COMMIT below; the files live on the SSD, outside the repository
    mug-from-photo/training/.venv/bin/python keyboard-from-photo/description/layouts/make-catalog-layouts.py [--qmk DIR]

Writes catalog-layouts.json: {about, source, layouts: {ref: {name, form, boards, keys}}}, ref
"qmk:keyboards/<folder>/<LAYOUT macro>" of the first board that has it. The catalogue's pictures are
reference only and are not read here.
"""

import argparse
import csv
import importlib.util
import json
import re
import subprocess
from collections import Counter
from pathlib import Path

HERE = Path(__file__).resolve().parent
PART = HERE.parents[1]
CATALOG = PART / "training" / "sources" / "keyboard-catalog-2026-11-01.csv"
OUT = HERE / "catalog-layouts.json"
QMK_DIR = Path("/Volumes/SSD/seetangent/qmk_firmware")      # git clone, sparse: keyboards/**/{info,keyboard}.json, keymaps/default
QMK_REPO = "https://github.com/qmk/qmk_firmware"
QMK_COMMIT = "f5db962110615fd263c3ebf9f0402e7c2b08fbe4"     # master, 2026-10-30: the commit make-products.py pins

# make-products.py's keymap reading, reused as it is (keycode -> legend and role, the keymap's base layer)
_spec = importlib.util.spec_from_file_location("make_products", HERE / "make-products.py")
products = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(products)

# --- a keycode -> its standard place (layouts.json's iso / id) --------------------------------------

LETTERS = {**{c: f"D{i + 1:02d}" for i, c in enumerate("QWERTYUIOP")}, **{c: f"C{i + 1:02d}" for i, c in enumerate("ASDFGHJKL")},
           **{c: f"B{i + 1:02d}" for i, c in enumerate("ZXCVBNM")}}
PLACE = {**{f"KC_{c}": iso for c, iso in LETTERS.items()},
         **{f"KC_{d}": f"E{(int(d) or 10):02d}" for d in "1234567890"},
         **{f"KC_F{n}": f"K{n:02d}" for n in range(1, 13)},
         "KC_GRV": "E00", "KC_GRAVE": "E00", "QK_GESC": "esc", "KC_GESC": "esc", "KC_MINS": "E11", "KC_MINUS": "E11",
         "KC_EQL": "E12", "KC_EQUAL": "E12", "KC_LBRC": "D11", "KC_RBRC": "D12", "KC_BSLS": "D13", "KC_SCLN": "C10",
         "KC_QUOT": "C11", "KC_NUHS": "C12", "KC_NUBS": "B00", "KC_COMM": "B08", "KC_DOT": "B09", "KC_SLSH": "B10",
         "KC_INT3": "E13", "KC_JYEN": "E13", "KC_SPC": "A03", "KC_SPACE": "A03",
         "KC_ESC": "esc", "KC_ESCAPE": "esc", "KC_BSPC": "bksp", "KC_BACKSPACE": "bksp", "KC_TAB": "tab", "KC_CAPS": "caps",
         "KC_ENT": "enter", "KC_ENTER": "enter", "KC_LSFT": "lshift", "KC_RSFT": "rshift", "KC_LCTL": "lctrl", "KC_RCTL": "rctrl",
         "KC_LALT": "lalt", "KC_LOPT": "lalt", "KC_RALT": "ralt", "KC_ROPT": "ralt", "KC_ALGR": "ralt", "KC_LGUI": "lgui",
         "KC_LWIN": "lgui", "KC_LCMD": "lgui", "KC_RGUI": "rgui", "KC_RWIN": "rgui", "KC_RCMD": "rgui", "KC_APP": "menu",
         "KC_MENU": "menu", "KC_PSCR": "prtsc", "KC_SCRL": "scrlk", "KC_SLCK": "scrlk", "KC_PAUS": "pause", "KC_INS": "ins",
         "KC_HOME": "home", "KC_PGUP": "pgup", "KC_DEL": "del", "KC_END": "end", "KC_PGDN": "pgdn", "KC_UP": "up",
         "KC_LEFT": "left", "KC_DOWN": "down", "KC_RGHT": "right", "KC_RIGHT": "right", "KC_NUM": "numlk", "KC_NLCK": "numlk",
         "KC_PSLS": "kpslash", "KC_PAST": "kpstar", "KC_PMNS": "kpminus", "KC_PPLS": "kpplus", "KC_PENT": "kpenter",
         "KC_PDOT": "kpdot", **{f"KC_P{d}": f"kp{d}" for d in "0123456789"}}
# a keymap's layer keys whose caps print a name layouts.json knows
LAYER_ID = {"LOWER": "lower", "RAISE": "raise", "FN": "fn", "FN1": "fn", "_FN": "fn", "FUNC": "fn"}
# a layout's own `label` (QMK info.json) -> the keycode it stands for, when no keymap is found
LABEL_CODE = {"ESC": "KC_ESC", "ESCAPE": "KC_ESC", "TAB": "KC_TAB", "CAPS": "KC_CAPS", "CAPS LOCK": "KC_CAPS", "CAPSLOCK": "KC_CAPS",
              "ENTER": "KC_ENT", "RETURN": "KC_ENT", "BACKSPACE": "KC_BSPC", "BKSP": "KC_BSPC", "BSPC": "KC_BSPC", "SPACE": "KC_SPC",
              "SPC": "KC_SPC", "DEL": "KC_DEL", "DELETE": "KC_DEL", "INS": "KC_INS", "INSERT": "KC_INS", "HOME": "KC_HOME",
              "END": "KC_END", "PGUP": "KC_PGUP", "PAGE UP": "KC_PGUP", "PGDN": "KC_PGDN", "PAGE DOWN": "KC_PGDN", "MENU": "KC_APP",
              "APP": "KC_APP", "PRTSC": "KC_PSCR", "PRINT SCREEN": "KC_PSCR", "SCROLL LOCK": "KC_SCRL", "PAUSE": "KC_PAUS",
              "NUM LOCK": "KC_NUM", "NUM": "KC_NUM", "FN": "MO(FN)", "←": "KC_LEFT", "→": "KC_RGHT", "↑": "KC_UP", "↓": "KC_DOWN",
              "LEFT": "KC_LEFT", "RIGHT": "KC_RGHT", "UP": "KC_UP", "DOWN": "KC_DOWN", "~": "KC_GRV", "`": "KC_GRV", "-": "KC_MINS",
              "_": "KC_MINS", "=": "KC_EQL", "+": "KC_EQL", "[": "KC_LBRC", "{": "KC_LBRC", "]": "KC_RBRC", "}": "KC_RBRC",
              "\\": "KC_BSLS", "|": "KC_BSLS", ";": "KC_SCLN", ":": "KC_SCLN", "'": "KC_QUOT", '"': "KC_QUOT", ",": "KC_COMM",
              "<": "KC_COMM", ".": "KC_DOT", ">": "KC_DOT", "/": "KC_SLSH", "?": "KC_SLSH", "#": "KC_NUHS"}
SIDED = {"SHIFT": ("KC_LSFT", "KC_RSFT"), "CTRL": ("KC_LCTL", "KC_RCTL"), "CONTROL": ("KC_LCTL", "KC_RCTL"), "ALT": ("KC_LALT", "KC_RALT"),
         "WIN": ("KC_LGUI", "KC_RGUI"), "GUI": ("KC_LGUI", "KC_RGUI"), "SUPER": ("KC_LGUI", "KC_RGUI"), "CMD": ("KC_LGUI", "KC_RGUI"),
         "OS": ("KC_LGUI", "KC_RGUI"), "META": ("KC_LGUI", "KC_RGUI")}
# the catalogue's form_factor -> the reader's size (vocab.json "size"), as gold counts sizes
CATALOG_SIZE = {"full_size": "100", "96_percent": "other", "tkl": "tkl", "75_percent": "75", "65_percent": "65",
                "alice_70_percent": "other", "60_percent": "60", "40_percent": "40", "split": "other", "ortholinear": "other",
                "numpad_macropad": "other"}


def loose_json(text):
    """QMK's JSON as its tools read it (hjson): // and /* */ comments, trailing commas, stray escapes."""
    out, i, n, string = [], 0, len(text), False
    while i < n:
        ch = text[i]
        if string:
            if ch == "\\" and i + 1 < n:
                out.append(text[i:i + 2] if text[i + 1] in '"\\/bfnrtu' else "\\\\" + text[i + 1])
                i += 2
                continue
            string = ch != '"'
        elif ch == '"':
            string = True
        elif text.startswith("//", i):
            i = text.find("\n", i)
            i = n if i < 0 else i
            continue
        elif text.startswith("/*", i):
            i = text.find("*/", i + 2) + 2
            continue
        out.append(ch)
        i += 1
    return json.loads(re.sub(r",(\s*[}\]])", r"\1", "".join(out)))


def merged(qmk, folder):
    """QMK's data for a folder: every info.json / keyboard.json from keyboards/ down, the deeper ones
    winning (a layout is taken whole from the deepest file that has it)."""
    data, path = {}, qmk / "keyboards"
    for part in [""] + folder.split("/"):
        path = path / part if part else path
        for name in ("info.json", "keyboard.json"):
            if (path / name).exists():
                d = loose_json((path / name).read_text())
                layouts = {**data.get("layouts", {}), **d.get("layouts", {})}
                data = {**data, **d, "layouts": layouts,
                        "layout_aliases": {**data.get("layout_aliases", {}), **d.get("layout_aliases", {})}}
    return data


def keymap_of(qmk, folder):
    """The nearest default keymap (the folder's own, else a parent's)."""
    path = qmk / "keyboards" / folder
    while path != qmk / "keyboards":
        for name in ("keymap.c", "keymap.json"):
            if (path / "keymaps" / "default" / name).exists():
                return path / "keymaps" / "default" / name
        path = path.parent
    return None


def codes_by_matrix(qmk, folder, data):
    """Each matrix position's base-layer keycode from the default keymap, the #define aliases, where the
    legends came from, and the keymap's layout macro."""
    path = keymap_of(qmk, folder)
    if path is None:
        return {}, {}, "none", None
    try:
        macro, codes, aliases = products.base_layer(path)
    except Exception:                                         # noqa: BLE001 - a keymap the plain reader cannot follow
        return {}, {}, "unreadable", None
    macro = data.get("layout_aliases", {}).get(macro, macro)
    layout = data["layouts"].get(macro) or next((l for l in data["layouts"].values() if len(l["layout"]) == len(codes)), None)
    if layout is None or len(layout["layout"]) != len(codes):
        return {}, {}, "unmatched", None
    return {tuple(k["matrix"]): c for k, c in zip(layout["layout"], codes) if "matrix" in k}, aliases, "keymap", macro


def label_code(label, x, middle):
    t = re.sub(r"\s+", " ", str(label).strip()).upper()
    if not t:
        return None
    for word, (left, right) in SIDED.items():
        if t in (word, "L" + word, "R" + word, "LEFT " + word, "RIGHT " + word, word.title().upper()):
            return right if t.startswith("R") or (not t.startswith("L") and x > middle) else left
    if re.fullmatch(r"[A-Z0-9]", t):
        return f"KC_{t}"
    if re.fullmatch(r"F([1-9]|1[0-2])", t):
        return f"KC_{t}"
    first = t.split("\n")[0].split(" ")[0] if len(t) > 1 and t not in LABEL_CODE else t
    return LABEL_CODE.get(t) or LABEL_CODE.get(first)


def place(code, aliases):
    """A keycode -> ('iso' | 'id', value) for a standard place, else None; mod-taps by their tap."""
    code = aliases.get(code, code).strip()
    for pattern in (r"^\w+_T\((.+)\)$", r"^MT\([^,]+,\s*(.+)\)$", r"^LT\([^,]+,\s*(.+)\)$"):
        m = re.match(pattern, code)
        if m:
            return place(m.group(1), aliases)
    m = re.match(r"^(?:MO|TT|OSL|LT)\(\s*(\w+)", code)
    if m:
        name = m.group(1).upper().lstrip("_")
        layer = LAYER_ID.get(name) or ("fn" if "FN" in name or "FUNC" in name else "lower" if "LOW" in name else "raise" if "RAI" in name else None)
        return ("id", layer) if layer else None
    if code in ("FN_MO13", "FN_MO23", "KC_FN", "MO_FN"):
        return "id", "fn"
    p = PLACE.get(code) or PLACE.get("KC_" + code)
    if p is None:
        return None
    return ("iso", p) if re.fullmatch(r"[A-EK][0-9]{2}", p) else ("id", p)


# --- a layout's keys and form -------------------------------------------------------------------------

def overlaps(keys):
    """Two keys in one place (an option drawn over another): rectangles of unrotated keys overlapping by
    more than a sliver."""
    flat = [k for k in keys if not k.get("r")]
    for i, a in enumerate(flat):
        for b in flat[i + 1:]:
            dx = min(a["x"] + a["w"], b["x"] + b["w"]) - max(a["x"], b["x"])
            dy = min(a["y"] + a["h"], b["y"] + b["h"]) - max(a["y"], b["y"])
            if dx > 0.1 and dy > 0.1:
                return True
    return False


def halves_gap(keys):
    """The gap (u) between a left and a right group of keys, cut somewhere in the middle 40 % of the
    board: a split board's halves (keys taken at their unturned places)."""
    width = max(k["x"] + k["w"] for k in keys)
    best = 0.0
    for cut in [width * f / 40 for f in range(12, 29)]:
        left = [k["x"] + k["w"] for k in keys if k["x"] + k["w"] / 2 < cut]
        right = [k["x"] for k in keys if k["x"] + k["w"] / 2 >= cut]
        if left and right:
            best = max(best, min(right) - max(left))
    return best


def row_of(y, rows):
    return min(rows, key=lambda r: abs(r - y))


def name_size(macro):
    """The size QMK's layout name says (LAYOUT_65_ansi_blocker -> 65), or None."""
    m = macro.lower()
    for pattern, size in ((r"fullsize|full_size|(^|_)104|(^|_)105", "100"), (r"(^|_)tkl|(^|_)87|(^|_)88|(^|_)80_", "tkl"),
                          (r"(^|_)75(_|$)", "75"), (r"(^|_)65(_|$)|(^|_)68(_|$)", "65"), (r"(^|_)60(_|$)|(^|_)64(_|$)", "60"),
                          (r"(^|_)40(_|$)|ortho_4x12", "40"), (r"alice|arisu|(^|_)96(_|$)|1800|(^|_)98(_|$)|ortho|split", "other")):
        if re.search(pattern, m):
            return size
    return None


def iso_by_shape(keys, at):
    """ISO by the keys' shapes alone (a keymap may be another option's): a tall Enter at the end of the D
    row, or a 1u key left of Z with a Shift of 1-1.5u left of it."""
    flat = [k for k in keys if not k.get("r")]
    if "D12" in at:
        d = at["D12"]
        if any(1.75 <= k["h"] <= 2.25 and 1.0 <= k["w"] <= 1.5 and abs(k["y"] - d["y"]) < 0.1
               and d["x"] + d["w"] - 0.3 <= k["x"] <= d["x"] + d["w"] + 1.05 for k in flat):
            return True
    def left_of(key):                                         # the key touching this one's left edge, on its row
        return next((k for k in flat if abs(k["y"] - key["y"]) < 0.1 and abs(k["x"] + k["w"] - key["x"]) < 0.05), None)
    if "B01" in at:
        b00 = left_of(at["B01"])
        shift = left_of(b00) if b00 is not None and b00["w"] == 1 else None
        return shift is not None and 1.0 <= shift["w"] <= 1.5
    return False


def form_of(keys, catalog_form, macro):
    """The layout's form from its keys: standard (ansi, iso, none), size (vocab.json's names), split,
    arrangement. The size is told by the blocks present (F-row, number row, navigation, number pad) and
    the width; it is checked against the catalogue's form_factor and QMK's layout name, the two other
    witnesses (sizeAgrees: the keys and at least one of them say the same)."""
    width = max(k["x"] + k["w"] for k in keys)
    n = len(keys)
    places = {k.get("iso") or k.get("id") for k in keys} - {None}
    letter_rows = {p[0] for p in places if re.fullmatch(r"[A-EK][0-9]{2}", p)}
    split = halves_gap(keys) >= 0.75 and catalog_form != "alice_70_percent" and not re.search(r"alice|arisu", macro.lower())
    enter = next((k for k in keys if k.get("id") == "enter"), None)
    at = {k.get("iso"): k for k in keys if k.get("iso")}
    column = [at[p]["x"] for p in ("D01", "C01", "B01") if p in at and not at[p].get("r")]
    grid = len({round(k["x"] % 1, 2) for k in keys if k["w"] == 1}) <= 1
    unstaggered = n >= 20 and (grid or (len(column) == 3 and max(column) - min(column) < 0.1))   # Q, A, Z in one column
    top = [at[f"D{i:02d}"]["y"] for i in range(1, 6) if f"D{i:02d}" in at]
    ortho = unstaggered and not split and (grid or max(top) - min(top) < 0.1)
    columns = unstaggered and not ortho                       # column-staggered, one piece or halves close together
    iso = iso_by_shape(keys, at)
    alphas = sum(1 for p in places if re.fullmatch(r"[BCD][0-9]{2}", p))
    standard = "none" if split or ortho or columns or alphas < 20 else ("iso" if iso else "ansi")
    numpad = sum(1 for p in places if p.startswith("kp")) >= 10
    nav = len({"ins", "home", "pgup", "del", "end", "pgdn"} & places) >= 4
    frow, numbers = "K" in letter_rows, "E" in letter_rows
    rows = len({round(k["y"]) for k in keys if not k.get("r")})
    if standard == "none":
        size = "40" if ortho and rows == 4 and 11.5 <= width <= 12.5 else "other"
    elif numpad:
        size = "100" if width >= 21 else "other"               # 96 % and 1800: gold counts them as other
    elif frow:
        size = "tkl" if nav and width >= 17.5 else ("75" if 15 <= width <= 17 else "other")
    elif numbers:
        size = "60" if 14.75 <= width <= 15.5 else ("65" if 15.75 <= width <= 17.75 else "other")
    else:
        size = "40" if 11 <= width <= 13.75 else "other"
    witnesses = {CATALOG_SIZE.get(catalog_form), name_size(macro)} - {None}
    return {"standard": standard, "size": size, "split": "split" if split else "unibody",
            "arrangement": "ortholinear" if ortho else ("column-stagger" if split or columns else "row-stagger"),
            "keys": n, "widthU": round(width, 3), "catalogForm": catalog_form or None, "nameSize": name_size(macro),
            "sizeAgrees": size in witnesses and not (catalog_form == "split" and not split and name_size(macro) != size)}


GENERIC = {"100": "fullsize", "tkl": "tkl", "75": "75", "65": "65", "60": "60"}


def generic_ref(keys, form):
    """The standard layout (layouts.json) a reading names this one by, as gold names an ordinary board:
    only where its size is agreed and its standard is ANSI or ISO; WKL, blocker and HHKB variants told
    by their keys."""
    size, std = form["size"], form["standard"]
    if not form["sizeAgrees"] or size not in GENERIC or std == "none":
        return None
    at = {k.get("iso") or k.get("id"): k for k in keys}
    if size == "60" and "caps" not in at and "lctrl" in at and "C01" in at and at["lctrl"]["y"] == at["C01"]["y"]:
        return "qmk:60_hhkb"
    ref = f"qmk:{GENERIC[size]}_{std}"
    if size == "tkl" and "lgui" not in at and "lctrl" in at and at["lctrl"]["w"] >= 1.5:
        ref += "_wkl"
    if size == "65" and "left" in at:
        row = [k for k in keys if abs(k["y"] - at["left"]["y"]) < 0.3 and k["x"] < at["left"]["x"]]
        if row and at["left"]["x"] - max(k["x"] + k["w"] for k in row) >= 0.4:
            ref += "_blocker"
    return ref


def key_array(layout, codes, aliases):
    """QMK layout keys -> layouts.json keys: x, y, w, h (r, rx, ry), role, iso or id, its own legend where
    no standard place prints one, profileRow by row."""
    raw = layout["layout"]
    middle = max(k["x"] + k.get("w", 1) for k in raw) / 2
    keys, used = [], set()
    for k in raw:
        key = {"x": k["x"], "y": k["y"], "w": k.get("w", 1), "h": k.get("h", 1)}
        for f in ("r", "rx", "ry"):
            if f in k:
                key[f] = k[f]
        code = codes.get(tuple(k.get("matrix", ())))
        if code is None and "label" in k:
            code = label_code(k["label"], k["x"], middle)
        main, shift, role = products.keycode(code, aliases) if code else ("", None, "modifier")
        where = place(code, aliases) if code else None
        if where and where[1] in used:                          # a second space bar, Shift or Fn: no second standard place
            where = ("id", "space2") if where[1] == "A03" and "space2" not in used else None
        if where:
            used.add(where[1])
            key[where[0]] = where[1]
            role = "space" if where[1] in ("A03", "space2") else role
        elif main or shift:
            key["legend"] = {"main": main, **({"shift": shift} if shift else {})}
        key["role"] = role if code else ("space" if key["w"] >= 3 else "alpha")
        if key["w"] == 1.25 and key["h"] == 2 and key.get("id") == "enter":   # QMK's ISO Enter: its top reaches 0.25u left
            key.update({"x2": -0.25, "y2": 0, "w2": 1.5, "h2": 1})
        keys.append(key)
    return keys


def iso_shapes(keys):
    """An ISO board read through an ANSI keymap (codes matched by matrix position) prints \\ on its tall
    Enter and Enter on the key left of it. The shapes decide: a key 1.25-1.5u wide and about 2u tall at
    the right end of the D and C rows is the ISO Enter, the 1u key left of its lower half is C12, and a 1u
    key right of a short left Shift is B00. The other way round, an ISO keymap on an ANSI board puts # on
    the D row's wide backslash key: that key is D13."""
    at = {k.get("iso") or k.get("id"): k for k in keys}
    if "D12" in at:
        d = at["D12"]
        tall = next((k for k in keys if 1.75 <= k["h"] <= 2.25 and 1.0 <= k["w"] <= 1.5 and abs(k["y"] - d["y"]) < 0.1
                     and d["x"] + d["w"] - 0.3 <= k["x"] <= d["x"] + d["w"] + 1.05 and not k.get("r")), None)
        if tall is not None and tall.get("id") != "enter":
            beside = at.get("enter")
            for k in (tall, beside):
                if k is not None:
                    for f in ("iso", "id", "legend"):
                        k.pop(f, None)
            tall.update({"id": "enter", "role": "modifier"})
            if tall["w"] == 1.25:
                tall.update({"x2": -0.25, "y2": 0, "w2": 1.5, "h2": 1})
            if beside is not None and abs(beside["y"] - d["y"] - 1) < 0.1 and beside["w"] == 1 and "C12" not in at:
                beside.update({"iso": "C12", "role": "alpha"})
        hash_key = at.get("C12")                                # an ISO keymap on an ANSI board: # on the D row's backslash
        if hash_key is not None and abs(hash_key["y"] - d["y"]) < 0.1 and hash_key["w"] >= 1.25 and "D13" not in at:
            hash_key.pop("legend", None)
            hash_key["iso"] = "D13"
    shift = at.get("lshift")
    if shift is not None and shift["w"] <= 1.5 and "B00" not in at:
        nxt = next((k for k in keys if abs(k["y"] - shift["y"]) < 0.1 and abs(k["x"] - shift["x"] - shift["w"]) < 0.05 and k["w"] == 1), None)
        if nxt is not None and not (nxt.get("iso") or "").startswith("B") and not nxt.get("id"):
            nxt.pop("legend", None)
            nxt.update({"iso": "B00", "role": "alpha"})
    return keys


ROW_NAME = {"K": "R5", "E": "R1", "D": "R2", "C": "R3", "B": "R4", "A": "R4"}


def name_rows(keys):
    """profileRow per key: the row of the standard keys at that height (K R5, E R1, D R2, C R3, B and A R4),
    the nearest such row for a key with none."""
    seen = {}
    for k in keys:
        if k.get("iso") and not k.get("r"):
            seen.setdefault(round(k["y"] * 4) / 4, Counter())[ROW_NAME[k["iso"][0]]] += 1
    if not seen:
        return keys
    rows = {y: c.most_common(1)[0][0] for y, c in seen.items()}
    for k in keys:
        k["profileRow"] = rows[row_of(round(k["y"] * 4) / 4, list(rows))]
    return keys


def kind_of(name):
    n = name.lower()
    return "iso" if re.search(r"(^|_)iso", n) else "ansi" if re.search(r"(^|_)ansi", n) else "all" if re.search(r"(^|_)all$", n) else ""


def choose(data, keymap_macro):
    """The board's layouts to keep: (macro, keys-free layout) for its ANSI one and its ISO one, where it
    has them, never one with overlapping keys; QMK's names first, then the keymap's layout."""
    layouts = data.get("layouts", {})
    good = {m: l for m, l in layouts.items() if l.get("layout") and not overlaps(
        [{"x": k["x"], "y": k["y"], "w": k.get("w", 1), "h": k.get("h", 1), **({"r": k["r"]} if k.get("r") else {})} for k in l["layout"]])}
    if not good:
        return []

    def score(m):                                             # plain options before split Backspace, Tsangan, WKL ...
        return (len(re.findall(r"split|tsangan|wkl|rwkl|7u|blocker|hhkb|numpad|left|right|bs|all", m.lower())), len(m))
    picks = []
    for want in ("ansi", "iso"):
        named = sorted((m for m in good if kind_of(m) == want), key=score)
        if named:
            picks.append(named[0])
    if not any(kind_of(p) == "ansi" for p in picks):          # the keymap's layout, else the plainest one
        first = keymap_macro if keymap_macro in good else sorted(good, key=score)[0]
        if first not in picks:
            picks.insert(0, first)
    return picks[:2]


def signature(keys):
    return json.dumps([[k["x"], k["y"], k["w"], k["h"], k.get("r", 0), k.get("iso") or k.get("id") or ""] for k in keys])


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--qmk", type=Path, default=QMK_DIR)
    a = ap.parse_args()
    head = subprocess.run(["git", "-C", str(a.qmk), "rev-parse", "HEAD"], capture_output=True, text=True).stdout.strip()
    if head != QMK_COMMIT:
        raise SystemExit(f"{a.qmk} is at {head or 'no commit'}, not {QMK_COMMIT}")
    rows = [r for r in csv.DictReader(CATALOG.open(encoding="utf-8")) if r["variant"]]
    layouts, by_sig, tally, failures = {}, {}, Counter(), []
    for r in rows:
        folder = r["variant"].strip().strip("/")
        try:
            data = merged(a.qmk, folder)
        except Exception as err:                              # noqa: BLE001
            failures.append({"id": r["id"], "folder": folder, "why": f"QMK data unreadable: {err}"})
            continue
        if not data.get("layouts"):
            failures.append({"id": r["id"], "folder": folder, "why": "no layouts in QMK's data"})
            continue
        codes, aliases, how, keymap_macro = codes_by_matrix(a.qmk, folder, data)
        tally[f"legends from {how}"] += 1
        picks = choose(data, keymap_macro)
        if not picks:
            failures.append({"id": r["id"], "folder": folder, "why": "every layout has overlapping keys"})
            continue
        tally["boards"] += 1
        for macro in picks:
            keys = name_rows(iso_shapes(key_array(data["layouts"][macro], codes, aliases)))
            board = {"id": r["id"], "brand": r["brand"], "model": r["model"], "folder": folder, "layout": macro}
            sig = signature(keys)
            if sig in by_sig:
                layouts[by_sig[sig]]["boards"].append(board)
                continue
            ref = f"qmk:keyboards/{folder}/{macro}"
            by_sig[sig] = ref
            form = form_of(keys, r["form_factor"], macro)
            form["generic"] = generic_ref(keys, form)
            layouts[ref] = {"name": f"{r['brand']} {r['model']} ({macro})", "form": form,
                            "nordicSold": r["nordic_available"] == "TRUE", "catalogLayouts": r["layouts"] or None,
                            "boards": [board], "keys": keys}
    about = ("Layouts of the owner's keyboard catalogue (2026-11-01) for the synthetic photos, made by make-catalog-layouts.py "
             "from QMK's keyboard data (GPL-2.0-or-later) at the pinned commit: every key's place, size and rotation, its "
             "ISO/IEC 9995 place or name from the default keymap (legends then follow the description's language), the "
             "layout's form from its keys and the catalogue's form_factor. Identical key arrays are kept once with every "
             "board that has them. Not part of the page's layout library; the reader does not name them.")
    source = {"repository": QMK_REPO, "commit": QMK_COMMIT, "licence": "GPL-2.0-or-later (QMK)",
              "files": QMK_REPO + "/blob/" + QMK_COMMIT + "/keyboards/<folder>/ (info.json and keyboard.json from keyboards/ down; keymaps/default)",
              "catalog": "training/sources/keyboard-catalog-2026-11-01.csv (variant = QMK folder)", "failures": failures}
    OUT.write_text(json.dumps({"about": about, "source": source, "layouts": layouts}, ensure_ascii=False, separators=(",", ":")) + "\n")
    forms = Counter((l["form"]["size"], l["form"]["standard"]) for l in layouts.values())
    print(f"{len(rows)} catalogue boards with a QMK folder; {tally['boards']} with a usable layout, {len(failures)} without")
    print(f"{len(layouts)} distinct key arrays from {sum(len(l['boards']) for l in layouts.values())} board layouts; {dict(tally)}")
    print("forms:", forms.most_common())
    print("size agrees with the catalogue:", sum(l["form"]["sizeAgrees"] for l in layouts.values()), "of", len(layouts))
    print(f"{OUT.stat().st_size / 1e6:.1f} MB")


if __name__ == "__main__":
    main()
