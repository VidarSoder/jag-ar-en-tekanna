"""Does the legend ladder (legends.py) catch changed caps? On the fake pass-2 sets, where every changed cap is
labelled (capSwap: moved, blank, other-language, artisan, other-set), each changed key and as many unchanged
ones are put through the ladder: the layout's legend for that place (the board's description with the
changed caps put back), what the key reader reads there, and, where the two disagree or the key reader is
unsure, what the independent reader reads.

    # 1. on the MacBook Pro (the sets, the builder): the keys, the key reader's readings, the crops
    python keyboard-from-photo/training/real/labelling/catch-rate.py keys --sets <keys-c> <keys-d> <keys-f> --boards 80 --out <folder>
    # 2. on the 5070: the independent reader on the disputed keys
    python keyboard-from-photo/training/real/labelling/bench-readers.py read --crops <folder> --list keys.jsonl --model <model>
    # 3. the rates
    python keyboard-from-photo/training/real/labelling/catch-rate.py score --crops <folder> --model <model>

A changed key is "caught" when its label is not the layout's legend (it is read right, or left out), and
"read right" when the label is what the cap shows. An unchanged key is "kept" when its label is the layout's
legend, "lost" when it is left out, and "wrong" when it is labelled with something else.
"""

import argparse
import json
import random
import sys
from pathlib import Path

import numpy as np
import torch
from PIL import Image

HERE = Path(__file__).resolve().parent
PART = HERE.parents[2]
sys.path[:0] = [str(HERE.parent), str(PART / "training" / "keys"), str(PART / "eval" / "end-to-end")]
import legends  # noqa: E402

LEGEND_CHANGES = ("moved", "blank", "other-language", "artisan")   # a cap whose legend is not the layout's
CHANGES = LEGEND_CHANGES + ("other-set",)                      # other-set: another set's cap, mostly the same legend


def expected_legends(builder, kb):
    """Each key's legend as the layout prints it: the description with every changed cap's legend taken out."""
    plain = dict(kb, keys=[{k: v for k, v in key.items() if k not in ("legend", "capSwap")} if key.get("capSwap") else key
                           for key in kb.get("keys", [])])
    full, _ = builder.expand(plain)
    return [[(k.get("legend") or {}).get("main") or "", (k.get("legend") or {}).get("shift") or ""] for k in full["keys"]]


def keys(a):
    import chain
    from builder import Builder
    from keycrops import crops
    from keynet import KeyNet
    import importlib.util
    spec = importlib.util.spec_from_file_location("pseudo_labels", HERE.parent / "pseudo-labels.py")
    pl = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(pl)
    runs = PART / "training" / "runs"
    args = json.loads((runs / a.keys / "metrics.json").read_text())["args"]
    net = KeyNet(args.get("backbone", "repvit_m0_9"), pretrained=False)
    net.load_state_dict(torch.load(runs / a.keys / "model.pt", map_location="cpu"))
    net.eval()
    out = Path(a.out)
    (out / "crops").mkdir(parents=True, exist_ok=True)
    rand = random.Random(7)
    rows_out, tally = [], {}
    with Builder() as builder:
        for folder in map(Path, a.sets):
            scenes = {}
            for line in (folder / "scenes.jsonl").open():
                r = json.loads(line)
                scenes.setdefault(r["seed"], r)                  # one view per board
            seeds = sorted(scenes)
            rand.shuffle(seeds)
            used = 0
            for seed in seeds:
                if used >= a.boards:
                    break
                board = json.loads((folder / "boards" / f"{seed}.json").read_text())
                changed = [k for k in board["keys"] if k.get("capSwap") in CHANGES and k["state"] == "complete"]
                if not changed:
                    continue
                row = scenes[seed]
                if not (folder / "photos" / f"{row['id']}.jpg").exists():     # a scene whose photo is not in the set
                    continue
                photo = Image.open(folder / "photos" / f"{row['id']}.jpg").convert("RGB")
                expected = expected_legends(builder, board["keyboard"])
                if len(expected) != len(board["keys"]):
                    continue
                used += 1
                cut = dict(crops(photo, row, board, np.random.default_rng(0), misplaced=0.0))
                tops = {k["i"]: k["top"] for k in row["keys"]}
                plain = [k for k in board["keys"] if not k.get("capSwap") and k["state"] == "complete" and k["index"] in cut and k["index"] in tops]
                picked = [k for k in changed if k["index"] in cut and k["index"] in tops] + rand.sample(plain, min(len(plain), len(changed)))
                xs = torch.from_numpy(np.stack([np.asarray(cut[k["index"]], np.float32) for k in picked]) / 255).permute(0, 3, 1, 2)
                with torch.no_grad():
                    got = net(xs)
                w, h = photo.size
                for n, k in enumerate(picked):
                    read = {which: [v, round(p, 3)] for which, (v, p) in chain.legend_words(got, n).items()}
                    main, shift = expected[k["index"]]
                    judged = {"i": k["index"], "main": main, "shift": shift, "read": read}
                    ladder = legends.ladder(judged)
                    name = f"{row['id']}--{k['index']}.png"
                    if any(v["status"] == "disputed" for v in ladder.values()):
                        pl.cut_key(photo, (np.asarray(tops[k["index"]]) * [w, h]).tolist()).save(out / "crops" / name)
                    kind = k.get("capSwap") or "none"
                    tally[kind] = tally.get(kind, 0) + 1
                    rows_out.append({"board": row["id"], "key": k["index"], "crop": name, "set": folder.name, "kind": kind,
                                     "expected": [main, shift], "shows": [(k["legend"] or {}).get("main") or "", (k["legend"] or {}).get("shift") or ""],
                                     "read": read, "ladder": {w_: v["status"] for w_, v in ladder.items()},
                                     "disputed": any(v["status"] == "disputed" for v in ladder.values())})
            print(folder.name, used, "boards", flush=True)
    (out / "all.jsonl").write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows_out))
    (out / "keys.jsonl").write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows_out if r["disputed"]))
    print(json.dumps({"keys": len(rows_out), "disputed": sum(r["disputed"] for r in rows_out), "kinds": tally}))


