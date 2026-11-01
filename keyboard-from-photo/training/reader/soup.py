"""A weight soup: several runs of the same network from the same start, their weights averaged into a new run
(runs/<name>/model.pt, metrics.json with the first run's args and what went in). Scored like any run
(score-gold.py <name>); the ratchet decides if it ships.

    mug-from-photo/training/.venv/bin/python keyboard-from-photo/training/reader/soup.py <name> <run>[/<file.pt>] ...

A run alone means its model-last.pt (runs from one start end in one basin; their best checkpoints may not).
"""

import json
import sys
from pathlib import Path

import torch

RUNS = Path(__file__).resolve().parent.parent / "runs"


def main():
    name, parts = sys.argv[1], sys.argv[2:]
    files = [RUNS / p if p.endswith(".pt") else RUNS / p / "model-last.pt" for p in parts]
    states = [torch.load(f, map_location="cpu") for f in files]
    assert all(s.keys() == states[0].keys() for s in states), "the runs are not the same network"
    soup = {k: (sum(s[k].double() for s in states) / len(states)).to(v.dtype) if v.is_floating_point() else v for k, v in states[0].items()}
    out = RUNS / name
    out.mkdir(parents=True, exist_ok=True)
    torch.save(soup, out / "model.pt")
    first = json.loads((files[0].parent / "metrics.json").read_text())
    (out / "metrics.json").write_text(json.dumps({"args": first["args"], "soup": [str(f.relative_to(RUNS)) for f in files]}, indent=1) + "\n")
    print(f"{name}: {len(files)} runs averaged")


if __name__ == "__main__":
    sys.exit(main())
