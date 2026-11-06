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
# From ODD_FROM (the path-traced set on the 5070; the owner on 2026-11-06: more of the unusual shapes) ODD_SHARE of
# the unnamed boards are drawn from the odd kinds by ODD_WEIGHTS (bowl: the Kinesis Advantage and the dactyls; pad:
# numpads and macropads), and describe.py draws the named boards on ODD_NAMED_SHARE (not KB_NAMED_SHARE's 0.7), so more
# boards are unnamed. Its own stream: every board before ODD_FROM draws as it did. The same lean on the Pro's sets
# keys-o1..o10 (seeds 770000-799999, never drawn before them): ODD_RANGES.
ODD_FROM = 917000
ODD_RANGES = ((770000, 800000), (ODD_FROM, 1000000))
ODD_SHARE = 0.8
ODD_NAMED_SHARE = 0.5
ODD_WEIGHTS = {"split": 25, "bowl": 10, "alice": 15, "pad": 10, "40": 15, "ortho": 15, "apple": 10}
BOWL = r"advantage|dactyl|glove80"


def odd(seed):
    """Whether this seed's board leans to the odd shapes (ODD_RANGES)."""
    return any(a <= seed < b for a, b in ODD_RANGES)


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


_ODD = {}


def odd_kinds(refs, split, apple, size_of):
    """The odd kinds' layouts among `refs` (the vocabulary's and the catalogue's): split ones (not the bowls),
    bowls, Alice/Arisu, numpads and macropads, 40 % boards (not split, not grids), ortholinear grids, Apple's."""
    if not _ODD:
        def size(r):
            return catalog_layouts.form(r)["size"] if r in catalog_layouts.LAYOUTS else size_of(r)
        def has(p, r):
            return re.search(p, r, re.I)
        ortho = {r for r in refs if has(r"ortho|planck|preonic", r)}
        _ODD.update({"split": sorted(r for r in split if not has(BOWL, r)), "bowl": sorted(r for r in refs if has(BOWL, r)),
                     "alice": sorted(r for r in refs if has(r"(^|[_/])(alice|arisu)(_|$)", r)),
                     "pad": sorted(r for r in refs if has(r"numpad|macropad|macro_pad|[_/]pad([_/]|$)", r)),
                     "40": sorted(r for r in refs if r not in split and r not in ortho and size(r) == "40"),
                     "ortho": sorted(ortho - set(split)), "apple": list(apple)})
    return _ODD


def mixed_ref(seed, ref, pools, odd_pools=None):
    """The layout this seed is drawn on: `ref` (what describe.py drew), or from FIRST_SEED on SHARE of boards
    one of `pools` (kinds()), the kind drawn by WEIGHTS; from ODD_FROM first ODD_SHARE of them one of `odd_pools`
    (odd_kinds()), the kind drawn by ODD_WEIGHTS."""
    if seed < FIRST_SEED:
        return ref
    if odd_pools and odd(seed):
        orand = random.Random(f"odd mix {seed}")
        if orand.random() < ODD_SHARE:
            names = [k for k in ODD_WEIGHTS if odd_pools.get(k)]
            return orand.choice(odd_pools[orand.choices(names, [ODD_WEIGHTS[k] for k in names])[0]])
    rand = random.Random(f"layout mix {seed}")
    if rand.random() >= SHARE:
        return ref
    names = [k for k in WEIGHTS if k in pools]
    kind = rand.choices(names, [WEIGHTS[k] for k in names])[0]
    return rand.choice(pools[kind])
