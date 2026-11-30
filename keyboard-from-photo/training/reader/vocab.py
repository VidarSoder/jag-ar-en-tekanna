"""What the reader names: the classes of each of its outputs, from vocab.json (the one source:
training, the synthetic photos and, through the exported model and the builder's command line, the
page's describe() all read it).

A label is an index into one of these lists. The order is part of a trained model: append, never
reorder or remove (a model trained on the old list would read the wrong names).

    mug-from-photo/training/.venv/bin/python keyboard-from-photo/training/reader/vocab.py --append

appends what the library and the study have that the lists lack (new layouts and products in
description/layouts/, new boards in catalog/looks.json), each layout with its form size and
standard (refForm), at the end; nothing already there moves. With --forms it makes every layout's
form again by the current rules (refForm is data about the layouts, not part of a trained model).
"""

import json
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
PART = HERE.parents[1]
LIBRARY = PART / "description" / "layouts"
FILE = HERE / "vocab.json"
DATA = json.loads(FILE.read_text())

VOCAB = DATA["lists"]
COLOURS = DATA["colours"]                                    # the colours read (sRGB, 0-1): the plastic's own, not the photo's pixel
MECHANISM = DATA["mechanism"]                                # what each build is described as (keyboard/1 internals.mechanism)
# The boards the owner's study names (catalog/looks.json, one per study row, in the study's order).
LOOKS = json.loads((PART / "catalog" / "looks.json").read_text())["models"]


def model_name(row):
    """A study row's name as the reader says it: 'Filco Majestouch' -> 'filco-majestouch'."""
    return "-".join("".join(c if c.isalnum() else " " for c in row.lower()).split())


def _real_builds():
    """{model index: build index} for the named boards whose real build is one the vocab names (HHKB and
    Realforce: topre; the IBM Model M: buckling-spring). Renders draw them as their drawAs (Cherry MX
    stems) and labelled them so until 2026-11-10; the label is what the board is, so describe.py labels
    them so from then and train-reader.py reads the older rows' build label through this map."""
    out = {}
    for m in LOOKS:
        real = {b["build"].get("real") for b in m["boards"]}
        drawn = {b["build"].get("drawAs") for b in m["boards"]}
        if len(real) == 1 and (r := real.pop()) in VOCAB["build"] and r not in drawn and model_name(m["studyRow"]) in VOCAB["model"]:
            out[VOCAB["model"].index(model_name(m["studyRow"]))] = VOCAB["build"].index(r)
    return out


REAL_BUILD = _real_builds()

# Profiles a photo cannot tell apart are one name, in training and in judging (2026-11-12). OEM and Cherry caps
# differ by a millimetre or two of height: gold, read by eye on zoomed crops, says oem 143 times and cherry 15, the
# teachers read cherry on 41 of gold's oem photos, and even on renders profile was right only 72 % of the time (t5).
# Cherry stays in the vocab (the head's shape and the builder's drawing are unchanged); the reader learns to say oem.
SAME_PROFILE = {"cherry": "oem"}
SAME_PROFILE_I = {VOCAB["profile"].index(a): VOCAB["profile"].index(b) for a, b in SAME_PROFILE.items()}

# The colour of a part as a class by eye, with an anchor value (2026-11-13). Gold's colours are the plastic's own
# colour judged by eye (eval/gold/README.md); a photo's pixels are lit, so dark caps sample about 0.11 lighter and
# light caps about 0.09 darker. On gold's 65 public references a sampled pixel is 0.114-0.119 off gold, t8's colour
# 0.092, the class by eye plus its anchor 0.058 (0.032-0.048 per board slot, coloured parts from the pixels). The
# classes and anchors come from gold's own 1,589 colours: lightness is the mean of the sRGB channels, chroma max minus
# min, warm a hue of 20-75 degrees. A neutral part is its anchor; a coloured one keeps hue and chroma from `sample`
# with its lightness by eye. Off-white is white; cream only when visibly warm.
COLOUR_ANCHORS = {"black": "#202224", "dark-grey": "#3a3b3e", "mid-grey": "#737375", "light-grey": "#c4c4be",
                  "white": "#e8e7e6", "beige": "#d0c9b0", "cream": "#e4dccc"}
