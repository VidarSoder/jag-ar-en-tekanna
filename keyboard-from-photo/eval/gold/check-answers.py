"""Check the gold answers (answers/<id>.json, format in README.md): each names a gold entry, has four
corners inside (or just outside) the photo, and reads only names the reader knows
(training/reader/vocab.py) or null. Prints what is wrong, and how many entries still have none.

    mug-from-photo/training/.venv/bin/python keyboard-from-photo/eval/gold/check-answers.py
"""

import json
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1] / "training" / "reader"))
from vocab import COLOURS, VOCAB  # noqa: E402

HEX = re.compile(r"^#[0-9a-f]{6}$")


def problems(answer, ids):
    out = []
    if answer.get("id") not in ids:
        out.append(f"no gold entry {answer.get('id')}")
    c = answer.get("corners")
    if not (isinstance(c, list) and len(c) == 4 and all(len(p) == 2 and all(-0.1 <= v <= 1.1 for v in p) for p in c)):
        out.append("corners: four [x, y] shares expected")
    r = answer.get("reading") or {}
    for k, names in VOCAB.items():
        if r.get(k) is not None and r[k] not in names:
            out.append(f"reading.{k}: {r[k]!r} is not a name the reader knows")
    for k in ("standard", "size", "exposure", "split"):
        if r.get(k) is None:
            out.append(f"reading.{k}: always readable, so never null")
    for k in COLOURS:
        v = (r.get("colours") or {}).get(k)
        if v is None and k != "accentCap":
            out.append(f"colours.{k} missing")
        elif v is not None and not HEX.match(v):
            out.append(f"colours.{k}: {v!r} is not #rrggbb")
    if not answer.get("review"):
        out.append("no review line")
    return out


def main():
    gold = json.loads((HERE / "gold.json").read_text())
    ids = {e["id"] for e in gold["keyboards"] + gold["wide"] + gold.get("private", [])}
    bad, done = 0, set()
    for f in sorted((HERE / "answers").glob("*.json")):
        answer = json.loads(f.read_text())
        done.add(answer.get("id"))
        for p in problems(answer, ids) + ([] if f.stem == answer.get("id") else ["file name is not the id"]):
            print(f"{f.name}: {p}")
            bad += 1
    print(f"{len(done & ids)} of {len(ids)} gold entries answered; {bad} problems")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
