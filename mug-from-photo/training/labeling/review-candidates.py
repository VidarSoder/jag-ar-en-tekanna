"""Labels worth a second look, and sheets to look at them on: every accepted real-photo label is
compared with a trained cut-out model's answer on the same photo; where they disagree most, one
of them is likely wrong. The worst --worst by overlap, and --control picked at random among the
rest (how often a label is wrong where the model agrees), go onto review sheets: each photo twice,
A with the label's outline (red), B with the model's (blue), for a reviewer to choose A, B, both
wrong or unsure (review-apply.py applies the choices). The model's masks are kept for B.

    .../python -I mug-from-photo/training/labeling/review-candidates.py --labels labels-teachers-clean.jsonl \\
        --run v17hL-saucers --worst 700 --control 120 --out data/review-sonnet

Writes <out>/sheets/sheet-NNN.jpg, <out>/model-masks/<id>.png and <out>/candidates.json
({sheet, items: [{n, id, source, iou, photo, mask}]}), and prints the overlap's spread.

--all --skip <decisions.jsonl>: every other accepted label instead, each photo once with the
label's outline, 20 to a sheet, for a quicker pass: keep, drop or unsure (no model needed).
Where the model and the label agree, 14 % of 120 checked were still not cups (glasses, paper
cups): the model had learnt them from the labels.

--zoom: every accepted label, cropped to the cup as the page's second pass crops it (its box and a
sixth more on each side), the label's outline beside the model's answer on that same close crop,
12 to a sheet: to judge the edges, the handle (and the gap inside it) and the rim, and to put the
model's mask in where it is the better one. Its masks go to <out>/zoom-masks/.
"""

import argparse
import importlib.util
import json
import random
import sys
from pathlib import Path

import numpy as np
import torch
import torch.nn.functional as F
from PIL import Image, ImageDraw, ImageFilter

HERE = Path(__file__).resolve().parent.parent  # training/
sys.path.insert(0, str(HERE))
from model import INPUT, load_run  # noqa: E402

PER_SHEET, PANEL = 12, 300  # items per sheet (3 across, 4 down), each panel's height


def outline(mask, colour, img):
    """img with the mask's edge drawn in colour, two pixels wide."""
    m = Image.fromarray((mask * 255).astype(np.uint8))
    edge = np.array(m.filter(ImageFilter.MaxFilter(5))) > 127
    edge &= ~(np.array(m.filter(ImageFilter.MinFilter(5))) > 127)
    a = np.array(img).copy()
    a[edge] = colour
    return Image.fromarray(a)


def predict(net, photo, dev):
    """The model's cup (and handle) at the photo's own size: letterboxed in, one pass."""
    w, h = photo.size
    s = INPUT / max(w, h)
    nw, nh = max(1, round(w * s)), max(1, round(h * s))
    arr = np.array(photo.resize((nw, nh), Image.BILINEAR))
    py, px = (INPUT - nh) // 2, (INPUT - nw) // 2
    arr = np.pad(arr, ((py, INPUT - nh - py), (px, INPUT - nw - px), (0, 0)), mode="edge")
    x = torch.from_numpy(arr).permute(2, 0, 1)[None].float().div(255).to(dev)
    with torch.no_grad():
        y = net(x)
    cup = torch.sigmoid(y[:, :2]).amax(1, keepdim=True) if y.shape[1] > 1 else torch.sigmoid(y[:, :1])
    cup = cup[:, :, py:py + nh, px:px + nw]
    return F.interpolate(cup, size=(h, w), mode="bilinear", align_corners=False)[0, 0].cpu().numpy() > 0.5