COLOUR_CLASSES = tuple(COLOUR_ANCHORS) + ("coloured",)


def colour_class(hex_):
    """The class a #rrggbb colour falls in by the rules above (for renders' true colours and for checking records)."""
    r, g, b = (int(hex_[i:i + 2], 16) / 255 for i in (1, 3, 5))
    light, chroma = (r + g + b) / 3, max(r, g, b) - min(r, g, b)
    if chroma < 0.06:
        return next(c for c, top in (("black", 0.20), ("dark-grey", 0.35), ("mid-grey", 0.60), ("light-grey", 0.82),
                                     ("white", 2)) if light < top)
    if chroma <= 0.22:
        import colorsys
        hue = colorsys.rgb_to_hsv(r, g, b)[0] * 360
        if 20 <= hue <= 75 and light >= 0.55:
            return "cream" if light >= 0.82 else "beige"
    return "coloured"


def build_seen(lab):
    """Whether a render's picture shows its build. Renders pick mx-plate-pcb or rubber-dome-membrane (or scissor
    under low caps) at random beneath the same caps (synth/describe.py), so that label is noise to the reader; a
    named product's build is what the product is, learnt from the board. Real photos' builds come from the product
    and are always kept (2026-11-12)."""
    return lab.get("model", 0) != 0


# The profiles the builder can draw: one without geometry (keycap-profiles.json basis "unknown") is drawn as OEM caps
# (building/model.js), so a render labelled xda, kat, low-profile or chiclet shows OEM caps; its profile label is
# left out (2026-11-12). Those names are learnt from real photos.
_CAPS = json.loads((PART / "app" / "src" / "building" / "data" / "keycap-profiles.json").read_text())
_CAPS = _CAPS.get("profiles", _CAPS)
DRAWN_PROFILE_I = {i for i, p in enumerate(VOCAB["profile"]) if (_CAPS.get(p) or {}).get("basis", "unknown") != "unknown"}


def size_of(ref):
    """The form size a layout in the vocab is (products are 'other')."""
    return DATA["refForm"][ref]["size"]


def standard_of(ref):
    """The standard a layout in the vocab follows: iso, ansi, jis or none."""
    return DATA["refForm"][ref]["standard"]


# A product's form as gold names it (2026-11-01): a row-staggered board is ANSI or ISO at any size, as
# its catalogue name says ("... (75 %, ISO UK)"); "none" is left for ortholinear, split, ergonomic and
# odd vintage layouts. Products whose name says neither, set by hand from their keys. The size is the
# study's form size (catalog/looks.json), a full size with extra keys counted as full size and a 96 %
# as "other", as gold counts them; a product the study lacks, or one with no standard (a split or
# ergonomic board: gold calls a Corne "other"), is "other".
PRODUCT_STANDARD = {"catalog:ibm-model-m-101": "ansi", "catalog:leopold-fc660m": "ansi", "catalog:leopold-fc980m": "ansi",
                    "catalog:southpaw75": "ansi", "catalog:kinesis-freestyle2": "ansi", "catalog:logitech-k400-plus": "ansi"}
PRODUCT_SIZE = {"catalog:kbdfans-kbd75": "75"}                # the study draws a 60 % on its layout too
LOOK_SIZE = {"full-plus": "100"}
SIZES = ("100", "tkl", "75", "65", "60", "40")
APPLE_LAYOUTS = ("catalog:apple-magic-keyboard-", "catalog:apple-macbook-",   # layouts.json's Apple boards (not the Apple II products)
                 "catalog:apple-aluminium-numpad-", "catalog:apple-white-numpad-")


def _product_form(ref):
    name = json.loads((LIBRARY / "products.json").read_text())["layouts"][ref]["name"]
    standard = PRODUCT_STANDARD.get(ref) or ("iso" if re.search(r"\bISO\b", name) else "ansi" if re.search(r"\bANSI\b", name) else "none")
    sizes = {LOOK_SIZE.get(b["form"]["size"], b["form"]["size"]) for m in LOOKS for b in m["boards"]
             if ref in (b["layout"].get("ref"), b["layout"].get("isoRef"))}
    size = PRODUCT_SIZE.get(ref) or (sizes.pop() if len(sizes) == 1 else next((s for s in SIZES if re.search(rf"\b{s} ?%", name)), "other"))
    return {"size": size if size in SIZES and standard != "none" else "other", "standard": standard}


