"""The layout library's product layouts (products.json): the key arrays of boards that are not one
of the standard layouts (split, column-staggered, contoured, vintage, gaming, steno, ...), so a
description that names one (layout.ref) builds with its real keys. Written from sources/:

  qmk/<board>.info.json      QMK's keyboard data (key positions, sizes and rotations, in the order of
                             the LAYOUT macro's arguments; GPL-2.0, keyboards/<board>/info.json or
                             keyboard.json via keyboards.qmk.fm)
  qmk/<board>.keymap.c|json  the board's default keymap in QMK (its base layer gives each key's legend)
  qmk/<board>.keyboard.json  a QMK keyboard.json or info.json fetched raw from a repository pinned to a
                             commit (QMK_PINNED: repository, commit and paths recorded per board), with
                             the knob that sits in a key's place marked kind "encoder"
  research/<id>.json         layouts researched from makers' firmware, manuals and spec sheets: every
                             key's place, size, legend and role, with sources, confidence and notes
  kle/<name>.json            keyboard-layout-editor samples (MIT): keys, legends and cap colours

Each entry: name, pitchMm, sources, confidence, notes and keys (x, y, w, h in u, top-left corner;
r, rx, ry for a turned key; legend {main, shift}; role; kind "encoder" for a knob in a key's place)
and, for knobs, rollers and dials on the case outside the key grid, controls (kind, centre x and y in u,
diameterMm, source). Legends from a keymap are what the board
does, which is what its stock caps print for letters, numbers and symbols; modifier names are
written short and plain. The order of products.json is kept from run to run and new layouts are
added at its end: the reader's names (training/reader/vocab.py) index it.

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
    # the SweClockers study's boards that QMK lacks: VIA/Vial, maker forks, drawings or measured photos (each file says which)
    "catalog:akko-3098b-plus": "akko-3098b-plus", "catalog:akko-5075b-plus": "akko-5075b-plus",
    "catalog:akko-5075b-plus-iso": "akko-5075b-plus-iso", "catalog:asus-rog-azoth": "asus-rog-azoth",
    "catalog:asus-rog-azoth-iso": "asus-rog-azoth-iso", "catalog:asus-rog-falchion": "asus-rog-falchion",
    "catalog:cherry-mx-board-3-0-s": "cherry-mx-board-3-0-s", "catalog:cherry-mx-board-3-0-s-iso": "cherry-mx-board-3-0-s-iso",
    "catalog:cooler-master-sk622": "cooler-master-sk622", "catalog:corsair-k100": "corsair-k100",
    "catalog:corsair-k100-iso": "corsair-k100-iso", "catalog:corsair-k65-plus": "corsair-k65-plus",
    "catalog:corsair-k65-plus-iso": "corsair-k65-plus-iso", "catalog:corsair-k95-platinum-xt": "corsair-k95-platinum-xt",
    "catalog:corsair-k95-platinum-xt-iso": "corsair-k95-platinum-xt-iso", "catalog:ducky-shine-7": "ducky-shine-7",
    "catalog:ducky-shine-7-iso": "ducky-shine-7-iso", "catalog:epomaker-th80-v2-pro": "epomaker-th80-v2-pro",
    "catalog:glorious-gmmk-3-pro-100": "glorious-gmmk-3-pro-100", "catalog:glorious-gmmk-3-pro-65": "glorious-gmmk-3-pro-65",
    "catalog:glorious-gmmk-3-pro-75": "glorious-gmmk-3-pro-75",
    "catalog:glorious-gmmk-3-pro-75-iso": "glorious-gmmk-3-pro-75-iso", "catalog:lofree-flow84": "lofree-flow84",
    "catalog:logitech-g815": "logitech-g815", "catalog:logitech-g815-iso": "logitech-g815-iso",
    "catalog:logitech-g915": "logitech-g915", "catalog:logitech-g915-iso": "logitech-g915-iso",
    "catalog:logitech-mx-keys-s": "logitech-mx-keys-s", "catalog:logitech-mx-keys-s-iso": "logitech-mx-keys-s-iso",
    "catalog:logitech-mx-mechanical": "logitech-mx-mechanical",
    "catalog:logitech-mx-mechanical-iso": "logitech-mx-mechanical-iso", "catalog:nuphy-air60-v2": "nuphy-air60-v2",
    "catalog:nuphy-air75-v2": "nuphy-air75-v2", "catalog:nuphy-air96-v2": "nuphy-air96-v2",
    "catalog:qwertykeys-qk65-mk3": "qwertykeys-qk65-mk3", "catalog:qwertykeys-qk80-mk2": "qwertykeys-qk80-mk2",
    "catalog:steelseries-apex-pro-tkl-gen3": "steelseries-apex-pro-tkl-gen3",
    "catalog:steelseries-apex-pro-tkl-gen3-iso": "steelseries-apex-pro-tkl-gen3-iso",
    "catalog:varmilo-minilo-75": "varmilo-minilo-75", "catalog:varmilo-muse65-he": "varmilo-muse65-he",
    "catalog:varmilo-muse65-he-iso": "varmilo-muse65-he-iso", "catalog:varmilo-va108": "varmilo-va108",
    "catalog:varmilo-va109": "varmilo-va109", "catalog:wobkey-crush80": "wobkey-crush80",
    "catalog:wooting-80he": "wooting-80he", "catalog:wooting-80he-iso": "wooting-80he-iso",
    "catalog:wooting-two-he": "wooting-two-he", "catalog:wooting-two-he-iso": "wooting-two-he-iso",
    "catalog:hp-960-ergonomic": "hp-960-ergonomic",
}
KLE = {
    "kle:samples/symbolics-spacecadet": ("symbolics-spacecadet", "Symbolics Space-cadet"),
    "catalog:commodore-64": ("commodore-vic20", "Commodore 64 (keys as the VIC-20's, which it shares)"),
}
KLE_URL = "https://github.com/ijprest/keyboard-layout-editor/blob/master/samples/"

# QMK keyboards fetched raw at a pinned commit: qmk/<stem>.keyboard.json is the file of `layoutFile`
# (the one holding `layouts`), qmk/<stem>.keymap.c the default keymap. `layout` names the physical
# layout the product is when the keymap uses a superset (its keys take their codes by matrix
# position); `layer` names the keymap layer whose codes the caps print (Keychron's Windows layer:
# its Mac layer prints media codes for the F-row); `encoders` are the knobs in a key's place
# (x, y as in the layout); `edits` pick the product's own option out of a superset layout.
QMK_SHA = "f5db962110615fd263c3ebf9f0402e7c2b08fbe4"        # qmk/qmk_firmware master, 2026-10-30
KC_SHA = "57e682caa0a821e6de1b589e6f983f266151ab02"         # Keychron/qmk_firmware branch 2025q3
KCW_SHA = "666862cb8123b64a6b96718d739c6203ad99031f"        # Keychron/qmk_firmware branch wireless_playground
QMK_REPO, KC_REPO = "qmk/qmk_firmware", "Keychron/qmk_firmware"


def _q(name, folder, layout_file, keymap, **more):
    return {"name": name, "repo": QMK_REPO, "commit": QMK_SHA, "folder": folder, "layoutFile": layout_file, "keymap": keymap, **more}


def _kc(name, folder, layout_file=None, commit=KC_SHA, **more):
    return {"name": name, "repo": KC_REPO, "commit": commit, "folder": folder, "layoutFile": layout_file or f"{folder}/keyboard.json",
            "keymap": f"{folder}/keymaps/default/keymap.c", "layer": "WIN_BASE", **more}


QMK_PINNED = {
    "catalog:glorious-gmmk-pro": _q("Glorious GMMK Pro 75 % (ANSI)", "gmmk/pro/rev1/ansi", "gmmk/pro/rev1/ansi/keyboard.json",
                                    "gmmk/pro/rev1/ansi/keymaps/default/keymap.c", encoders=[[15.5, 0]]),
    "catalog:glorious-gmmk-pro-iso": _q("Glorious GMMK Pro 75 % (ISO)", "gmmk/pro/rev1/iso", "gmmk/pro/rev1/iso/keyboard.json",
                                        "gmmk/pro/rev1/iso/keymaps/default/keymap.c", encoders=[[15.5, 0]]),
    "catalog:monsgeek-m1": _q("MonsGeek M1 (ANSI)", "monsgeek/m1", "monsgeek/m1/keyboard.json", "monsgeek/m1/keymaps/default/keymap.c",
                              layout="LAYOUT_ansi", encoders=[[15.5, 0]]),
    "catalog:meletrix-zoom75": _q("Meletrix Zoom75 (ANSI, knob module)", "meletrix/zoom75", "meletrix/zoom75/keyboard.json",
                                  "meletrix/zoom75/keymaps/default/keymap.c", encoders=[[15, 0]], edits=[
                                      {"merge": [[13, 1.25], [14, 1.25]], "why": "the stock 2u Backspace (LAYOUT holds the split option too)"},
                                      {"merge": [[0, 4.25], [1.25, 4.25]], "why": "the stock 2.25u left Shift (LAYOUT holds the split ISO option too)"},
                                      {"merge": [[3.75, 5.25], [6, 5.25], [7.25, 5.25]], "why": "the stock 6.25u space (LAYOUT holds the split space too)"}]),
    "catalog:meletrix-zoom65": _q("Meletrix Zoom65 (ANSI blocker, module top right)", "meletrix/zoom65", "meletrix/zoom65/keyboard.json",
                                  "meletrix/zoom65/keymaps/default/keymap.c", layout="LAYOUT_65_ansi_blocker", edits=[
                                      {"drop": [15, 0], "why": "the module bay right of Backspace: an LCD by default (a knob, badge or one key "
                                                               "are options), not a key cap; recorded as a control"}],
                                  controls=[{"kind": "other", "x": 15.5, "y": 0.5, "w": 1, "h": 1,
                                             "label": "module bay: LCD by default (knob, badge or a key are options)",
                                             "diameterMm": None, "source": "https://zoom65.com/"}]),
    "catalog:corne": _q("Corne (crkbd), 3x6 + 3 thumbs per half", "crkbd", "crkbd/info.json", "crkbd/keymaps/default/keymap.c"),
    "catalog:olkb-preonic": _q("OLKB Preonic (5x12 grid)", "preonic/rev3", "preonic/rev3/keyboard.json", "preonic/keymaps/default/keymap.c"),
    "catalog:glorious-gmmk-2-96": _q("Glorious GMMK 2 96 % (ANSI)", "gmmk/gmmk2/p96/ansi", "gmmk/gmmk2/p96/ansi/keyboard.json",
                                     "gmmk/gmmk2/p96/ansi/keymaps/default/keymap.c"),
    "catalog:glorious-gmmk-2-96-iso": _q("Glorious GMMK 2 96 % (ISO)", "gmmk/gmmk2/p96/iso", "gmmk/gmmk2/p96/iso/keyboard.json",
                                         "gmmk/gmmk2/p96/iso/keymaps/default/keymap.c"),
    "catalog:drop-shift-v2": _q("Drop SHIFT v2 (1800, ANSI)", "drop/shift/v2", "drop/shift/v2/keyboard.json", "drop/shift/keymaps/default/keymap.c"),
    "catalog:kbdfans-kbd75": _q("KBDfans KBD75 (rev2, ANSI, 16-key F-row)", "kbdfans/kbd75/rev2", "kbdfans/kbd75/rev2/keyboard.json",
                                "kbdfans/kbd75/keymaps/default/keymap.c", layout="LAYOUT_75_ansi"),
    "catalog:leopold-fc980m": _q("Leopold FC980M (1800-compact, 98 keys; QMK's FC980C has the same keys)", "fc980c", "fc980c/keyboard.json",
                                 "fc980c/keymaps/default/keymap.c"),
    "catalog:leopold-fc660m": _q("Leopold FC660M (66 keys; QMK's FC660C has the same keys)", "fc660c", "fc660c/keyboard.json",
                                 "fc660c/keymaps/default/keymap.c"),
    "catalog:mode-sonnet": _q("Mode Sonnet (75 %, M75H PCB, ANSI blocker)", "mode/m75h", "mode/m75h/keyboard.json", "mode/m75h/keymaps/default/keymap.c"),
    "catalog:ducky-one-2-sf": _q("Ducky One 2 SF (65 %, ANSI)", "ducky/one2sf/1967st/ansi", "ducky/one2sf/1967st/ansi/keyboard.json",
                                 "ducky/one2sf/1967st/ansi/keymaps/default/keymap.c"),
    "catalog:ibm-model-m-101": _q("IBM Model M Enhanced (101 keys, US)", "ibm/model_m/teensypp", "ibm/model_m/teensypp/keyboard.json",
                                  "ibm/model_m/teensypp/keymaps/default/keymap.c", edits=[
                                      {"drop": [12.75, 3.5], "why": "the ISO key left of Enter: not on the 101-key US board (LAYOUT holds 101/102)"},
                                      {"drop": [1.25, 4.5], "why": "the ISO key right of left Shift: not on the 101-key US board"},
                                      {"set": [0, 4.5], "w": 2.25, "why": "the US left Shift spans the dropped ISO key's place"},
                                      {"set": [13.75, 3.5], "x": 12.75, "w": 2.25, "why": "the US Enter spans the dropped ISO key's place"},
                                      {"set": [0, 3.5], "w": 1.75, "why": "Caps Lock reaches A (A at x 1.75 in the same layout)"}]),
    "catalog:keychron-q1-max": _kc("Keychron Q1 Max (ANSI, knob)", "keychron/q1_max/ansi_encoder", encoders=[[15.25, 0]]),
    "catalog:keychron-q1-max-iso": _kc("Keychron Q1 Max (ISO, knob)", "keychron/q1_max/iso_encoder", encoders=[[15.25, 0]]),
    "catalog:keychron-q1-he": _kc("Keychron Q1 HE (ANSI, knob)", "keychron/q1_he/ansi_encoder", encoders=[[15.25, 0]]),
    "catalog:keychron-q1-he-iso": _kc("Keychron Q1 HE (ISO, knob)", "keychron/q1_he/iso_encoder", encoders=[[15.25, 0]]),
    "catalog:keychron-v1-max": _kc("Keychron V1 Max (ANSI, knob)", "keychron/v1_max/ansi_encoder", encoders=[[15.25, 0]]),
    "catalog:keychron-v1-max-iso": _kc("Keychron V1 Max (ISO, knob)", "keychron/v1_max/iso_encoder", encoders=[[15.25, 0]]),
    "catalog:keychron-q1-pro": _kc("Keychron Q1 Pro (ANSI, knob)", "keychron/q1_pro/ansi_knob", "keychron/q1_pro/ansi_knob/info.json",
                                   commit=KCW_SHA, encoders=[[15.25, 0]]),
    "catalog:keychron-q1-pro-iso": _kc("Keychron Q1 Pro (ISO, knob)", "keychron/q1_pro/iso_knob", "keychron/q1_pro/iso_knob/info.json",
                                       commit=KCW_SHA, encoders=[[15.25, 0]]),
    "catalog:keychron-k2-max": _kc("Keychron K2 Max (ANSI, 84 keys)", "keychron/k2_max/ansi/rgb", "keychron/k2_max/info.json"),
    "catalog:keychron-k2-max-iso": _kc("Keychron K2 Max (ISO, 85 keys)", "keychron/k2_max/iso/rgb", "keychron/k2_max/info.json"),
    "catalog:keychron-k3-max": _kc("Keychron K3 Max (ANSI, 84 keys, low profile)", "keychron/k3_max/ansi/rgb", "keychron/k3_max/info.json"),
    "catalog:keychron-k3-max-iso": _kc("Keychron K3 Max (ISO, 85 keys, low profile)", "keychron/k3_max/iso/rgb", "keychron/k3_max/info.json"),
    "catalog:keychron-k1-pro": _kc("Keychron K1 Pro (TKL, ANSI, low profile)", "keychron/k1_pro/ansi/rgb", "keychron/k1_pro/info.json", commit=KCW_SHA),
    "catalog:keychron-k1-pro-iso": _kc("Keychron K1 Pro (TKL, ISO, low profile)", "keychron/k1_pro/iso/rgb", "keychron/k1_pro/info.json", commit=KCW_SHA),
    "catalog:keychron-q2-max": _kc("Keychron Q2 Max (65 %, ANSI, knob)", "keychron/q2_max/ansi_encoder", encoders=[[15.25, 0]]),
    "catalog:keychron-q2-max-iso": _kc("Keychron Q2 Max (65 %, ISO, knob)", "keychron/q2_max/iso_encoder", encoders=[[15.25, 0]]),
    "catalog:keychron-q3-max": _kc("Keychron Q3 Max (TKL, ANSI, knob)", "keychron/q3_max/ansi_encoder", encoders=[[14, 0]]),
    "catalog:keychron-q3-max-iso": _kc("Keychron Q3 Max (TKL, ISO, knob)", "keychron/q3_max/iso_encoder", encoders=[[14, 0]]),
    "catalog:keychron-q5-max": _kc("Keychron Q5 Max (96 %, ANSI, knob)", "keychron/q5_max/ansi_encoder", encoders=[[19.5, 0]]),
    "catalog:keychron-q5-max-iso": _kc("Keychron Q5 Max (96 %, ISO, knob)", "keychron/q5_max/iso_encoder", encoders=[[19.5, 0]]),
    "catalog:keychron-q6-max": _kc("Keychron Q6 Max (full size, ANSI, knob)", "keychron/q6_max/ansi_encoder", encoders=[[14, 0]]),
    "catalog:keychron-q6-max-iso": _kc("Keychron Q6 Max (full size, ISO, knob)", "keychron/q6_max/iso_encoder", encoders=[[14, 0]]),
}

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
         "PDOT": (".", "numpad"), "PEQL": ("=", "numpad"), "PCMM": (",", "numpad"),
         "GESC": ("Esc", "modifier"), "QK_GESC": ("Esc", "modifier"), "RIGHT": ("→", "nav"), "LWIN": ("Win", "modifier"),
         "RWIN": ("Win", "modifier"), "LOPT": ("Opt", "modifier"), "ROPT": ("Opt", "modifier"), "LOPTN": ("Opt", "modifier"),
         "ROPTN": ("Opt", "modifier"), "LCMMD": ("Cmd", "modifier"), "RCMMD": ("Cmd", "modifier"), "CALC": ("Calc", "media"),
         "PRINT_SCREEN": ("PrtSc", "function"), "SCROLL_LOCK": ("ScrLk", "function"), "NUM_LOCK": ("Num", "numpad"),
         "INSERT": ("Ins", "nav"), "DELETE": ("Del", "nav"), "BACKSPACE": ("Bksp", "modifier"), "ESCAPE": ("Esc", "modifier")}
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
        if "FN" in name.upper() and code.startswith("MO("):           # MO(WIN_FN), MO(_FN1): the cap prints Fn
            return "Fn", None, "modifier"
        return (name.title()[:6] if not name.isdigit() else f"L{name}"), None, "modifier"
    if code in ("FN_MAC", "FN_WIN", "MO_FN"):
        return "Fn", None, "modifier"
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


def base_layer(path, layer=None):
    """The keymap's first layer, or the one named `layer`: (layout macro name, its keycodes in
    argument order, #define aliases)."""
    if path.suffix == ".json":
        km = json.loads(path.read_text())
        return km["layout"], km["layers"][0], {}
    text = strip_c(path.read_text())
    aliases = dict(re.findall(r"#define\s+(\w+)\s+(\S.*)", text))
    start = text.index("keymaps[]")
    if layer:
        start = re.compile(r"\[\s*" + layer + r"\s*\]\s*=").search(text, start).end()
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


