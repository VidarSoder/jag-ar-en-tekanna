"""The key reader on real photos: the 3D gold boards (eval/references), every key read by eye and fitted
to its photo by hand (boards/<id>/keys.json), never trained on (second-pass.md, "Real"). Each key is cut
where its hand fit puts its cap top, so this scores the reading alone, not where the keys were found.

    python keyboard-from-photo/training/keys/score-references.py --reader k1 [--sheet <out.jpg>]

The private boards' photos are in eval/gold/private (the owner's Macs and the 5070 only): they are scored where it is
there and reported only together (the by-group line), never one by one. Score where the private gold is.

Scored on main and shift legends, in two groups: characters (one printed character: letters, digits,
punctuation; what tells a language) and words (Esc, Caps Lock: compared without case or spacing, since
boards spell them many ways). Keys whose legend is not in the reader's vocabulary are counted apart, and
worn keys are left out.
"""

import argparse
import importlib.util
import json
from pathlib import Path

import numpy as np
import torch
from PIL import Image, ImageDraw

from aligner import GAP_U
from keycrops import cut
from keynet import VOCAB, KeyNet

HERE = Path(__file__).resolve().parent
RUNS = HERE.parent / "runs"
REFS = HERE.parents[1] / "eval" / "references"
GOLD = HERE.parents[1] / "eval" / "gold"
spec = importlib.util.spec_from_file_location("fitted", REFS / "measuring" / "keys.py")
fitted = importlib.util.module_from_spec(spec)
spec.loader.exec_module(fitted)


def placing(fit):
    """keys.json's placing g, as measuring/keys.py's to_straight takes it."""
    return [fit["pxPerU"], np.radians(fit["angleDeg"]), *fit["shiftPx"], fit.get("yScale", 1.0), *fit.get("perspective", [])]


def straightening(fit):
    """Photo px -> straightened px. Fits older than photoToStraight kept the outline (corners, back-left
    first) and the straightened size, which is all keys.py made it from."""
    if "photoToStraight" in fit:
        return np.array(fit["photoToStraight"])
    w, h = fit["straightenedPx"]
    return fitted.homography(np.array(fit["corners"], float), np.array([[0, 0], [w, 0], [w, h], [0, h]], float))


def cap_box(key, g):
    """The key's cap top (its first rect less the gap round a cap) in straightened px."""
    x, y, w, h = fitted.rects(key)[0]
    q = fitted.to_straight(np.array([[x + GAP_U / 2, y + GAP_U / 2], [x + w - GAP_U / 2, y + GAP_U / 2],
                                     [x + w - GAP_U / 2, y + h - GAP_U / 2], [x + GAP_U / 2, y + h - GAP_U / 2]]), g)
    return (*q.min(0), *q.max(0))


def word(text):
    return "".join(text.lower().split())


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--reader", default="k1")
    ap.add_argument("--sheet", help="write every key's crop with its reading (wrong ones marked) here")
    a = ap.parse_args()
    reader_args = json.loads((RUNS / a.reader / "metrics.json").read_text())["args"]
    reader = KeyNet(reader_args.get("backbone", "repvit_m0_9"), pretrained=False)
    reader.load(torch.load(RUNS / a.reader / "model.pt", map_location="cpu"))
    reader.eval()
    legends = VOCAB["legend"]
    words = {word(v): v for v in legends if len(v) > 1}
    tally = {f"{which} {group}": [0, 0] for which in ("main", "shift") for group in ("characters", "words")}
    outside, boards, tiles, skipped = {"main": 0, "shift": 0}, {}, [], []
    groups = {g: {f"main {k}": [0, 0] for k in ("characters", "words")} for g in ("public", "private")}
    for folder in sorted((REFS / "boards").iterdir()):
        layout = json.loads((folder / "layout.json").read_text())
        fit = json.loads((folder / "keys.json").read_text())
        file = GOLD / "photos" / f"{folder.name}.jpg"
        private = not file.exists()                             # a private board's photo is in eval/gold/private (the owner's Macs, the 5070)
        if private:
            file = GOLD / "private" / "photos" / f"{folder.name}.jpg"
            if not file.exists():
                skipped.append(folder.name)
                continue
        photo = Image.open(file).convert("RGB")
        keys = [k for k in fit["keys"] if k["label"] not in layout.get("worn", {})]
        crops = []
        for body, part in (fit["bodies"].items() if "bodies" in fit else [(None, fit)]):   # a split board: each half its own fit
            g = placing(part)
            crops += cut(photo, np.linalg.inv(straightening(part)), [(n, cap_box(k, g)) for n, k in enumerate(keys) if k.get("body") == body])
        x = torch.from_numpy(np.stack([np.asarray(c, np.float32) for _, c in crops]) / 255).permute(0, 3, 1, 2)
        with torch.no_grad():
            out = reader(x)["legends"]
        right = {"characters": [0, 0], "words": [0, 0]}
        for which in ("main", "shift"):
            for (n, crop), q in zip(crops, out[which].argmax(-1).tolist()):
                want = (layout["legends"].get(keys[n]["label"]) or {}).get(which) or ""
                read = legends[q]
                if len(want) <= 1:
                    group, ok = "characters", want in legends and read == want
                    known = want in legends
                else:
                    group, ok = "words", word(read) == word(want)
                    known = word(want) in words
                if not known:
                    outside[which] += 1
                    continue
                tally[f"{which} {group}"][0] += ok
                tally[f"{which} {group}"][1] += 1
                if which == "main":
                    groups["private" if private else "public"][f"main {group}"][0] += ok
                    groups["private" if private else "public"][f"main {group}"][1] += 1
                    right[group][0] += ok
                    right[group][1] += 1
                    if a.sheet and not private:                 # the sheet shows public boards only
                        tiles.append((crop, read, ok))
        boards[folder.name] = {group: f"{r}/{n}" for group, (r, n) in right.items()}
        if not private:                                          # a private board is reported only with the others
            print(folder.name, json.dumps(boards[folder.name]), flush=True)
    print(json.dumps({k: round(r / max(1, n), 4) for k, (r, n) in tally.items()}), "keys:", json.dumps({k: n for k, (_, n) in tally.items()}),
          "outside the vocabulary:", json.dumps(outside))
    print("by group:", json.dumps({g: {k: f"{round(r / max(1, n), 4)} of {n}" for k, (r, n) in v.items()} for g, v in groups.items()}),
          f"boards {len(boards)}" + (f", photo missing: {len(skipped)}" if skipped else ""))
    if a.sheet:
        cols, size = 24, 96
        sheet = Image.new("RGB", (cols * size, -(-len(tiles) // cols) * (size + 14)), (255, 255, 255))
        draw = ImageDraw.Draw(sheet)
        for n, (crop, read, ok) in enumerate(tiles):
            x0, y0 = n % cols * size, n // cols * (size + 14)
            sheet.paste(crop, (x0, y0))
            draw.text((x0 + 2, y0 + size), read.replace("\n", " ")[:12], fill=(0, 0, 0) if ok else (220, 0, 0))
        sheet.save(a.sheet, quality=85)


if __name__ == "__main__":
    main()
