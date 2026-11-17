"""Exact board masks without a reviewer on every photo: SAM 3 makes the mask the way the careful labeller starts one
(mask-fix.py: "keyboard" on a crop round the board, cables and hands taken away, holes filled), and two independent
mask models (BiRefNet-lite, real-photos/masks/, and BEN2, real-photos/masks-ben2/) say whether it can be trusted: their
outlines are measured against SAM's along the whole edge (pixel distances, both ways). Where all three agree within a
rule that `calibrate` has proved on the photos the labeller fixed by eye, the mask is taken as exact; elsewhere the
labeller looks.

    PY=~/julhus-run/mlx-venv/bin/python; A=keyboard-from-photo/training/real/labelling/mask-auto.py
    HF_HOME=~/julhus-run/hf $PY $A run --ids fixed [--part 1/2]     # the photos with a mask fixed by eye
    HF_HOME=~/julhus-run/hf $PY $A run --ids train                   # real/train's photos (or a file of ids)
    $PY $A calibrate                                                  # auto against the eye: which agreement is exact
    ... run|calibrate --recipe 2                     # recipe 2: SAM again on tiles along the edge (masks-auto-r2/)
    HF_HOME=~/julhus-run/hf $PY $A sheet <id>       # the auto mask's sheets to judge (made now if the run has not)
    $PY $A accept <id> --note "..."                  # judged exact edge by edge: it becomes masks-fixed/<id>.png
    $PY $A accept <id> --cut-poly x y x y x y ...    # ... with a small edit the eye found (also --add-poly; shares)
    $PY $A accept <id> --cut-backdrop x0 y0 x1 y1    # ... the backdrop seen through gaps between caps cut away in a box
    $PY $A accept <id> --cut-backdrop ... --backdrop-chroma  # ... only pixels with the backdrop's tint (a blue cloth beside black caps)

The first calibration (2026-11-07, 241 photos fixed by eye): the auto mask was exact (99 % of its edge within 2 px of
the eye's) on 87 %; agreement with BiRefNet and BEN2 proved exactness for only 15-25 % of photos (those models are 4-5
px off at the edge themselves, and once all three made the same 190 px mistake). So every auto mask is still judged by
eye, edge by edge (`sheet`, then `accept` or mask-fix.py), but the eye starts from a mask that is usually right.

Recipe 2 (SAM again on tiles along the edge) was tried on 2026-11-08 against the 297 masks made by hand: exact on 68 %
(recipe 1: 87 %), closer to the eye's mask on 16 photos, further on 210, and on the 42 with hand work 16 exact against
14. Its outline moves by 1-2 px from recipe 1's, below what masks made from SAM's own whole-crop masks can judge, and it
costs about five times the time, so recipe 1 stays the labeller's start.

Writes, on the review desk (training/data/real-review/, git-ignored, private):
- masks-auto/<id>.png   SAM's mask at the photo's size (0 / 255)
- auto.jsonl            one line a photo: SAM's score, pieces, and the agreement with BiRefNet and BEN2 (IoU; edge
                        distance p50/p95/p99/max in px and as a share of the board's diagonal); a later line wins
- calibrate prints the auto masks against the fixed ones and, for candidate rules, how many photos each would take
  and how many of those are exact (p99 edge distance to the eye's mask within EXACT_PX)
"""

import argparse
import importlib.util
import json
import os
import sys
import time
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw
from scipy import ndimage

HERE = Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location("mask_fix", HERE / "mask-fix.py")
mf = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mf)

DESK = mf.DESK
REAL = Path(os.environ.get("KB_REAL_SSD", Path.home() / "seetangent/real-photos"))   # on the Pro (the SSD went to the Studio on 2026-11-17)
TAKE, MINUS = "keyboard", ("cable", "hand")
EXACT_PX = 2.0          # an auto mask is exact when 99 % of its edge lies within this of the eye's (and back)
RECIPE = 1              # bump when the way the auto mask is made changes; calibrate reads only this recipe's lines


def binary(path, size=None):
    m = Image.open(path).convert("L")
    if size and m.size != size:
        m = m.resize(size, Image.NEAREST)
    return np.asarray(m) > 127