def score(a):
    rows = [json.loads(line) for line in (Path(a.crops) / "all.jsonl").open()]
    other = {}
    path = Path(a.crops) / f"read-{a.model}.jsonl"
    if path.exists():
        for r in map(json.loads, path.open()):
            other[(r["board"], r["key"])] = r
    out = {}
    for r in rows:
        judged = {"i": r["key"], "main": r["expected"][0], "shift": r["expected"][1], "read": r["read"]}
        ind = other.get((r["board"], r["key"])) if r["disputed"] else None
        ladder = legends.ladder(judged, True, ind) if ind else legends.ladder(judged)
        for n, which in enumerate(legends.WHICH):
            expected, shows = r["expected"][n], r["shows"][n]
            if legends.same(expected, shows) and r["kind"] != "none":   # a changed cap that prints the same here: not a legend change
                continue
            v = ladder[which]
            label = v["value"] if v["status"] == "confirmed" else None
            group = out.setdefault(f"{r['kind']} {which}", {"keys": 0, "disputed": 0, "caught": 0, "readRight": 0, "kept": 0, "lost": 0, "wrong": 0,
                                                             "waiting": 0})
            group["keys"] += 1
            group["disputed"] += r["ladder"][which] == "disputed"
            if v["status"] == "disputed":
                group["waiting"] += 1                        # the independent reader has not read it (yet)
            if r["kind"] == "none":
                group["kept"] += label is not None and legends.same(label, expected)
                group["lost"] += label is None
                group["wrong"] += label is not None and not legends.same(label, shows)
            else:
                group["caught"] += label is None or not legends.same(label, expected)
                group["readRight"] += label is not None and legends.same(label, shows)
    for g in out.values():
        n = g["keys"]
        for k in ("disputed", "caught", "readRight", "kept", "lost", "wrong", "waiting"):
            g[k] = round(g[k] / n, 3) if n else None
    print(json.dumps(dict(sorted(out.items())), indent=1))
    (Path(a.crops) / f"catch-{a.model}.json").write_text(json.dumps(out, indent=1) + "\n")


def main():
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="step", required=True)
    k = sub.add_parser("keys")
    k.add_argument("--sets", nargs="+", required=True)
    k.add_argument("--boards", type=int, default=80, help="boards with a changed cap, per set")
    k.add_argument("--keys", default="k3")
    k.add_argument("--out", required=True)
    s = sub.add_parser("score")
    s.add_argument("--crops", required=True)
    s.add_argument("--model", required=True)
    a = ap.parse_args()
    (keys if a.step == "keys" else score)(a)


if __name__ == "__main__":
    main()
