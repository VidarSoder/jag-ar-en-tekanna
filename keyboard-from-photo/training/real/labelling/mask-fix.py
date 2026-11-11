"""A real photo's board mask made exact: SAM 3 (mlx-community/sam3-8bit through mlx_vlm, local and offline; SAM License)
prompted on the photo at full size, its masks combined and cut until the outline is the keyboard (case and keys) and
nothing else, then checked by eye on an overlay and on zooms along the whole edge. The careful labeller's tool
(pro-labeller.md); a mask is only called fixed after the edge sheet has been looked at tile by tile.

Works on the review desk (training/data/real-review/, git-ignored, private): reads originals/<id>.jpg and the trained
mask (train/masks/<id>.png, letterboxed to 512), writes

- masks-fixed/<id>.png    the corrected mask at the original photo's size (0 / 255)
- masks-fixed/<id>.json   how it was made (crop, prompts, the masks taken and cut, edits), so it can be made again
- sheets/<id>/mask-candidates.jpg   every mask SAM found for the prompts, numbered (prompt:i, best score first)
- sheets/<id>/mask-fixed.jpg        the new outline (green) on the photo, and what changed against the trained
                                    mask (added green, removed red)
- sheets/<id>/mask-edges-<page>.jpg zooms at full size along the whole new outline, numbered clockwise from the top left,
                                    8 a page

    PY=~/julhus-run/mlx-venv/bin/python; M=keyboard-from-photo/training/real/labelling/mask-fix.py
    HF_HOME=~/julhus-run/hf $PY $M sam <id> [--prompts keyboard cable hand] [--crop x0 y0 x1 y1]
    HF_HOME=~/julhus-run/hf $PY $M make <id> [--take keyboard:0 ...] [--minus cable ...] [--cut x0 y0 x1 y1 ...]
                                       [--add x0 y0 x1 y1 ...] [--add-sam x0 y0 x1 y1 prompt ...] [--add-poly x y x y x y ...] [--cut-poly x y x y x y ...] [--box x0 y0 x1 y1]
                                       [--detail x0 y0 x1 y1 ...]
                                       [--hole-poly x y x y x y ...] [--white-backdrop level grow x0 y0 x1 y1 ...]
                                       [--no-fill] [--minus-last [--strand-level L]] [--largest N]
    $PY $M look <id> x0 y0 x1 y1 [--auto|--trained]  # one box, the outline 1 px over the photo, scaled up (left the photo
                                       # alone); the fixed mask, or mask-auto.py's, or the trained one
    $PY $M edges <id> [--trained]      # the edge sheet again (or the trained mask's, to judge it edge by edge)

Boxes and crops are shares of the photo (0-1). A mask reference is prompt (all of that prompt's masks) or prompt:i.
--cut and --add are boxes taken out of or put into the mask after SAM (for a sliver SAM will not part; say so in the
review); --add-poly is a polygon put into the mask, for a thin part along an edge (a clear bottom plate, a lip) that SAM
leaves out and a box cannot follow, --cut-poly one taken out (a slanted cast shadow), --hole-poly one taken out after
the holes are filled (an object lying on the board inside its outline, such as a pen in its tray), --white-backdrop
sets the outline by brightness inside a box where the backdrop is clipped white (vents and fins SAM cuts through; the
mask grown a few px, the sweep's pixels taken out; never where a shadow lies); --box gives SAM a box prompt round the case (the detector, with the text). SAM runs on a crop round the board
(default: the trained mask's box and 12 % round it), so its 288-px masks cover the board, not the whole photo; results
are cached per crop and prompt in cache/sam3/.
"""

import argparse
import datetime
import hashlib
import json
import os
import sys
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont
from scipy import ndimage

HERE = Path(__file__).resolve().parent
PART = HERE.parents[2]
DESK = PART / "training" / "data" / "real-review"
MODEL = "mlx-community/sam3-8bit"
RES = 1008
THRESHOLD = 0.3
EDGE_TILE = 300                                              # a zoom's side in original px (before scaling up)
EDGE_SHOW = 360                                              # its side on the sheet


