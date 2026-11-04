"""Score a key finder run (finder.py), or the one model's key head (a reader run trained with --keys), on real reference boards and fake held-out photos: key recall (true keys
found), precision (found keys that are real), box IoU of the found cap tops, and the share of photos with every
key found and none made up.

- references: the 3D reference boards (eval/references/boards/<id>/), every key fitted to its gold photo by
  hand (keys.json): each key's cap top is its rectangles' box less the gap round a cap (aligner.GAP_U), placed
  in the photo by the hand fit, as eval/end-to-end/score.py places them. Keys under the gold entry's ignore
  boxes are not judged. Private boards are scored where their photos are and reported only together.
- sets: a pass-2 set's held-out photos (every 20th seed).

    python keyboard-from-photo/training/keys/score-finder.py <run folder> [--references] [--sets <set> ...] \\
        [--gold <eval/gold>] [--sheets <folder>] [--threshold 0.5]

Writes <run>/finder-scores.json (per public board, all private boards together, each set) and prints the
summaries. --sheets draws each public board: found keys green, missed red, made up yellow.
"""

import argparse
import importlib.util
import json
import sys
from pathlib import Path

import numpy as np
import torch
from PIL import Image, ImageDraw

HERE = Path(__file__).resolve().parent
PART = HERE.parents[1]
sys.path.insert(0, str(HERE.parent / "reader"))
from aligner import GAP_U  # noqa: E402
from finder import FinderNet, board_labels, decode, letterbox, score_photo, summary  # noqa: E402

REFS = PART / "eval" / "references"
spec = importlib.util.spec_from_file_location("fitted", REFS / "measuring" / "keys.py")
fitted = importlib.util.module_from_spec(spec)
spec.loader.exec_module(fitted)


class OneModel(torch.nn.Module):
    """A reader run with the key head (reader/train-reader.py --keys), answering as a finder does."""

    def __init__(self, net):
        super().__init__()
        self.net = net

    def forward(self, x):
        k = self.net(x)["keys"]
        return k["heat"], k["quad"], k["colour"], k["sticker"], *(k[n] for n in ("anatomy", "grid") if n in k)


def load(run, device):
    """A finder run, or a reader run with the key head (the one model): the net and its key input size."""
    run = Path(run)
    args = json.loads((run / "metrics.json").read_text())["args"]
    if "keys" in args and "heads" in args:                    # the one model: its key batches' size
        from model import load_run
        assert args["keys"], f"{run}: a reader run without the key head"
        return OneModel(load_run(run)).to(device).eval(), args.get("key_input", 1024)
    net = FinderNet(args.get("backbone", "convnext_large_dinov3"), pretrained=False)
    missing = net.load_state_dict(torch.load(run / "model.pt", map_location="cpu"), strict=False).missing_keys
    if any(not k.startswith(("colour.", "sticker.")) for k in missing):
        raise ValueError(f"{run}: missing weights {missing[:3]}")
    net.colour_known = not missing                            # a run from before the colour and sticker heads (2026-11-02) has neither
    return net.to(device).eval(), args.get("input", 1024)


@torch.no_grad()
def find(net, size, photo, device, threshold=0.3):
    """The keys found in a PIL photo: [(quad in photo px, confidence, decode's colour and sticker calls)] (none from a
    run without those heads)."""
    img, (s, ox, oy) = letterbox(photo, size)
    x = torch.from_numpy(np.asarray(img, np.float32) / 255).permute(2, 0, 1)[None].to(device)
    heat, quad, colour, sticker, *more = net(x)               # the one model also says what each key is and where
    known = getattr(net, "colour_known", True)
    found = decode(heat[0], quad[0], threshold, colour=colour[0] if known else None, sticker=sticker[0] if known else None,
                   **({"anatomy": more[0][0], "grid": more[1][0]} if more else {}))
    return [((f[0] - [ox, oy]) / s, *f[1:]) for f in found]


def reference_tops(folder):
    """A reference board's keys' cap tops in its gold photo's px (keys.json's hand fit)."""
    fit = json.loads((folder / "keys.json").read_text())
    out = []
    for key in fit["keys"]:
        part = fit["bodies"][key["body"]] if "bodies" in fit else fit
        g = [part["pxPerU"], np.radians(part["angleDeg"]), *part["shiftPx"], part.get("yScale", 1.0), *part.get("perspective", [])]
        to_photo = np.array(part["photoToStraight"]) if "photoToStraight" in part else fitted.homography(
            np.array(part["corners"], float), np.array([[0, 0], [part["straightenedPx"][0], 0], part["straightenedPx"], [0, part["straightenedPx"][1]]], float))
        back = np.linalg.inv(to_photo)
        rs = fitted.rects(key)
        x0, y0 = min(r[0] for r in rs) + GAP_U / 2, min(r[1] for r in rs) + GAP_U / 2
        x1, y1 = max(r[0] + r[2] for r in rs) - GAP_U / 2, max(r[1] + r[3] for r in rs) - GAP_U / 2
        uv = fitted.turn(np.array([[x0, y0], [x1, y0], [x1, y1], [x0, y1]], float), key.get("r", 0), key.get("rx", 0), key.get("ry", 0))
        out.append(fitted.apply_h(back, fitted.to_straight(uv, g)))
    return out


def gold_entries(gold):
    data = json.loads((gold / "gold.json").read_text())
    return {e["id"]: (e, group == "private") for group in ("keyboards", "wide", "private") for e in data.get(group, [])}