def stem_of(folder):
    return folder.replace("/", "_")


def from_pinned(ref, spec):
    """A QMK keyboard fetched raw at a pinned commit (QMK_PINNED)."""
    stem = stem_of(spec["folder"])
    data = json.loads((SOURCES / "qmk" / f"{stem}.keyboard.json").read_text())
    layouts, aliases = data["layouts"], data.get("layout_aliases", {})
    macro, codes, defines = base_layer(SOURCES / "qmk" / f"{stem}.keymap.c", spec.get("layer"))
    macro = aliases.get(macro, macro)
    if len(layouts[macro]["layout"]) != len(codes):
        raise SystemExit(f"{ref}: the keymap's {macro} has {len(codes)} keys, the layout {len(layouts[macro]['layout'])}")
    by_matrix = {tuple(k["matrix"]): c for k, c in zip(layouts[macro]["layout"], codes)}
    target = spec.get("layout", macro)
    raw = [dict(k, code=by_matrix.get(tuple(k["matrix"]), "KC_NO")) for k in layouts[aliases.get(target, target)]["layout"]]
    at = lambda xy: next(k for k in raw if [k["x"], k["y"]] == xy)          # noqa: E731
    for edit in spec.get("edits", []):
        if "merge" in edit:
            group = [at(xy) for xy in edit["merge"]]
            group[0]["w"] = sum(k.get("w", 1) for k in group)
            for k in group[1:]:
                raw.remove(k)
        elif "drop" in edit:
            raw.remove(at(edit["drop"]))
        elif "set" in edit:
            at(edit["set"]).update({f: v for f, v in edit.items() if f in ("x", "y", "w", "h")})
    encoders = [list(xy) for xy in spec.get("encoders") or []]
    keys = []
    for k in raw:
        main, shift, role = keycode(k["code"], defines)
        key = {"x": k["x"], "y": k["y"], "w": k.get("w", 1), "h": k.get("h", 1), "role": role}
        for f in ("r", "rx", "ry"):
            if f in k:
                key[f] = k[f]
        if [k["x"], k["y"]] in encoders:
            key.update({"role": "media", "kind": "encoder"})
            main = shift = None
        elif key["w"] == 1.25 and key["h"] == 2 and main == "Enter":   # QMK's ISO Enter: its top row reaches 0.25u further left
            key.update({"x2": -0.25, "y2": 0, "w2": 1.5, "h2": 1})
        if main or shift:
            key["legend"] = {"main": main, **({"shift": shift} if shift else {})}
        keys.append(key)
    raw_url = f"https://github.com/{spec['repo']}/blob/{spec['commit']}/keyboards/"
    sources = [{"url": raw_url + spec["layoutFile"], "what": f"key positions and sizes ({target})", "licence": "GPL-2.0-or-later (QMK)"},
               {"url": raw_url + spec["keymap"], "what": "legends: the default keymap's " + (f"{spec['layer']} layer" if spec.get("layer") else "base layer"),
                "licence": "GPL-2.0-or-later (QMK)"}]
    notes = [f"QMK layout {target}, {len(keys)} keys, from {spec['repo']} at {spec['commit'][:12]}."]
    if encoders:
        notes.append("The knob in a key's place (" + ", ".join(f"x {x} y {y}" for x, y in encoders) + ") is kind encoder; its press is a key in the matrix.")
    notes += [f"Edit: {e['why']}." for e in spec.get("edits", [])]
    out = {"name": spec["name"], "pitchMm": 19.05, "keys": keys, "sources": sources,
           "confidence": "high for places and sizes (the firmware's own physical layout, which can draw a dropped arrow cluster or a "
                         "gap a little differently from the case); legends are the default keymap's, which the stock caps follow for "
                         "letters, numbers and symbols but not always for modifiers",
           "notes": " ".join(notes)}
    if spec.get("controls"):
        out["controls"] = [control(c) for c in spec["controls"]]
    return out


