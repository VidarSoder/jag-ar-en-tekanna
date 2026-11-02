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


def size_of(ref):
    """The form size a layout in the vocab is (products are 'other')."""
    return DATA["refForm"][ref]["size"]


def standard_of(ref):
    """The standard a layout in the vocab follows: iso, ansi or none."""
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
APPLE_LAYOUTS = ("catalog:apple-magic-keyboard-", "catalog:apple-macbook-")   # layouts.json's Apple boards (not the Apple II products)


def _product_form(ref):
    name = json.loads((LIBRARY / "products.json").read_text())["layouts"][ref]["name"]
    standard = PRODUCT_STANDARD.get(ref) or ("iso" if re.search(r"\bISO\b", name) else "ansi" if re.search(r"\bANSI\b", name) else "none")
    sizes = {LOOK_SIZE.get(b["form"]["size"], b["form"]["size"]) for m in LOOKS for b in m["boards"]
             if ref in (b["layout"].get("ref"), b["layout"].get("isoRef"))}
    size = PRODUCT_SIZE.get(ref) or (sizes.pop() if len(sizes) == 1 else next((s for s in SIZES if re.search(rf"\b{s} ?%", name)), "other"))
    return {"size": size if size in SIZES and standard != "none" else "other", "standard": standard}


def _size_rule(ref):
    if ref.startswith(APPLE_LAYOUTS):                         # Apple's 14.5 u boards: no generic size, as gold answers them
        return "other"
    if not ref.startswith("qmk:"):
        return _product_form(ref)["size"]
    for part, size in (("fullsize", "100"), ("tkl", "tkl"), ("75_", "75"), ("65_", "65"), ("60_", "60"), ("ortho_4x12", "40")):
        if part in ref:
            return size
    return "other"


def _standard_rule(ref):
    if ref.startswith(APPLE_LAYOUTS):
        return "iso" if ref.endswith("-iso") else "ansi"
    if not ref.startswith("qmk:"):
        return _product_form(ref)["standard"]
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
