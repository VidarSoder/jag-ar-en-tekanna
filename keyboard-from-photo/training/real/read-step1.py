"""Step 1 read on many photos by several readers at once, for the pseudo-labels: run it where the big
teacher fits (the RTX 5070; t1-large-dinov3 takes about 8 s a photo on the MacBook Pro's MPS), then hand
the file to `pseudo-labels.py judge --step1`, which runs the rest of the chain from these readings.

    python keyboard-from-photo/training/real/read-step1.py --photos <folder> --readers t1-large-dinov3 r6-m11 --out <step1.jsonl>

Writes one line per photo (resumable: photos already in the file are skipped): its id (the file's stem),
size, and per reader what it picked and how sure it was for every name, the three likeliest values of
each, the colours, and the corners as shares of the photo's width and height, twice: "corners" is the
reader's own (the soft-argmax, the mean of each corner's whole heat map) and "cornersPeak" the mean of a
small window round each map's peak, with "peakMass" the share of the map in that window, and "quadMaskIoU" how
well each one's quad covers the reader's own mask (a sanity check: corners that fit no mask are wrong). Where a corner is
hidden or at the photo's edge the map has two peaks and the soft-argmax falls between them (the end-to-end
check, 2026-11-02); the peak's window does not.
"""

import argparse
import json
import sys
import time
from pathlib import Path

import numpy as np
import torch
import torch.nn.functional as F
from PIL import Image, ImageDraw

PART = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(PART / "training" / "reader"))
from model import load_run  # noqa: E402
from vocab import COLOURS, VOCAB  # noqa: E402

PHOTOS = (".jpg", ".jpeg", ".png", ".webp")
WINDOW = 1 / 24                                                 # the peak's window, half its side, as a share of the map


def hexof(c):
    return "#" + "".join(f"{round(float(v) * 255):02x}" for v in c)


def letterboxed(photo, size):
    """The photo in a size x size grey square, as training's gold score and read-photo.py see it."""
    w, h = photo.size
    s = size / max(w, h)
    nw, nh = round(w * s), round(h * s)
    sq = Image.new("RGB", (size, size), (128, 128, 128))
    ox, oy = (size - nw) // 2, (size - nh) // 2
    sq.paste(photo.resize((nw, nh), Image.BILINEAR), (ox, oy))
    return sq, (ox, oy, nw, nh)


def quad_iou(corners, mask):
    """IoU of the quad through the corners (shares of the square) with the reader's mask (a bool square)."""
    side = mask.shape[0]
    im = Image.new("L", (side, side), 0)
    ImageDraw.Draw(im).polygon([(x * side, y * side) for x, y in corners], fill=1)
    q = np.asarray(im, bool)
    union = (q | mask).sum()
    return round(float((q & mask).sum() / union), 4) if union else 0.0


def peak_corners(maps):
    """K x H x W corner logits -> (K x 2 window means round each peak, as shares of the map; K peak masses)."""
    k, h, w = maps.shape
    p = F.softmax(maps.flatten(1).float(), -1).view(k, h, w).cpu().numpy()
    r = max(2, round(w * WINDOW))
    out, mass = [], []
    for m in p:
        iy, ix = np.unravel_index(m.argmax(), m.shape)
        y0, x0 = max(0, iy - r), max(0, ix - r)
        win = m[y0:iy + r + 1, x0:ix + r + 1]
        yy, xx = np.mgrid[y0:y0 + win.shape[0], x0:x0 + win.shape[1]]
        out.append([float(((xx + 0.5) * win).sum() / win.sum() / w), float(((yy + 0.5) * win).sum() / win.sum() / h)])
        mass.append(float(win.sum()))
    return np.array(out), mass


class Reader:
    def __init__(self, run, device):
        self.run, self.device = run, device
        self.net = load_run(PART / "training" / "runs" / run).to(device).eval()
        self.taps = {}
        self.net.pixels.register_forward_hook(lambda m, i, o: self.taps.__setitem__("pixels", o))

    @torch.no_grad()
    def read(self, photo):
        size = self.net.input
        sq, (ox, oy, nw, nh) = letterboxed(photo, size)
        x = torch.from_numpy(np.asarray(sq, np.float32) / 255).permute(2, 0, 1)[None].to(self.device)
        with torch.autocast(self.device.split(":")[0], dtype=torch.float16, enabled=self.device.startswith("cuda")):
            out = self.net(x)
        peak, mass = peak_corners(self.taps["pixels"][0, 1:])
        mask = (out["mask"][0, 0].float() > 0).cpu().numpy()
        soft = out["corners"][0].float().cpu().numpy()
        back = lambda cx, cy: [round((float(cx) * size - ox) / nw, 4), round((float(cy) * size - oy) / nh, 4)]
        names = {k: torch.softmax(v[0].float(), -1).cpu() for k, v in out["names"].items()}
        top = {k: [[VOCAB[k][int(i)], round(float(p[i]), 4)] for i in p.argsort(descending=True)[:3]] for k, p in names.items()}
        return {"picked": {k: t[0][0] for k, t in top.items()}, "sure": {k: round(t[0][1], 3) for k, t in top.items()}, "top": top,
                "colours": {k: hexof(c) for k, c in zip(COLOURS, out["colours"][0].float().cpu())},
                "corners": [back(*c) for c in out["corners"][0].float().cpu()], "cornersPeak": [back(*c) for c in peak],
                "peakMass": [round(m, 3) for m in mass], "quadMaskIoU": {"soft": quad_iou(soft, mask), "peak": quad_iou(peak, mask)}}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--photos", required=True, help="a folder of photos (searched below too)")
    ap.add_argument("--readers", nargs="+", default=["t1-large-dinov3", "r6-m11"])
    ap.add_argument("--out", required=True)
    ap.add_argument("--device", default="cuda" if torch.cuda.is_available() else "mps" if torch.backends.mps.is_available() else "cpu")
    ap.add_argument("--limit", type=int, default=0)
    a = ap.parse_args()
    out = Path(a.out)
    done = {json.loads(line)["id"] for line in out.open()} if out.exists() else set()
    photos = sorted(p for p in Path(a.photos).rglob("*") if p.suffix.lower() in PHOTOS and p.stem not in done)
    photos = photos[:a.limit] if a.limit else photos
    readers = [Reader(r, a.device) for r in a.readers]
    print(f"{len(photos)} photos to read ({len(done)} already), readers {a.readers} on {a.device}", flush=True)
    started = time.time()
    with out.open("a") as f:
        for n, path in enumerate(photos, 1):
            try:
                photo = Image.open(path).convert("RGB")
            except OSError as err:                           # a photo that does not open is said, not read
                f.write(json.dumps({"id": path.stem, "failed": str(err)[:200]}) + "\n")
                continue
            row = {"id": path.stem, "file": path.name, "size": list(photo.size), "readers": {r.run: r.read(photo) for r in readers}}
            f.write(json.dumps(row, ensure_ascii=False) + "\n")
            if n % 100 == 0:
                f.flush()
                print(f"{n} read, {(time.time() - started) / n:.2f} s each", flush=True)
    print(f"done: {len(photos)} read in {time.time() - started:.0f} s", flush=True)


if __name__ == "__main__":
    main()
