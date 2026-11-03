"""The one model against the separate ones, head by head (the owner, 2026-11-02: one model that knows it all; if it
is clearly worse than two, measure it and say so): the first pass's heads on the gold photos (score-gold.py's
gold-scores.json) for the one model and the step-1 model (t1), and the key head on the reference boards
(score-finder.py --references, finder-scores.json) for the one model and a separate finder.

    python keyboard-from-photo/training/reader/compare-heads.py --one t2 --step1 t1-large-dinov3 [--keys f1] [--margin 0.02]

Run score-gold.py on both reader runs and score-finder.py --references on the one model and the finder first. Prints a
table and writes runs/<one>/compare-heads.json; a head the one model reads worse by more than --margin is marked.
"""

import argparse
import json
from pathlib import Path

RUNS = Path(__file__).resolve().parent.parent / "runs"
LOWER = {"cornerErr", "colourErr", "centreErr", "capColour", "legendColour"}   # smaller is better


def read(run, file):
    path = RUNS / run / file
    if not path.exists():
        raise SystemExit(f"{path} is missing: run {'score-gold.py' if file.startswith('gold') else 'score-finder.py --references'} on {run}")
    return json.loads(path.read_text())


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--one", required=True, help="the one model's run (train-reader.py --keys)")
    ap.add_argument("--step1", required=True, help="the step-1 model's run (e.g. t1-large-dinov3)")
    ap.add_argument("--keys", help="a separate key finder's run (train-finder.py)")
    ap.add_argument("--margin", type=float, default=0.02, help="how much worse counts as clearly worse")
    a = ap.parse_args()
    rows = []
    one, step1 = read(a.one, "gold-scores.json")["summary"], read(a.step1, "gold-scores.json")["summary"]
    for head in one:
        if head in step1:
            rows.append(("gold", head, one[head]["mean"], step1[head]["mean"]))
    if a.keys:
        mine, theirs = read(a.one, "finder-scores.json")["references"], read(a.keys, "finder-scores.json")["references"]
        for part in ("public", "private"):
            for k in ("recall", "precision", "iou", "perfect", "centreErr", "capColour", "legendColour", "stickerRecall", "stickerPrecision"):
                if mine[part].get(k) is not None and theirs[part].get(k) is not None:
                    rows.append((f"keys {part}", k, mine[part][k], theirs[part][k]))
    out = []
    print(f"{'where':14} {'head':18} {a.one:>10} {'separate':>10}  ")
    for where, head, x, y in rows:
        worse = (x - y if head in LOWER else y - x) > a.margin
        out.append({"where": where, "head": head, "one": x, "separate": y, "clearlyWorse": worse})
        print(f"{where:14} {head:18} {x:10.4f} {y:10.4f}  {'WORSE' if worse else ''}")
    (RUNS / a.one / "compare-heads.json").write_text(json.dumps({"one": a.one, "step1": a.step1, "keys": a.keys, "margin": a.margin, "heads": out}, indent=1) + "\n")
    worse = [f"{r['where']} {r['head']}" for r in out if r["clearlyWorse"]]
    print(f"clearly worse in {len(worse)} of {len(out)}: {', '.join(worse) or 'none'}")


if __name__ == "__main__":
    main()
