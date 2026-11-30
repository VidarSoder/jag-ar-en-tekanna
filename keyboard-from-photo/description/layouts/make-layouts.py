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


def fullsize(iso, wkl=False):
    """The full-size board; wkl: the classic 101/102-key one with no Windows or Menu keys (IBM Model M style:
    Ctrl, a gap, Alt, a 7 u space bar, Alt, a gap, Ctrl), as most older and office boards are."""
    return rows_named(tkl(iso, wkl) + numpad(18.5, 1.25), {0: "R5", 1.25: "R1", 2.25: "R2", 3.25: "R3", 4.25: "R4", 5.25: "R4", 6.25: "R4"})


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


def mac(name, x, y, w, h, legend, role="modifier", **extra):
    """An Apple key: the usual id (so patches, accents and the readers find it), with the legend Apple prints
    on it, which the language tables do not replace (the names table holds the PC ones)."""
    return {**k(name, x, y, w, h, role=role, **extra), "legend": {"main": legend}}


# What Apple prints on the keys around the letters: ISO boards show symbols, US ones words (the gold photos
# magic-keyboard-touch-id-swiss, magic-keyboard-us, apple-wireless-swedish-white). Option and command carry
# their symbol only (both print it beside the word, which would not fit the legend at its size); control says
# "ctrl", as Apple's Nordic boards did (the legend fonts have no ⌃).
MAC_NAMES = {True: {"bksp": "⌫", "tab": "⇥", "caps": "⇪", "enter": "↩", "lshift": "⇧", "rshift": "⇧"},
             False: {"bksp": "delete", "tab": "tab", "caps": "caps lock", "enter": "return", "lshift": "shift", "rshift": "shift"}}


# The icons Apple prints on its F keys, the F number small beside them (the cap's main legend is the icon, as gold
# labels it; products.json's MEDIA_ROWS does the same for Keychron). F1, F2 and F7-F12 have printed the same since the
# 2007 aluminium boards (brightness down and up, back, play/pause, forward, mute, volume down and up); F3-F6 changed
# from one generation to the next (Expose, Dashboard, Launchpad, Spotlight, dictation, keyboard light), so they keep
# their F number until a photo tells which.
APPLE_F_ICONS = {1: "☼", 2: "☀", 7: "⏪", 8: "⏯", 9: "⏩", 10: "🔇", 11: "🔉", 12: "🔊"}


def apple_f(n):
    key = k(f"K{n:02d}", 0.5 + n, 0, role="function")
    if n in APPLE_F_ICONS:
        key["legend"] = {"main": APPLE_F_ICONS[n], "extra": [f"F{n}"]}
    return key


def apple(iso, laptop):
    """Apple's chiclet boards since 2021, the Magic Keyboard with Touch ID and the MacBook Air and Pro: a 14.5 u
    main block under a full-height function row (a 1.5 u esc, F1-F12, Touch ID), delete and tab 1.5 u, caps
    1.75 u, the right shift 2.25 u, on ISO a return 1 u wide at the top and 0.75 u below; fn, control, option,
    a 1.25 u command, a 5 u space bar, command, option and the arrows. Measured on the gold photo
    magic-keyboard-touch-id-swiss (pitch 126.5 px; every row 14.5 u). The MacBooks' arrows are all half height
    (an inverted T); the Magic Keyboard's left and right arrows are full height."""
    names = MAC_NAMES[iso]
    keys = [mac("esc", 0, 0, 1.5, 1, "esc")] + [apple_f(n) for n in range(1, 13)]
    keys += [mac("touchid", 13.5, 0, 1, 1, "")]
    keys += [k("E00", 0, 1)] + [k(f"E{n:02d}", n, 1) for n in range(1, 13)] + [mac("bksp", 13, 1, 1.5, 1, names["bksp"])]
    keys += [mac("tab", 0, 2, 1.5, 1, names["tab"])] + [k(f"D{n:02d}", 1.5 + n - 1, 2) for n in range(1, 13)]
    if iso:
        keys.append(mac("enter", 13.75, 2, 0.75, 2, names["enter"], x2=-0.25, y2=0, w2=1, h2=1))
    else:
        keys.append(k("D13", 13.5, 2))
    keys += [mac("caps", 0, 3, 1.75, 1, names["caps"])] + [k(f"C{n:02d}", 1.75 + n - 1, 3) for n in range(1, 12)]
    keys.append(k("C12", 12.75, 3) if iso else mac("enter", 12.75, 3, 1.75, 1, names["enter"]))
    keys += [mac("lshift", 0, 4, 1.25 if iso else 2.25, 1, names["lshift"])] + ([k("B00", 1.25, 4)] if iso else [])
    keys += [k(f"B{n:02d}", 2.25 + n - 1, 4) for n in range(1, 11)] + [mac("rshift", 12.25, 4, 2.25, 1, names["rshift"])]
    keys += [mac("fn", 0, 5, 1, 1, "fn"), mac("lctrl", 1, 5, 1, 1, "ctrl"), mac("lalt", 2, 5, 1, 1, "⌥"),
             mac("lgui", 3, 5, 1.25, 1, "⌘"), k("A03", 4.25, 5, 5, role="space"),
             mac("rgui", 9.25, 5, 1.25, 1, "⌘"), mac("ralt", 10.5, 5, 1, 1, "⌥")]
    side = (5.5, 0.5) if laptop else (5, 1)                  # the left and right arrows: half height on the MacBooks
    keys += [mac("left", 11.5, side[0], 1, side[1], "◀", role="nav"), mac("up", 12.5, 5, 1, 0.5, "▲", role="nav"),
             mac("down", 12.5, 5.5, 1, 0.5, "▼", role="nav"), mac("right", 13.5, side[0], 1, side[1], "▶", role="nav")]
    return rows_named(keys, {0: "R5", 1: "R1", 2: "R2", 3: "R3", 4: "R4", 5: "R4", 5.5: "R4"})


