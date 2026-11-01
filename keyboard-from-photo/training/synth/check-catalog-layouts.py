"""What the catalogue's layouts (catalog_layouts.py) add to the synthetic photos, measured: every layout
in the pool drawn once as the factory draws it (describe.py's describe() on that layout, then the
builder), so a layout that does not build or does not validate is found here and not in a render run;
the drawn case's size against the catalogue's measured sizes; and the boards for a contact sheet.

The catalogue has no sizes for its QMK rows, so two checks: (1) per layout, a measured catalogue row of
the same brand whose model holds the QMK model's words (a sibling, e.g. "Q2 Max" for "Q2"; rows of
stands, rests and parts left out; width and depth taken as the larger and smaller number); (2) per size,
the medians of all 1,124 measured rows against the medians of the drawn key grids. A catalogue width
is "inside" when it lies between the key grid plus the narrowest and the widest border describe.py
draws (1 to 32 mm across).

    mug-from-photo/training/.venv/bin/python keyboard-from-photo/training/synth/check-catalog-layouts.py [--jobs 6]
    ... --sheet 36     also describe that many boards (spread over sizes, standards, split) into data/synth for
                       make-synth.mjs, at seeds from 9,000,000 (a range the factory never reaches)

Writes training/synth/review/catalog-layouts.json (the numbers, and every layout that failed and why).
"""

import argparse
import csv
import json
import random
import re
import statistics
import sys
from collections import Counter, defaultdict
from multiprocessing import Pool
from pathlib import Path

HERE = Path(__file__).resolve().parent
PART = HERE.parents[1]
sys.path.insert(0, str(HERE))
import catalog_layouts  # noqa: E402
import describe as factory  # noqa: E402

CATALOG = PART / "training" / "sources" / "keyboard-catalog-2026-11-01.csv"
OUT = HERE / "review" / "catalog-layouts.json"
SHEET_SEED = 9_000_000
BORDER = (1.0, 32.0)                                          # describe.py's bezel: 0.5-16 mm a side
FORCED = {}                                                   # seed -> the catalogue layout it is drawn on


def forced_pick(seed, ref):
    return FORCED.get(seed, ref)


def force(seed, ref):
    """Draw `seed` on catalogue layout `ref`: the pick returns it, and no seed is a named board (the
    draw that decides it still happens, so the rest of the board is as the factory would draw it)."""
    FORCED[seed] = ref
    catalog_layouts.pick = forced_pick
    factory.NAMED_SHARE = 0


def build_one(job):
    """(seed, ref) -> what the factory makes of it: ok, case and key grid sizes, keys with a legend."""
    seed, ref = job
    force(seed, ref)
    try:
        kb, labels = factory.describe(seed)
        built = factory.builder().build(kb, parts=True)
    except Exception as err:                                  # noqa: BLE001 - every failure is recorded with its reason
        return {"ref": ref, "ok": False, "why": f"{type(err).__name__}: {str(err)[:300]}"}
    case, bezel = built.parts["case"], kb["case"]["bezelMm"]
    keys = built.ref["keyboard"]["keys"]
    return {"ref": ref, "ok": True, "caseMm": [round(case["widthMm"], 1), round(case["depthMm"], 1)],
            "gridMm": [round(case["widthMm"] - bezel["left"] - bezel["right"], 1), round(case["depthMm"] - bezel["top"] - bezel["bottom"], 1)],
            "keys": len(keys), "legends": sum(1 for k in keys if (k.get("legend") or {}).get("main") or (k.get("legend") or {}).get("shift")),
            "labels": {k: labels[k] for k in ("ref", "standard", "size") if k in labels}}


def words(text):
    return re.findall(r"[a-z0-9]+", text.lower())


PLAIN = {"ansi", "iso", "jis", "rgb", "solder", "soldered", "hotswap", "hs", "white", "keyboard", "rev1", "rev2", "rev3", "pcb", "kit",
         "wireless", "mechanical", "edition", "black", "pro", "plus", "mini", "max", "v1", "v2", "v3"}
NOT_A_BOARD = re.compile(r"stand|wrist|rest|extras|plate|keycap|switch|cable|foam|case only", re.I)


def measured_siblings(rows):
    """layout ref -> catalogue rows with sizes that are the same board or a sibling (check 1)."""
    by_brand = defaultdict(list)
    for r in rows:
        if r["width_mm"] and r["depth_mm"] and not NOT_A_BOARD.search(r["model"]) and words(r["brand"]):
            w, d = sorted((float(r["width_mm"]), float(r["depth_mm"])), reverse=True)
            if w >= 100:                                      # a few rows are in cm
                by_brand[words(r["brand"])[0]].append((set(words(r["model"])), r["id"], r["model"], w, d))
    out = {}
    for ref, entry in catalog_layouts.LAYOUTS.items():
        for b in entry["boards"]:
            brand = words(b["brand"])
            model = [w for w in words(b["model"]) if w not in brand]
            key = [w for w in model if w not in PLAIN]
            if not brand or not key or not any(re.search(r"\d", w) or len(w) >= 4 for w in key):
                continue
            for mw, rid, name, w, d in by_brand.get(brand[0], []):
                if set(model) <= mw or (set(key) <= mw and any(re.search(r"\d", x) for x in key)):
                    out.setdefault(ref, []).append({"id": rid, "model": name, "widthMm": w, "depthMm": d})
    return out


