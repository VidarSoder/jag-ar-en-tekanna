"""Average a run's kept steps (train-cutout.py --keep-every) into one model: late checkpoints of a
run swing from one to the next on the small gold sets, and their mean is usually steadier than
any of them. The batch-norm statistics are then measured afresh on training photos (real and
synthetic, never a test photo), since the mean of the weights is a model none of the steps' own
statistics belong to.

    mug-from-photo/training/.venv/bin/python mug-from-photo/training/average-steps.py v20-long \\
        --from 20000 [--to 30000] [--name v20-long-avg] [--photos 1024]

Writes runs/<name>/model.pt and metrics.json (the run's own args, and which steps went in), so
export-js.py <name> --out <dir> takes it like any run.
"""

import argparse
import importlib.util
import json
from pathlib import Path

import numpy as np
import torch
from PIL import Image

from model import load_run

HERE = Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location("train_cutout", HERE / "train-cutout.py")
tc = importlib.util.module_from_spec(spec)
spec.loader.exec_module(tc)


def averaged(paths):
    states = [torch.load(p, map_location="cpu") for p in paths]
    out = {}
    for k, v in states[0].items():
        out[k] = torch.stack([s[k].float() for s in states]).mean(0).to(v.dtype) if v.is_floating_point() else v
    return out


def photos(run_args, n):
    """Half accepted real photos (less any that name a test photo), half synthetic scenes, evenly
    spread; letterboxed whole, as the page's first pass sees a photo."""
    labels = [json.loads(l) for l in (HERE / (run_args.get("labels") or "labels.jsonl")).read_text().splitlines() if l.strip()]
    marks = tc.test_marks()
    real = [r for r in labels if r["status"] == "accepted" and not any(mk in json.dumps(r, ensure_ascii=False) for mk in marks)]
    real = [HERE / "data" / r["photo"] for r in real if (HERE / "data" / r["photo"]).exists()]
    synth = HERE / "data" / "synth"
    scenes = [json.loads(l)["id"] for l in (synth / "scenes.jsonl").read_text().splitlines() if l.strip()]
    synth_files = [synth / "photos" / f"{i}.jpg" for i in scenes if (synth / "photos" / f"{i}.jpg").exists()]
    even = lambda xs, k: [xs[round(i * len(xs) / k)] for i in range(k)] if len(xs) > k else xs  # noqa: E731
    files = even(real, n // 2) + even(synth_files, n - n // 2)
    size = run_args.get("input") or 256
    return torch.from_numpy(np.stack([tc.letterbox(Image.open(f).convert("RGB"), size) for f in files])).permute(0, 3, 1, 2)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("run")
    ap.add_argument("--from", dest="first", type=int, required=True)
    ap.add_argument("--to", dest="last", type=int, default=10**9)
    ap.add_argument("--name")
    ap.add_argument("--photos", type=int, default=1024, help="training photos to measure the batch-norm statistics on")
    args = ap.parse_args()
    src = HERE / "runs" / args.run
    steps = sorted((p for p in (src / "steps").glob("*.pt") if args.first <= int(p.stem) <= args.last), key=lambda p: int(p.stem))
    if len(steps) < 2:
        raise SystemExit(f"{len(steps)} kept steps in {args.first}-{args.last}: nothing to average")
    run_args = json.loads((src / "metrics.json").read_text())["args"]
    name = args.name or f"{args.run}-avg"
    out = HERE / "runs" / name
    out.mkdir(parents=True, exist_ok=True)
    (out / "metrics.json").write_text(json.dumps({"args": run_args, "averaged": {"run": args.run, "steps": [int(p.stem) for p in steps]}}, indent=1))
    torch.save(averaged(steps), out / "model.pt")

    dev = torch.device("cuda" if torch.cuda.is_available() else "mps" if torch.backends.mps.is_available() else "cpu")
    net = load_run(out).to(dev)
    bns = [m for m in net.modules() if isinstance(m, torch.nn.modules.batchnorm._BatchNorm)]
    for m in bns:
        m.reset_running_stats()
        m.momentum = None  # a plain mean over every batch
    x = photos(run_args, args.photos)
    net.train()
    with torch.no_grad():
        for i in range(0, len(x), 32):
            net(x[i:i + 32].to(dev).float() / 255)
    torch.save({k: v.cpu() for k, v in net.state_dict().items()}, out / "model.pt")
    print(f"runs/{name}/model.pt: the mean of {len(steps)} steps ({', '.join(p.stem for p in steps)}), "
          f"batch norm measured on {len(x)} training photos")


if __name__ == "__main__":
    main()
