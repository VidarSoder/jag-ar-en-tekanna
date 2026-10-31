"""How far synthetic photos are from real ones: each folder of synthetic photos measured against the
gold photos, without training the reader.

1. Framing: how much of the photo the keyboard's mask takes (area, its box's width and height, as
   shares of the photo itself, bars left out) and how often it runs off the photo's edge.
2. Look: brightness, contrast, saturation, warmth (red minus blue), sharpness (mean absolute
   Laplacian at 256 px) and fine noise (the Laplacian's median in flat parts), of the photo itself.
3. Domain gap, as the reader sees the photos (letterboxed into a square at 320 px): features from an
   ImageNet MobileNetV3-Large (never trained on our photos, so neutral between the looks), cut to 32
   principal components fitted on gold, then
   - the Fréchet distance between the gold and synthetic features (lower is closer), and
   - how well a logistic regression tells synthetic from gold (cross-validated ROC AUC: 1.0 always
     tells them apart, 0.5 cannot).
   Each is the mean over a few random draws of as many synthetic photos as there are gold photos.

Gold is only measured here, never trained on.

    mug-from-photo/training/.venv/bin/python keyboard-from-photo/training/synth/realism.py <folder> [<folder> ...] [--draws 3] [--out realism.json]
"""

import argparse
import json
import random
from pathlib import Path

import numpy as np
import torch
from PIL import Image, ImageFilter
from scipy import linalg
from torchvision.models import MobileNet_V3_Large_Weights, mobilenet_v3_large

HERE = Path(__file__).resolve().parent
GOLD = HERE.parents[1] / "eval" / "gold"
SIZE = 320


def content_box(row, w, h):
    """The photo inside a synthetic square (look v2 letterboxes it); the whole square otherwise."""
    aspect = (row or {}).get("camera", {}).get("aspect", 1) if (row or {}).get("look") == "v2" else w / h
    nw, nh = (w, round(w / aspect)) if aspect >= 1 else (round(h * aspect), h)
    ox, oy = (w - nw) // 2, (h - nh) // 2
    return ox, oy, ox + nw, oy + nh


def framing(mask):
    m = np.asarray(mask) > 127
    h, w = m.shape
    ys, xs = np.nonzero(m)
    if not len(xs):
        return None
    return {"area": m.mean(), "width": (xs.max() - xs.min() + 1) / w, "height": (ys.max() - ys.min() + 1) / h,
            "offEdge": float(xs.min() == 0 or ys.min() == 0 or xs.max() == w - 1 or ys.max() == h - 1)}


def look(photo):
    a = np.asarray(photo.resize((256, 256), Image.BILINEAR), np.float32) / 255
    lum = a @ np.array([0.2126, 0.7152, 0.0722], np.float32)
    mx, mn = a.max(-1), a.min(-1)
    lap = np.abs(4 * lum[1:-1, 1:-1] - lum[:-2, 1:-1] - lum[2:, 1:-1] - lum[1:-1, :-2] - lum[1:-1, 2:])
    coarse = np.asarray(Image.fromarray((lum * 255).astype(np.uint8)).filter(ImageFilter.BoxBlur(3)), np.float32) / 255
    flat = np.abs(np.gradient(coarse)[0][1:-1, 1:-1]) + np.abs(np.gradient(coarse)[1][1:-1, 1:-1]) < 0.01
    return {"brightness": lum.mean(), "contrast": lum.std(), "saturation": ((mx - mn) / (mx + 1e-3)).mean(),
            "warmth": (a[..., 0] - a[..., 2]).mean(), "sharpness": lap.mean(), "noise": float(np.median(lap[flat])) if flat.any() else 0.0}


