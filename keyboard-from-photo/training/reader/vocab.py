"""What the reader names: the classes of each of its outputs, from vocab.json (the one source:
training, the synthetic photos and, through the exported model and the builder's command line, the
page's describe() all read it).

A label is an index into one of these lists. The order is part of a trained model: append, never
reorder or remove (a model trained on the old list would read the wrong names).

    mug-from-photo/training/.venv/bin/python keyboard-from-photo/training/reader/vocab.py --append

appends what the library and the study have that the lists lack (new layouts and products in
description/layouts/, new boards in catalog/looks.json), each layout with its form size and
standard (refForm), at the end; nothing already there moves.
"""

import json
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


def _size_rule(ref):
    for part, size in (("fullsize", "100"), ("tkl", "tkl"), ("75_", "75"), ("65_", "65"), ("60_", "60"), ("ortho_4x12", "40")):
        if part in ref:
            return size
    return "other"


def _standard_rule(ref):
    return "iso" if "_iso" in ref else ("ansi" if ref.startswith("qmk:") and "ortho" not in ref and "split" not in ref else "none")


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
    else:
        print({k: len(v) for k, v in VOCAB.items()})