def apple_nav(x, first):
    """The six keys right of the letters on Apple's full-size boards, and the arrows."""
    return [mac("fn" if first == "fn" else "ins", x, 1, 1, 1, first), mac("home", x + 1, 1, 1, 1, "↖", role="nav"), mac("pgup", x + 2, 1, 1, 1, "⇞", role="nav"),
            mac("del", x, 2, 1, 1, "⌦", role="nav"), mac("end", x + 1, 2, 1, 1, "↘", role="nav"), mac("pgdn", x + 2, 2, 1, 1, "⇟", role="nav"),
            mac("up", x + 1, 4, 1, 1, "▲", role="nav"), mac("left", x, 5, 1, 1, "◀", role="nav"),
            mac("down", x + 1, 5, 1, 1, "▼", role="nav"), mac("right", x + 2, 5, 1, 1, "▶", role="nav")]


def apple_pad(x):
    """Apple's numpad: clear = / *, then minus and plus of 1 u, an enter 2 u tall."""
    pad = [("numlk", "⌧"), ("kpequal", "="), ("kpslash", "/"), ("kpstar", "*")], [("kp7", "7"), ("kp8", "8"), ("kp9", "9"), ("kpminus", "-")], \
          [("kp4", "4"), ("kp5", "5"), ("kp6", "6"), ("kpplus", "+")], [("kp1", "1"), ("kp2", "2"), ("kp3", "3")]
    keys = [mac(n, x + i, y, 1, 1, legend, role="numpad") for y, row in enumerate(pad, start=1) for i, (n, legend) in enumerate(row)]
    return keys + [mac("kpenter", x + 3, 4, 1, 2, "⌅", role="numpad"), mac("kp0", x, 5, 2, 1, "0", role="numpad"), k("kpdot", x + 2, 5, role="numpad")]


def apple_numpad(iso, aluminium):
    """Apple's full-size chiclet boards: the compact board's letters, control 1.5 u, option 1.25 u and a 1.5 u command each
    side of a 6 u space bar, F13-F15 over fn, home and page up, the inverted T, and F16-F19 over a numpad with clear, = / *
    on its first row and 1 u minus and plus. The aluminium one of 2007 (A1243) has a half-height row of 14 equal keys (esc,
    F1-F12, eject), measured on the reference apple-keyboard-aluminium-numpad; the Magic Keyboard with Numeric Keypad (A1843)
    a full-height one with a 1.5 u esc (gold's magic-keyboard-numpad-zhuyin). Not in the reader's vocabulary (2026-11-30):
    pass 2 takes it by the caps' places (letters.js macLayout)."""
    w, h, left = (14.5 / 14, 0.5, 0) if aluminium else (1, 1, 0.5)
    keys = [mac("esc", 0, 0, round(w + left, 4), h, "esc")]
    keys += [{**apple_f(n), "x": round(left + n * w, 4), "w": round(w, 4), "h": h} for n in range(1, 13)]
    keys += [mac("eject", left + 13 * w, 0, round(w, 4), h, "⏏")]
    keys += [mac(f"f{13 + i}", 15 + i, 0, 1, h, f"F{13 + i}", role="function") for i in range(3)]
    keys += [mac(f"f{16 + i}", 18.5 + i, 0, 1, h, f"F{16 + i}", role="function") for i in range(4)]
    rest = [q for q in apple(iso, laptop=False) if q["y"] in (1, 2, 3, 4)]
    rest += [mac("lctrl", 0, 5, 1.5, 1, "ctrl"), mac("lalt", 1.5, 5, 1.25, 1, "⌥"), mac("lgui", 2.75, 5, 1.5, 1, "⌘"),
             k("A03", 4.25, 5, 6, role="space"),
             mac("rgui", 10.25, 5, 1.5, 1, "⌘"), mac("ralt", 11.75, 5, 1.25, 1, "⌥"), mac("rctrl", 13, 5, 1.5, 1, "ctrl")]
    rest = rows_named(rest + apple_nav(15, "fn") + apple_pad(18.5), {1: "R1", 2: "R2", 3: "R3", 4: "R4", 5: "R4"})
    return rows_named(keys, {0: "R5"}) + [{**q, "y": round(q["y"] - 1 + h, 4)} for q in rest]