SIZE_OF_FORM = {"full_size": "100", "tkl": "tkl", "75_percent": "75", "65_percent": "65", "60_percent": "60",
                "40_percent": "40", "96_percent": "96"}


def sheet_refs(count, built):
    """`count` layouts that built, spread over (size, standard, split) groups, a fixed choice."""
    rand = random.Random(7)
    groups = defaultdict(list)
    for b in built:
        f = catalog_layouts.form(b["ref"])
        groups[(f["size"], f["standard"], f["split"])].append(b["ref"])
    order = sorted(groups, key=lambda g: -len(groups[g]))
    picks = []
    while len(picks) < count and any(groups.values()):
        for g in order:
            if groups[g] and len(picks) < count:
                picks.append(groups[g].pop(rand.randrange(len(groups[g]))))
    return picks


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--jobs", type=int, default=6)
    ap.add_argument("--sheet", type=int, default=0)
    a = ap.parse_args()
    pool_refs = catalog_layouts.POOL
    jobs = [(SHEET_SEED - 1 - i, ref) for i, ref in enumerate(pool_refs)]
    with Pool(a.jobs) as pool:
        results = list(pool.imap(build_one, jobs, chunksize=8))
    ok = [r for r in results if r["ok"]]
    failed = [r for r in results if not r["ok"]]
    rows = list(csv.DictReader(CATALOG.open(encoding="utf-8")))

    siblings = measured_siblings(rows)                         # check 1: per layout
    per_layout = []
    for r in ok:
        if r["ref"] in siblings:
            m = siblings[r["ref"]]
            w = statistics.median(x["widthMm"] for x in m)
            d = statistics.median(x["depthMm"] for x in m)
            per_layout.append({"ref": r["ref"], "catalogMm": [w, d], "gridMm": r["gridMm"], "rows": [x["id"] for x in m][:5],
                               "border": round(w - r["gridMm"][0], 1), "inside": BORDER[0] <= w - r["gridMm"][0] <= BORDER[1]})
    by_size = {}                                              # check 2: per size
    for form, size in SIZE_OF_FORM.items():
        cat = [max(float(r["width_mm"]), float(r["depth_mm"] or 0)) for r in rows
               if r["form_factor"] == form and r["width_mm"] and not NOT_A_BOARD.search(r["model"])]
        cat = [w for w in cat if w >= 100]
        grids = [r["gridMm"][0] for r in ok if catalog_layouts.form(r["ref"])["size"] == size
                 or (size == "96" and catalog_layouts.form(r["ref"])["catalogForm"] == "96_percent")]
        if cat and grids:
            by_size[size] = {"catalogRows": len(cat), "catalogWidthMedianMm": round(statistics.median(cat), 1),
                             "layouts": len(grids), "gridWidthMedianMm": round(statistics.median(grids), 1),
                             "borderAtMediansMm": round(statistics.median(cat) - statistics.median(grids), 1)}
    labels = Counter()
    for r in ok:
        labels["with layout label"] += "ref" in r["labels"]
        labels["with size label"] += "size" in r["labels"]
    report = {
        "about": "check-catalog-layouts.py: every catalogue layout in the factory's pool drawn once through describe() and the "
                 "builder; drawn sizes against the catalogue's measured sizes.",
        "layoutsInFile": len(catalog_layouts.LAYOUTS), "boardsInFile": sum(len(e["boards"]) for e in catalog_layouts.LAYOUTS.values()),
        "pool": len(pool_refs), "built": len(ok), "failed": len(failed),
        "forms": Counter(f"{catalog_layouts.form(r['ref'])['size']} {catalog_layouts.form(r['ref'])['standard']} "
                         f"{catalog_layouts.form(r['ref'])['split']}" for r in ok).most_common(),
        "labels": dict(labels),
        "legendShare": round(sum(r["legends"] for r in ok) / max(1, sum(r["keys"] for r in ok)), 3),
        "sizeCheck": {"border": BORDER,
                      "perLayout": {"layouts": len(per_layout), "inside": sum(p["inside"] for p in per_layout),
                                    "borderMedianMm": statistics.median(p["border"] for p in per_layout) if per_layout else None,
                                    "rows": per_layout},
                      "perSize": by_size},
        "failures": failed,
    }
    if a.sheet:
        refs = sheet_refs(a.sheet, ok)
        report["sheet"] = []
        for d in ("glb", "boards"):
            (HERE.parent / "data" / "synth" / d).mkdir(parents=True, exist_ok=True)
        for i, ref in enumerate(refs):
            seed = SHEET_SEED + i
            force(seed, ref)
            factory.OUT = HERE.parent / "data" / "synth"
            why = factory.make(seed)
            report["sheet"].append({"seed": seed, "ref": ref, "name": catalog_layouts.LAYOUTS[ref]["name"], **({"skipped": why} if why else {})})
    OUT.parent.mkdir(exist_ok=True)
    OUT.write_text(json.dumps(report, indent=1, ensure_ascii=False) + "\n")
    print(json.dumps({k: v for k, v in report.items() if k not in ("failures", "sizeCheck", "sheet", "forms")}, ensure_ascii=False))
    print("per layout:", {k: v for k, v in report["sizeCheck"]["perLayout"].items() if k != "rows"})
    print("per size:", json.dumps(by_size))
    print(Counter(f["why"][:80] for f in failed).most_common(10))


if __name__ == "__main__":
    main()