def from_research(ref, stem):
    d = json.loads((SOURCES / "research" / f"{stem}.json").read_text())
    keys = []
    for k in d["keys"]:
        key = {f: k[f] for f in ("x", "y", "w", "h", "x2", "y2", "w2", "h2", "r", "rx", "ry", "kind") if f in k}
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
    if d.get("controls"):
        out["controls"] = [control(c) for c in d["controls"]]
    return out


CONTROL_FIELDS = ("kind", "x", "y", "w", "h", "r", "diameterMm", "orientation", "count", "label", "colour", "source")


def control(c):
    """A control off the key grid as keyboard/1 says it (features.controls), plus its source; what a
    research file says beyond that stays in its notes."""
    return {f: c[f] for f in CONTROL_FIELDS if f in c}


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


# Stock caps that print a media F row (2026-11-16): each F key's icon is its main legend and its number is printed small
# (extra), as gold labels them; the keymap only knows F1-F12. Keychron's K and Q boards print one row (the public
# keychron-k2-top and k3 references and every Keychron Q Max board in gold agree); its V1 Max prints another and is
# left as the keymap has it until a public photo shows it.
MEDIA_ROWS = {"keychron": ("☼", "☀", "⧉", "▦", "◡", "◠", "⏪", "⏯", "⏩", "🔇", "🔉", "🔊")}
MEDIA_PRODUCTS = {"keychron": lambda ref: ref.startswith("catalog:keychron-") and not ref.startswith("catalog:keychron-v1")}