def draw(path, photo, found, truth, ignore, threshold, width=1400):
    """Found keys green, missed red, made up yellow (the same matching as score_photo)."""
    import finder
    s = width / photo.size[0]
    img = photo.resize((width, round(photo.size[1] * s)))
    d = ImageDraw.Draw(img)
    row = finder.score_photo(found, truth, ignore, threshold)
    tc = np.array([q.mean(0) for q in truth]).reshape(-1, 2)
    ts = np.array([finder.short_side(q) for q in truth])
    taken = np.zeros(len(truth), bool)
    for q, c, *_ in sorted([f for f in found if f[1] >= threshold], key=lambda f: -f[1]):
        dist = np.linalg.norm(tc - q.mean(0), axis=1) / np.maximum(ts, 1e-6) if len(truth) else np.array([])
        dist[taken] = np.inf
        j = int(np.argmin(dist)) if len(dist) else -1
        ok = j >= 0 and dist[j] <= finder.GATE
        if ok:
            taken[j] = True
        d.polygon([tuple(p * s) for p in q], outline=(40, 220, 40) if ok else (255, 220, 0), width=3)
    for j in np.flatnonzero(~taken):
        d.polygon([tuple(p * s) for p in truth[j]], outline=(255, 40, 40), width=3)
    for q in ignore:
        d.polygon([tuple(p * s) for p in q], outline=(128, 128, 128), width=1)
    from PIL import ImageFont
    d.text((8, 8), font=ImageFont.truetype(str(PART / "app" / "src" / "building" / "data" / "fonts" / "NotoSans-SemiBold.ttf"), 22), text=f"hittade {row['found']} av {row['truth']}, påhittade {row['madeUp']}", fill=(255, 255, 255))
    path.parent.mkdir(parents=True, exist_ok=True)
    img.save(path, quality=85)


def score_references(net, size, device, gold, threshold, sheets=None):
    entries = gold_entries(gold)
    public, private = {}, []
    for folder in sorted(p for p in (REFS / "boards").iterdir() if (p / "keys.json").exists()):
        entry, is_private = entries.get(folder.name, (None, False))
        photo_file = gold / ("private" if is_private else "") / "photos" / f"{folder.name}.jpg"
        if entry is None or not photo_file.exists():
            continue
        photo = Image.open(photo_file).convert("RGB")
        w, h = photo.size
        tops = reference_tops(folder)
        boxes = [np.array(b, float) * [w, h, w, h] for b in entry.get("ignore", [])]
        hidden = lambda q: any(b[0] <= q.mean(0)[0] <= b[2] and b[1] <= q.mean(0)[1] <= b[3] for b in boxes)   # noqa: E731
        truth, ignore = [q for q in tops if not hidden(q)], [q for q in tops if hidden(q)]
        found = find(net, size, photo, device)
        row = score_photo(found, truth, ignore, threshold)
        if is_private:
            private.append(row)
        else:
            public[folder.name] = row
            if sheets:
                draw(Path(sheets) / f"{folder.name}.jpg", photo, found, truth, ignore, threshold)
    return public, private


def score_set(net, size, device, folder, threshold, limit=None):
    folder = Path(folder)
    rows = [json.loads(line) for line in (folder / "scenes.jsonl").read_text().splitlines() if line.strip()]
    rows = [r for r in rows if r.get("keys") and not r["seed"] % 20 and (folder / "photos" / f"{r['id']}.jpg").exists()][:limit]
    out = []
    for r in rows:
        photo = Image.open(folder / "photos" / f"{r['id']}.jpg").convert("RGB")
        w, h = photo.size
        tops = [(np.asarray(k["top"], float) * [w, h], k["seen"] >= 0.5) for k in r["keys"]]
        known = board_labels(folder, r["seed"])
        labels = [known.get(k["i"], {"cap": None, "legend": None, "sticker": None}) for k in r["keys"] if k["seen"] >= 0.5] if known else None
        out.append(score_photo(find(net, size, photo, device), [q for q, ok in tops if ok], [q for q, ok in tops if not ok], threshold, labels))
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("run")
    ap.add_argument("--references", action="store_true")
    ap.add_argument("--sets", nargs="*", default=[])
    ap.add_argument("--limit", type=int, help="held-out photos per set")
    ap.add_argument("--gold", type=Path, default=PART / "eval" / "gold")
    ap.add_argument("--sheets", type=Path)
    ap.add_argument("--threshold", type=float, default=0.5)
    ap.add_argument("--device", default="auto")
    a = ap.parse_args()
    device = a.device if a.device != "auto" else ("cuda" if torch.cuda.is_available() else "mps" if torch.backends.mps.is_available() else "cpu")
    net, size = load(a.run, device)
    out_file = Path(a.run) / "finder-scores.json"
    out = json.loads(out_file.read_text()) if out_file.exists() else {}
    out["threshold"] = a.threshold
    if a.references:
        public, private = score_references(net, size, device, a.gold, a.threshold, a.sheets)
        out["references"] = {"public": summary(list(public.values())), "private": summary(private),
                             "all": summary(list(public.values()) + private),
                             "boards": {k: {f: v[f] for f in ("truth", "found", "madeUp")} | {"iou": round(float(np.mean(v["ious"])), 3) if v["ious"] else None}
                                        for k, v in public.items()}}
        for k in ("public", "private", "all"):
            print("references", k, json.dumps(out["references"][k]))
    for s in a.sets:
        out.setdefault("sets", {})[Path(s).name] = summary(score_set(net, size, device, s, a.threshold, a.limit))
        print(Path(s).name, json.dumps(out["sets"][Path(s).name]))
    out_file.write_text(json.dumps(out, indent=1, ensure_ascii=False) + "\n")


if __name__ == "__main__":
    main()
