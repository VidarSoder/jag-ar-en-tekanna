"""How a drawn board prints its legends: one scheme per board, as real boards come in families (the 3D
references show them): modern boards with letters centred and the shifted sign stacked above the digit;
office, Cherry, IBM and Realforce boards with every legend in the cap's top left (letters there, digits
with the shifted sign above and AltGr's at the lower right); Apple's chiclets with modifiers small in a
corner; and the plain look with one legend centred. Without this every render drew the plain look, and the
key reader read 42 % of the references' characters (it never saw a legend off centre or two on a cap).

The scheme is a patch entry per key (its legend's layout, app/src/building/legends.js), drawn from its own
random stream so the rest of a seed's board is unchanged. A key whose layout already names one (a
product's own) keeps it.
"""

import random
import re

SCHEMES = {                                                   # per kind of key: letter, two (a shifted or AltGr sign), word, fkey
    "centred": ({"letter": "center", "two": "stack", "word": "small", "fkey": "small"}, 3),
    "top-left": ({"letter": "corners", "two": "nordic", "word": "left-small", "fkey": "small"}, 3),
    "apple": ({"letter": "center", "two": "stack", "word": "left-bottom", "fkey": "small"}, 1.5),
    "plain": ({"letter": "center", "two": "center", "word": "center", "fkey": "center"}, 1),
}
DRAWS = {"stack": ("main", "shift"), "nordic": ("main", "shift", "altgr"), "nordic-numpad": ("main", "shift", "altgr"),
         "letter-kana": ("main", "altgr")}   # else main only
KANA = re.compile(r"[\u3040-\u30ff]")                        # hiragana and katakana


def kana_layout(legend):
    """A Japanese key (its kana in the altgr place) prints as Japanese boards do, whatever the scheme: the
    letter top left and the kana bottom right, or a digit and its shifted sign at the left with the kana at
    the right (2026-11-10; only ja-JP legends carry kana, so other boards draw as before)."""
    if not KANA.search(legend.get("altgr") or ""):
        return None
    return "nordic" if legend.get("shift") else "letter-kana"


def drawn(layout, which):
    """Whether a key printed with this layout shows its legend `which` (main, shift, altgr)."""
    return which in DRAWS.get(layout or "center", ("main",))


def kind_of(key):
    legend = key.get("legend") or {}
    main = legend.get("main") or ""
    if not main:
        return None
    if legend.get("shift") or legend.get("altgr"):
        return "two"
    if re.fullmatch(r"F\d{1,2}", main) or re.fullmatch(r"f\d{1,2}", key.get("id") or ""):
        return "fkey"
    return "letter" if len(main) == 1 else "word"


def legend_layouts(seed, keys):
    """The board's scheme name and its patch entries: each key with a legend and no layout of its own,
    found by its ISO position, id, or a point inside it."""
    rand = random.Random(f"legend layouts {seed}")
    name = rand.choices(list(SCHEMES), [w for _, w in SCHEMES.values()])[0]
    scheme = SCHEMES[name][0]
    out = []
    for k in keys:
        kind = kind_of(k)
        if kind is None or (k.get("legend") or {}).get("layout") or k.get("r"):
            continue
        at = {"iso": k["iso"]} if k.get("iso") else {"id": k["id"]} if k.get("id") else {"at": [k["x"] + k.get("w", 1) / 2, k["y"] + k.get("h", 1) / 2]}
        out.append({**at, "legend": {"layout": kana_layout(k.get("legend") or {}) or scheme[kind]}})
    return name, out
