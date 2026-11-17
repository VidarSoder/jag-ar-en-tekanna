"""The careful labeller's desk: every real training photo looked at by eye (Claude, in a Claude Code session),
researched, and given board labels with their evidence, one reviewed photo at a time. The bar is zero wrong
confirmed values: what the photo does not show, or a reliable product source does not state, is uncertain.

Works on a copy in training/data/real-review/ (git-ignored; the photos are private: never committed, shown on a
page or sent to any outside service):

- train/        the training set as check-real.py made it (scenes.jsonl, 512 px photos and masks), from the SSD
- witness/      what the machines and lists say: fetched.jsonl, kind.jsonl, checks.jsonl, step1-t1+r6.jsonl,
                labels-settled.jsonl (pseudo-t1+r6+a1+k3), human-labels.jsonl, finder-boxes.jsonl, catalog-labels.jsonl
- originals/    the photos at full size (up to 1600 px), fetched for the photos being reviewed
- cache/        difference hashes of the training and gold photos (the duplicate and gold checks)
- sheets/<id>/  per photo: overview.jpg (the mask and the corner readings drawn on the photo), crop-*.jpg (the board
                at full size, so the caps can be read), neighbours.jpg (the nearest training and gold photos),
                summary.txt (every witness and the source's title, page and licence)
- reviews.jsonl one line per review, never rewritten: a correction is a new line for the same id, which supersedes
                the earlier one (README "Reviews by eye" has the record format)
- claims.jsonl  which labeller `next` handed which photo, and when: two labellers (Claude Code and Codex, 2026-11-16)
                can run at once and never get the same photo. A claim holds for CLAIM_HOURS or until a review of that
                photo is added after it; a labeller's own open claims come back to it first (a batch cut short by a
                usage limit carries on with the same photos). `--ids` claims too, and leaves out ids another labeller
                holds. Who asks: KB_LABELLER (the runners set it), else Claude Code (CLAUDECODE) or Codex
                (CODEX_THREAD_ID), else "by hand".

    PY=~/julhus-run/mlx-venv/bin/python           # the Pro (needs numpy, Pillow; no torch)
    T=keyboard-from-photo/training/real/labelling/photo-review.py
    $PY $T pull                          # the witnesses and the training set from the SSD (rsync)
    $PY $T next 10 [--ids a b ...]       # sheets for the next unreviewed photos (spread over the sources, by how many they keep)
    $PY $T show <id>                     # the summary again
    $PY $T zoom <id> x0 y0 x1 y1         # a crop of the original (shares of the photo), for a closer look
    $PY $T sample <id> x0 y0 x1 y1       # the median colour in a box (and how even it is)
    $PY $T add <record.json>             # validate one review and append it
    $PY $T stats                         # what is done
    $PY $T mirror                        # reviews.jsonl to the SSD (real-photos/claude-review/)
"""

import argparse
import contextlib
import csv
import datetime
import fcntl
import hashlib
import json
import os
import re
import subprocess
import sys
import urllib.parse
from collections import Counter, defaultdict
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont, ImageOps

HERE = Path(__file__).resolve().parent
REAL = HERE.parent
PART = HERE.parents[2]
sys.path[:0] = [str(HERE), str(REAL), str(PART / "training" / "reader")]
import fields  # noqa: E402
from photo_lists import SOURCES, rows as listed  # noqa: E402
from vocab import COLOUR_ANCHORS, COLOUR_CLASSES, COLOURS, DATA as VOCAB_DATA, VOCAB  # noqa: E402



class pseudo:
    """pseudo-labels.py's difference hash and gold check (dhash within 6 bits), the same rule; copied, not imported,
    because that module needs torch (the chain) and the MacBook Pro's mlx venv, where the labeller runs, has none."""

    @staticmethod
    def dhash(photo, size=8):
        g = np.asarray(photo.convert("L").resize((size + 1, size), Image.BILINEAR), np.int16)
        return int("".join("1" if b else "0" for b in (g[:, 1:] > g[:, :-1]).ravel()), 2)

    @staticmethod
    def like_gold(photo, hashes):
        h = pseudo.dhash(photo)
        return min(bin(h ^ g).count("1") for g in hashes) <= 6

DESK = PART / "training" / "data" / "real-review"
REMOTE = "vidarsoderquist@vidars-macbook-pro:seetangent"    # the labelled photos, on the Pro under its home (the SSD went to the Studio on 2026-11-17)
WITNESS_FILES = {"real-photos/fetched.jsonl", "real-photos/kind.jsonl", "real-photos/checks.jsonl", "real-photos/step1-t1+r6.jsonl",
                 "real-photos/human-labels.jsonl", "real-photos/finder-boxes.jsonl",
                 "real-photos/pseudo-t1+r6+a1+k3/labels-settled.jsonl", "catalog-labels.jsonl"}
OWNER_LIST = "owner-keyboard-dataset-2026-11-10.csv"           # the owner's collection, merged into real-photos on 2026-11-10
REVIEWER = "claude-opus-5-5 (Claude Code, by eye)"
FORMAT = 1
NAMES = tuple(VOCAB)                                         # ref, language, standard, size, profile, build, exposure, split, model
STATUSES = ("confirmed", "uncertain", "rejected")
MASK_VERDICTS = ("good", "fixed", "unfixable")                # from the Pro's labeller on (pro-labeller.md); only good and fixed train
OLD_MASK_VERDICTS = ("small-error", "bad")                   # the Air's first reviews: a verdict without a fix (superseded as they are fixed)
CORNER_VERDICTS = ("fits", "small-error", "off", "no-reading")
CAP_KINDS = ("stock", "custom-set", "artisan", "blank", "other-language", "stickers", "worn", "missing-caps", "mixed", "novelty")
WITNESSES = ("t1-large-dinov3", "r6-m11", "settled", "scene-label", "human", "catalogue", "kind", "check", "source")
GOLD_BITS = 6                                                # pseudo-labels.py's like_gold
NEAR_BITS = (2, 18)                                          # a training photo this close (of 64 bits, or of 256) is flagged as a possible duplicate
TILE_W, TILE_H, OVERVIEW_W = 1100, 760, 1100
HEX = re.compile(r"^#[0-9a-f]{6}$")
LAYOUTS = PART / "description" / "layouts" / "catalog-layouts.json"
VENDOR_GROUPS = ("shop-", "prisjakt", "catalog", "catfind")  # sources where vendor renders are common


