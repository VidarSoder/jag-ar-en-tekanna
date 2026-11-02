"""The layouts the key finder's boards are drawn on from FIRST_SEED (the overnight sets of 2026-11-02: "many
layouts (60 %, 65 %, TKL, full, split, ortho, laptop, Apple)"): on SHARE of the unnamed boards the layout is
drawn again, evenly by kind, so the odd kinds (split halves, ortholinear grids, Apple's and the MacBooks')
are as common as the boards people own. From FIRST_SEED the boards' scenes change too (scene.js, `finder: 2`):
hard light, hands on the keys, close-ups, far and low shots.

Its own random stream, and only from FIRST_SEED: every board drawn before redraws as it was.
"""

import random
import re

import catalog_layouts

FIRST_SEED = 620000
SHARE = 0.45
WEIGHTS = {"60": 13, "65": 13, "75": 9, "tkl": 13, "100": 13, "split": 15, "ortho": 12, "apple": 12}


def kinds(standard_refs, wkl_full, split, apple, size_of):
    """Each kind's layouts: the standard ones by size (the 101/102-key ones among the full-size), the split
    and Apple ones, and the ortholinear grids of at least 4 rows by 10 columns."""
    out = {k: [r for r in standard_refs if size_of(r) == k] for k in ("60", "65", "75", "tkl", "100")}
    out["100"] += wkl_full
    out["split"] = sorted(split)
    out["ortho"] = sorted({r for r in [*standard_refs, *catalog_layouts.LAYOUTS, "catalog:olkb-preonic"]
                           if r == "catalog:olkb-preonic" or ((m := re.search(r"ortho_(\d+)x(\d+)", r)) and int(m[1]) >= 4 and int(m[2]) >= 10)})
    out["apple"] = list(apple)
    return {k: v for k, v in out.items() if v}


def mixed_ref(seed, ref, pools):
    """The layout this seed is drawn on: `ref` (what describe.py drew), or from FIRST_SEED on SHARE of boards
    one of `pools` (kinds()), the kind drawn by WEIGHTS."""
    if seed < FIRST_SEED:
        return ref
    rand = random.Random(f"layout mix {seed}")
    if rand.random() >= SHARE:
        return ref
    names = [k for k in WEIGHTS if k in pools]
    kind = rand.choices(names, [WEIGHTS[k] for k in names])[0]
    return rand.choice(pools[kind])