def zoomed(args):
    out = HERE / args.out
    (out / "sheets").mkdir(parents=True, exist_ok=True)
    (out / "zoom-masks").mkdir(exist_ok=True)
    dev = torch.device("mps" if torch.backends.mps.is_available() else "cpu")
    net = load_run(HERE / "runs" / args.run).to(dev).eval()
    rows = [json.loads(l) for l in (HERE / args.labels).read_text().splitlines() if l.strip()]
    rows = [r for r in rows if r["status"] == "accepted"]
    sheets, per, panel, cols, tiles, items = [], 12, 300, 3, [], []

    def flush():
        rows_ = [tiles[j:j + cols] for j in range(0, len(tiles), cols)]
        W = max(sum(t.width for t in row) + 14 * (len(row) - 1) for row in rows_)
        sheet = Image.new("RGB", (W, len(rows_) * (panel + 36)), "white")
        for y, row in enumerate(rows_):
            x = 0
            for t in row:
                sheet.paste(t, (x, y * (panel + 36))); x += t.width + 14
        name = f"zoom-{len(sheets) + 1:03d}.jpg"
        sheet.save(out / "sheets" / name, quality=88)
        sheets.append({"sheet": name, "items": list(items)})
        tiles.clear(); items.clear()

    for k, r in enumerate(rows):
        photo = Image.open(HERE / "data" / r["photo"]).convert("RGB")
        W, H = photo.size
        label = np.array(Image.open(HERE / "data" / r["mask"]).convert("L").resize(photo.size, Image.NEAREST)) > 127
        ys, xs = np.nonzero(label)
        if not len(ys):
            continue
        y0, y1, x0, x1 = ys.min(), ys.max() + 1, xs.min(), xs.max() + 1
        my, mx = int(np.ceil((y1 - y0) / 6)), int(np.ceil((x1 - x0) / 6))
        box = (max(0, x0 - mx), max(0, y0 - my), min(W, x1 + mx), min(H, y1 + my))
        crop = photo.crop(box)
        close = predict(net, crop, dev)
        full = np.zeros_like(label); full[box[1]:box[3], box[0]:box[2]] = close
        Image.fromarray((full * 255).astype(np.uint8)).save(out / "zoom-masks" / f"{r['id']}.png")
        s = panel / crop.height
        size = (max(1, round(crop.width * s)), panel)
        if size[0] > 1.6 * panel:  # a wide crop: fit its width instead
            s = 1.6 * panel / crop.width
            size = (round(1.6 * panel), max(1, round(crop.height * s)))
        lab = np.array(Image.fromarray(label[box[1]:box[3], box[0]:box[2]]).resize(size, Image.NEAREST))
        mod = np.array(Image.fromarray(close).resize(size, Image.NEAREST))
        a, b = outline(lab, (255, 30, 30), crop.resize(size)), outline(mod, (30, 140, 255), crop.resize(size))
        tile = Image.new("RGB", (size[0] * 2 + 12, panel + 22), "white")
        tile.paste(a, (0, 22)); tile.paste(b, (size[0] + 12, 22))
        d = ImageDraw.Draw(tile)
        d.text((4, 4), f"{len(tiles) + 1}   A (red)", fill="black"); d.text((size[0] + 16, 4), "B (blue)", fill="black")
        tiles.append(tile)
        items.append({"n": len(tiles), "id": r["id"], "source": r["source"]})
        if len(tiles) == per:
            flush()
        if k % 500 == 0:
            print(f"{k}/{len(rows)}", flush=True)
    if tiles:
        flush()
    (out / "candidates-zoom.json").write_text(json.dumps({"labels": args.labels, "run": args.run, "sheets": sheets}, indent=1))
    print(f"{sum(len(s['items']) for s in sheets)} labels on {len(sheets)} sheets -> {out}")