def font(size):
    try:
        return ImageFont.load_default(size=size)
    except TypeError:
        return ImageFont.load_default()


def label(draw, xy, text, fill, size=16):
    f = font(size)
    box = draw.textbbox(xy, text, font=f)
    draw.rectangle([box[0] - 2, box[1] - 1, box[2] + 2, box[3] + 1], fill=(0, 0, 0))
    draw.text(xy, text, fill=fill, font=f)


def original(root, pid):
    return Image.open(root / "originals" / f"{pid}.jpg").convert("RGB")


def trained_mask(root, pid, size):
    """The trained mask (letterboxed to 512) put back on the original's frame (photo-review.py's mask_on)."""
    m = Image.open(root / "train" / "masks" / f"{pid}.png").convert("L")
    side = m.size[0]
    w, h = size
    s = side / max(w, h)
    nw, nh = round(w * s), round(h * s)
    ox, oy = (side - nw) // 2, (side - nh) // 2
    return np.asarray(m.crop((ox, oy, ox + nw, oy + nh)).resize(size, Image.BILINEAR)) > 127


def px_box(box, size):
    w, h = size
    x0, y0, x1, y1 = box
    return round(x0 * w), round(y0 * h), round(x1 * w), round(y1 * h)


def default_crop(mask, size, pad=0.12):
    ys, xs = np.nonzero(mask)
    w, h = size
    if not len(xs):
        return (0.0, 0.0, 1.0, 1.0)
    x0, x1, y0, y1 = xs.min(), xs.max() + 1, ys.min(), ys.max() + 1
    px, py = (x1 - x0) * pad, (y1 - y0) * pad
    return (max(0, x0 - px) / w, max(0, y0 - py) / h, min(w, x1 + px) / w, min(h, y1 + py) / h)


_predictor = None


def predictor():
    global _predictor
    if _predictor is None:
        os.environ.setdefault("HF_HOME", str(Path.home() / "julhus-run" / "hf"))
        os.environ.setdefault("HF_HUB_OFFLINE", "1")
        from mlx_vlm.models.sam3.generate import _load_predictor
        _predictor = _load_predictor(MODEL, THRESHOLD, RES)
    return _predictor


def sam(root, pid, photo, crop, prompts, box=None):
    """SAM 3's masks for each prompt on the crop, pasted back on the photo's frame: {prompt: [(score, mask)]}, best first.
    Cached per photo, crop, prompt and box."""
    from mlx_vlm.models.sam3.generate import predict_multi
    cx0, cy0, cx1, cy1 = px_box(crop, photo.size)
    part = photo.crop((cx0, cy0, cx1, cy1))
    out = {}
    for prompt in prompts:
        key = hashlib.sha1(json.dumps([pid, crop, prompt, box, MODEL, RES, THRESHOLD]).encode()).hexdigest()[:16]
        cache = root / "cache" / "sam3" / f"{pid}-{key}.npz"
        if cache.exists():
            z = np.load(cache)
            scores, masks = z["scores"], z["masks"].astype(bool)
        else:
            boxes = None
            if box is not None:                              # the box prompt, in the crop's px
                bx0, by0, bx1, by1 = px_box(box, photo.size)
                boxes = np.array([[bx0 - cx0, by0 - cy0, bx1 - cx0, by1 - cy0]], np.float32)
            r = predict_multi(predictor(), part, [prompt], boxes=boxes)
            order = np.argsort(-np.asarray(r.scores)) if len(r.scores) else []
            scores = np.asarray(r.scores, np.float32)[order] if len(r.scores) else np.zeros(0, np.float32)
            masks = np.zeros((len(scores), photo.size[1], photo.size[0]), bool)
            for n, i in enumerate(order):
                m = np.asarray(r.masks[i]).astype(bool)
                if m.shape != (cy1 - cy0, cx1 - cx0):
                    m = np.asarray(Image.fromarray(m.astype(np.uint8) * 255).resize((cx1 - cx0, cy1 - cy0), Image.BILINEAR)) > 127
                masks[n, cy0:cy1, cx0:cx1] = m
            cache.parent.mkdir(parents=True, exist_ok=True)
            np.savez_compressed(cache, scores=scores, masks=masks)
        out[prompt] = list(zip(scores.tolist(), masks))
    return out


