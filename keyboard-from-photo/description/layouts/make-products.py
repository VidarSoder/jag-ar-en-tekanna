"""The layout library's product layouts (products.json): the key arrays of boards that are not one
of the standard layouts (split, column-staggered, contoured, vintage, gaming, steno, ...), so a
description that names one (layout.ref) builds with its real keys. Written from sources/:

  qmk/<board>.info.json      QMK's keyboard data (key positions, sizes and rotations, in the order of
                             the LAYOUT macro's arguments; GPL-2.0, keyboards/<board>/info.json or
                             keyboard.json via keyboards.qmk.fm)
  qmk/<board>.keymap.c|json  the board's default keymap in QMK (its base layer gives each key's legend)
  research/<id>.json         layouts researched from makers' firmware, manuals and spec sheets: every
                             key's place, size, legend and role, with sources, confidence and notes
  kle/<name>.json            keyboard-layout-editor samples (MIT): keys, legends and cap colours

Each entry: name, pitchMm, sources, confidence, notes and keys (x, y, w, h in u, top-left corner;
r, rx, ry for a turned key; legend {main, shift}; role). Legends from a keymap are what the board
does, which is what its stock caps print for letters, numbers and symbols; modifier names are
written short and plain.

    python3 keyboard-from-photo/description/layouts/make-products.py
"""

import html
import json
import re
from pathlib import Path

HERE = Path(__file__).resolve().parent
SOURCES = HERE / "sources"
QMK_URL = "https://github.com/qmk/qmk_firmware/tree/master/keyboards/"

# ref (as descriptions name it) -> where its keys come from
QMK = {
    "qmk:split_3x5_2": ("ferris_sweep", "ferris/sweep", "Ferris Sweep"),
    "catalog:lily58": ("lily58_rev1", "lily58", "Lily58"),
    "catalog:sofle": ("sofle_rev1", "sofle", "Sofle"),
    "catalog:lotus58": ("tweetydabird_lotus58", "tweetydabird/lotus58", "Lotus58"),
    "catalog:kyria": ("splitkb_kyria_rev3", "splitkb/kyria", "splitkb Kyria"),
    "catalog:zsa-moonlander": ("zsa_moonlander", "zsa/moonlander", "ZSA Moonlander"),
    "catalog:zsa-voyager": ("zsa_voyager", "zsa/voyager", "ZSA Voyager"),
    "kle:preset/ErgoDox": ("ergodox_ez_base", "ergodox_ez", "ErgoDox EZ"),
    "catalog:keyboardio-model-100": ("keyboardio_model01", "keyboardio/model01", "Keyboardio Model 01 (the Model 100 has the same keys)"),
    "catalog:keychron-q0": ("keychron_q0_base", "keychron/q0", "Keychron Q0"),
    "kle:preset/Kinesis%20Advantage": ("kinesis_kint36", "kinesis", "Kinesis Advantage2 (kint36 controller)"),
    "catalog:microsoft-sculpt": ("ms_sculpt", "ms_sculpt", "Microsoft Sculpt Ergonomic"),
    "catalog:stenokeyboards-uni-v4": ("stenokeyboards_the_uni_usb_c", "stenokeyboards/the_uni", "StenoKeyboards The Uni"),
    "catalog:x-bows-nature": ("xbows_nature", "xbows/nature", "X-Bows Nature"),
}
RESEARCH = {
    "catalog:glove80": "glove80", "catalog:kinesis-advantage-360": "kinesis-advantage-360", "catalog:dygma-defy": "dygma-defy",
    "catalog:maltron-single-hand-left": "maltron-single-hand-left", "catalog:dactyl-manuform-4x5": "dactyl-manuform-4x5",
    "catalog:kinesis-freestyle2": "kinesis-freestyle2", "catalog:logitech-g13": "logitech-g13", "catalog:preh-mci-128": "preh-mci-128",
    "catalog:razer-tartarus-v2": "razer-tartarus-v2", "catalog:southpaw75": "southpaw75", "catalog:stenograph-luminex-ii": "stenograph-luminex-ii",
    "catalog:logitech-k400-plus": "logitech-k400-plus", "catalog:logitech-dinovo-edge": "logitech-dinovo-edge",
    "catalog:cherry-g84-4400": "cherry-g84-4400",
    "catalog:apple-ii-plus": "apple-ii-plus", "catalog:apple-iie": "apple-iie", "catalog:apple-iic": "apple-iic",
    "catalog:apple-iie-platinum": "apple-iie-platinum", "catalog:apple-iii": "apple-iii", "catalog:apple-m1242": "apple-m1242",
    "catalog:apple-m0120": "apple-m0120", "catalog:bbc-micro": "bbc-micro", "catalog:ibm-model-f-xt": "ibm-model-f-xt",
    "catalog:ibm-model-f-at": "ibm-model-f-at", "catalog:bigkeys-lx-abc": "bigkeys-lx-abc",
    "catalog:blackberry-key2": "blackberry-key2", "catalog:typematrix-2030": "typematrix-2030",
}
KLE = {
    "kle:samples/symbolics-spacecadet": ("symbolics-spacecadet", "Symbolics Space-cadet"),
    "catalog:commodore-64": ("commodore-vic20", "Commodore 64 (keys as the VIC-20's, which it shares)"),
}
KLE_URL = "https://github.com/ijprest/keyboard-layout-editor/blob/master/samples/"