def apple_numpad_white(iso):
    """Apple's white and clear full-size boards before the aluminium ones (the Pro Keyboard M7803, the Keyboard A1048): the
    usual 15 u letters with Apple's names, control 1.5 u, option 1.25 u and a 1.5 u command each side of a 6.5 u space bar,
    a full-height row of a 1.5 u esc, F1-F12 (plain) and a 1.5 u F13, F14-F16 over help, home and page up, and the volume
    keys over the numpad. Measured on the references apple-keyboard-a1048 and apple-pro-keyboard. Named by pass 2 alone, as
    apple_numpad."""
    names = MAC_NAMES[iso]
    main = number_row(1) + top_row(2, iso) + home_row(3, iso) + bottom_letters(4, iso)
    keys = [{**q, "legend": {"main": names[q["id"]]}} if q.get("id") in names else q for q in main]
    keys += [mac("esc", 0, 0, 1.5, 1, "esc")] + [k(f"K{n:02d}", 0.5 + n, 0, role="function") for n in range(1, 13)]
    keys += [mac("f13", 13.5, 0, 1.5, 1, "F13", role="function")]
    keys += [mac("lctrl", 0, 5, 1.5, 1, "ctrl"), mac("lalt", 1.5, 5, 1.25, 1, "⌥"), mac("lgui", 2.75, 5, 1.5, 1, "⌘"),
             k("A03", 4.25, 5, 6.5, role="space"),
             mac("rgui", 10.75, 5, 1.5, 1, "⌘"), mac("ralt", 12.25, 5, 1.25, 1, "⌥"), mac("rctrl", 13.5, 5, 1.5, 1, "ctrl")]
    keys += [mac(f"f{14 + i}", 15.6 + i, 0, 1, 1, f"F{14 + i}", role="function") for i in range(3)]
    keys += apple_nav(15.6, "help")
    keys += [mac(n, 19.2 + i, 0, 1, 1, legend, role="nav") for i, (n, legend) in enumerate((("voldown", "🔉"), ("volup", "🔊"), ("mute", "🔇"), ("eject", "⏏")))]
    return rows_named(keys + apple_pad(19.2), {0: "R5", 1: "R1", 2: "R2", 3: "R3", 4: "R4", 5: "R4"})


def jis_key(name, x, y, w, legend, role="modifier", **extra):
    """A JIS board's own key: the usual id where there is one, with what Japanese boards print on it (the
    language tables hold only the alphanumeric positions; the shared names table is English)."""
    return {**k(name, x, y, w, role=role, **extra), "legend": {"main": legend}}


