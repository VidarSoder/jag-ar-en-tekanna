"""The teacher's scoreboard: every big model (the t-series) and the live browser model (r3) side by side on gold and
on the 3D references, against the game plan's targets (docs/gameplan.md, section 4), so "the teacher beats it" is
read off numbers, not hoped for (the owner, 2026-11-11: "we must prove that it beats it 100%").

It reads only what the runs and the end-to-end scoring already wrote: training/runs/<run>/gold-scores.json
(score-gold.py: pass 1 on the gold photos), training/runs/<run>/finder-scores.json (score-finder.py: the key head on
the references) and eval/end-to-end/results/<run>[-step1]+*.json (score.py: the built board against the reference).
A blank cell is a score not made for that run. Writes eval/scoreboard.md and prints it.

    python3 keyboard-from-photo/eval/scoreboard.py [run ...]      # default: r3 and every t-run with gold scores
"""

import json
import re
import sys
from pathlib import Path

PART = Path(__file__).resolve().parent.parent
RUNS = PART / "training" / "runs"
E2E = PART / "eval" / "end-to-end" / "results"
KEYS_OF = {"r3": "f1"}                                       # the live app reads keys with f1 beside r3

# (label, where, key, target, higher is better); where: gold summary, laptops, finder public/private, e2e
ROWS = [
    ("Mask IoU (mean)", "gold", "maskIoU", 0.92, True),
    ("Mask: photos under 0.75", "gold-min", "maskIoU", 0, False),
    ("Corner error", "gold", "cornerErr", 0.03, False),
    ("Layout (ref)", "gold", "ref", 0.95, True),
    ("Size", "gold", "size", 0.95, True),
    ("Standard", "gold", "standard", 0.95, True),
    ("Language", "gold", "language", None, True),
    ("Build", "gold", "build", None, True),
    ("Profile", "gold", "profile", None, True),
    ("Colour error", "gold", "colourErr", None, False),
    ("Laptops: mask IoU", "laptops", "maskIoU", None, True),
    ("Keys found, public refs", "finder:public", "recall", None, True),
    ("Keys found, private refs", "finder:private", "recall", None, True),
    ("Every key right, public refs", "finder:public", "perfect", None, True),
    ("Built board (fit e2e, all refs)", "e2e", "fit.e2e", None, True),
    ("Legends right (built board)", "e2e", "fit.legendRight", 0.99, True),
]


def load(path):
    return json.loads(path.read_text()) if path.exists() else None


def e2e_file(run):
    """The end-to-end result with this run as step 1 (newest first)."""
    found = sorted([*E2E.glob(f"{run}-step1+*.json"), *E2E.glob(f"{run}+*.json")], key=lambda p: p.stat().st_mtime, reverse=True)
    return next((p for p in found if "@" not in p.name), None)


def value(run, where, key):
    gold = load(RUNS / run / "gold-scores.json")
    if where in ("gold", "laptops"):
        part = (gold or {}).get("summary" if where == "gold" else "laptops", {})
        return (part.get(key) or {}).get("mean")
    if where == "gold-min":
        photos = [p for p in (gold or {}).get("photos", []) if not p.get("laptop") and p.get(key) is not None]
        return sum(p[key] < 0.75 for p in photos) if photos else None
    if where.startswith("finder:"):
        f = load(RUNS / KEYS_OF.get(run, run) / "finder-scores.json")
        return (((f or {}).get("references") or {}).get(where.split(":")[1]) or {}).get(key)
    if where == "e2e":
        path = e2e_file(run)
        d = load(path)["summary"]["all"] if path else None
        for k in key.split("."):
            d = (d or {}).get(k)
        return d


def meets(v, target, higher):
    return v is not None and target is not None and (v >= target if higher else v <= target)


def main():
    def order(name):                                         # t1-large-dinov3, t2, t2-real, t2-real-last, t3, ...
        m = re.match(r"t(\d+)(.*)", name)
        return (int(m.group(1)), m.group(2)) if m else (0, name)
    runs = sys.argv[1:] or ["r3"] + sorted((p.parent.name for p in RUNS.glob("t*/gold-scores.json")), key=order)
    lines = ["# Teacher scoreboard", "",
             "Made by `eval/scoreboard.py` from the runs' own scores. r3 is the live browser model (its key rows: f1, the",
             "live key finder); the t-runs are the big teacher (never shipped). Bold: the best in the row. ✓: target met.", "",
             "| measure | target | " + " | ".join(runs) + " |", "|---|---|" + "---|" * len(runs)]
    # Gold grows (2026-11-11: 311 -> 322 photos, more labels): runs scored on different photos can't be compared.
    scored = {r: frozenset(p["id"] for p in (load(RUNS / r / "gold-scores.json") or {}).get("photos", [])) for r in runs}
    sets = {s for s in scored.values() if s}
    if len(sets) > 1:
        newest = max(sets, key=len)
        behind = [f"{r} ({len(s)})" for r, s in scored.items() if s and s != newest]
        lines[5:5] = [f"**Not comparable yet:** scored on other gold photos than the newest {len(newest)}: {', '.join(behind)}.",
                      "Score them again (`training/reader/score-gold.py <run>`) before reading the gold rows.", ""]
    for label, where, key, target, higher in ROWS:
        vals = [value(r, where, key) for r in runs]
        have = [v for v in vals if v is not None]
        best = (max(have) if higher else min(have)) if have else None
        cells = []
        for v in vals:
            if v is None:
                cells.append("")
                continue
            s = f"{v}" if isinstance(v, int) else f"{v:.3f}"
            if v == best and len(have) > 1:
                s = f"**{s}**"
            cells.append(s + (" ✓" if meets(v, target, higher) else ""))
        t = "" if target is None else (f"≥ {target}" if higher else (f"{target}" if target == 0 else f"≤ {target}"))
        lines.append(f"| {label} | {t} | " + " | ".join(cells) + " |")
    out = "\n".join(lines) + "\n"
    (PART / "eval" / "scoreboard.md").write_text(out)
    print(out)


if __name__ == "__main__":
    main()