def lite_mask(pid, size):
    """BiRefNet-lite's mask at the photo's size: real-photos/masks/ when it has the photo, else the 512 px one on the
    desk (train/masks/, letterboxed), which is where review-only photos (merge-real-folder.py) bring theirs."""
    full = REAL / "masks" / f"{pid}.png"
    return binary(full, size) if full.exists() else mf.trained_mask(DESK, pid, size)


def edge(m):
    return m & ~ndimage.binary_erosion(m, border_value=0)


def agreement(a, b):
    """IoU and the edge distances between two masks, both ways (px, and as a share of a's box diagonal)."""
    inter, union = (a & b).sum(), (a | b).sum()
    ea, eb = edge(a), edge(b)
    if not ea.any() or not eb.any():
        return {"iou": round(float(inter / union), 4) if union else 0.0, "p50": None, "p95": None, "p99": None, "max": None}
    da = ndimage.distance_transform_edt(~eb)[ea]
    db = ndimage.distance_transform_edt(~ea)[eb]
    d = np.concatenate([da, db])
    ys, xs = np.nonzero(a)
    diag = float(np.hypot(xs.max() - xs.min() + 1, ys.max() - ys.min() + 1))
    q = {k: float(np.percentile(d, p)) for k, p in (("p50", 50), ("p95", 95), ("p99", 99))}
    q["max"] = float(d.max())
    out = {"iou": round(float(inter / union), 4)}
    out.update({k: round(v, 2) for k, v in q.items()})
    out["p99Share"] = round(q["p99"] / diag, 5)
    return out


def auto_mask(pid, photo, ref):
    """SAM 3's board mask: the 'keyboard' masks that lie mostly on the reference mask, cables and hands taken away,
    holes filled, pieces under a tenth of the biggest dropped (a split board's halves stay)."""
    crop = mf.default_crop(ref, photo.size)
    found = mf.sam(DESK, pid, photo, crop, (TAKE,) + MINUS)
    kb = [(s, m) for s, m in found.get(TAKE) or [] if m.any() and (m & ref).sum() > 0.5 * m.sum()]
    if not kb:
        return None, {"why": "SAM found no keyboard on the reference mask"}
    m = np.logical_or.reduce([x for _, x in kb])
    for p in MINUS:
        for _, x in found.get(p) or []:
            m &= ~x
    m = ndimage.binary_fill_holes(m)
    lab, n = ndimage.label(m)
    if n > 1:
        sizes = ndimage.sum(m, lab, range(1, n + 1))
        m = np.isin(lab, 1 + np.nonzero(sizes >= 0.1 * sizes.max())[0])
        n = int((sizes >= 0.1 * sizes.max()).sum())
    info = {"score": round(max(s for s, _ in kb), 3), "kbMasks": len(kb), "pieces": int(n),
            "minus": {p: len(found.get(p) or []) for p in MINUS}, "area": round(float(m.mean()), 5)}
    return m, info


TILE = 420             # recipe 2: a tile's side on the photo in px before its overlap (SAM sees it at 1008, masks at 288)


