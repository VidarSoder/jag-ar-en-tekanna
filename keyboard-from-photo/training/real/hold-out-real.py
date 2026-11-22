"""A reviewed real set split into a training set and a real hold-out the trainer scores at every evaluation
(train-reader.py --real-held), with one label rule mended in both (2026-11-22).

The hold-out takes the photos a later set added (not in --seen, the set the starting run trained on), from public
sources only: the owner's collection holds several photos of one board, so a split by photo would leak; its photos all
train. The public sources are broad (wikimedia-commons, deskthority, QMK readmes: one board per photo), so public
photos are held out one by one (real-reviewed-9 over 8: 217 photos from 38 sources, 41 with a ref). The teacher audit (docs/handoff.md, 2026-11-22) found the step a run keeps,
chosen on rendered photos, says nothing about real ones, and more steps of one recipe flat on unseen real photos.

The label rule: language is the primary printed script (docs/taxonomy.md section 4). 132 photos of
real-reviewed-9 were labelled ja-JP on ANSI boards: US boards with kana sub-legends (the public ones looked at), whose
main and shift legends are the US ones. They become en-US; ja-JP stays on JIS boards and where the standard is unknown.

    python3 hold-out-real.py <set> --seen <set the start run trained on> --train-out <folder> --held-out <folder>
"""
import argparse
import json
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "reader"))
from vocab import VOCAB  # noqa: E402

LANG, STD = VOCAB["language"], VOCAB["standard"]


def mended(row):
    lab = row.get("labels") or {}
    if lab.get("language") is not None and LANG[lab["language"]] == "ja-JP" and "standard" in lab and STD[lab["standard"]] == "ansi":
        row = {**row, "labels": {**lab, "language": LANG.index("en-US")}}
        return row, True
    return row, False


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
    ap.add_argument("--train-out", required=True)
    ap.add_argument("--held-out", required=True)
    a = ap.parse_args()
    src = Path(a.set)
    rows = [json.loads(line) for line in open(src / "scenes.jsonl")]
    seen = {json.loads(line)["id"] for line in open(Path(a.seen) / "scenes.jsonl")}
    held, train, changed = [], [], 0
    for r in rows:
        r, was = mended(r)
        changed += was
        (held if r["id"] not in seen and not r["id"].startswith("owner-") else train).append(r)
    refs = sum("ref" in r["labels"] for r in held)
    write(Path(a.train_out), src, train, f"{src.name} without the hold-out in {Path(a.held_out).name} "
          f"(training/real/hold-out-real.py): {len(train)} photos; ja-JP on ANSI made en-US ({changed} in both sets).")
    write(Path(a.held_out), src, held, f"The real hold-out (training/real/hold-out-real.py): the {len(held)} public photos of "
          f"{src.name} not in {Path(a.seen).name} ({refs} with a ref); never trained on.")
    print(f"train {len(train)}, hold-out {len(held)} ({refs} with a ref), ja-JP on ANSI made en-US: {changed}")


if __name__ == "__main__":
    main()
