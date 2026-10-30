"""What the reader names: the classes of each of its outputs, shared by the scene maker
(training/synth/describe.py, which writes them as labels) and the reader (model, training,
reading a photo back into a keyboard/1 description).

A label is an index into one of these lists. The order is part of a trained model: append, never
reorder or remove (a model trained on the old list would read the wrong names).
"""

import json
from pathlib import Path

PART = Path(__file__).resolve().parents[2]
LIBRARY = PART / "description" / "layouts"

# Every key array the builder has: the standard layouts, then the product layouts.
LAYOUTS = list(json.loads((LIBRARY / "layouts.json").read_text())["layouts"])
PRODUCTS = list(json.loads((LIBRARY / "products.json").read_text())["layouts"])
# The boards the owner's study names (catalog/looks.json, one per study row, in the study's order).
LOOKS = json.loads((PART / "catalog" / "looks.json").read_text())["models"]


def model_name(row):
    """A study row's name as the reader says it: 'Filco Majestouch' -> 'filco-majestouch'."""
    return "-".join("".join(c if c.isalnum() else " " for c in row.lower()).split())


VOCAB = {
    "ref": LAYOUTS + PRODUCTS,
    "language": ["en-US", "en-GB", "sv-SE", "nb-NO", "da-DK", "de-DE"],
    "standard": ["ansi", "iso", "none"],
    "size": ["100", "tkl", "75", "65", "60", "40", "other"],
    "profile": ["oem", "cherry", "sa", "dsa", "xda", "kat", "mt3", "low-profile", "chiclet"],
    "build": ["mx-plate-pcb", "rubber-dome-membrane", "scissor-membrane"],
    "exposure": ["framed", "floating"],
    "split": ["unibody", "split"],
    "model": ["none"] + [model_name(m["studyRow"]) for m in LOOKS],   # which named board, or none of them
}
# The colours read (sRGB, 0-1): the plastic's own colour, not the photo's pixel.
COLOURS = ["case", "alphaCap", "alphaLegend", "modifierCap", "accentCap"]

# What each build is described as (keyboard/1 internals.mechanism).
MECHANISM = {"mx-plate-pcb": "cherry-mx", "rubber-dome-membrane": "rubber-dome-membrane", "scissor-membrane": "scissor"}


def size_of(ref):
    """The form size a standard layout is (products are 'other')."""
    for part, size in (("fullsize", "100"), ("tkl", "tkl"), ("75_", "75"), ("65_", "65"), ("60_", "60"), ("ortho_4x12", "40")):
        if part in ref:
            return size
    return "other"


def standard_of(ref):
    return "iso" if "_iso" in ref else ("ansi" if ref.startswith("qmk:") and "ortho" not in ref and "split" not in ref else "none")