def jis_main(x0=0.0, y0=0.0):
    """The JIS (JIS X 6002, the 106/109-key PC board) alphanumeric block, 15 u wide like the others: 半角/全角
    at E00, a 13th key on the number row (E13, ¥) beside a 1 u Backspace, the ISO-shaped Enter, a 2.25 u left
    shift, a 13th key on the bottom letter row (B11, ろ) and a 1.75 u right shift; the bottom row Ctrl, Windows,
    Alt, 無変換, a 4.5 u space bar, 変換, カタカナ/ひらがな, Alt, Menu, Ctrl (no right Windows key, as most
    Japanese boards: Realforce R2/R3 JIS, Logitech K120 JP, Microsoft's JIS boards)."""
    y = y0
    keys = [jis_key("E00", x0, y, 1, "半角/全角", role="alpha")] + [k(f"E{n:02d}", x0 + n, y, role="alpha") for n in range(1, 14)]
    keys.append(k("bksp", x0 + 14, y, 1.0, role="modifier"))
    y += 1
    keys += [k("tab", x0, y, 1.5, role="modifier")] + [k(f"D{n:02d}", x0 + 1.5 + n - 1, y, role="alpha") for n in range(1, 13)]
    keys.append(k("enter", x0 + 13.75, y, 1.25, 2, role="modifier", x2=-0.25, y2=0, w2=1.5, h2=1))
    y += 1
    keys += [jis_key("caps", x0, y, 1.75, "英数")] + [k(f"C{n:02d}", x0 + 1.75 + n - 1, y, role="alpha") for n in range(1, 13)]
    y += 1
    keys += [k("lshift", x0, y, 2.25, role="modifier")] + [k(f"B{n:02d}", x0 + 2.25 + n - 1, y, role="alpha") for n in range(1, 12)]
    keys.append(k("rshift", x0 + 13.25, y, 1.75, role="modifier"))
    y += 1
    x = x0
    for name, w, legend in (("lctrl", 1.25, None), ("lgui", 1.0, None), ("lalt", 1.25, None), ("muhenkan", 1.25, "無変換")):
        keys.append(jis_key(name, x, y, w, legend) if legend else k(name, x, y, w, role="modifier"))
        x += w
    keys.append(k("A03", x, y, 4.5, role="space"))
    x += 4.5
    for name, w, legend in (("henkan", 1.25, "変換"), ("kana", 1.25, "カタカナ\nひらがな"), ("ralt", 1.0, "Alt"), ("menu", 1.0, None), ("rctrl", 1.25, None)):
        keys.append(jis_key(name, x, y, w, legend) if legend else k(name, x, y, w, role="modifier"))
        x += w
    return keys


def jis_tkl():
    keys = function_row(0) + jis_main(0, 1.25) + nav_block(15.25, 0, 1.25)
    return rows_named(keys, {0: "R5", 1.25: "R1", 2.25: "R2", 3.25: "R3", 4.25: "R4", 5.25: "R4", 6.25: "R4"})


def jis_fullsize():
    return rows_named(jis_tkl() + numpad(18.5, 1.25), {0: "R5", 1.25: "R1", 2.25: "R2", 3.25: "R3", 4.25: "R4", 5.25: "R4", 6.25: "R4"})


LAYOUTS = {
    "qmk:fullsize_ansi": fullsize(False), "qmk:fullsize_iso": fullsize(True),
    "qmk:fullsize_ansi_wkl": fullsize(False, wkl=True), "qmk:fullsize_iso_wkl": fullsize(True, wkl=True),
    "qmk:tkl_ansi": tkl(False), "qmk:tkl_iso": tkl(True), "qmk:tkl_ansi_wkl": tkl(False, wkl=True), "qmk:tkl_iso_wkl": tkl(True, wkl=True),
    "qmk:75_ansi": seventy_five(False), "qmk:75_iso": seventy_five(True),
    "qmk:65_ansi": sixty_five(False), "qmk:65_iso": sixty_five(True),
    "qmk:65_ansi_blocker": sixty_five(False, True), "qmk:65_iso_blocker": sixty_five(True, True),
    "qmk:60_ansi": sixty(False), "qmk:60_iso": sixty(True), "qmk:60_hhkb": hhkb(), "qmk:ortho_4x12": ortho_4x12(),
    "catalog:apple-magic-keyboard-ansi": apple(False, laptop=False), "catalog:apple-magic-keyboard-iso": apple(True, laptop=False),
    "catalog:apple-macbook-ansi": apple(False, laptop=True), "catalog:apple-macbook-iso": apple(True, laptop=True),
    # appended 2026-11-10: the Japanese boards (the qmk: prefix as the other standard arrays; vocab.py reads _jis)
    "qmk:fullsize_jis": jis_fullsize(), "qmk:tkl_jis": jis_tkl(),
}