# --- QMK keycodes -> what the cap says, and its colour group ------------------------------------

SHIFTED = {"1": "!", "2": "@", "3": "#", "4": "$", "5": "%", "6": "^", "7": "&", "8": "*", "9": "(", "0": ")"}
PUNCT = {"MINS": ("-", "_"), "MINUS": ("-", "_"), "EQL": ("=", "+"), "EQUAL": ("=", "+"), "LBRC": ("[", "{"), "RBRC": ("]", "}"),
         "BSLS": ("\\", "|"), "SCLN": (";", ":"), "QUOT": ("'", '"'), "GRV": ("`", "~"), "COMM": (",", "<"), "DOT": (".", ">"),
         "SLSH": ("/", "?"), "NUBS": ("\\", "|"), "NUHS": ("#", "~")}
SYMBOLS = {"EXLM": "!", "AT": "@", "HASH": "#", "DLR": "$", "PERC": "%", "CIRC": "^", "AMPR": "&", "ASTR": "*", "LPRN": "(",
           "RPRN": ")", "UNDS": "_", "PLUS": "+", "LCBR": "{", "RCBR": "}", "PIPE": "|", "COLN": ":", "DQUO": '"', "TILD": "~",
           "LABK": "<", "RABK": ">", "QUES": "?"}
NAMED = {"ESC": ("Esc", "modifier"), "ENT": ("Enter", "modifier"), "ENTER": ("Enter", "modifier"), "TAB": ("Tab", "modifier"),
         "BSPC": ("Bksp", "modifier"), "DEL": ("Del", "nav"), "SPC": ("", "space"), "SPACE": ("", "space"),
         "CAPS": ("Caps", "modifier"), "LSFT": ("Shift", "modifier"), "RSFT": ("Shift", "modifier"), "LCTL": ("Ctrl", "modifier"),
         "RCTL": ("Ctrl", "modifier"), "LALT": ("Alt", "modifier"), "RALT": ("AltGr", "modifier"), "LGUI": ("Win", "modifier"),
         "RGUI": ("Win", "modifier"), "LCMD": ("Cmd", "modifier"), "RCMD": ("Cmd", "modifier"), "APP": ("Menu", "modifier"),
         "HOME": ("Home", "nav"), "END": ("End", "nav"), "PGUP": ("PgUp", "nav"), "PGDN": ("PgDn", "nav"), "INS": ("Ins", "nav"),
         "LEFT": ("←", "nav"), "RGHT": ("→", "nav"), "UP": ("↑", "nav"), "DOWN": ("↓", "nav"), "PSCR": ("PrtSc", "function"),
         "SCRL": ("ScrLk", "function"), "PAUS": ("Pause", "function"), "NUM": ("Num", "numpad"), "HYPR": ("Hyper", "modifier"),
         "MEH": ("Meh", "modifier"), "MUTE": ("Mute", "media"), "VOLU": ("Vol+", "media"), "VOLD": ("Vol−", "media"),
         "MPLY": ("Play", "media"), "MNXT": ("Next", "media"), "MPRV": ("Prev", "media"),
         "PSLS": ("/", "numpad"), "PAST": ("*", "numpad"), "PMNS": ("−", "numpad"), "PPLS": ("+", "numpad"), "PENT": ("Enter", "numpad"),
         "PDOT": (".", "numpad"), "PEQL": ("=", "numpad"), "PCMM": (",", "numpad")}
BLANK = {"KC_NO", "XXXXXXX", "KC_TRNS", "_______", "KC_TRANSPARENT"}


