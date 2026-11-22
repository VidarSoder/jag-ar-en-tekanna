"""A reader run scored on photos of a scene folder it may have trained on (e.g. real-reviewed-9-768), per head, the
same way train-reader.py scores its held-out renders (score_held). Beside the gold scores it tells memorising from
under-training: high here and low on gold means the run learnt these photos, not the task (more steps will not help);
low on both means it has not learnt enough yet (2026-11-22).

    python score-seen.py <run folder> <scene folder> [--rows 500] [--seed 0] [--only-in | --not-in <scene folder>] [--device mps]

A run that trained on an earlier set (t14 on real-reviewed-7-768) scored on a later one (real-reviewed-9-768) with
--only-in and --not-in the earlier set gives seen and unseen photos from one source.
"""
import argparse
import importlib.util
import json
import random
import sys
from pathlib import Path

import torch
from torch.utils.data import DataLoader

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from model import load_run  # noqa: E402

spec = importlib.util.spec_from_file_location("train_reader", HERE / "train-reader.py")
train_reader = importlib.util.module_from_spec(spec)
spec.loader.exec_module(train_reader)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("run")
    ap.add_argument("scenes")
    ap.add_argument("--rows", type=int, default=500)
    ap.add_argument("--seed", type=int, default=0)
    ap.add_argument("--only-in", help="only the photos whose id is also in this scene folder (e.g. the set the run trained on)")
    ap.add_argument("--not-in", help="only the photos whose id is not in this scene folder (photos the run has not seen)")
    ap.add_argument("--out", help="write each photo's label, read and sureness per head here (JSON lines) instead of the held-out summary")
    ap.add_argument("--device", default="mps" if torch.backends.mps.is_available() else "cpu")
    a = ap.parse_args()
    run, folder = Path(a.run), Path(a.scenes)
    args = json.loads((run / "metrics.json").read_text())["args"]
    train_reader.SIZE = args.get("input", train_reader.INPUT)        # the run's own input size (Scenes reads it)
    rows = [json.loads(line) for line in open(folder / "scenes.jsonl")]
    ids = lambda f: {json.loads(line)["id"] for line in open(Path(f) / "scenes.jsonl")}  # noqa: E731
    if a.only_in:
        keep = ids(a.only_in)
        rows = [r for r in rows if r["id"] in keep]
    if a.not_in:
        drop = ids(a.not_in)
        rows = [r for r in rows if r["id"] not in drop]
    if a.rows > 0:                                                # 0: every photo
        rows = random.Random(a.seed).sample(rows, min(a.rows, len(rows)))
    data = train_reader.Scenes(rows, False, folder)
    data.size = train_reader.SIZE
    loader = DataLoader(data, batch_size=8, num_workers=0)       # workers cannot import train-reader.py by its file name
    net = load_run(run).to(a.device)
    if not a.out:
        got = train_reader.score_held(net, loader, a.device)
        print(json.dumps({"run": run.name, "scenes": folder.name, "rows": len(rows), **got}))
        return
    heads = list(train_reader.VOCAB)
    n, hits, counts = 0, {k: 0 for k in heads}, {k: 0 for k in heads}
    with torch.no_grad(), open(a.out, "w") as f:                  # per photo: for each head [label, read, sureness]
        for x, m, corners, inside, names, colours, weight in loader:
            out = net(x.to(a.device))
            for b in range(len(x)):
                row = {"id": rows[n]["id"]}
                for j, k in enumerate(heads):
                    p = torch.softmax(out["names"][k][b].float(), -1)
                    label, read = int(names[b, j]), int(p.argmax())
                    row[k] = [label, read, round(float(p.max()), 4)]
                    if label >= 0:
                        counts[k] += 1
                        hits[k] += label == read
                f.write(json.dumps(row) + "\n")
                n += 1
    print(json.dumps({"run": run.name, "scenes": folder.name, "rows": n, **{f"{k}Acc": round(hits[k] / max(1, counts[k]), 4) for k in heads},
                      "labelled": counts}))


if __name__ == "__main__":
    main()