# Appended 2026-11-10 (the owner: "add all keyboards with all shapes and sizes"): QMK's community layouts that the most
# boards in the owner's catalogue are made on and that no name above or product covers (a Corne's split_3x6_3 and a
# Preonic's ortho_5x12 are products already). Each array is the one most of those boards share (catalog-layouts.json,
# make-catalog-layouts.py: by its keys' places and sizes, boards counted), with a board's own layer key ("L1") made the
# Fn key and its other own legends kept (F13, a split Backspace's "Bksp"); keys no standard place prints are blank.
COMMUNITY = ["60_ansi_tsangan", "60_iso_tsangan", "60_ansi_wkl", "60_iso_wkl", "60_ansi_split_bs_rshift",
             "60_ansi_tsangan_split_bs_rshift", "60_ansi_arrow", "64_ansi", "65_ansi_blocker_tsangan", "65_ansi_blocker_split_bs",
             "tkl_ansi_tsangan", "tkl_iso_tsangan", "tkl_f13_ansi", "tkl_f13_iso", "tkl_f13_ansi_tsangan", "tkl_f13_iso_tsangan",
             "tkl_nofrow_ansi", "tkl_nofrow_iso", "96_ansi", "96_iso", "alice", "alice_split_bs", "split_3x5_3", "planck_mit",
             "ortho_5x15", "numpad_5x4", "numpad_6x4"]


def community(name):
    """The key array most of the catalogue's boards on QMK's community layout `name` share."""
    import re
    catalog = json.loads((HERE / "catalog-layouts.json").read_text())["layouts"]
    shapes, first = {}, {}
    for ref, entry in sorted(catalog.items()):
        if not ref.endswith(f"/LAYOUT_{name}"):
            continue
        shape = tuple(sorted((round(q["x"], 2), round(q["y"], 2), round(q["w"], 2), round(q["h"], 2), round(q.get("r", 0), 1))
                             for q in entry["keys"]))
        shapes[shape] = shapes.get(shape, 0) + len(entry.get("boards") or [1])
        first.setdefault(shape, entry["keys"])
    if not shapes:
        raise SystemExit(f"no catalogue board is on LAYOUT_{name}")
    keys = [dict(q) for q in first[max(shapes, key=lambda s: (shapes[s], s))]]
    fn = any(q.get("id") == "fn" for q in keys)
    for q in keys:
        if re.fullmatch(r"L\d+", (q.get("legend") or {}).get("main", "")):
            del q["legend"]
            if not fn:
                q["id"], fn = "fn", True
    return keys


LAYOUTS.update({f"qmk:{name}": community(name) for name in COMMUNITY})
# Apple's full-size boards (2026-11-30), pass 2's to name; after the rest, so no layout above moves.
for _standard in ("ansi", "iso"):
    LAYOUTS[f"catalog:apple-magic-keyboard-numpad-{_standard}"] = apple_numpad(_standard == "iso", aluminium=False)
    LAYOUTS[f"catalog:apple-aluminium-numpad-{_standard}"] = apple_numpad(_standard == "iso", aluminium=True)
    LAYOUTS[f"catalog:apple-white-numpad-{_standard}"] = apple_numpad_white(_standard == "iso")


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
        out[iso] = {k: v for k, v in zip(("main", "shift", "altgr"), parts) if v}   # "-" is the minus key's own (was dropped until 2026-11-16)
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
# Japanese (JIS X 6002): the ASCII legends with the kana of the JIS kana layout beside them (in the altgr place:
# the cap's right half, where Japanese boards print them); E00 and the modifiers print in the layout (jis_key).
JA_KANA = {"E01": "ぬ", "E02": "ふ", "E03": "あ", "E04": "う", "E05": "え", "E06": "お", "E07": "や", "E08": "ゆ", "E09": "よ", "E10": "わ",
           "E11": "ほ", "E12": "へ", "E13": "ー", "D01": "た", "D02": "て", "D03": "い", "D04": "す", "D05": "か", "D06": "ん", "D07": "な",
           "D08": "に", "D09": "ら", "D10": "せ", "D11": "゛", "D12": "゜", "C01": "ち", "C02": "と", "C03": "し", "C04": "は", "C05": "き",
           "C06": "く", "C07": "ま", "C08": "の", "C09": "り", "C10": "れ", "C11": "け", "C12": "む", "B01": "つ", "B02": "さ", "B03": "そ",
           "B04": "ひ", "B05": "こ", "B06": "み", "B07": "も", "B08": "ね", "B09": "る", "B10": "め", "B11": "ろ"}
JA = table({"E01": "1 !", "E02": "2 \"", "E03": "3 #", "E04": "4 $", "E05": "5 %", "E06": "6 &", "E07": "7 '", "E08": "8 (", "E09": "9 )",
            "E10": "0", "E11": "- =", "E12": "^ ~", "E13": "¥ |", "D11": "@ `", "D12": "[ {", "C10": "; +", "C11": ": *", "C12": "] }",
            "B08": ", <", "B09": ". >", "B10": "/ ?", "B11": "\\ _"})