def auto_mask_tiles(pid, photo, ref):
    """Recipe 2: recipe 1's mask, then SAM again on overlapping tiles along the board's edge, so each mask pixel covers
    about 1.5 px of the photo instead of 3-4; inside each tile (a margin of its overlap kept) the tile's mask replaces
    the whole one, when it agrees with it there (IoU 0.9 or more: SAM saw the same board, not a part of something else)."""
    m1, info = auto_mask(pid, photo, ref)
    if m1 is None:
        return None, info
    W, H = photo.size
    ys, xs = np.nonzero(m1)
    bx0, by0, bx1, by1 = xs.min(), ys.min(), xs.max() + 1, ys.max() + 1
    nx, ny = max(1, -(-(bx1 - bx0) // TILE)), max(1, -(-(by1 - by0) // TILE))
    tw, th = (bx1 - bx0) / nx, (by1 - by0) / ny
    ov = 0.25
    e1 = edge(m1)
    m = m1.copy()
    used = skipped = 0
    for j in range(ny):
        for i in range(nx):
            x0, x1 = bx0 + i * tw - ov * tw, bx0 + (i + 1) * tw + ov * tw
            y0, y1 = by0 + j * th - ov * th, by0 + (j + 1) * th + ov * th
            x0, y0, x1, y1 = max(0, int(x0)), max(0, int(y0)), min(W, int(x1)), min(H, int(y1))
            if not e1[y0:y1, x0:x1].any():
                continue
            tile = (x0 / W, y0 / H, x1 / W, y1 / H)
            found = mf.sam(DESK, pid, photo, tile, (TAKE,) + MINUS)
            near = ndimage.binary_dilation(m1, iterations=8)
            kb = [x for _, x in found.get(TAKE) or [] if x.any() and (x & near).sum() > 0.5 * x.sum()]
            if not kb:
                skipped += 1
                continue
            t = np.logical_or.reduce(kb)
            for p in MINUS:
                for _, x in found.get(p) or []:
                    t &= ~x
            mx_, my_ = round((x1 - x0) * ov / (1 + 2 * ov)), round((y1 - y0) * ov / (1 + 2 * ov))
            ix0, iy0 = x0 + (mx_ if x0 > 0 else 0), y0 + (my_ if y0 > 0 else 0)
            ix1, iy1 = x1 - (mx_ if x1 < W else 0), y1 - (my_ if y1 < H else 0)
            a, b = t[iy0:iy1, ix0:ix1], m1[iy0:iy1, ix0:ix1]
            union = (a | b).sum()
            if union and (a & b).sum() / union < 0.9:
                skipped += 1
                continue
            m[iy0:iy1, ix0:ix1] = a
            used += 1
    m = ndimage.binary_fill_holes(m)
    lab, n = ndimage.label(m)
    if n > 1:
        sizes = ndimage.sum(m, lab, range(1, n + 1))
        m = np.isin(lab, 1 + np.nonzero(sizes >= 0.1 * sizes.max())[0])
    info = dict(info, tiles=used, tilesSkipped=skipped, area=round(float(m.mean()), 5))
    return m, info


RECIPES = {1: (auto_mask, "masks-auto"), 2: (auto_mask_tiles, "masks-auto-r2")}


def reviews():
    last = {}
    for line in open(DESK / "reviews.jsonl"):
        r = json.loads(line)
        last[r["id"]] = r
    return last


def ids_for(which):
    if which == "fixed":
        return sorted(i for i, r in reviews().items() if (r.get("mask") or {}).get("verdict") == "fixed"
                      and (DESK / "masks-fixed" / f"{i}.png").exists())
    if which == "train":
        return sorted(p.stem for p in (REAL / "train" / "masks").glob("*.png"))
    return [l.strip() for l in open(which) if l.strip()]


def run(a):
    ids = ids_for(a.ids)
    i, n = (int(x) for x in a.part.split("/"))
    ids = ids[i - 1::n]
    make, folder = RECIPES[a.recipe]
    out = DESK / folder
    out.mkdir(parents=True, exist_ok=True)
    log = DESK / "auto.jsonl"
    done = set()
    if log.exists():
        for line in open(log):
            r = json.loads(line)
            if r.get("recipe") == a.recipe:
                done.add(r["id"])
    todo = [x for x in ids if x not in done]
    print(f"{len(ids)} photos, {len(todo)} to do", flush=True)
    t0 = time.time()
    for k, pid in enumerate(todo):
        src = REAL / "photos" / f"{pid}.jpg"
        if not src.exists():
            src = DESK / "originals" / f"{pid}.jpg"
        if not src.exists() or not (REAL / "masks" / f"{pid}.png").exists():
            continue
        photo = Image.open(src).convert("RGB")
        ref = binary(REAL / "masks" / f"{pid}.png", photo.size)
        rec = {"id": pid, "recipe": a.recipe, "size": list(photo.size)}
        m, info = make(pid, photo, ref)
        rec.update(info)
        if m is not None:
            Image.fromarray(m.astype(np.uint8) * 255).save(out / f"{pid}.png")
            rec["birefnet"] = agreement(m, ref)
            ben = REAL / "masks-ben2" / f"{pid}.png"
            rec["ben2"] = agreement(m, binary(ben, photo.size)) if ben.exists() else None
        with open(log, "a") as f:
            f.write(json.dumps(rec) + "\n")
        if k % 10 == 9:
            el = time.time() - t0
            print(f"{k + 1}/{len(todo)}  {el / (k + 1):.1f} s a photo", flush=True)


def calibrate(a):
    rev = reviews()
    auto = {}
    folder = RECIPES[a.recipe][1]
    for line in open(DESK / "auto.jsonl"):
        r = json.loads(line)
        if r.get("recipe") == a.recipe:
            auto[r["id"]] = r
    rows = []
    for pid, r in auto.items():
        if (rev.get(pid, {}).get("mask") or {}).get("verdict") != "fixed" or "birefnet" not in r:
            continue
        eye = DESK / "masks-fixed" / f"{pid}.png"
        if not eye.exists():
            continue
        m = binary(DESK / folder / f"{pid}.png")
        g = agreement(m, binary(eye, m.shape[::-1]))
        recipe = json.loads((DESK / "masks-fixed" / f"{pid}.json").read_text()) if (DESK / "masks-fixed" / f"{pid}.json").exists() else {}
        handwork = any(recipe.get(k) for k in ("detail", "add", "addSam", "addPoly", "cut", "cutPoly"))
        rows.append((pid, r, g, handwork))
    if not rows:
        sys.exit("no auto masks of photos fixed by eye yet: run --ids fixed first")
    exact = [g["p99"] is not None and g["p99"] <= EXACT_PX for _, _, g, _ in rows]
    print(f"{len(rows)} photos fixed by eye have an auto mask; exact (p99 edge distance <= {EXACT_PX} px): "
          f"{sum(exact)} ({100 * sum(exact) / len(rows):.0f} %); the eye's masks with hand work: {sum(h for *_, h in rows)}")
    print("\nnot exact: id, p99/max to the eye's mask px, IoU; BiRefNet p99, BEN2 p99")
    for (pid, r, g, h), e in zip(rows, exact):
        if not e:
            b2 = (r.get("ben2") or {}).get("p99")
            print(f"  {pid:45s} {g['p99']}/{g['max']}  {g['iou']}   {r['birefnet']['p99']}  {b2}  {'hand work' if h else ''}")
    print("\nrules: both BiRefNet and BEN2 within p99 <= X px (and SAM's score >= S): photos taken, exact among them")
    for need_ben in (True, False):
        for x in (1.5, 2, 3, 4, 6):
            for s in (0.0, 0.8, 0.9):
                take = []
                for (pid, r, g, h), e in zip(rows, exact):
                    b = r["birefnet"]["p99"]
                    b2 = (r.get("ben2") or {}).get("p99")
                    ok = b is not None and b <= x and r["score"] >= s and r.get("pieces", 1) == 1
                    if need_ben:
                        ok = ok and b2 is not None and b2 <= x
                    if ok:
                        take.append(e)
                if take:
                    print(f"  {'both' if need_ben else 'BiRefNet only':14s} X {x:>4} S {s:.1f}: take {len(take):4d} of {len(rows)} "
                          f"({100 * len(take) / len(rows):3.0f} %), exact {sum(take)} ({100 * sum(take) / len(take):.1f} %)")


def photo_of(pid):
    for p in (DESK / "originals" / f"{pid}.jpg", REAL / "photos" / f"{pid}.jpg"):
        if p.exists():
            return Image.open(p).convert("RGB")
    sys.exit(f"{pid}: no photo in originals/ or {REAL / 'photos'}")


def auto_record(pid):
    """This recipe's auto mask and its line in auto.jsonl, made now when the run has not reached the photo yet."""
    rec = None
    if (DESK / "auto.jsonl").exists():
        for line in open(DESK / "auto.jsonl"):
            r = json.loads(line)
            if r["id"] == pid and r.get("recipe") == RECIPE:
                rec = r
    path = DESK / "masks-auto" / f"{pid}.png"
    if rec and path.exists():
        return binary(path), rec
    photo = photo_of(pid)
    ref = lite_mask(pid, photo.size)
    m, info = auto_mask(pid, photo, ref)
    rec = {"id": pid, "recipe": RECIPE, "size": list(photo.size), **info}
    if m is not None:
        path.parent.mkdir(parents=True, exist_ok=True)
        Image.fromarray(m.astype(np.uint8) * 255).save(path)
        rec["birefnet"] = agreement(m, ref)
        ben = REAL / "masks-ben2" / f"{pid}.png"
        rec["ben2"] = agreement(m, binary(ben, photo.size)) if ben.exists() else None
    with open(DESK / "auto.jsonl", "a") as f:
        f.write(json.dumps(rec) + "\n")
    return m, rec


def sheet(a):
    """The auto mask to judge: its outline on the photo (and the change against the trained mask), the zooms along
    the whole edge, and what the other models say."""
    photo = photo_of(a.id)
    m, rec = auto_record(a.id)
    if m is None:
        print(f"{a.id}: no auto mask ({rec.get('why')}): make one with mask-fix.py")
        return
    try:
        old = mf.trained_mask(DESK, a.id, photo.size)
    except FileNotFoundError:
        old = lite_mask(a.id, photo.size)
    sheets = DESK / "sheets" / a.id
    sheets.mkdir(parents=True, exist_ok=True)
    mf.fixed_sheet(photo, m, old, sheets / "mask-auto.jpg")
    n = mf.edges_sheet(photo, m, sheets / "mask-auto-edges.jpg", "auto mask")
    worst = max((r or {}).get("p99") or 0 for r in (rec.get("birefnet"), rec.get("ben2")))
    print(f"{a.id}: SAM score {rec['score']}, {rec['pieces']} piece(s), cables taken away {rec['minus']['cable']}, hands {rec['minus']['hand']}")
    for name in ("birefnet", "ben2"):
        r = rec.get(name)
        print(f"  {name}: " + (f"IoU {r['iou']}, edge distance p95 {r['p95']} px, p99 {r['p99']} px, max {r['max']} px" if r else "none"))
    if worst > 15:
        print(f"  the models disagree by {worst:.0f} px somewhere: find where (a cable, a hand, a missing part) before anything else")
    print(sheets / "mask-auto.jpg")
    print(sheets / "mask-auto-edges-*.jpg", n, "zooms")


def cut_backdrop(id, m, box, tol, chroma=False):
    """Inside a box (shares), the mask's pixels the colour of the backdrop (the median of the box's pixels outside the
    mask, within tol in RGB) that reach the outside through such pixels: the backdrop seen through a gap between caps
    that the auto mask bridged. Pixels of that colour enclosed by the board (a cap of the backdrop's colour) stay.
    With chroma, a pixel must also share the backdrop's tint (its colour less its grey, within half the backdrop's own
    tint): a coloured cloth in light and shade is cut while grey or black caps lit to a like brightness stay."""
    H, W = m.shape
    im = np.asarray(Image.open(DESK / "originals" / f"{id}.jpg").convert("RGB")).astype(np.float32)
    x0, y0, x1, y1 = int(box[0] * W), int(box[1] * H), int(np.ceil(box[2] * W)), int(np.ceil(box[3] * H))
    inbox = np.zeros_like(m)
    inbox[y0:y1, x0:x1] = True
    bg = np.median(im[inbox & ~m], axis=0)
    near = np.linalg.norm(im - bg, axis=2) < tol
    if chroma:
        tint = bg - bg.mean()
        near &= np.linalg.norm((im - im.mean(axis=2, keepdims=True)) - tint, axis=2) < np.linalg.norm(tint) / 2
    reach = ndimage.binary_propagation(inbox & ~m, mask=inbox & (~m | near))
    cut = reach & m
    out = m & ~cut
    # the backdrop's own texture leaves specks a little off its colour inside the cut gaps: pieces the cut left lying
    # wholly inside the box, under a thousandth of the mask, are backdrop too
    lab, n = ndimage.label(out)
    sizes = ndimage.sum(out, lab, range(1, n + 1))
    outside = set(np.unique(lab[~inbox & out]).tolist())
    specks = [i + 1 for i, s in enumerate(sizes) if i + 1 not in outside and s < out.sum() / 1000]
    if specks:
        out &= ~np.isin(lab, specks)
    print(f"  backdrop {bg.round().astype(int).tolist()} in {box}: {int(cut.sum())} px cut, {len(specks)} specks left by it taken out")
    return out


def set_dark(id, m, box):
    """Inside a box (shares) drawn tight round a dark part of the board against a light backdrop (a laptop keyboard's
    mounting tab on a white sweep), the mask is set by brightness: pixels darker than Otsu's threshold of the box are in,
    lighter ones out, so the part is in to its own edge and the backdrop seen through its holes stays out."""
    H, W = m.shape
    grey = np.asarray(Image.open(DESK / "originals" / f"{id}.jpg").convert("L").resize((W, H)), np.float32)
    x0, y0, x1, y1 = int(box[0] * W), int(box[1] * H), int(np.ceil(box[2] * W)), int(np.ceil(box[3] * H))
    g = grey[y0:y1, x0:x1]
    hist = np.bincount(g.astype(np.uint8).ravel(), minlength=256).astype(np.float64)
    levels = np.arange(256)
    best, t = -1.0, 128
    for k in range(1, 256):                         # Otsu: the threshold that best splits the box's two brightnesses
        w0, w1 = hist[:k].sum(), hist[k:].sum()
        if w0 == 0 or w1 == 0:
            continue
        between = w0 * w1 * ((hist[:k] @ levels[:k]) / w0 - (hist[k:] @ levels[k:]) / w1) ** 2
        if between > best:
            best, t = between, k
    m = m.copy()
    before = m[y0:y1, x0:x1].copy()
    part = g < t
    holes, n = ndimage.label(ndimage.binary_fill_holes(part) & ~part)
    sizes = ndimage.sum(np.ones_like(holes), holes, range(1, n + 1))
    for k, s in enumerate(sizes, 1):                # a glint on the metal is not a hole: only enclosed light areas of 20 px or more stay out
        if s < 20:
            part[holes == k] = True
    m[y0:y1, x0:x1] = part
    print(f"  set by brightness in {box} (threshold {t}): {int((m[y0:y1, x0:x1] & ~before).sum())} px in, "
          f"{int((before & ~m[y0:y1, x0:x1]).sum())} px out")
    return m


def accept(a):
    """The auto mask, judged exact edge by edge, becomes the photo's fixed mask (masks-fixed/), with where it came from."""
    m, rec = auto_record(a.id)
    if m is None:
        sys.exit(f"{a.id}: no auto mask")
    H, W = m.shape
    for x, y in a.drop_piece:                       # a second device the auto mask kept as a separate piece (a macropad beside the board)
        pieces, _ = ndimage.label(m)
        k = pieces[min(int(y * H), H - 1), min(int(x * W), W - 1)]
        if k == 0:
            sys.exit(f"--drop-piece {x} {y}: not on the mask")
        print(f"  dropped the piece at {x} {y}: {int((pieces == k).sum())} px")
        m = m & (pieces != k)
    def poly_mask(poly):
        if len(poly) < 6 or len(poly) % 2:          # a small edit the eye found on an otherwise exact auto mask (a spur, a tab)
            sys.exit("--add-poly / --cut-poly need three or more x y pairs (shares)")
        canvas = Image.new("L", (W, H), 0)
        ImageDraw.Draw(canvas).polygon([(poly[i] * W, poly[i + 1] * H) for i in range(0, len(poly), 2)], fill=255)
        return np.asarray(canvas) > 127
    for n, *box in a.grow:                          # a thin rim along a straight edge the auto mask stops short of (a clear plate)
        x0, y0, x1, y1 = int(box[0] * W), int(box[1] * H), int(box[2] * W), int(box[3] * H)
        grown = ndimage.binary_dilation(m, iterations=int(n))
        m[y0:y1, x0:x1] = grown[y0:y1, x0:x1]
    for poly in a.add_poly:
        m = m | poly_mask(poly)
    if a.add_poly:                                  # many small added polygons (a measured edge) can leave pinholes between them
        m = ndimage.binary_fill_holes(m)
    for poly in a.cut_poly:                         # cut after the fill, so a hole cut inside the board (a tab's screw hole) stays
        m = m & ~poly_mask(poly)
    for box in a.cut_backdrop:                      # backdrop seen through gaps (between caps) that the auto mask kept
        m = cut_backdrop(a.id, m, box, a.backdrop_tol, a.backdrop_chroma)
    for box in a.set_dark:                          # a dark part with holes against a light backdrop, set by brightness
        m = set_dark(a.id, m, box)
    out = DESK / "masks-fixed"
    out.mkdir(parents=True, exist_ok=True)
    Image.fromarray(m.astype(np.uint8) * 255).save(out / f"{a.id}.png")
    recipe = {"id": a.id, "at": time.strftime("%Y-%m-%dT%H:%M:%S%z"), "from": "mask-auto.py", "recipe": RECIPE,
              "model": mf.MODEL, "take": [TAKE], "minus": list(MINUS), "auto": rec, "note": a.note,
              "addPoly": a.add_poly, "cutPoly": a.cut_poly, "cutBackdrop": a.cut_backdrop, "backdropTol": a.backdrop_tol, "backdropChroma": a.backdrop_chroma, "setDark": a.set_dark, "grow": a.grow,
              "dropPiece": a.drop_piece}
    (out / f"{a.id}.json").write_text(json.dumps(recipe, indent=1) + "\n")
    print(out / f"{a.id}.png", f"area {m.mean():.4f}")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("run")
    r.add_argument("--ids", default="fixed", help="fixed, train, or a file of ids")
    r.add_argument("--part", default="1/1")
    r.add_argument("--recipe", type=int, default=RECIPE, choices=sorted(RECIPES))
    k = sub.add_parser("calibrate")
    k.add_argument("--recipe", type=int, default=RECIPE, choices=sorted(RECIPES))
    s = sub.add_parser("sheet")
    s.add_argument("id")
    c = sub.add_parser("accept")
    c.add_argument("id")
    c.add_argument("--note", default="", help="what was checked (e.g. '19 edge zooms: on the case edge')")
    c.add_argument("--add-poly", type=float, nargs="+", action="append", default=[],
                   help="a polygon x y x y ... (shares) put into the accepted mask: a thin part the auto mask left out")
    c.add_argument("--cut-poly", type=float, nargs="+", action="append", default=[],
                   help="a polygon x y x y ... (shares) taken out of the accepted mask: a spur or a sliver the auto mask kept")
    c.add_argument("--cut-backdrop", type=float, nargs=4, action="append", default=[], metavar=("X0", "Y0", "X1", "Y1"),
                   help="a box (shares) where the backdrop's colour seen through gaps the auto mask bridged is cut away")
    c.add_argument("--backdrop-tol", type=float, default=45.0, help="RGB distance to the backdrop's median for --cut-backdrop")
    c.add_argument("--backdrop-chroma", action="store_true",
                   help="--cut-backdrop cuts only pixels with the backdrop's tint too (a coloured cloth beside grey or black caps)")
    c.add_argument("--set-dark", type=float, nargs=4, action="append", default=[], metavar=("X0", "Y0", "X1", "Y1"),
                   help="a box (shares) tight round a dark part against a light backdrop (a mounting tab with holes) where "
                        "the mask is set by brightness: darker than Otsu's threshold in, lighter out")
    c.add_argument("--grow", type=float, nargs=5, action="append", default=[], metavar=("N", "X0", "Y0", "X1", "Y1"),
                   help="the mask grown N px inside a box (shares): a thin rim the auto mask stops a few px short of all along "
                        "an edge, such as a clear acrylic plate under the case (measure N on a look before using it)")
    c.add_argument("--drop-piece", type=float, nargs=2, action="append", default=[], metavar=("X", "Y"),
                   help="a point (shares) on a separate piece of the auto mask that is not the board (a macropad, a second "
                        "device beside it): that whole piece is taken out first")
    a = ap.parse_args()
    {"run": run, "calibrate": calibrate, "sheet": sheet, "accept": accept}[a.cmd](a)


if __name__ == "__main__":
    main()
