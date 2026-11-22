"""A reviewed real set split into a training set and a real hold-out the trainer scores at every evaluation
(train-reader.py --real-held), 2026-11-22.

The hold-out takes the photos a later set added (not in --seen, the set the starting run trained on), from public
sources only: the owner's collection holds several photos of one board, so a split by photo would leak; its photos all
train. Public photos are held out one by one; most come from broad sources (wikimedia-commons, deskthority, QMK
readmes), but near-duplicates within a source were not checked, and only 15 of real-reviewed-9's 217 come from a
source new to set 8. Photos trained on elsewhere (--trained: e.g. the real key boxes' finder-boxes-clean-2.jsonl,
whose key batches train the same backbone) stay in training. The teacher audit (docs/handoff.md, 2026-11-22) found
the step a run keeps, chosen on rendered photos, says nothing about real ones.

Labels are kept as reviewed: kana beside US legends is ja-JP, as gold labels it (2026-11-10 vocab).

    python3 hold-out-real.py <set> --seen <set the start run trained on> [--trained <jsonl with "id"> ...] \
        --train-out <folder> --held-out <folder>
"""
import argparse
import json
import os
from pathlib import Path


def write(folder, src, rows, note):
    folder.mkdir(parents=True)
    for sub in ("photos", "masks"):
        os.symlink((src / sub).resolve(), folder / sub)
    with open(folder / "scenes.jsonl", "w") as f:
        for r in rows:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")
    (folder / "README.txt").write_text(note + "\n")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("set")
    ap.add_argument("--seen", required=True)
    ap.add_argument("--trained", nargs="*", default=[], help="JSON-lines files whose ids are trained on elsewhere")
    ap.add_argument("--train-out", required=True)
    ap.add_argument("--held-out", required=True)
    a = ap.parse_args()
    src = Path(a.set)
    rows = [json.loads(line) for line in open(src / "scenes.jsonl")]
    seen = {json.loads(line)["id"] for line in open(Path(a.seen) / "scenes.jsonl")}
    for f in a.trained:
        seen |= {json.loads(line)["id"] for line in open(f) if line.strip()}
    held = [r for r in rows if r["id"] not in seen and not r["id"].startswith("owner-")]
    keep = {r["id"] for r in held}
    train = [r for r in rows if r["id"] not in keep]
    refs = sum("ref" in r["labels"] for r in held)
    write(Path(a.train_out), src, train, f"{src.name} without the hold-out in {Path(a.held_out).name} "
          f"(training/real/hold-out-real.py): {len(train)} photos.")
    write(Path(a.held_out), src, held, f"The real hold-out (training/real/hold-out-real.py): the {len(held)} public photos of "
          f"{src.name} not in {Path(a.seen).name} nor trained on elsewhere ({refs} with a ref); never trained on.")
    print(f"train {len(train)}, hold-out {len(held)} ({refs} with a ref)")


if __name__ == "__main__":
    main()