def every_label(args):
    out = HERE / args.out
    (out / "sheets").mkdir(parents=True, exist_ok=True)
    done = {json.loads(l)["id"] for l in (HERE / args.skip).read_text().splitlines() if l.strip()} if args.skip else set()
    rows = [json.loads(l) for l in (HERE / args.labels).read_text().splitlines() if l.strip()]
    rows = [r for r in rows if r["status"] == "accepted" and r["id"] not in done]
    sheets, per, panel, cols = [], 20, 240, 5
    for i in range(0, len(rows), per):
        tiles, items = [], []
        for n, r in enumerate(rows[i:i + per], start=1):
            photo = Image.open(HERE / "data" / r["photo"]).convert("RGB")
            label = np.array(Image.open(HERE / "data" / r["mask"]).convert("L").resize(photo.size, Image.NEAREST)) > 127
            s = panel / max(photo.size)
            size = (max(1, round(photo.width * s)), max(1, round(photo.height * s)))
            tile = Image.new("RGB", (panel, panel + 18), "white")
            tile.paste(outline(np.array(Image.fromarray(label).resize(size, Image.NEAREST)), (255, 30, 30), photo.resize(size)), ((panel - size[0]) // 2, 18 + (panel - size[1]) // 2))
            ImageDraw.Draw(tile).text((4, 3), str(n), fill="black")
            tiles.append(tile)
            items.append({"n": n, "id": r["id"], "source": r["source"], "photo": r["photo"], "mask": r["mask"]})
        rows_ = [tiles[j:j + cols] for j in range(0, len(tiles), cols)]
        sheet = Image.new("RGB", (cols * (panel + 10), len(rows_) * (panel + 28)), "white")
        for y, row in enumerate(rows_):
            for x, t in enumerate(row):
                sheet.paste(t, (x * (panel + 10), y * (panel + 28)))
        name = f"all-{len(sheets) + 1:03d}.jpg"
        sheet.save(out / "sheets" / name, quality=85)
        sheets.append({"sheet": name, "items": items})
    (out / "candidates-all.json").write_text(json.dumps({"labels": args.labels, "sheets": sheets}, indent=1))
    print(f"{len(rows)} labels on {len(sheets)} sheets -> {out}")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--labels", default="labels-teachers.jsonl")
    ap.add_argument("--run", default="v17hL-saucers")
    ap.add_argument("--worst", type=int, default=700)
    ap.add_argument("--control", type=int, default=120)
    ap.add_argument("--out", default="data/review-sonnet")
    ap.add_argument("--zoom", action="store_true", help="every accepted label, zoomed to the cup, label beside the model's close look")
    ap.add_argument("--all", action="store_true", help="every accepted label not in --skip, the label's outline only")
    ap.add_argument("--skip", default="", help="decisions already made (jsonl with id)")
    args = ap.parse_args()
    if args.all:
        return every_label(args)
    if args.zoom:
        return zoomed(args)
    out = HERE / args.out
    (out / "sheets").mkdir(parents=True, exist_ok=True)
    (out / "model-masks").mkdir(exist_ok=True)
    dev = torch.device("mps" if torch.backends.mps.is_available() else "cpu")
    net = load_run(HERE / "runs" / args.run).to(dev).eval()
    rows = [json.loads(l) for l in (HERE / args.labels).read_text().splitlines() if l.strip()]
    rows = [r for r in rows if r["status"] == "accepted"]
    scored = []
    for k, r in enumerate(rows):
        photo = Image.open(HERE / "data" / r["photo"]).convert("RGB")
        label = np.array(Image.open(HERE / "data" / r["mask"]).convert("L").resize(photo.size, Image.NEAREST)) > 127
        pred = predict(net, photo, dev)
        union = (label | pred).sum()
        scored.append((float((label & pred).sum() / union) if union else 1.0, r, pred))
        if k % 500 == 0:
            print(f"{k}/{len(rows)}", flush=True)
    ious = np.array([s[0] for s in scored])
    print("overlap of label and model: " + ", ".join(f"<{t:.2f}: {int((ious < t).sum())}" for t in (0.5, 0.7, 0.8, 0.85, 0.9, 0.95)), flush=True)
    order = sorted(scored, key=lambda s: s[0])
    picked = order[:args.worst]
    rest = order[args.worst:]
    random.Random(7).shuffle(rest)
    picked += rest[:args.control]
    random.Random(8).shuffle(picked)  # the reviewer does not see which are the controls
    sheets = []
    for i in range(0, len(picked), PER_SHEET):
        tiles, items = [], []
        for n, (iou, r, pred) in enumerate(picked[i:i + PER_SHEET], start=1):
            photo = Image.open(HERE / "data" / r["photo"]).convert("RGB")
            label = np.array(Image.open(HERE / "data" / r["mask"]).convert("L").resize(photo.size, Image.NEAREST)) > 127
            Image.fromarray((pred * 255).astype(np.uint8)).save(out / "model-masks" / f"{r['id']}.png")
            s = PANEL / photo.height
            size = (max(1, round(photo.width * s)), PANEL)
            a = outline(np.array(Image.fromarray(label).resize(size, Image.NEAREST)), (255, 30, 30), photo.resize(size))
            b = outline(np.array(Image.fromarray(pred).resize(size, Image.NEAREST)), (30, 140, 255), photo.resize(size))
            tile = Image.new("RGB", (size[0] * 2 + 16, PANEL + 24), "white")
            tile.paste(a, (0, 24)); tile.paste(b, (size[0] + 16, 24))
            d = ImageDraw.Draw(tile)
            d.text((4, 4), f"{n}   A (red)", fill="black"); d.text((size[0] + 20, 4), "B (blue)", fill="black")
            tiles.append(tile)
            items.append({"n": n, "id": r["id"], "source": r["source"], "iou": round(iou, 4), "photo": r["photo"], "mask": r["mask"]})
        cols = 3
        rows_ = [tiles[j:j + cols] for j in range(0, len(tiles), cols)]
        W = max(sum(t.width for t in row) + 12 * (len(row) - 1) for row in rows_)
        sheet = Image.new("RGB", (W, len(rows_) * (PANEL + 36)), "white")
        y = 0
        for row in rows_:
            x = 0
            for t in row:
                sheet.paste(t, (x, y)); x += t.width + 12
            y += PANEL + 36
        name = f"sheet-{len(sheets) + 1:03d}.jpg"
        sheet.save(out / "sheets" / name, quality=85)
        sheets.append({"sheet": name, "items": items})
    (out / "candidates.json").write_text(json.dumps({"labels": args.labels, "run": args.run, "worst": args.worst,
                                                       "control": args.control, "sheets": sheets}, indent=1))
    print(f"{len(picked)} labels on {len(sheets)} sheets -> {out}")


if __name__ == "__main__":
    main()