JA = {iso: {**v, "altgr": JA_KANA[iso]} for iso, v in {**letters(), **JA}.items()}
for t in (SV, NB, DA, DE):
    t["D03"] = {"main": "E", "altgr": "€"}
SV["B07"] = NB["B07"] = DA["B07"] = {"main": "M", "altgr": "µ"}
NAMES = {"esc": "Esc", "bksp": "⟵", "tab": "Tab ↹", "caps": "Caps Lock", "enter": "Enter ↵", "lshift": "⇧ Shift", "rshift": "⇧ Shift",
         "lctrl": "Ctrl", "rctrl": "Ctrl", "lalt": "Alt", "ralt": "Alt Gr", "lgui": "⊞", "rgui": "⊞", "menu": "▤", "fn": "Fn",
         "prtsc": "PrtSc", "scrlk": "ScrLk", "pause": "Pause", "ins": "Ins", "home": "Home", "pgup": "PgUp", "del": "Del", "end": "End",
         "pgdn": "PgDn", "up": "↑", "left": "←", "down": "↓", "right": "→", "numlk": "Num", "kpslash": "/", "kpstar": "*", "kpminus": "-",
         "kpplus": "+", "kpenter": "Enter", "kpdot": ",", "kp0": "0", "kp1": "1", "kp2": "2", "kp3": "3", "kp4": "4", "kp5": "5",
         "kp6": "6", "kp7": "7", "kp8": "8", "kp9": "9", "lower": "Lower", "raise": "Raise", "space2": ""}
# What a language's boards print on the named keys where it differs from NAMES (2026-11-17): German (DIN 2137) boards
# print the signs alone on Shift, Enter, Tab and Caps Lock and German words on the rest (the public cherry-g80-german
# reference shows the same); the numpad's decimal key prints "." on US, UK and Japanese boards and "," on the Nordic
# and German ones (NAMES). Nordic boards vary by maker, so they keep NAMES.
NAMES_BY_LANGUAGE = {
    "de-DE": {"lshift": "⇧", "rshift": "⇧", "enter": "↵", "tab": "⇥", "caps": "⇪", "lctrl": "Strg", "rctrl": "Strg",
              "prtsc": "Druck", "scrlk": "Rollen", "ins": "Einfg", "home": "Pos 1", "pgup": "Bild ↑", "del": "Entf",
              "end": "Ende", "pgdn": "Bild ↓"},
    "en-US": {"kpdot": "."}, "en-GB": {"kpdot": "."}, "ja-JP": {"kpdot": "."},
}
FUNCTION = {f"K{n:02d}": {"main": f"F{n}"} for n in range(1, 13)}
LEGENDS = {
    "en-US": {**letters(), **US, **FUNCTION}, "en-GB": {**letters(), **GB, **FUNCTION},
    "sv-SE": {**letters(), **SV, **FUNCTION}, "nb-NO": {**letters(), **NB, **FUNCTION}, "da-DK": {**letters(), **DA, **FUNCTION},
    "de-DE": {**letters(qwertz=True), **DE, **FUNCTION}, "ja-JP": {**JA, **FUNCTION},
}
ALIASES = {"sv": "sv-SE", "fi": "sv-SE", "fi-FI": "sv-SE", "nb": "nb-NO", "no": "nb-NO", "nn-NO": "nb-NO", "da": "da-DK", "de": "de-DE",
           "en": "en-US", "nordic": "sv-SE", "ja": "ja-JP"}


def main():
    (HERE / "layouts.json").write_text(json.dumps({"about": "Standard key arrays for layout.ref (make-layouts.py); community: the QMK "
                                                            "community layouts among them taken from the catalogue's boards.",
                                                   "community": COMMUNITY, "layouts": LAYOUTS},
                                                  indent=1, ensure_ascii=False) + "\n")
    (HERE / "legends.json").write_text(json.dumps({"about": "Legends per language at ISO positions, and the names on the other keys (make-layouts.py).",
                                                   "byLanguage": LEGENDS, "aliases": ALIASES, "names": NAMES,
                                                   "namesByLanguage": NAMES_BY_LANGUAGE}, indent=1, ensure_ascii=False) + "\n")
    for name, keys in LAYOUTS.items():
        print(name, len(keys))


if __name__ == "__main__":
    main()