def pick(found, ref):
    prompt, _, i = ref.partition(":")
    got = found.get(prompt) or []
    if i:
        if int(i) >= len(got):
            sys.exit(f"{ref}: SAM found {len(got)} masks for {prompt!r}")
        return got[int(i)][1]
    if not got:
        sys.exit(f"{ref}: SAM found nothing for {prompt!r}")
    return np.logical_or.reduce([m for _, m in got])


def outline(mask, width=3):
    width |= 1                                               # Pillow's rank filters take odd sizes only
    im = Image.fromarray(mask.astype(np.uint8) * 255)
    return np.asarray(im.filter(ImageFilter.MaxFilter(width))) != np.asarray(im.filter(ImageFilter.MinFilter(width)))


def candidates_sheet(photo, found, crop, out):
    colours = [(255, 60, 60), (60, 255, 60), (80, 160, 255), (255, 230, 0), (255, 0, 255), (0, 255, 255), (255, 140, 0)]
    cx0, cy0, cx1, cy1 = px_box(crop, photo.size)
    base = photo.crop((cx0, cy0, cx1, cy1))
    s = min(1.0, 1100 / base.size[0])
    tiles = []
    for prompt, got in found.items():
        for i, (score, m) in enumerate(got):
            a = np.asarray(base, np.float32)
            mm = m[cy0:cy1, cx0:cx1]
            a = a * (0.35 + 0.65 * mm[..., None])
            a[outline(mm, 5)] = colours[i % len(colours)]
            t = Image.fromarray(a.clip(0, 255).astype(np.uint8)).resize((round(base.size[0] * s), round(base.size[1] * s)))
            label(ImageDraw.Draw(t), (6, 6), f"{prompt}:{i}  score {score:.2f}  area {m.mean():.3f}", (255, 255, 255), 20)
            tiles.append(t)
    if not tiles:
        print("SAM found nothing")
        return
    w, h = tiles[0].size
    cols = 1 if len(tiles) < 3 else 2
    rows = -(-len(tiles) // cols)
    sheet = Image.new("RGB", (w * cols + 8 * (cols - 1), h * rows + 8 * (rows - 1)), (40, 40, 40))
    for n, t in enumerate(tiles):
        sheet.paste(t, ((n % cols) * (w + 8), (n // cols) * (h + 8)))
    sheet.save(out, quality=88)


def fixed_sheet(photo, new, old, out):
    """The new outline on the photo above, the change against the trained mask below."""
    s = min(1.0, 1100 / photo.size[0])
    size = (round(photo.size[0] * s), round(photo.size[1] * s))
    a = np.asarray(photo, np.float32)
    top = a * (0.4 + 0.6 * new[..., None])
    top[outline(new, max(3, round(3 / s)))] = (0, 255, 0)
    bottom = a * 0.55
    bottom[new & ~old] = (0, 255, 0)
    bottom[old & ~new] = (255, 40, 40)
    t, b = (Image.fromarray(x.clip(0, 255).astype(np.uint8)).resize(size, Image.LANCZOS) for x in (top, bottom))
    label(ImageDraw.Draw(t), (6, 6), f"fixed mask (area {new.mean():.3f})", (0, 255, 0), 18)
    label(ImageDraw.Draw(b), (6, 6), f"against the trained mask: added green {int((new & ~old).sum())} px, removed red {int((old & ~new).sum())} px",
          (255, 255, 255), 18)
    sheet = Image.new("RGB", (size[0], size[1] * 2 + 8), (40, 40, 40))
    sheet.paste(t, (0, 0))
    sheet.paste(b, (0, size[1] + 8))
    sheet.save(out, quality=88)


def edge_points(mask, tile):
    """Zoom centres such that every pixel of the outline lies well inside one zoom (a greedy cover, the outline taken
    in angle order round its centre), clockwise from the top left."""
    edge = mask & ~ndimage.binary_erosion(mask)
    ys, xs = np.nonzero(edge)
    if not len(xs):
        return []
    cy, cx = ys.mean(), xs.mean()
    order = np.argsort((np.arctan2(ys - cy, xs - cx) + np.pi * 0.75) % (2 * np.pi))
    reach = tile * 0.47                                      # covered: within this of a centre, both ways (a margin to the tile's side)
    pts = []
    for i in order:
        x, y = xs[i], ys[i]
        if not any(abs(x - px) <= reach and abs(y - py) <= reach for px, py in pts[-8:]) and \
                not any(abs(x - px) <= reach and abs(y - py) <= reach for px, py in pts):
            pts.append((int(x), int(y)))
    return pts


def edges_sheet(photo, mask, out, title):
    """Zooms along the whole outline at full size (each EDGE_TILE px of the photo, the outline 1 px green over it,
    the outside dimmed a little), numbered clockwise from the top left."""
    w, h = photo.size
    tile = min(EDGE_TILE, max(80, min(w, h) // 3))
    pts = edge_points(mask, tile)
    a = np.asarray(photo, np.float32)
    shown = a * (0.7 + 0.3 * mask[..., None])
    shown[mask & ~ndimage.binary_erosion(mask)] = (0, 255, 0)  # the mask's own edge pixels, 1 px
    shown = Image.fromarray(shown.clip(0, 255).astype(np.uint8))
    raw = photo
    tiles = []
    for n, (x, y) in enumerate(pts):
        box = (max(0, x - tile // 2), max(0, y - tile // 2))
        box = (min(box[0], max(0, w - tile)), min(box[1], max(0, h - tile)))
        box = box + (box[0] + tile, box[1] + tile)
        pair = Image.new("RGB", (EDGE_SHOW * 2 + 4, EDGE_SHOW), (40, 40, 40))
        pair.paste(raw.crop(box).resize((EDGE_SHOW, EDGE_SHOW), Image.LANCZOS), (0, 0))
        pair.paste(shown.crop(box).resize((EDGE_SHOW, EDGE_SHOW), Image.NEAREST), (EDGE_SHOW + 4, 0))
        label(ImageDraw.Draw(pair), (4, 4), f"{n + 1}  x {(box[0] + tile / 2) / w:.2f} y {(box[1] + tile / 2) / h:.2f}", (255, 255, 0), 16)
        tiles.append(pair)
    cols, per = 2, 8                                         # pages of 8 zooms: a page is seen near its full size
    tw, th = EDGE_SHOW * 2 + 4, EDGE_SHOW
    for old in out.parent.glob(f"{out.stem}-*.jpg"):
        old.unlink()
    pages = max(1, -(-len(tiles) // per))
    for page in range(pages):
        part = tiles[page * per:(page + 1) * per]
        rows = max(1, -(-len(part) // cols))
        sheet = Image.new("RGB", (tw * cols + 12, th * rows + 6 * rows + 30), (25, 25, 25))
        label(ImageDraw.Draw(sheet), (6, 6), f"{title}, page {page + 1} of {pages}: {len(tiles)} zooms along the outline ({tile} px each; "
              "left the photo, right the outline)", (255, 255, 255), 18)
        for n, t in enumerate(part):
            sheet.paste(t, ((n % cols) * (tw + 12), 30 + (n // cols) * (th + 6)))
        sheet.save(out.parent / f"{out.stem}-{page + 1}.jpg", quality=88)
    return len(tiles)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--desk", default=str(DESK))
    sub = ap.add_subparsers(dest="cmd", required=True)
    for name in ("sam", "make"):
        p = sub.add_parser(name)
        p.add_argument("id")
        p.add_argument("--crop", type=float, nargs=4)
        p.add_argument("--box", type=float, nargs=4, help="a box prompt round the case (shares)")
        if name == "sam":
            p.add_argument("--prompts", nargs="+", default=["keyboard", "cable"])
        else:
            p.add_argument("--take", nargs="+", default=["keyboard:0"])
            p.add_argument("--minus", nargs="*", default=[])
            p.add_argument("--cut", type=float, nargs=4, action="append", default=[])
            p.add_argument("--add", type=float, nargs=4, action="append", default=[])
            p.add_argument("--add-sam", nargs=5, action="append", default=[], metavar=("X0", "Y0", "X1", "Y1", "PROMPT"),
                           help="SAM run on this crop alone with this prompt, its masks put into the mask (a small part the main crop misses)")
            p.add_argument("--add-poly", type=float, nargs="+", action="append", default=[],
                           help="a polygon (x y pairs, shares) put into the mask: a thin part SAM leaves out that a box cannot follow")
            p.add_argument("--cut-poly", type=float, nargs="+", action="append", default=[],
                           help="a polygon x y x y ... (shares) taken out of the mask after SAM")
            p.add_argument("--detail", type=float, nargs=4, action="append", default=[],
                           help="SAM again on this tighter crop (more pixels on an edge); inside it its masks replace the main ones")
            p.add_argument("--hole-poly", type=float, nargs="+", action="append", default=[],
                           help="a polygon x y x y ... (shares) taken out after the holes are filled: an object lying on the board (a pen in its tray)")
            p.add_argument("--white-backdrop", type=float, nargs=6, action="append", default=[], metavar=("LEVEL", "GROW", "X0", "Y0", "X1", "Y1"),
                           help="inside this box the backdrop is clipped white: the mask is grown GROW px and every pixel whose darkest "
                                "channel is LEVEL or more taken out (the exact outline against a blown-out sweep; not where a shadow lies)")
            p.add_argument("--no-fill", action="store_true", help="keep holes (default: holes inside the board filled)")
            p.add_argument("--minus-last", action="store_true",
                           help="take the --minus masks away again at the very end, after the polygons and the fill: thin cables or "
                                "wires lying across the board, cut out along their strands even where a polygon adds the board under them")
            p.add_argument("--strand-level", type=float, default=None,
                           help="with --minus-last: cut only the pixels of the --minus masks darker than this grey (a dark wire "
                                "over light caps: SAM's mask of a thin wire is wider than the wire)")
            p.add_argument("--largest", type=int, default=0, help="keep only the N largest parts (0: all)")
            p.add_argument("--note", default="")
    k = sub.add_parser("look")
    k.add_argument("id")
    k.add_argument("box", type=float, nargs=4)
    k.add_argument("--trained", action="store_true")
    k.add_argument("--auto", action="store_true", help="mask-auto.py's mask (masks-auto/), to judge it before accept")
    e = sub.add_parser("edges")
    e.add_argument("id")
    e.add_argument("--trained", action="store_true")
    a = ap.parse_args()
    root = Path(a.desk)
    photo = original(root, a.id)
    old = trained_mask(root, a.id, photo.size)
    sheets = root / "sheets" / a.id
    sheets.mkdir(parents=True, exist_ok=True)
    if a.cmd == "edges":
        if a.trained:
            n = edges_sheet(photo, old, sheets / "mask-edges-trained.jpg", "trained mask")
            print(sheets / "mask-edges-trained-*.jpg", n, "zooms")
        else:
            new = np.asarray(Image.open(root / "masks-fixed" / f"{a.id}.png")) > 127
            n = edges_sheet(photo, new, sheets / "mask-edges.jpg", "fixed mask")
            print(sheets / "mask-edges-*.jpg", n, "zooms")
        return
    if a.cmd == "look":                                      # one box of the photo, the outline drawn 1 px, scaled up
        m = old if a.trained else np.asarray(Image.open(root / ("masks-auto" if a.auto else "masks-fixed") / f"{a.id}.png")) > 127
        x0, y0, x1, y1 = px_box(a.box, photo.size)
        part, mm = photo.crop((x0, y0, x1, y1)), m[y0:y1, x0:x1]
        up = max(1, min(6, 1100 // max(1, x1 - x0), 760 // max(1, y1 - y0)))
        big = part.resize((part.size[0] * up, part.size[1] * up), Image.NEAREST)
        a2 = np.asarray(big).copy()
        e = np.kron((mm & ~ndimage.binary_erosion(mm)).astype(np.uint8), np.ones((up, up), np.uint8)).astype(bool)
        a2[e] = (0, 255, 0)
        out = sheets / f"look-{'trained-' if a.trained else 'auto-' if a.auto else ''}{a.box[0]:.3f}-{a.box[1]:.3f}-{a.box[2]:.3f}-{a.box[3]:.3f}.jpg"
        side = Image.new("RGB", (big.size[0] * 2 + 6, big.size[1]), (40, 40, 40))
        side.paste(big, (0, 0))
        side.paste(Image.fromarray(a2), (big.size[0] + 6, 0))
        side.save(out, quality=92)
        print(out, f"x{up}")
        return
    crop = tuple(a.crop) if a.crop else default_crop(old, photo.size)
    box = tuple(a.box) if a.box else None
    if a.cmd == "sam":
        found = sam(root, a.id, photo, crop, a.prompts, box)
        for prompt, got in found.items():
            for i, (score, m) in enumerate(got):
                ys, xs = np.nonzero(m)
                bb = (xs.min() / photo.size[0], ys.min() / photo.size[1], xs.max() / photo.size[0], ys.max() / photo.size[1]) if len(xs) else ()
                print(f"{prompt}:{i} score {score:.3f} area {m.mean():.4f} box {tuple(round(v, 3) for v in bb)}")
        candidates_sheet(photo, found, crop, sheets / "mask-candidates.jpg")
        print(sheets / "mask-candidates.jpg")
        return
    prompts = sorted({r.partition(":")[0] for r in a.take + a.minus})
    found = sam(root, a.id, photo, crop, prompts, box)
    def combine(found):
        m = np.logical_or.reduce([pick(found, r) for r in a.take])
        for r in a.minus:
            if not found.get(r.partition(":")[0]):       # nothing of it in this crop (a --detail crop away from the cable): nothing to take away
                continue
            m &= ~pick(found, r)
        return m
    new = combine(found)
    gone = np.logical_or.reduce([pick(found, r) for r in a.minus if found.get(r.partition(":")[0])] or [np.zeros_like(new)])
    for d in a.detail:                                       # a tighter crop's masks, inside it, keeping a 3 % margin of the main ones
        x0, y0, x1, y1 = px_box(d, photo.size)
        mx_, my_ = round((x1 - x0) * 0.03), round((y1 - y0) * 0.03)
        found_d = sam(root, a.id, photo, tuple(d), prompts, None)
        fine = combine(found_d)
        ix0, iy0 = x0 + (mx_ if x0 > 0 else 0), y0 + (my_ if y0 > 0 else 0)
        ix1, iy1 = x1 - (mx_ if x1 < photo.size[0] else 0), y1 - (my_ if y1 < photo.size[1] else 0)
        new[iy0:iy1, ix0:ix1] = fine[iy0:iy1, ix0:ix1]
        if a.minus:                                          # the strands --minus-last cuts, from the tighter crop too (a wire's
            fine_gone = np.logical_or.reduce(                # outline is sharper there; give --minus as whole prompts, since the
                [pick(found_d, r) for r in a.minus if found_d.get(r.partition(":")[0])] or [np.zeros_like(new)])  # crop numbers its masks anew)
            gone[iy0:iy1, ix0:ix1] = fine_gone[iy0:iy1, ix0:ix1]
    W, H = photo.size
    for *b, prompt in a.add_sam:                             # a small part SAM finds only in a tight crop of its own (a foot, a knob)
        b = tuple(float(v) for v in b)
        got = sam(root, a.id, photo, b, [prompt], None).get(prompt) or []
        if not got:
            sys.exit(f"--add-sam {b} {prompt!r}: SAM found nothing there")
        x0, y0, x1, y1 = px_box(b, photo.size)
        part = np.logical_or.reduce([m for _, m in got])
        new[y0:y1, x0:x1] |= part[y0:y1, x0:x1]
    for b in a.add:
        x0, y0, x1, y1 = px_box(b, photo.size)
        new[y0:y1, x0:x1] = True
    for poly in a.add_poly:
        if len(poly) < 6 or len(poly) % 2:
            sys.exit("--add-poly needs three or more x y pairs")
        canvas = Image.new("L", (W, H), 0)
        ImageDraw.Draw(canvas).polygon([(poly[i] * W, poly[i + 1] * H) for i in range(0, len(poly), 2)], fill=255)
        new |= np.asarray(canvas) > 127
    if a.white_backdrop:
        rgb = np.asarray(photo.convert("RGB"))
    for level, grow, *b in a.white_backdrop:                 # a clipped white sweep: its pixels are the outline's outside, exactly
        x0, y0, x1, y1 = px_box(tuple(b), photo.size)
        grown = ndimage.binary_dilation(new, iterations=int(grow))
        board = grown & (rgb.min(axis=2) < level)
        lab, n = ndimage.label(board)                        # only what touches SAM's board, not a speck on the sweep
        if n:
            touch = np.unique(lab[new & board])
            board = np.isin(lab, touch[touch > 0])
        new[y0:y1, x0:x1] = board[y0:y1, x0:x1]
    for b in a.cut:
        x0, y0, x1, y1 = px_box(b, photo.size)
        new[y0:y1, x0:x1] = False
    for poly in a.cut_poly:                                  # a slanted sliver along an edge (a cast shadow) a box cannot follow
        if len(poly) < 6 or len(poly) % 2:
            sys.exit("--cut-poly needs three or more x y pairs")
        canvas = Image.new("L", (W, H), 0)
        ImageDraw.Draw(canvas).polygon([(poly[i] * W, poly[i + 1] * H) for i in range(0, len(poly), 2)], fill=255)
        new &= ~(np.asarray(canvas) > 127)
    if not a.no_fill:
        new = ndimage.binary_fill_holes(new)
    for poly in a.hole_poly:                                 # an object lying on the board inside its outline: a hole the fill must not close
        if len(poly) < 6 or len(poly) % 2:
            sys.exit("--hole-poly needs three or more x y pairs")
        canvas = Image.new("L", (W, H), 0)
        ImageDraw.Draw(canvas).polygon([(poly[i] * W, poly[i + 1] * H) for i in range(0, len(poly), 2)], fill=255)
        new &= ~(np.asarray(canvas) > 127)
    if a.minus_last:                                         # strands lying across the board: out, after everything that added
        if a.strand_level is not None:                       # only the strand's own dark pixels, not SAM's halo round a thin wire
            gone &= np.asarray(photo.convert("L")) < a.strand_level
        new &= ~gone
    if a.largest:
        lab, n = ndimage.label(new)
        if n > a.largest:
            sizes = ndimage.sum(new, lab, range(1, n + 1))
            keep = 1 + np.argsort(-sizes)[:a.largest]
            new = np.isin(lab, keep)
    out = root / "masks-fixed"
    out.mkdir(parents=True, exist_ok=True)
    Image.fromarray(new.astype(np.uint8) * 255).save(out / f"{a.id}.png")
    recipe = {"id": a.id, "at": datetime.datetime.now().astimezone().isoformat(timespec="seconds"), "model": MODEL, "res": RES,
              "threshold": THRESHOLD, "crop": crop, "box": box, "take": a.take, "minus": a.minus, "detail": a.detail, "add": a.add, "addSam": a.add_sam, "addPoly": a.add_poly, "cut": a.cut, "cutPoly": a.cut_poly, "holePoly": a.hole_poly, "whiteBackdrop": a.white_backdrop,
              "fill": not a.no_fill, "minusLast": a.minus_last, "strandLevel": a.strand_level, "largest": a.largest, "size": [W, H], "area": round(float(new.mean()), 5),
              "scores": {p: [round(s, 3) for s, _ in got] for p, got in found.items()}, "note": a.note}
    (out / f"{a.id}.json").write_text(json.dumps(recipe, indent=1) + "\n")
    fixed_sheet(photo, new, old, sheets / "mask-fixed.jpg")
    n = edges_sheet(photo, new, sheets / "mask-edges.jpg", "fixed mask")
    print(out / f"{a.id}.png", f"area {new.mean():.4f} (trained {old.mean():.4f}); added {int((new & ~old).sum())} px, removed {int((old & ~new).sum())} px")
    print(sheets / "mask-fixed.jpg")
    print(sheets / "mask-edges-*.jpg", n, "zooms")


if __name__ == "__main__":
    main()
