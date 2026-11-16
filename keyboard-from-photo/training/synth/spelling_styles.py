"""How a board spells its keys, for the key reader's boards from FIRST_SEED. The layout library spells every board
one way (Ctrl, ⇧ Shift, Enter, PgUp, ←), so the key reader only ever saw those; real boards spell the same keys in
families. On gold's 117 reference boards (11,325 printed legends, 2026-11-13) the key vocab spelled 83.7 % exactly,
7.3 % were the same key spelled otherwise and 9.0 % glyphs it never saw. A share of boards here takes one spelling
style, each choice weighted as the references print it:

- the case of every word on the board: as the layout has it (Ctrl), upper (CTRL) or lower (ctrl);
- Apple's words (control, option, command, return, delete), most often on lower-case boards;
- Shift, Enter, Tab and Caps Lock as a word, a sign alone (⇧ ↵ ⇥ ⇪) or a sign with the word (⇧ Shift);
- Backspace as ⟵, a word, or ← with the word;
- the nav keys' spellings (Del / Delete, Ins / Insert, PgUp / Page Up on two lines, PrtSc / Print Screen, ...);
- the arrows as arrows (←), triangles (◀), carets (‹ ˄) or heavy arrows (⬅);
- the minus key's dash as an en dash (–), as IBM and Das Keyboard print it;
- a media F-row: each F key's icon as its main legend and its number small (☼ ☀ ⧉ ▦ ◡ ◠ ⏪ ⏯ ⏩ 🔇 🔉 🔊);
- from NUMPAD_FROM, the numpad's second functions: the digit large and Home, ↑, PgUp, ←, →, End, ↓, PgDn, Ins and
  Del small below it (the builder's "numpad" layout), spelled in the board's style. k4 (2026-11-13) read numpad 9 as
  PgUp, 1 as End, . as Del on the references: no render had printed them.

Every sign is a character the builder's legend fonts have (Noto Sans, Noto Sans Symbols 2, Noto Sans Math; checked
against their character maps on 2026-11-13: ⌃ and ⎋ are missing and not used), so what the cap shows is what its
label says (keycrops.legend_of reads the patched legend). make-vocab.py adds the spellings a set shows often enough.

Its own random stream, and only from FIRST_SEED (after every set drawn before 2026-11-13): every board drawn before
redraws as it was. A key whose legend or cap another patch replaced (worn, custom, an icon, a sticker, another set's
cap, pulled) is left alone; one only marked, pressed or coloured takes the board's spelling.
"""

import random
import re

FIRST_SEED = 1_300_000
NUMPAD_FROM = 1_306_000                          # after keys-sp1 (1,300,000-1,305,999): its boards redraw as they were
NUMPAD_SHARE = 0.75                              # of styled boards with a numpad: 0.56 of all (gold: 14 of the 25 numpads print them)
NUMPAD_NAV = {"kp7": "home", "kp8": "up", "kp9": "pgup", "kp4": "left", "kp6": "right", "kp1": "end", "kp2": "down",
              "kp3": "pgdn", "kp0": "ins", "kpdot": "del"}
SHARE = 0.75                                     # of the key reader's boards; the others keep the layout's spelling


def pick(rand, options):
    """One of [(value, weight), ...]."""
    return rand.choices([v for v, _ in options], [w for _, w in options])[0]