def media_row(product, icons):
    """Put the media icons on a product's F1-F12 keys, their numbers small. Returns how many keys changed."""
    changed = 0
    for key in product["keys"]:
        m = re.fullmatch(r"F(\d+)", (key.get("legend") or {}).get("main") or "")
        if m and 1 <= int(m.group(1)) <= 12 and icons[int(m.group(1)) - 1]:
            key["legend"] = {"main": icons[int(m.group(1)) - 1], "extra": [m.group(0)]}
            changed += 1
    if changed:
        product["notes"] += (" The F row's legends are the media icons its stock caps print, the F numbers small "
                             "(make-products.py MEDIA_ROWS).")
    return changed


def main():
    products = {}
    for ref, (stem, folder, name) in QMK.items():
        products[ref] = from_qmk(ref, stem, folder, name)
    for ref, spec in QMK_PINNED.items():
        products[ref] = from_pinned(ref, spec)
    for ref, stem in RESEARCH.items():
        if (SOURCES / "research" / f"{stem}.json").exists():
            products[ref] = from_research(ref, stem)
    for ref, (stem, name) in KLE.items():
        products[ref] = from_kle(ref, stem, name)
    for maker, icons in MEDIA_ROWS.items():
        for ref in sorted(products):
            if MEDIA_PRODUCTS[maker](ref):
                media_row(products[ref], icons)
    about = ("Product layouts (make-products.py): the key arrays of boards outside the standard layouts, keyed by the "
             "layout.ref descriptions name them by. Sources per entry; QMK data is GPL-2.0, keyboard-layout-editor samples MIT.")
    old = list(json.loads((HERE / "products.json").read_text())["layouts"]) if (HERE / "products.json").exists() else []
    order = [r for r in old if r in products] + sorted(r for r in products if r not in old)   # the reader indexes this order
    (HERE / "products.json").write_text(json.dumps({"about": about, "layouts": {r: products[r] for r in order}}, indent=1, ensure_ascii=False) + "\n")
    for ref, p in sorted(products.items()):
        print(f"{ref:44s} {len(p['keys']):4d} keys  {sum(1 for k in p['keys'] if k.get('legend'))} with legends")


if __name__ == "__main__":
    main()