def letterbox(im):
    w, h = im.size
    s = SIZE / max(w, h)
    out = Image.new("RGB", (SIZE, SIZE), (128, 128, 128))
    out.paste(im.resize((round(w * s), round(h * s)), Image.BILINEAR), ((SIZE - round(w * s)) // 2, (SIZE - round(h * s)) // 2))
    return out


class Features:
    def __init__(self):
        net = mobilenet_v3_large(weights=MobileNet_V3_Large_Weights.IMAGENET1K_V1).eval()
        self.body = net.features
        self.mean = torch.tensor([0.485, 0.456, 0.406]).view(1, 3, 1, 1)
        self.std = torch.tensor([0.229, 0.224, 0.225]).view(1, 3, 1, 1)

    @torch.no_grad()
    def __call__(self, squares):
        out = []
        for i in range(0, len(squares), 32):
            x = torch.stack([torch.from_numpy(np.asarray(s, np.float32) / 255).permute(2, 0, 1) for s in squares[i:i + 32]])
            out.append(self.body((x - self.mean) / self.std).mean((2, 3)).numpy())
        return np.concatenate(out)


def frechet(a, b):
    ma, mb = a.mean(0), b.mean(0)
    ca, cb = np.cov(a, rowvar=False), np.cov(b, rowvar=False)
    root = linalg.sqrtm(ca @ cb).real
    return float(((ma - mb) ** 2).sum() + np.trace(ca + cb - 2 * root))


def auc(scores, labels):
    order = np.argsort(scores)
    ranks = np.empty(len(scores))
    ranks[order] = np.arange(1, len(scores) + 1)
    pos = labels == 1
    return float((ranks[pos].sum() - pos.sum() * (pos.sum() + 1) / 2) / (pos.sum() * (~pos).sum()))


def separability(gold, synth, seed):
    """Cross-validated ROC AUC of a logistic regression telling synthetic (1) from gold (0)."""
    x = np.concatenate([gold, synth]).astype(np.float32)
    y = np.concatenate([np.zeros(len(gold)), np.ones(len(synth))])
    folds = np.random.default_rng(seed).permutation(len(x)) % 5
    scores = np.zeros(len(x))
    for k in range(5):
        tr, te = folds != k, folds == k
        mu, sd = x[tr].mean(0), x[tr].std(0) + 1e-6
        xt, xe = torch.from_numpy((x[tr] - mu) / sd), torch.from_numpy((x[te] - mu) / sd)
        w = torch.zeros(x.shape[1], requires_grad=True)
        b = torch.zeros(1, requires_grad=True)
        opt = torch.optim.LBFGS([w, b], max_iter=200)
        yt = torch.from_numpy(y[tr]).float()

        def closure():
            opt.zero_grad()
            loss = torch.nn.functional.binary_cross_entropy_with_logits(xt @ w + b, yt) + 1e-2 * (w ** 2).sum()
            loss.backward()
            return loss
        opt.step(closure)
        scores[te] = (xe @ w + b).detach().numpy()
    return auc(scores, y)


def summary(rows):
    rows = [r for r in rows if r]
    return {k: {"p25": round(float(np.percentile([r[k] for r in rows], 25)), 3), "median": round(float(np.median([r[k] for r in rows])), 3),
                "p75": round(float(np.percentile([r[k] for r in rows], 75)), 3)} if k != "offEdge" else round(float(np.mean([r[k] for r in rows])), 3)
            for k in rows[0]}


def gold_set():
    gold = json.loads((GOLD / "gold.json").read_text())
    for e in gold["keyboards"] + gold["wide"]:
        if (GOLD / "masks" / f"{e['id']}.png").exists():
            yield Image.open(GOLD / e["photo"]).convert("RGB"), Image.open(GOLD / "masks" / f"{e['id']}.png").convert("L")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("folders", nargs="+", type=Path)
    ap.add_argument("--draws", type=int, default=3)
    ap.add_argument("--out", type=Path)
    a = ap.parse_args()
    features = Features()
    gold_photos = list(gold_set())
    n = len(gold_photos)
    cache = HERE.parent / "data" / "realism-gold.npz"       # the gold's features, kept while gold.json is unchanged
    stamp = (GOLD / "gold.json").stat().st_mtime
    if cache.exists() and np.load(cache)["stamp"] == stamp:
        gold_feat = np.load(cache)["features"]
    else:
        gold_feat = features([letterbox(p) for p, _ in gold_photos])
        cache.parent.mkdir(exist_ok=True)
        np.savez(cache, features=gold_feat, stamp=stamp)
    mu = gold_feat.mean(0)
    _, _, vt = np.linalg.svd(gold_feat - mu, full_matrices=False)
    project = lambda f: (f - mu) @ vt[:32].T            # noqa: E731 - the gold's 32 main directions
    report = {"gold": {"photos": n, "framing": summary([framing(m) for _, m in gold_photos]), "look": summary([look(p) for p, _ in gold_photos])}}
    print("gold", json.dumps(report["gold"]))
    for folder in a.folders:
        rows = {json.loads(line)["id"]: json.loads(line) for line in (folder / "scenes.jsonl").read_text().splitlines() if line.strip()}
        ids = sorted(i for i in rows if (folder / "photos" / f"{i}.jpg").exists())
        fr, lk, fd, au = [], [], [], []
        for d in range(a.draws):
            pick = random.Random(d).sample(ids, min(n, len(ids)))
            squares = []
            for i in pick:
                photo = Image.open(folder / "photos" / f"{i}.jpg").convert("RGB")
                box = content_box(rows[i], *photo.size)
                squares.append(photo.resize((SIZE, SIZE), Image.BILINEAR))
                if d == 0:
                    fr.append(framing(Image.open(folder / "masks" / f"{i}.png").convert("L").crop(box)))
                    lk.append(look(photo.crop(box)))
            f = features(squares)
            fd.append(frechet(project(gold_feat), project(f)))
            au.append(separability(project(gold_feat), project(f), d))
        report[str(folder)] = {"photos": len(ids), "frechet": round(float(np.mean(fd)), 2), "auc": round(float(np.mean(au)), 3),
                               "draws": {"frechet": [round(v, 2) for v in fd], "auc": [round(v, 3) for v in au]},
                               "framing": summary(fr), "look": summary(lk)}
        print(folder, json.dumps(report[str(folder)]))
    if a.out:
        a.out.write_text(json.dumps(report, indent=1) + "\n")


if __name__ == "__main__":
    main()
