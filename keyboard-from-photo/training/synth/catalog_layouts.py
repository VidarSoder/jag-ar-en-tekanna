"""The owner's catalogue's QMK layouts (description/layouts/catalog-layouts.json, made by
make-catalog-layouts.py) as boards of the synthetic photos: describe.py draws a share of its boards on
one of them, so the reader sees thousands of real key arrays beyond the 16 standard layouts and 129
products.

The share is off unless asked for (KB_CATALOG_SHARE, 0..1, or describe.py --catalog-share), so a seed
drawn before this file existed is drawn the same again. When on, a seed's own generator (not the
board's) decides whether it is a catalogue board and which, so the rest of the board (colours, case,
profile, wear) is drawn as it would be. Named boards (catalog/looks.json) are never replaced.

What a catalogue board is labelled with: its standard from its keys (ISO Enter, the key by left Shift);
its size only where its keys and the catalogue or QMK's layout name agree; its layout as the standard
layout gold would name it (form.generic) where there is one, else no layout label (the reader's layout
names stay the vocab's; a missing label is left out of training). From 2026-11-10 a board whose QMK layout is one the
vocab names (community_ref: the community layouts make-layouts.py takes from this file, a Planck's ortho_4x12) is labelled
with that layout and its form (describe.py).
"""

import json
import os
import random
from pathlib import Path

PART = Path(__file__).resolve().parents[2]
FILE = PART / "description" / "layouts" / "catalog-layouts.json"
LAYOUTS = json.loads(FILE.read_text())["layouts"] if FILE.exists() else {}
# Boards drawn: keyboards, not macro pads (a pad of under 30 keys stays in the file, not in the photos).
POOL = sorted(ref for ref, entry in LAYOUTS.items() if entry["form"]["keys"] >= 30)
SPLIT = {ref for ref, entry in LAYOUTS.items() if entry["form"]["split"] == "split"}


def share():
    return float(os.environ.get("KB_CATALOG_SHARE", "0") or 0)


def pick(seed, ref):
    """The catalogue layout this seed is drawn on, or `ref` (the layout describe.py drew) when it is not
    one of the share."""
    rand = random.Random(f"catalog-layouts-{seed}")
    return rand.choice(POOL) if POOL and rand.random() < share() else ref


def form(ref):
    return LAYOUTS[ref]["form"]


def community_ref(ref):
    """The vocab's name of QMK's community layout a catalogue board's layout is ("qmk:keyboards/x/LAYOUT_60_ansi_tsangan"
    -> "qmk:60_ansi_tsangan"): from 2026-11-10 describe.py labels a board with it where the vocab has the name and it is
    one of make-layouts.py COMMUNITY (over form.generic's nearest standard layout) or form.generic names none (a Planck's
    ortho_4x12); where form.generic names a standard layout from the keys, that name stays."""
    return "qmk:" + ref.rsplit("/LAYOUT_", 1)[1] if "/LAYOUT_" in ref else None


def labels(ref):
    """(layout label or None, standard, size or None) for a catalogue layout."""
    f = form(ref)
    return f["generic"], f["standard"], (f["size"] if f["sizeAgrees"] else None)