CASE = [("as", 0.45), ("upper", 0.30), ("lower", 0.25)]          # Ctrl 59, CTRL 42, ctrl 35 on the references
SHIFT = [("word", 0.50), ("⇧", 0.25), ("⇧ word", 0.17), ("⇧word", 0.08)]
ENTER = [("word", 0.55), ("↵", 0.22), ("↵ word", 0.13), ("↩", 0.05), ("⏎", 0.05)]
TAB = [("word", 0.78), ("⇥", 0.14), ("↹", 0.05), ("⇥ word", 0.03)]
CAPS = [("Caps Lock", 0.40), ("Caps", 0.14), ("CapsLock", 0.10), ("Caps\nLock", 0.12), ("⇪", 0.14), ("⇪ Caps Lock", 0.10)]
BKSP = [("⟵", 0.40), ("Backspace", 0.45), ("← Backspace", 0.15)]
DEL = [("Del", 0.55), ("Delete", 0.45)]
INS = [("Ins", 0.55), ("Insert", 0.45)]
PAGE = [(("PgUp", "PgDn"), 0.50), (("Page\nUp", "Page\nDown"), 0.25), (("Pg Up", "Pg Dn"), 0.15), (("Page Up", "Page Down"), 0.10)]
PRINT = [("PrtSc", 0.45), ("Print\nScreen", 0.25), ("Prt Sc", 0.15), ("Prnt Scr", 0.15)]
SCROLL = [("ScrLk", 0.50), ("Scroll\nLock", 0.50)]
NUM = [("Num", 0.30), ("Num\nLock", 0.50), ("NumLk", 0.20)]
ARROWS = [("←↑→↓", 0.55), ("◀▲▶▼", 0.22), ("‹˄›˅", 0.13), ("⬅⬆➡⬇", 0.05), ("◁▲▷▼", 0.05)]
APPLE_WORDS = {"ctrl": "control", "alt": "option", "enter": "return", "bksp": "delete", "cmd": "command"}
EN_DASH = 0.15
MEDIA_SHARE = 0.60                               # of styled boards with F1-F12: a media F-row
MEDIA_ROWS = [("☼", "☀", "⧉", "▦", "◡", "◠", "⏪", "⏯", "⏩", "🔇", "🔉", "🔊"),   # MacBooks, Keychron, Logitech
              ("☼", "☀", "▦", "⧉", "◡", "◠", "⏪", "⏯", "⏩", "🔇", "🔉", "🔊"),
              ("☼", "☀", "⧉", "▦", "◡", "◠", "⏪", "⏯", "⏩", "🔈", "🔉", "🔊"),
              ("☼", "☀", "⧉", "▦", "", "", "⏪", "⏯", "⏩", "🔇", "🔉", "🔊")]   # Apple's with two blank keys
SIGN_LAYOUT = [("center", 0.6), ("left", 0.4)]   # a sign alone on a modifier: large, centred or at the left

# What a key is, by how the layout library spells it (lower case).
KIND = {"ctrl": "ctrl", "control": "ctrl", "shift": "shift", "⇧ shift": "shift", "enter": "enter", "enter ↵": "enter",
        "return": "enter", "tab": "tab", "tab ↹": "tab", "caps lock": "caps", "caps": "caps", "backspace": "bksp", "bksp": "bksp",
        "⟵": "bksp", "esc": "word", "alt": "alt", "opt": "alt", "alt gr": "word", "altgr": "word", "del": "del", "delete": "del",
        "ins": "ins", "insert": "ins", "home": "word", "end": "word", "pause": "word", "break": "word", "fn": "word", "menu": "word",
        "space": "word", "pgup": "pgup", "page up": "pgup", "pgdn": "pgdn", "page down": "pgdn", "prtsc": "prt", "prnt scr": "prt",
        "scrlk": "scrl", "num": "num", "cmd": "cmd", "←": "left", "↑": "up", "→": "right", "↓": "down", "-": "minus"}
SIGNED = {"shift": "⇧", "enter": "↵", "tab": "⇥"}


def styled(rand):
    """One board's spelling style: a choice per kind of key."""
    case = pick(rand, CASE)
    return {"case": case, "apple": rand.random() < (0.30 if case == "lower" else 0.08), "shift": pick(rand, SHIFT),
            "enter": pick(rand, ENTER), "tab": pick(rand, TAB), "caps": pick(rand, CAPS), "bksp": pick(rand, BKSP),
            "del": pick(rand, DEL), "ins": pick(rand, INS), "page": pick(rand, PAGE), "prt": pick(rand, PRINT),
            "scrl": pick(rand, SCROLL), "num": pick(rand, NUM), "arrows": pick(rand, ARROWS), "dash": rand.random() < EN_DASH,
            "sign": pick(rand, SIGN_LAYOUT)}


def recased(text, case):
    """A word in the board's case; signs and single characters stay as they are."""
    if case == "as" or len(text) < 2 or not re.search(r"[A-Za-z]{2}", text):
        return text
    return text.upper() if case == "upper" else text.lower()