# QMK's community layouts appended 2026-11-10 (make-layouts.py COMMUNITY) whose form the rules below would get wrong,
# as gold answers them: a TKL with no F-row is no TKL; a 64-key board is 15 u wide, a 60 % (make-catalog-layouts.py's
# rule); a Planck with a 2 u space is a 40 %; split Backspace is not a split board; Alice boards, numpads and
# ortholinear grids follow no standard (gold's prime-e-ergo, planck-ez-cyan).
COMMUNITY_FORM = {"qmk:tkl_nofrow_ansi": ("other", "ansi"), "qmk:tkl_nofrow_iso": ("other", "iso"), "qmk:planck_mit": ("40", "none"),
                  "qmk:60_ansi_split_bs_rshift": ("60", "ansi"), "qmk:60_ansi_tsangan_split_bs_rshift": ("60", "ansi"),
                  "qmk:65_ansi_blocker_split_bs": ("65", "ansi"), "qmk:64_ansi": ("60", "ansi"), "qmk:alice": ("other", "none"), "qmk:alice_split_bs": ("other", "none"),
                  "qmk:split_3x5_3": ("other", "none"), "qmk:ortho_5x15": ("other", "none"),
                  "qmk:numpad_5x4": ("other", "none"), "qmk:numpad_6x4": ("other", "none")}


def _size_rule(ref):
    if ref in COMMUNITY_FORM:
        return COMMUNITY_FORM[ref][0]
    if ref.startswith(APPLE_LAYOUTS):                         # Apple's 14.5 u boards: no generic size, as gold answers them
        return "100" if "-numpad-" in ref else "other"
    if not ref.startswith("qmk:"):
        return _product_form(ref)["size"]
    for part, size in (("fullsize", "100"), ("tkl", "tkl"), ("75_", "75"), ("65_", "65"), ("60_", "60"), ("ortho_4x12", "40")):
        if part in ref:
            return size
    return "other"


def _standard_rule(ref):
    if ref in COMMUNITY_FORM:
        return COMMUNITY_FORM[ref][1]
    if ref.startswith(APPLE_LAYOUTS):
        return "iso" if ref.endswith("-iso") else "ansi"
    if not ref.startswith("qmk:"):
        return _product_form(ref)["standard"]
    if "_jis" in ref:                                        # appended 2026-11-10: the Japanese boards
        return "jis"
    return "iso" if "_iso" in ref else ("ansi" if "ortho" not in ref and "split" not in ref else "none")


def forms():
    """Each product's form made again by the rules above (the lists are untouched)."""
    changed = 0
    for ref in VOCAB["ref"]:
        new = {"size": _size_rule(ref), "standard": _standard_rule(ref)}
        changed += new != DATA["refForm"][ref]
        DATA["refForm"][ref] = new
    FILE.write_text(json.dumps(DATA, indent=1, ensure_ascii=False) + "\n")
    print(f"{changed} layouts' forms changed")


def append():
    """The library's and the study's new names, added at the end of their lists."""
    layouts = list(json.loads((LIBRARY / "layouts.json").read_text())["layouts"])
    products = list(json.loads((LIBRARY / "products.json").read_text())["layouts"])
    added = []
    for ref in layouts + products:
        if ref not in VOCAB["ref"]:
            VOCAB["ref"].append(ref)
            DATA["refForm"][ref] = {"size": _size_rule(ref), "standard": _standard_rule(ref)}
            added.append(ref)
    for name in (model_name(m["studyRow"]) for m in LOOKS):
        if name not in VOCAB["model"]:
            VOCAB["model"].append(name)
            added.append(name)
    FILE.write_text(json.dumps(DATA, indent=1, ensure_ascii=False) + "\n")
    print(f"{len(added)} names added" + (f": {', '.join(added)}" if added else ""))


if __name__ == "__main__":
    if "--append" in sys.argv:
        append()
    elif "--forms" in sys.argv:
        forms()
    else:
        print({k: len(v) for k, v in VOCAB.items()})