def keycode(code, aliases):
    """A keymap entry -> (legend main, shift, role)."""
    code = aliases.get(code, code).strip()
    if code in BLANK:
        return "", None, "modifier"
    for pattern in (r"^\w+_T\((.+)\)$", r"^MT\([^,]+,\s*(.+)\)$", r"^LT\([^,]+,\s*(.+)\)$", r"^[LR]?(?:SFT|CTL|ALT|GUI|S|C|A|G)\((.+)\)$"):
        m = re.match(pattern, code)
        if m:
            return keycode(m.group(1), aliases)
    m = re.match(r"^(?:MO|TG|TT|OSL|TO|DF|LM)\(\s*_?(\w+?)\s*(?:,.*)?\)$", code)
    if m:
        name = m.group(1)
        return (name.title()[:6] if not name.isdigit() else f"L{name}"), None, "modifier"
    if code.startswith("OSM("):
        return "Shift" if "SFT" in code else ("Ctrl" if "CTL" in code else ("Alt" if "ALT" in code else "Win")), None, "modifier"
    k = code[3:] if code.startswith("KC_") else code
    if re.fullmatch(r"[A-Z]", k):
        return k, None, "alpha"
    if re.fullmatch(r"[0-9]", k):
        return k, SHIFTED[k], "alpha"
    if re.fullmatch(r"P[0-9]", k):
        return k[1], None, "numpad"
    if re.fullmatch(r"F([1-9]|1[0-9]|2[0-4])", k):
        return k, None, "function"
    if k in PUNCT:
        main, shift = PUNCT[k]
        return main, shift, "alpha"
    if k in SYMBOLS:
        return SYMBOLS[k], None, "alpha"
    if k in NAMED:
        main, role = NAMED[k]
        return main, None, role
    if k.startswith(("STN_", "QK_STENO")):                  # steno chords: the stroke's letter
        return k.split("_")[-1][:3], None, "alpha"
    return "", None, "modifier"                              # a board function with no printed legend


def strip_c(text):
    text = re.sub(r"/\*.*?\*/", "", text, flags=re.S)
    return re.sub(r"//[^\n]*", "", text)


def split_args(body):
    out, depth, cur = [], 0, ""
    for ch in body:
        if ch == "(":
            depth += 1
        elif ch == ")":
            depth -= 1
        if ch == "," and depth == 0:
            out.append(cur.strip())
            cur = ""
        else:
            cur += ch
    if cur.strip():
        out.append(cur.strip())
    return out


def base_layer(path):
    """The keymap's first layer: (layout macro name, its keycodes in argument order, #define aliases)."""
    if path.suffix == ".json":
        km = json.loads(path.read_text())
        return km["layout"], km["layers"][0], {}
    text = strip_c(path.read_text())
    aliases = dict(re.findall(r"#define\s+(\w+)\s+(\S.*)", text))
    start = text.index("keymaps[]")
    m = re.compile(r"(LAYOUT\w*)\s*\(").search(text, start)
    depth, i = 1, m.end()
    while depth:
        depth += {"(": 1, ")": -1}.get(text[i], 0)
        i += 1
    return m.group(1), split_args(text[m.end():i - 1]), aliases


def from_qmk(ref, stem, folder, name):
    info = json.loads((SOURCES / "qmk" / f"{stem}.info.json").read_text())
    board = next(iter(info["keyboards"].values()))
    keymap = next(p for p in (SOURCES / "qmk").glob(f"{stem}.keymap.*"))
    macro, codes, aliases = base_layer(keymap)
    layouts = board["layouts"]
    macro = board.get("layout_aliases", {}).get(macro, macro)
    layout = layouts.get(macro) or next((l for l in layouts.values() if len(l["layout"]) == len(codes)), None)
    if layout is None or len(layout["layout"]) != len(codes):
        raise SystemExit(f"{ref}: the keymap's {macro} ({len(codes)} keys) matches no layout in {stem}.info.json")
    keys = []
    for k, code in zip(layout["layout"], codes):
        main, shift, role = keycode(code, aliases)
        key = {"x": k["x"], "y": k["y"], "w": k.get("w", 1), "h": k.get("h", 1), "role": role}
        for f in ("r", "rx", "ry"):
            if f in k:
                key[f] = k[f]
        if main or shift:
            key["legend"] = {"main": main, **({"shift": shift} if shift else {})}
        keys.append(key)
    return {"name": name, "pitchMm": 19.05, "keys": keys,
            "sources": [{"url": QMK_URL + folder, "what": "key positions, sizes and rotations (info.json, keyboards.qmk.fm)", "licence": "GPL-2.0 (QMK)"},
                        {"url": QMK_URL + folder + "/keymaps/default", "what": "legends: the default keymap's base layer", "licence": "GPL-2.0 (QMK)"}],
            "confidence": "high for places and sizes (the firmware's own physical layout); legends are the default keymap's base layer, "
                          "which the stock caps follow for letters, numbers and symbols but not always for modifiers",
            "notes": f"QMK layout {macro}, {len(keys)} keys."}


