"""A reader run scored on photos of a scene folder it may have trained on (e.g. real-reviewed-9-768), per head, the
same way train-reader.py scores its held-out renders (score_held). Beside the gold scores it tells memorising from
under-training: high here and low on gold means the run learnt these photos, not the task (more steps will not help);
low on both means it has not learnt enough yet (2026-11-22).

    python score-seen.py <run folder> <scene folder> [--rows 500] [--seed 0] [--device mps]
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
    ap.add_argument("--device", default="mps" if torch.backends.mps.is_available() else "cpu")
    a = ap.parse_args()
    run, folder = Path(a.run), Path(a.scenes)
    args = json.loads((run / "metrics.json").read_text())["args"]
    train_reader.SIZE = args.get("input", train_reader.INPUT)        # the run's own input size (Scenes reads it)
    rows = [json.loads(line) for line in open(folder / "scenes.jsonl")]
    rows = random.Random(a.seed).sample(rows, min(a.rows, len(rows)))
    data = train_reader.Scenes(rows, False, folder)
    data.size = train_reader.SIZE
    loader = DataLoader(data, batch_size=8, num_workers=4)
    net = load_run(run).to(a.device)
    got = train_reader.score_held(net, loader, a.device)
    print(json.dumps({"run": run.name, "scenes": folder.name, "rows": len(rows), **got}))


if __name__ == "__main__":
    main()