CLAIM_HOURS = 6   # a claim not reviewed by then goes back to the pool (a runner that died, a week's limit reached)


def labeller():
    """Who is asking for photos: KB_LABELLER when set (run-on-pro.sh, run-codex-on-pro.sh), else the agent's own mark."""
    if os.environ.get("KB_LABELLER"):
        return os.environ["KB_LABELLER"]
    if os.environ.get("CLAUDECODE"):
        return "claude-code"
    if os.environ.get("CODEX_THREAD_ID") or os.environ.get("CODEX_SESSION_ID"):
        return "codex"
    return "by hand"


@contextlib.contextmanager
def desk_lock(root):
    """One writer at a time on the desk's claims and reviews (two labellers can run at once)."""
    root.mkdir(parents=True, exist_ok=True)
    with open(root / "claims.lock", "a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        try:
            yield
        finally:
            fcntl.flock(lock, fcntl.LOCK_UN)


def claim(desk, n, ids, who, now=None):
    """The photos for `who`'s next batch, claimed in claims.jsonl under the desk's lock: the ids asked for less those
    another labeller holds, or (no ids) its own open claims first, then the next unreviewed photos nobody holds.
    Returns (chosen, skipped: {id: holder})."""
    now = now or datetime.datetime.now().astimezone()
    with desk_lock(desk.root):
        done = desk.reviews()
        live = {}
        for c in jsonl(desk.root / "claims.jsonl"):
            at = datetime.datetime.fromisoformat(c["at"])
            if now - at > datetime.timedelta(hours=CLAIM_HOURS):
                continue
            r = done.get(c["id"])
            if r and datetime.datetime.fromisoformat(r["at"]) >= at:   # reviewed since: the claim is spent
                live.pop(c["id"], None)
                continue
            live[c["id"]] = c
        held = {i: c["by"] for i, c in live.items() if c["by"] != who}
        if ids:
            chosen = [i for i in dict.fromkeys(ids) if i not in held]
        else:
            order = [i for i in desk.order() if i not in done]
            mine = [i for i in order if live.get(i, {}).get("by") == who]
            chosen = (mine + [i for i in order if i not in live])[:n]
        at = now.isoformat(timespec="seconds")
        with (desk.root / "claims.jsonl").open("a") as f:
            for i in chosen:
                f.write(json.dumps({"id": i, "by": who, "at": at}) + "\n")
    return chosen, {i: held[i] for i in (ids or []) if i in held}


def jsonl(path):
    path = Path(path)
    return [json.loads(line) for line in path.read_text().splitlines() if line.strip()] if path.exists() else []


# A kept photo of these sources is worth more than one of the common boards: the odd shapes (split, ortho, Alice,
# numpads) are where the product is weakest end to end (2026-11-15: the eight split boards 0.763 against 0.877 for all)
VALUE = {"odd": 2.0}


def group_of(photo_id):
    """The source a photo came from, from its id's prefix (fetch-real.py's file_id): shop-* and qmk-readme-* as one each."""
    prefix = re.sub(r"-[0-9a-f]{12}$", "", photo_id)
    for g in ("shop", "qmk", "museum-digital", "europeana", "k-sams-k", "prisjakt"):
        if prefix.startswith(g):
            return g
    return prefix


def dhash(im, size=8):
    return pseudo.dhash(im, size)


def bits(a, b):
    return bin(a ^ b).count("1")


class Desk:
    """Everything known about the training photos, loaded once."""

    def __init__(self, root=DESK):
        self.root = Path(root)
        self.scenes = {r["id"]: r for r in jsonl(self.root / "train" / "scenes.jsonl")}
        w = self.root / "witness"
        self.kind = {r["id"]: r for r in jsonl(w / "kind.jsonl")}
        self.checks = {r["id"]: r for r in jsonl(w / "checks.jsonl")}
        self.step1 = {r["id"]: r for r in jsonl(w / "step1-t1+r6.jsonl") if "readers" in r}
        self.settled = {r["id"]: r for r in jsonl(w / "labels-settled.jsonl")}
        self.human = defaultdict(list)
        for r in jsonl(w / "human-labels.jsonl"):
            self.human[r["photo"]].append(r)
        self.boxes = {r["id"]: len(r["keys"]) for r in jsonl(w / "finder-boxes.jsonl")}
        self.fetched = {Path(r["file"]).stem: r for r in jsonl(w / "fetched.jsonl") if r.get("file")}
        self.catalogue = fields.Catalogue(w / "fetched.jsonl", w / "catalog-labels.jsonl", VOCAB) if (w / "catalog-labels.jsonl").exists() else None
        self._listed = None

    # -- the source: list row, title, catalogue model ---------------------------------------------------------------
    def source(self, photo_id):
        f = self.fetched.get(photo_id)
        if not f:
            return {}
        if self._listed is None:
            self._listed = {r["id"]: r for r in listed()}
            extra = {}
            for name, title in (("real-photos.csv", "title"), ("keyboard-photos-2026-11-01.csv", "title"),
                                ("catalogue-photo-finds-2026-11-02.csv", "title")):
                for r in csv.DictReader((SOURCES / name).open(newline="", encoding="utf-8")):
                    key = f"catfind:{r['catalog_id']}:{r['id']}" if "catalog_id" in r else r["id"]
                    extra[key] = {k: r.get(k, "") for k in (title, "brand", "model", "query") if r.get(k)}
            if (SOURCES / OWNER_LIST).exists():   # the owner's own collection (import-owner-photos.py): no page, no licence
                for r in csv.DictReader((SOURCES / OWNER_LIST).open(newline="", encoding="utf-8")):
                    extra[r["id"]] = {"source": r["source"], "licence": r["licence"], "title": r["title"],
                                      "tags (the collection's own, often wrong: hints only)": r["tags"]}
            self._models = {r["id"]: r for r in csv.DictReader((SOURCES / "keyboard-catalog-2026-11-01.csv").open(newline="", encoding="utf-8"))}
            self._extra = extra
        row = dict(self._listed.get(f["id"], {"id": f["id"]}))
        row.update(self._extra.get(f["id"], {}))
        m = re.match(r"(?:catalog|shop|catfind):([A-Z]{3}-\d+)", f["id"])
        if m and m.group(1) in self._models:
            c = self._models[m.group(1)]
            row["catalogueModel"] = {k: c[k] for k in ("group", "brand", "model", "variant", "year_from", "form_factor", "layouts",
                                                       "nordic_available", "switch_type", "keycap_profile", "connection", "source_url",
                                                       "sources", "notes") if c.get(k)}
        return row

    # -- photos ----------------------------------------------------------------------------------------------------
    def original(self, photo_id):
        return Image.open(self.root / "originals" / f"{photo_id}.jpg").convert("RGB")

    def train_photo(self, photo_id):
        return Image.open(self.root / "train" / "photos" / f"{photo_id}.jpg").convert("RGB")

    def mask_on(self, photo_id, size):
        """The mask trained on (train/masks, letterboxed to 512) put back on the original's frame."""
        m = Image.open(self.root / "train" / "masks" / f"{photo_id}.png").convert("L")
        side = m.size[0]
        w, h = size
        s = side / max(w, h)
        nw, nh = round(w * s), round(h * s)
        ox, oy = (side - nw) // 2, (side - nh) // 2
        return m.crop((ox, oy, ox + nw, oy + nh)).resize(size, Image.BILINEAR)

    def readings(self, photo_id, size):
        r = self.step1.get(photo_id)
        return fields.unletterboxed(r, size) if r else None

    # -- hashes ----------------------------------------------------------------------------------------------------
    def train_hashes(self):
        cache = self.root / "cache" / "train-dhash.json"
        known = json.loads(cache.read_text()) if cache.exists() else {}
        missing = [i for i in self.scenes if i not in known]
        for i in missing:
            im = self.train_photo(i)
            known[i] = [dhash(im, 8), dhash(im, 16)]
        if missing:
            cache.parent.mkdir(parents=True, exist_ok=True)
            cache.write_text(json.dumps(known))
        return known

    def gold_hashes(self):
        cache = self.root / "cache" / "gold-dhash.json"
        if cache.exists():
            return json.loads(cache.read_text())
        gold = json.loads((PART / "eval" / "gold" / "gold.json").read_text())
        out = {}
        for e in gold["keyboards"] + gold["wide"] + gold.get("private", []):
            p = PART / "eval" / "gold" / e["photo"]
            if p.exists():
                im = Image.open(p).convert("RGB")
                out[e["id"]] = {"h": [dhash(im, 8), dhash(im, 16)], "photo": e["photo"], "source": e.get("source", ""),
                                "covers": e.get("covers", "")}
        if len(out) < len(gold["keyboards"]) + len(gold["wide"]) + len(gold.get("private", [])):
            sys.exit("some gold photos are missing here (eval/gold, eval/gold/private): the gold check cannot run")
        cache.parent.mkdir(parents=True, exist_ok=True)
        cache.write_text(json.dumps(out))
        return out

    # -- reviews ---------------------------------------------------------------------------------------------------
    def reviews(self):
        """The latest review of each photo (a later line supersedes an earlier one)."""
        latest = {}
        for r in jsonl(self.root / "reviews.jsonl"):
            latest[r["id"]] = r
        return latest

    def order(self):
        """Every training photo in an order spread over the sources: each source group's photos in the order of their
        ids' SHA-1, the groups interleaved in proportion to the square root of their size times the share of their
        reviewed photos kept so far (a big source comes up more often, a small one is not left to the end, and a
        source whose photos are nearly all dropped comes up rarely), so any batch is a mix. Since 2026-11-16: the
        labellers' allowance went to sources kept 1 % (prisjakt) as often as to ones kept 89 % (deskthority-wiki);
        the share is (kept + 1) / (reviewed + 2), so a source not yet reviewed counts as half kept, times VALUE."""
        groups = defaultdict(list)
        for i in sorted(self.scenes, key=lambda i: hashlib.sha1(i.encode()).hexdigest()):
            groups[group_of(i)].append(i)
        kept, seen = Counter(), Counter()
        for i, r in self.reviews().items():
            seen[group_of(i)] += 1
            kept[group_of(i)] += r["usable"]["verdict"] == "keep"
        rate = {g: VALUE.get(g, 1.0) * (kept[g] + 1) / (seen[g] + 2) for g in groups}
        keyed = [((k + 0.5) / (len(ids) ** 0.5 * rate[g]), g, i) for g, ids in groups.items() for k, i in enumerate(ids)]
        return [i for _, _, i in sorted(keyed)]


def font(size):
    try:
        return ImageFont.load_default(size=size)
    except TypeError:                                        # an older Pillow
        return ImageFont.load_default()


def label(draw, xy, text, fill, size=18):
    f = font(size)
    x, y = xy
    box = draw.textbbox((x, y), text, font=f)
    draw.rectangle([box[0] - 3, box[1] - 2, box[2] + 3, box[3] + 2], fill=(0, 0, 0))
    draw.text((x, y), text, fill=fill, font=f)


def overview(desk, photo_id, photo, out):
    """The photo twice, one above the other: the mask trained on (outside darkened, its outline in magenta), and
    the two readers' corners (t1 cyan, r6 yellow; 0 = the case top's back left, then clockwise)."""
    w, h = photo.size
    s = min(1.0, OVERVIEW_W / w)
    size = (round(w * s), round(h * s))
    base = photo.resize(size, Image.LANCZOS)
    m = np.asarray(desk.mask_on(photo_id, photo.size).resize(size, Image.BILINEAR), np.float32) / 255
    a = np.asarray(base, np.float32)
    dark = a * (0.35 + 0.65 * m[..., None])
    inside = Image.fromarray(((m > 0.5) * 255).astype(np.uint8))
    edge = np.asarray(inside.filter(ImageFilter.MaxFilter(5))) != np.asarray(inside.filter(ImageFilter.MinFilter(5)))
    dark[edge] = [255, 0, 255]
    masked = Image.fromarray(dark.clip(0, 255).astype(np.uint8))
    d = ImageDraw.Draw(masked)
    label(d, (6, 6), f"mask trained on (area {desk.scenes[photo_id].get('area')})", (255, 0, 255))
    corners = base.copy()
    d = ImageDraw.Draw(corners)
    r = desk.readings(photo_id, photo.size)
    if r:
        for name, colour in ((fields.PRIMARY, (0, 255, 255)), (fields.SECOND, (255, 230, 0))):
            q = [(x * size[0], y * size[1]) for x, y in fields.best_corners(r["readers"][name])]
            d.line(q + [q[0]], fill=colour, width=3)
            for n, (x, y) in enumerate(q):
                d.ellipse([x - 6, y - 6, x + 6, y + 6], outline=colour, width=3)
                label(d, (x + 8, y + (8 if name == fields.PRIMARY else -28)), str(n), colour, 16)
        label(d, (6, 6), "corners: t1 cyan, r6 yellow (0 back left, clockwise)", (255, 255, 255))
    else:
        label(d, (6, 6), "no step-1 reading for this photo", (255, 255, 255))
    sheet = Image.new("RGB", (size[0], size[1] * 2 + 8), (40, 40, 40))
    sheet.paste(masked, (0, 0))
    sheet.paste(corners, (0, size[1] + 8))
    sheet.save(out / "overview.jpg", quality=88)


def board_box(desk, photo_id, photo, pad=0.04):
    m = np.asarray(desk.mask_on(photo_id, photo.size)) > 127
    ys, xs = np.nonzero(m)
    w, h = photo.size
    if not len(xs):
        return 0, 0, w, h
    x0, x1, y0, y1 = xs.min(), xs.max(), ys.min(), ys.max()
    px, py = (x1 - x0) * pad, (y1 - y0) * pad
    return max(0, int(x0 - px)), max(0, int(y0 - py)), min(w, int(x1 + px)), min(h, int(y1 + py))


def crops(desk, photo_id, photo, out):
    """The board (the mask's box) at full size, in tiles small enough to be seen whole, overlapping a little;
    a small board scaled up to the tile size."""
    for old in out.glob("crop-*.jpg"):
        old.unlink()
    x0, y0, x1, y1 = board_box(desk, photo_id, photo)
    bw, bh = x1 - x0, y1 - y0
    up = min(2.0, TILE_W / max(bw, 1), TILE_H / max(bh, 1))
    if up >= 1:                                              # fits in one tile
        photo.crop((x0, y0, x1, y1)).resize((round(bw * up), round(bh * up)), Image.LANCZOS).save(out / "crop-1.jpg", quality=90)
        return [f"crop-1.jpg: the whole board, x{up:.1f}"]
    nx, ny = int(np.ceil(bw / (TILE_W * 0.9))), int(np.ceil(bh / (TILE_H * 0.9)))
    tw, th = min(bw, int(np.ceil(bw / nx * 1.08))), min(bh, int(np.ceil(bh / ny * 1.08)))
    said, n = [], 0
    for j in range(ny):
        for i in range(nx):
            cx = x0 + (bw - tw) * (i / max(nx - 1, 1)) if nx > 1 else x0
            cy = y0 + (bh - th) * (j / max(ny - 1, 1)) if ny > 1 else y0
            n += 1
            box = (int(cx), int(cy), int(cx) + tw, int(cy) + th)
            photo.crop(box).save(out / f"crop-{n}.jpg", quality=90)
            w, h = photo.size
            said.append(f"crop-{n}.jpg: x {box[0] / w:.2f}-{box[2] / w:.2f}, y {box[1] / h:.2f}-{box[3] / h:.2f} (row {j + 1}, column {i + 1}), full size")
    return said


def neighbours(desk, photo_id, photo, out):
    """The nearest training photos (difference hashes of the 512 px copies) and gold photos (of the originals),
    as thumbnails with their distances; returns what the summary says about them."""
    train = desk.train_hashes()
    gold = desk.gold_hashes()
    mine8, mine16 = train[photo_id]
    near = sorted(((bits(mine16, h16), bits(mine8, h8), i) for i, (h8, h16) in train.items() if i != photo_id))[:4]
    o8, o16 = dhash(photo, 8), dhash(photo, 16)
    gnear = sorted(((bits(o16, g["h"][1]), bits(o8, g["h"][0]), gid) for gid, g in gold.items()))[:3]
    tiles = [(desk.train_photo(i), f"train {i[:28]}  {b8}/64 {b16}/256") for b16, b8, i in near]
    for b16, b8, g in gnear:                                 # a private gold photo may be only a hash on this Mac: a grey tile
        f = PART / "eval" / "gold" / gold[g]["photo"]
        im = Image.open(f).convert("RGB") if f.exists() else Image.new("RGB", (300, 200), (90, 90, 90))
        tiles.append((im, f"GOLD {g[:28]}  {b8}/64 {b16}/256" + ("" if f.exists() else " (no file here)")))
    side = 300
    sheet = Image.new("RGB", (side * 4, (side + 28) * 2), (40, 40, 40))
    d = ImageDraw.Draw(sheet)
    thumb = ImageOps.contain(desk.train_photo(photo_id), (side, side))
    for n, (im, text) in enumerate([(thumb, f"THIS {photo_id[:30]}")] + tiles[:7]):
        x, y = (n % 4) * side, (n // 4) * (side + 28)
        sheet.paste(ImageOps.contain(im, (side - 6, side - 6)), (x + 3, y + 3))
        d.text((x + 4, y + side + 4), text, fill=(255, 255, 255), font=font(13))
    sheet.save(out / "neighbours.jpg", quality=85)
    lines = [f"nearest training photos (dhash 8x8 bits of 64 / 16x16 of 256; {NEAR_BITS[0]}/64 or {NEAR_BITS[1]}/256 or less flagged):"]
    lines += [f"  {i}  {b8}/64  {b16}/256" + ("   <-- possible duplicate" if b8 <= NEAR_BITS[0] or b16 <= NEAR_BITS[1] else "") for b16, b8, i in near]
    lines.append(f"nearest gold photos (originals; like gold at {GOLD_BITS} or less of 64, pseudo-labels.py's rule):")
    lines += [f"  {g}  {b8}/64  {b16}/256  ({gold[g]['covers'][:70]})" + ("   <-- LIKE GOLD" if b8 <= GOLD_BITS else "") for b16, b8, g in gnear]
    page = norm_url(desk.source(photo_id).get("landing_page_url", "")) | norm_url(desk.source(photo_id).get("image_url", ""))
    same = [g for g, e in gold.items() if norm_url(e["source"]) & page]
    lines.append(f"gold entries with the same source page or file: {same or 'none'}")
    return lines, pseudo.like_gold(photo, [g["h"][0] for g in gold.values()])


def norm_url(url):
    """A page or file address in one spelling: no scheme, www, trailing slash or tracking query; a query that names
    the page (geekhack's index.php?topic=...) is kept."""
    url = urllib.parse.unquote(url or "").lower()
    base, _, query = url.partition("?")
    keep = "&".join(q for q in query.split("&") if q and not q.startswith(("utm_", "v=", "width=", "height=")))
    url = (base.rstrip("/") + ("?" + keep if keep and ".php" in base else ""))
    if not url:
        return set()
    out = {re.sub(r"^https?://(www\.)?", "", url)}
    m = re.search(r"(?:file:|/)([^/]+\.(?:jpe?g|png|webp|gif|tiff?))$", url)
    if m:
        out.add("file:" + m.group(1).replace(" ", "_"))
    return out


def decode_labels(lab):
    out = {}
    for k, v in (lab or {}).items():
        out[k] = VOCAB[k][v] if k in VOCAB and isinstance(v, int) and 0 <= v < len(VOCAB[k]) else v
    return out


def summary(desk, photo_id, photo):
    s = desk.scenes[photo_id]
    lines = [f"# {photo_id}   (group {group_of(photo_id)})", f"original {photo.size[0]} x {photo.size[1]} px; mask area {s.get('area')}"]
    lines.append(f"scene labels now (trained on): {json.dumps(decode_labels(s.get('labels')), ensure_ascii=False) or '{}'}")
    if s.get("reviewOnly"):
        lines.append(f"review only (not in train/; the judges did not pass it: {s['reviewOnly']}): the mask shown is lite's, unchecked")
    src = desk.source(photo_id)
    lines.append("## source")
    lines += [f"  {k}: {v}" for k, v in src.items() if k != "catalogueModel"]
    if src.get("catalogueModel"):
        lines.append("  catalogue model: " + json.dumps(src["catalogueModel"], ensure_ascii=False))
    if desk.catalogue:
        facts = desk.catalogue.facts(photo_id)
        if facts:
            lines.append("  catalogue labels: " + "; ".join(f"{k}={v[0]} ({v[1]})" for k, v in facts.items()))
    lines.append("## kind and mask checks")
    k = desk.kind.get(photo_id)
    if k:
        top = sorted(k["logits"].items(), key=lambda kv: -kv[1])[:4]
        lines.append(f"  kind: {k['kind']} (keyboard {k['keyboard']}); top logits {top}")
    c = desk.checks.get(photo_id)
    if c:
        lines.append("  check: " + json.dumps(c))
    lines.append("## step 1 (t1-large-dinov3, r6-m11)")
    r = desk.readings(photo_id, photo.size)
    if r:
        t, q = r["readers"][fields.PRIMARY], r["readers"][fields.SECOND]
        for name in NAMES:
            lines.append(f"  {name:9s} t1 {t['picked'][name]} ({t['sure'][name]})   r6 {q['picked'][name]} ({q['sure'][name]})"
                         + ("" if t["picked"][name] == q["picked"][name] else "   DIFFER")
                         + f"   t1 top {t['top'][name][:3]}")
        for name in COLOURS:
            lines.append(f"  {name:12s} t1 {t['colours'].get(name)}  r6 {q['colours'].get(name)}")
        lines.append(f"  corners peak mass t1 {t['peakMass']} r6 {q['peakMass']}")
    else:
        lines.append("  no reading (step 1 ran on the first 960 photos only)")
    lines.append("## settled by the machine rules (pseudo-t1+r6+a1+k3)")
    st = desk.settled.get(photo_id)
    if st:
        lines.append(f"  agreement (a1 marks) {st.get('agreement')}")
        for name, v in st["fields"].items():
            if v["status"] == "final":
                lines.append(f"  FINAL {name}: {v['value']}")
        lines.append("  open: " + ", ".join(n for n, v in st["fields"].items() if v["status"] != "final"))
        keys = st.get("keys") or []
        final = sum(1 for kk in keys for v in kk["legends"].values() if v["status"] == "final")
        lines.append(f"  keys placed {len(keys)}, legends final {final}")
    else:
        lines.append("  not settled")
    if desk.human.get(photo_id):
        lines.append(f"## the owner's own labels: {len(desk.human[photo_id])}")
        for h in desk.human[photo_id]:
            if "key" in h:
                lines.append(f"  key {h['key']}: {h.get('main')!r} / {h.get('shift')!r}  {h.get('comment', '')}")
            else:                                          # a board field (owner corrections, 2026-11-02 on)
                lines.append(f"  field {h.get('field')}: {h.get('value')!r} ({h.get('status')}; {h.get('source', '')})  {h.get('note', '')}")
    lines.append(f"## real key boxes (finder-boxes.jsonl): {desk.boxes.get(photo_id, 'none')}")
    return lines


def render_hint(desk, photo_id, photo):
    """A hint, never a verdict: how flat and noiseless the background is (outside the mask, at 512 px). Shop renders
    sit on one flat colour with no sensor noise; photos have grain, shadows and a room. The eye decides."""
    small = photo.copy()
    small.thumbnail((512, 512))
    a = np.asarray(small.convert("L"), dtype=np.float32)
    m = np.asarray(desk.mask_on(photo_id, small.size), dtype=np.float32) > 64
    out = ~m
    if out.sum() < 500:
        return "  render hint: too little background to judge"
    flat = float((np.abs(a[out] - np.median(a[out])) <= 6).mean())
    lap = np.abs(4 * a[1:-1, 1:-1] - a[:-2, 1:-1] - a[2:, 1:-1] - a[1:-1, :-2] - a[1:-1, 2:])
    calm = out[1:-1, 1:-1] & (lap < 12)                     # flat-ish background pixels only: grain, not edges
    noise = float(np.median(lap[calm])) if calm.any() else 0.0
    vendor = group_of(photo_id).startswith(VENDOR_GROUPS)
    look = ("FLAT BACKDROP, NO GRAIN (a render or a cut-out)" if flat > 0.8 and noise < 0.5 else
            "NO GRAIN (a render?)" if noise < 0.5 else "photo-like" if noise >= 1.5 else "unclear")
    return (f"  render hint: {look} (background flat share {flat:.2f}, grain {noise:.2f}"
            f"{', vendor source' if vendor else ''}); look before deciding")


def catalogue_layouts(desk, photo_id):
    """The QMK key arrays (description/layouts/catalog-layouts.json) of the source's catalogue board, row by row."""
    m = re.match(r"(?:catalog|shop|catfind):([A-Z]{3}-\d+)", (desk.fetched.get(photo_id) or {}).get("id", ""))
    if not m or not LAYOUTS.exists():
        return []
    if not hasattr(desk, "_layouts"):
        desk._layouts = defaultdict(list)
        for name, lay in json.loads(LAYOUTS.read_text())["layouts"].items():
            for b in lay.get("boards", []):
                desk._layouts[b["id"]].append((name, lay))
    lines = []
    for name, lay in desk._layouts.get(m.group(1), [])[:3]:
        f = lay.get("form", {})
        lines.append(f"  layout {name}: {f.get('keys')} keys, {f.get('standard')} {f.get('size')} {f.get('split')} "
                     f"{f.get('arrangement')}, generic {f.get('generic')}")
        rows = defaultdict(list)
        for k in lay.get("keys", []):
            rows[round(k["y"] * 2) / 2].append(k)
        for y in sorted(rows):
            ks = sorted(rows[y], key=lambda k: k["x"])
            lines.append(f"    y{y:g}: " + " ".join((k.get("iso") or k.get("id") or "?") + (f"/{k['w']:g}" if k.get("w", 1) != 1 else "")
                                                     for k in ks))
    return lines


def make_sheet(desk, photo_id):
    out = desk.root / "sheets" / photo_id
    out.mkdir(parents=True, exist_ok=True)
    photo = desk.original(photo_id)
    overview(desk, photo_id, photo, out)
    tiles = crops(desk, photo_id, photo, out)
    near, gold_like = neighbours(desk, photo_id, photo, out)
    lines = summary(desk, photo_id, photo)
    lines.append("## render or photo")
    lines.append(render_hint(desk, photo_id, photo))
    lay = catalogue_layouts(desk, photo_id)
    if lay:
        lines.append("## the catalogue board's QMK layouts (key/width in u)")
        lines += lay
    lines.append("## duplicates and gold")
    lines += ["  " + x for x in near]
    if gold_like:
        lines.append("  !! LIKE A GOLD PHOTO: drop it")
    lines.append("## views")
    lines += [f"  {out / 'overview.jpg'}", f"  {out / 'neighbours.jpg'}"] + [f"  {out / t.split(':')[0]}  ({t.split(': ', 1)[1]})" for t in tiles]
    (out / "summary.txt").write_text("\n".join(lines) + "\n")
    return out


def rsync(sources, dest):
    subprocess.run(["rsync", "-a", "-e", "ssh -o BatchMode=yes", *sources, str(dest)], check=True)


def pull_review_only(root, remote):
    """real-photos/review-only/ (merge-real-folder.py: photos the judges did not pass only because the teachers or the
    reader disagree, kept out of train/, which the trainer reads) put on the desk with train/'s photos: the same 512 px
    photo and mask, and their scenes rows (with `reviewOnly`, why) after train/'s. The trainer never sees them; a review
    gives each its exact mask, and make-reviewed-set.py takes the kept ones as it takes train/'s."""
    extra = root / "review-only"
    extra.mkdir(exist_ok=True)
    got = subprocess.run(["rsync", "-a", "-e", "ssh -o BatchMode=yes", f"{remote}/real-photos/review-only/", str(extra)],
                         capture_output=True)
    if got.returncode != 0 or not (extra / "scenes.jsonl").exists():
        return                                                # none yet
    for d in ("photos", "masks"):
        rsync([f"{extra / d}/"], root / "train" / d)
    scenes = root / "train" / "scenes.jsonl"
    have = {r["id"] for r in jsonl(scenes)}
    add = [r for r in jsonl(extra / "scenes.jsonl") if r["id"] not in have]
    if add:
        with scenes.open("a") as f:
            f.write("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in add))
    print(f"review-only: {len(add)} more photos on the desk")


def fetch_originals(desk, ids, remote):
    missing = [i for i in ids if not (desk.root / "originals" / f"{i}.jpg").exists()]
    if missing:
        (desk.root / "originals").mkdir(parents=True, exist_ok=True)
        lst = desk.root / "cache" / "fetch-list.txt"
        lst.parent.mkdir(parents=True, exist_ok=True)
        lst.write_text("".join(f"{i}.jpg\n" for i in missing))
        subprocess.run(["rsync", "-a", "-e", "ssh -o BatchMode=yes", f"--files-from={lst}", f"{remote}/real-photos/photos/",
                        str(desk.root / "originals")], check=True)


# -- the record: validation --------------------------------------------------------------------------------------

def sources_ok(sources):
    return isinstance(sources, list) and sources and all(isinstance(x, str) and x for x in sources)


def from_eye_or_product(sources):
    """A confirmed value rests on the photo itself or a product source (a URL), never on a machine reading alone."""
    return any(x.startswith("photo") or x.startswith("http") for x in sources)


def machine_views(desk, photo_id):
    """What the witnesses say per field, for the disagreement check: {field: {witness: value}}."""
    out = defaultdict(dict)
    r = desk.step1.get(photo_id)
    if r:
        for who in (fields.PRIMARY, fields.SECOND):
            for name, v in r["readers"][who]["picked"].items():
                out[name][who] = v
    st = desk.settled.get(photo_id)
    if st:
        for name, v in st["fields"].items():
            if v["status"] == "final" and name in NAMES:
                out[name]["settled"] = v["value"]
    for name, v in decode_labels(desk.scenes[photo_id].get("labels")).items():
        if name in NAMES:
            out[name]["scene-label"] = v
    return out


def validate(desk, rec):
    errors = []
    err = errors.append
    pid = rec.get("id")
    if pid not in desk.scenes:
        return [f"id {pid!r} is not a training photo (train/scenes.jsonl)"]
    usable = rec.get("usable") or {}
    if usable.get("verdict") not in ("keep", "drop") or not usable.get("why"):
        err("usable: verdict keep or drop, and why")
    if not isinstance(usable.get("quality"), dict):
        err("usable.quality: {blur, crop, occlusion, boards, notes}")
    mask = rec.get("mask") or {}
    if mask.get("verdict") not in MASK_VERDICTS or (mask.get("verdict") != "good" and not mask.get("what")):
        err(f"mask: verdict one of {MASK_VERDICTS}; what is wrong when not good")
    if mask.get("verdict") == "fixed" and not (desk.root / "masks-fixed" / f"{pid}.png").exists():
        err(f"mask: fixed, but there is no masks-fixed/{pid}.png (mask-fix.py make)")
    if mask.get("verdict") == "good" and (desk.root / "masks-fixed" / f"{pid}.png").exists():
        err(f"mask: good, but masks-fixed/{pid}.png exists: fixed, or remove the file")
    if usable.get("verdict") == "drop":
        if any(rec.get(k) for k in ("fields", "colours")) and any(
                v.get("status") == "confirmed" for v in list((rec.get("fields") or {}).values()) + list((rec.get("colours") or {}).values())):
            err("a dropped photo confirms nothing")
        return errors
    board = rec.get("board") or {}
    if board.get("identified") not in STATUSES[:2] + ("unknown",) or not isinstance(board.get("evidence"), list):
        err("board: identified confirmed/uncertain/unknown, make, model, evidence [..]")
    if board.get("identified") == "confirmed" and not (board.get("make") and board.get("model") and board["evidence"]):
        err("board: a confirmed board needs make, model and evidence")
    fs = rec.get("fields") or {}
    missing_vocab = {(m.get("field"), m.get("text")) for m in rec.get("vocabMissing") or []}
    for name in NAMES:
        v = fs.get(name)
        if not isinstance(v, dict):
            err(f"fields.{name}: missing")
            continue
        if v.get("status") not in STATUSES:
            err(f"fields.{name}: status one of {STATUSES}")
        if not v.get("why"):
            err(f"fields.{name}: why")
        if v.get("status") == "confirmed":
            if v.get("value") not in VOCAB[name]:
                err(f"fields.{name}: confirmed value {v.get('value')!r} is not in vocab.json")
            if not sources_ok(v.get("sources")) or not from_eye_or_product(v["sources"]):
                err(f"fields.{name}: a confirmed value needs sources with 'photo...' or a URL")
        if v.get("value") is not None and v.get("value") not in VOCAB[name]:
            err(f"fields.{name}: {v['value']!r} is not a vocab class: value null, the name in text, and a vocabMissing entry")
        if v.get("text") and (name, v["text"]) not in missing_vocab:
            err(f"fields.{name}: text {v['text']!r} needs a vocabMissing entry {{field, text}}")
    ref, size, std = (fs.get(n) or {} for n in ("ref", "size", "standard"))
    if ref.get("status") == "confirmed" and ref.get("value") in VOCAB_DATA["refForm"]:
        form = VOCAB_DATA["refForm"][ref["value"]]
        for name, f in (("size", size), ("standard", std)):
            if f.get("status") == "confirmed" and f.get("value") != form[name]:
                err(f"fields.{name}: {f.get('value')} but the confirmed ref {ref['value']} is {form[name]} (vocab refForm)")
    cols = rec.get("colours") or {}
    for name in COLOURS:
        v = cols.get(name)
        if not isinstance(v, dict) or v.get("status") not in STATUSES:
            err(f"colours.{name}: {{value, status, sources, why}}")
            continue
        no_accent = name == "accentCap" and v.get("value") is None and (rec.get("accent") or {}).get("value") is False
        if v["status"] == "confirmed" and ((not HEX.match(str(v.get("value"))) and not no_accent) or not sources_ok(v.get("sources"))
                                           or not from_eye_or_product(v["sources"])):
            err(f"colours.{name}: a confirmed colour is #rrggbb with 'photo...' sources (accentCap: null on a board with no accent)")
        elif v["status"] == "confirmed" and not no_accent:          # since 2026-11-13: the class by eye, then its anchor
            cls = v.get("class")
            if cls not in COLOUR_CLASSES:
                err(f"colours.{name}: a confirmed colour names its class by eye ({', '.join(COLOUR_CLASSES)})")
            elif cls != "coloured" and v.get("value") != COLOUR_ANCHORS[cls]:
                err(f"colours.{name}: a {cls} part is its anchor {COLOUR_ANCHORS[cls]}, not the photo's pixels")
    accent = rec.get("accent") or {}
    if accent.get("status") not in STATUSES or (accent.get("status") == "confirmed" and not isinstance(accent.get("value"), bool)):
        err("accent: {value true/false, status, sources}")
    if accent.get("status") == "confirmed" and accent.get("value") is False and (cols.get("accentCap") or {}).get("value") is not None:
        err("colours.accentCap confirmed on a board with no accent")
    corners = rec.get("corners") or {}
    if corners.get("verdict") not in CORNER_VERDICTS or not corners.get("why"):
        err(f"corners: verdict one of {CORNER_VERDICTS}, and why")
    for who in ("t1", "r6"):
        if who in corners and corners[who] not in CORNER_VERDICTS:
            err(f"corners.{who}: one of {CORNER_VERDICTS}")
    if pid not in desk.step1 and corners.get("verdict") != "no-reading":
        err("corners: there is no step-1 reading for this photo (no-reading)")
    if any(isinstance(x, (list, float, int)) and not isinstance(x, bool) for x in corners.values()):
        err("corners: a verdict on the readers' corners only, never coordinates")
    caps = rec.get("caps") or {}
    if not set(caps.get("kinds") or ["?"]) <= set(CAP_KINDS):
        err(f"caps.kinds: from {CAP_KINDS}")
    told = {(d.get("field"), d.get("witness")) for d in rec.get("disagreements") or []}
    for d in rec.get("disagreements") or []:
        if not all(d.get(k) is not None for k in ("field", "witness", "theirs", "ours", "why")) or d["witness"] not in WITNESSES:
            err(f"disagreements: each {{field, witness ({'/'.join(WITNESSES)}), theirs, ours, why}}: {d}")
    for name, said in machine_views(desk, pid).items():
        mine = fs.get(name) or {}
        for who, theirs in said.items():
            trained = who in ("settled", "scene-label")
            differs = (mine.get("status") == "confirmed" and theirs != mine.get("value")) or (trained and mine.get("status") != "confirmed")
            if differs and (name, who) not in told:
                err(f"disagreements: {who} says {name}={theirs}, you say {mine.get('value')} ({mine.get('status')}): say why")
    return errors


def add(desk, path):
    rec = json.loads(Path(path).read_text() if path != "-" else sys.stdin.read())
    errors = validate(desk, rec)
    if errors:
        print("not added:\n  " + "\n  ".join(errors))
        sys.exit(1)
    with desk_lock(desk.root):
        earlier = desk.reviews().get(rec["id"])
        rec = {"id": rec["id"], "format": FORMAT, "at": datetime.datetime.now().astimezone().isoformat(timespec="seconds"),
               "reviewer": rec.get("reviewer", REVIEWER), "supersedes": earlier["at"] if earlier else None,
               **{k: v for k, v in rec.items() if k not in ("id", "format", "at", "reviewer", "supersedes")}}
        with (desk.root / "reviews.jsonl").open("a") as f:
            f.write(json.dumps(rec, ensure_ascii=False) + "\n")
    print(f"added {rec['id']}" + (f" (supersedes {earlier['at']})" if earlier else ""))


def stats(desk):
    latest = desk.reviews()
    print(f"reviewed {len(latest)} of {len(desk.scenes)}")
    use = Counter(r["usable"]["verdict"] for r in latest.values())
    print("usable:", dict(use))
    for r in latest.values():
        if r["usable"]["verdict"] == "drop":
            print(f"  dropped {r['id']}: {r['usable']['why']}")
    print("mask:", dict(Counter(r["mask"]["verdict"] for r in latest.values())))
    kept = [r for r in latest.values() if r["usable"]["verdict"] == "keep"]
    print("board identified:", dict(Counter(r["board"]["identified"] for r in kept)))
    print("by source:", dict(Counter(group_of(i) for i in latest)))
    for name in NAMES:
        print(f"  {name:9s}", dict(Counter(r["fields"][name]["status"] for r in kept)))
    for name in COLOURS:
        print(f"  {name:12s}", dict(Counter(r["colours"][name]["status"] for r in kept)))
    print("  accent      ", dict(Counter(r["accent"]["status"] for r in kept)))
    print("corners:", dict(Counter(r["corners"]["verdict"] for r in kept)))
    dis = Counter((d["witness"], d["field"]) for r in latest.values() for d in r.get("disagreements") or [])
    print("disagreements:", sum(dis.values()), dict(dis))
    miss = Counter((m["field"], m["text"]) for r in latest.values() for m in r.get("vocabMissing") or [])
    print("vocab missing:", dict(miss))


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--desk", default=str(DESK))
    ap.add_argument("--remote", default=REMOTE, help="where the labelled photos are (user@host:seetangent, or a local folder)")
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("pull")
    n = sub.add_parser("next")
    n.add_argument("n", type=int)
    n.add_argument("--ids", nargs="*")
    sub.add_parser("show").add_argument("id")
    for name in ("zoom", "sample"):
        z = sub.add_parser(name)
        z.add_argument("id")
        z.add_argument("box", type=float, nargs=4)
    sub.add_parser("add").add_argument("record")
    sub.add_parser("stats")
    sub.add_parser("mirror")
    a = ap.parse_args()
    root = Path(a.desk)
    if a.cmd == "pull":
        (root / "witness").mkdir(parents=True, exist_ok=True)
        rsync([f"{a.remote}/{f}" for f in sorted(WITNESS_FILES)], root / "witness")
        rsync([f"{a.remote}/real-photos/train/"], root / "train")
        pull_review_only(root, a.remote)
        return
    desk = Desk(root)
    if a.cmd == "next":
        ids, skipped = claim(desk, a.n, a.ids, labeller())
        for i, by in skipped.items():
            print(f"left out {i}: {by} has it (claims.jsonl)", file=sys.stderr)
        fetch_originals(desk, ids, a.remote)
        for i in ids:
            print(make_sheet(desk, i) / "summary.txt")
    elif a.cmd == "show":
        print((root / "sheets" / a.id / "summary.txt").read_text())
    elif a.cmd == "zoom":
        photo = desk.original(a.id)
        w, h = photo.size
        x0, y0, x1, y1 = a.box
        crop = photo.crop((round(x0 * w), round(y0 * h), round(x1 * w), round(y1 * h)))
        up = min(4.0, TILE_W / crop.size[0], TILE_H / crop.size[1])
        crop = crop.resize((round(crop.size[0] * up), round(crop.size[1] * up)), Image.LANCZOS)
        out = root / "sheets" / a.id / f"zoom-{x0:.2f}-{y0:.2f}-{x1:.2f}-{y1:.2f}.jpg"
        crop.save(out, quality=92)
        print(out, f"x{up:.1f}")
    elif a.cmd == "sample":
        photo = desk.original(a.id)
        w, h = photo.size
        x0, y0, x1, y1 = a.box
        px = np.asarray(photo.crop((round(x0 * w), round(y0 * h), round(x1 * w), round(y1 * h))), np.float32).reshape(-1, 3)
        med = np.median(px, 0)
        q1, q3 = np.percentile(px, 25, 0), np.percentile(px, 75, 0)
        print("median #" + "".join(f"{round(v):02x}" for v in med), f"IQR {np.round((q3 - q1) / 255, 3).tolist()} (0-1)", f"{len(px)} px")
    elif a.cmd == "add":
        add(desk, a.record)
    elif a.cmd == "stats":
        stats(desk)
    elif a.cmd == "mirror":
        if ":" in a.remote:                                 # the SSD on another Mac
            subprocess.run(["ssh", "-o", "BatchMode=yes", a.remote.split(":")[0], f"mkdir -p '{a.remote.split(':', 1)[1]}/real-photos/claude-review'"], check=True)
        else:                                               # run where the photos are (the MacBook Pro): --remote ~/seetangent
            Path(a.remote, "real-photos", "claude-review").mkdir(parents=True, exist_ok=True)
        rsync([str(root / "reviews.jsonl")], f"{a.remote}/real-photos/claude-review/")
        print("mirrored to", f"{a.remote}/real-photos/claude-review/reviews.jsonl")


if __name__ == "__main__":
    main()