def from_research(ref, stem):
    d = json.loads((SOURCES / "research" / f"{stem}.json").read_text())
    keys = []
    for k in d["keys"]:
        key = {f: k[f] for f in ("x", "y", "w", "h", "x2", "y2", "w2", "h2", "r", "rx", "ry") if f in k}
        key.setdefault("w", 1)
        key.setdefault("h", 1)
        key["role"] = k.get("role") or "alpha"
        main, shift = k.get("label") or "", k.get("shift")
        if main or shift:
            key["legend"] = {"main": main, **({"shift": shift} if shift else {})}
        keys.append(key)
    out = {"name": d["name"], "pitchMm": d.get("pitchMm", 19.05), "keys": keys, "sources": d.get("sources", []),
           "confidence": d.get("confidence", ""), "notes": d.get("notes", "")}
    if d.get("pitchYMm"):
        out["pitchYMm"] = d["pitchYMm"]
    return out


def kle_rows(data):
    """keyboard-layout-editor's raw rows -> keys (x, y, w, h, x2.., r, rx, ry, labels, colour)."""
    keys, y, r, rx, ry = [], 0.0, 0.0, 0.0, 0.0
    c = "#cccccc"
    for row in data:
        if not isinstance(row, list):
            continue
        x = rx
        props = {}
        for item in row:
            if isinstance(item, dict):
                if "r" in item:
                    r = item["r"]
                if "rx" in item:
                    rx = item["rx"]
                    x, y = rx, ry
                if "ry" in item:
                    ry = item["ry"]
                    x, y = rx, ry
                x += item.get("x", 0)
                y += item.get("y", 0)
                c = item.get("c", c)
                props.update({k: item[k] for k in ("w", "h", "x2", "y2", "w2", "h2") if k in item})
                continue
            key = {"x": round(x, 4), "y": round(y, 4), "w": props.get("w", 1), "h": props.get("h", 1), "label": item, "colour": c}
            for f in ("x2", "y2", "w2", "h2"):
                if f in props:
                    key[f] = props[f]
            if r:
                key.update({"r": r, "rx": rx, "ry": ry})
            keys.append(key)
            x += props.get("w", 1)
            props = {}
        y += 1
    return keys


def kle_legend(label):
    parts = [html.unescape(re.sub(r"<[^>]+>", " ", p)).strip() for p in label.split("\n")]
    parts = [re.sub(r"\s+", " ", p) for p in parts]
    if len(parts) > 1 and parts[1]:
        return parts[1], parts[0] or None
    main = next((p for p in parts if p), "")
    return main, None


def from_kle(ref, stem, name):
    data = json.loads((SOURCES / "kle" / f"{stem}.json").read_text())
    keys = []
    for k in kle_rows(data):
        main, shift = kle_legend(k.pop("label"))
        colour = k.pop("colour")
        k["role"] = "alpha" if len(main) == 1 else ("space" if not main and k["w"] >= 4 else "modifier")
        if main or shift:
            k["legend"] = {"main": main, **({"shift": shift} if shift else {})}
        k["colour"] = {"cap": colour.lower()}
        keys.append(k)
    return {"name": name, "pitchMm": 19.05, "keys": keys,
            "sources": [{"url": KLE_URL + stem, "what": "keys, legends and cap colours (keyboard-layout-editor sample)", "licence": "MIT"}],
            "confidence": "medium: a hand-drawn layout of the board, not measured",
            "notes": f"{len(keys)} keys."}


def main():
    products = {}
    for ref, (stem, folder, name) in QMK.items():
        products[ref] = from_qmk(ref, stem, folder, name)
    for ref, stem in RESEARCH.items():
        if (SOURCES / "research" / f"{stem}.json").exists():
            products[ref] = from_research(ref, stem)
    for ref, (stem, name) in KLE.items():
        products[ref] = from_kle(ref, stem, name)
    about = ("Product layouts (make-products.py): the key arrays of boards outside the standard layouts, keyed by the "
             "layout.ref descriptions name them by. Sources per entry; QMK data is GPL-2.0, keyboard-layout-editor samples MIT.")
    (HERE / "products.json").write_text(json.dumps({"about": about, "layouts": dict(sorted(products.items()))}, indent=1, ensure_ascii=False) + "\n")
    for ref, p in sorted(products.items()):
        print(f"{ref:44s} {len(p['keys']):4d} keys  {sum(1 for k in p['keys'] if k.get('legend'))} with legends")


if __name__ == "__main__":
    main()