def spelt(kind, main, s):
    """(main legend, its layout or None) as the style spells a key of this kind; None: leave it."""
    word = {"ctrl": "Ctrl", "alt": "Alt", "shift": "Shift", "enter": "Enter", "tab": "Tab", "cmd": "Cmd"}.get(kind)
    if s["apple"] and kind in APPLE_WORDS:
        word = APPLE_WORDS[kind]
    if kind in SIGNED:
        form, sign = s[kind], SIGNED[kind]
        if form == "word":
            return recased(word, s["case"]), None
        if form in ("⇧", "↵", "⇥", "↩", "⏎", "↹"):
            return form, s["sign"]
        return form.replace("word", recased(word, s["case"])), None          # "⇧ Shift", "⇧Shift", "↵ Enter", "⇥ Tab"
    if kind == "caps":
        return (s["caps"], s["sign"]) if s["caps"] == "⇪" else (recased(s["caps"], s["case"]), None)
    if kind == "bksp":
        if s["apple"]:
            return recased("delete", s["case"]), None
        return (s["bksp"], "left") if s["bksp"] == "⟵" else (recased(s["bksp"], s["case"]), None)
    if kind in ("ctrl", "alt", "cmd"):
        if kind == "cmd" and not s["apple"]:
            return None                                                      # the Windows keys: printed_icons.py
        return recased(word, s["case"]), None
    if kind in ("del", "ins", "prt", "scrl", "num"):
        return recased(s[kind], s["case"]), None
    if kind in ("pgup", "pgdn"):
        return recased(s["page"][kind == "pgdn"], s["case"]), None
    if kind in ("left", "up", "right", "down"):
        return s["arrows"]["left up right down".split().index(kind)], None
    if kind == "minus":
        return ("–", None) if s["dash"] else None
    if kind == "word":
        return recased(main, s["case"]), None
    return None


def spelling_styles(seed, keys, taken):
    """The board's spelling: patch entries for keys (applied after every other patch). keys: the expanded keys;
    taken: the ISO positions and ids other patches already changed."""
    if seed < FIRST_SEED:
        return []
    rand = random.Random(f"spelling styles {seed}")
    if rand.random() >= SHARE:
        return []
    s = styled(rand)
    out = []

    def at(k):
        return {"iso": k["iso"]} if k.get("iso") else {"id": k["id"]}

    free = [k for k in keys if (k.get("iso") or k.get("id")) and (k.get("iso") or k.get("id")) not in taken and not k.get("r")
            and k.get("kind", "key") == "key" and k.get("state", "complete") == "complete"]
    fkeys = {}
    for k in free:
        legend = k.get("legend") or {}
        main = legend.get("main") or ""
        if re.fullmatch(r"F([1-9]|1[0-2])", main):
            fkeys[int(main[1:])] = k
            continue
        kind = KIND.get(main.lower())
        if kind is None:
            continue
        got = spelt(kind, main, s)
        if got is None or got[0] == main:
            continue
        new, layout = got
        out.append({**at(k), "legend": {"main": new, **({"layout": layout} if layout else {})}})
    if seed >= NUMPAD_FROM and random.Random(f"numpad styles {seed}").random() < NUMPAD_SHARE:   # its own stream
        for k in free:
            nav = NUMPAD_NAV.get(k.get("id") or "")
            main = (k.get("legend") or {}).get("main") or ""
            if nav is None or not main:
                continue
            small = (recased(nav.title(), s["case"]) if nav in ("home", "end") else spelt(nav, nav, s)[0]).replace("\n", " ")
            out.append({**at(k), "legend": {"main": main, "layout": "numpad", "extra": [small]}})
    if len(fkeys) == 12 and rand.random() < MEDIA_SHARE:                     # a media F-row: the icon above, the number small
        row, layout = rand.choice(MEDIA_ROWS), rand.choice(["fkey-apple", "fkey-apple", "fkey"])
        for n, k in sorted(fkeys.items()):
            icon = row[n - 1]
            out.append({**at(k), "legend": {"main": icon, "layout": layout, "extra": [f"F{n}"]}})
    return out
