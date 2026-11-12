"""Audits the gold set: every entry's files, mask, corners and answers, near duplicates, and the
answers the trained readers dispute. Prints a summary and writes the flags, one line per photo and
problem, for a look by eye. It changes nothing.

    mug-from-photo/training/.venv/bin/python keyboard-from-photo/eval/gold/audit-gold.py --out <dir>
        [--runs t3,t2-real-last,t2-real,t1-large-dinov3,r6-m11]

Checks:
- files: photo, mask and answers exist; the mask is the photo's size; the photo's longest side is at
  most 1920 px and it carries no EXIF.
- mask: covers 2-95 % of the photo; one piece (a split board may have two); no holes over 1 %; does
  not run off the frame (a cut-off board belongs in `removed`).
- corners: four points inside the photo, in order (back-left, back-right, front-right, front-left
  turn one way round), the quad mostly on the mask and covering most of it.
- answers: every name is in the vocab; size and standard agree with the ref's form; language and
  standard agree (en-US is ANSI; de, fr, sv, nb, en-GB are ISO, except the boards in MIXED_LEGENDS; a JIS board is ja-JP);
  colours are #rrggbb.
- duplicates: two entries whose photos are near the same (difference hash).
- disputes: a field where the runs all read the same value and gold says another; a mask the best
  run's overlaps by under 0.85; corners off by over 0.06.
"""

import argparse
import collections
import json
from pathlib import Path

import numpy as np
from PIL import Image
from scipy import ndimage

HERE = Path(__file__).resolve().parent
PART = HERE.parents[1]
VOCAB = json.loads((PART / "training" / "reader" / "vocab.json").read_text())
RUNS = PART / "training" / "runs"
FIELDS = ("ref", "language", "standard", "size", "profile", "build", "exposure", "split")
SAME_KEYS = {"catalog:ibm-model-m-101": "qmk:fullsize_ansi_wkl"}
ISO_LANGS = ("de-DE", "fr-FR", "sv-SE", "nb-NO", "en-GB")
# Boards whose legends really are another region's than their arrangement, checked on the photo (2026-11-12)
MIXED_LEGENDS = {
    "apple-keyboard-ii-mitsumi": "UK legends (pound on 3) on Apple's ANSI shapes: wide Return, long left shift",
    "logitech-k270-computer-keyboard": "US-International legends (@ on 2, euro on 5) on ISO shapes: tall Enter, short left shift",
}


def dhash(path, n=16):
    with Image.open(path) as im:
        a = np.asarray(im.convert("L").resize((n + 1, n), Image.BILINEAR), dtype=np.int16)
    return int("".join("1" if b else "0" for b in (a[:, 1:] > a[:, :-1]).ravel()), 2)


def photo_path(entry):
    return HERE / entry["photo"]


def file_checks(entry, answer):
    why = []
    p = photo_path(entry)
    if not p.exists():
        return ["photo missing"], None
    with Image.open(p) as im:
        size = im.size
        if max(size) > 1920:
            why.append(f"photo {size[0]}x{size[1]}, over 1920 px")
        if len(im.getexif()):
            why.append("photo carries EXIF")
    mask_file = p.parent.parent / "masks" / f"{entry['id']}.png"
    if not mask_file.exists():
        return why + ["mask missing"], None
    m = np.asarray(Image.open(mask_file).convert("L")) > 127
    if (m.shape[1], m.shape[0]) != size:
        why.append(f"mask {m.shape[1]}x{m.shape[0]}, photo {size[0]}x{size[1]}")
    if answer is None:
        why.append("answers missing")
    return why, m


def mask_checks(m, answer):
    why = []
    area = m.mean()
    if area < 0.02 or area > 0.95:
        why.append(f"mask covers {area:.1%} of the photo")
    labels, n = ndimage.label(m)
    split = ((answer or {}).get("reading") or {}).get("split")
    if n > 1:
        sizes = np.sort(np.bincount(labels.ravel())[1:])[::-1]
        kept = sizes[:2].sum() if split == "split" else sizes[0]
        if kept / sizes.sum() < 0.97:
            why.append(f"mask in {n} pieces (main {kept / sizes.sum():.0%})")
    filled = ndimage.binary_fill_holes(m)
    if m.sum() and (filled.sum() - m.sum()) / m.sum() > 0.01:
        why.append(f"holes: {(filled.sum() - m.sum()) / m.sum():.1%} of the mask")
    edges = [name for name, e in (("top", m[0]), ("bottom", m[-1]), ("left", m[:, 0]), ("right", m[:, -1]))
             if e.mean() > 0.01]
    if edges:
        why.append(f"mask runs off the frame ({', '.join(edges)})")
    return why


def quad_mask(corners, shape):
    from PIL import ImageDraw
    h, w = shape
    im = Image.new("L", (w, h), 0)
    ImageDraw.Draw(im).polygon([(x * w, y * h) for x, y in corners], fill=255)
    return np.asarray(im) > 127


def corner_checks(answer, m):
    why = []
    c = answer.get("corners")
    if not c or len(c) != 4:
        return ["corners missing or not four"]
    if any(not (-0.01 <= v <= 1.01) for p in c for v in p):
        why.append("a corner lies outside the photo")
    # signed turns: all one way round, and clockwise on screen (back-left, back-right, front-right, front-left)
    def cross(u, v):
        return u[0] * v[1] - u[1] * v[0]
    turns = [cross(np.subtract(c[(i + 1) % 4], c[i]), np.subtract(c[(i + 2) % 4], c[(i + 1) % 4])) for i in range(4)]
    if not (all(t > 0 for t in turns) or all(t < 0 for t in turns)):
        why.append("corners do not make a convex quad in order")
    elif all(t < 0 for t in turns):
        why.append("corners go round the wrong way (front and back swapped?)")
    if m is not None and m.any():
        q = quad_mask(c, m.shape)
        if q.sum():
            on = (q & m).sum() / q.sum()
            cover = (q & m).sum() / m.sum()
            if on < 0.9:
                why.append(f"only {on:.0%} of the corners' quad lies on the mask")
            if cover < 0.6:
                why.append(f"the corners' quad covers {cover:.0%} of the mask")
    return why


def answer_checks(answer):
    why = []
    r = answer.get("reading") or {}
    for f in FIELDS:
        v = r.get(f)
        if v is not None and v not in VOCAB["lists"][f]:
            why.append(f"{f} '{v}' is not in the vocab")
    ref, size, std, lang = r.get("ref"), r.get("size"), r.get("standard"), r.get("language")
    form = VOCAB["refForm"].get(ref) if ref else None
    if form:
        if size and form["size"] != size:
            why.append(f"size {size}, but {ref} is {form['size']}")
        if std and form["standard"] != std:
            why.append(f"standard {std}, but {ref} is {form['standard']}")
    if answer.get("id") in MIXED_LEGENDS:
        pass
    elif lang == "en-US" and std == "iso":
        why.append("en-US legends on an ISO board")
    elif lang in ISO_LANGS and std == "ansi":
        why.append(f"{lang} legends on an ANSI board")
    if std == "jis" and lang not in (None, "ja-JP"):
        why.append(f"{lang} legends on a JIS board")
    for k, v in (r.get("colours") or {}).items():
        if v is not None and not (isinstance(v, str) and len(v) == 7 and v[0] == "#"):
            why.append(f"colour {k} '{v}' is not #rrggbb")
    for f in FIELDS:
        if r.get(f) is None and f not in ("language", "ref", "profile", "build") :
            why.append(f"{f} is null")
    return why


def disputes(runs):
    """Per photo: fields every run reads alike and gold answers otherwise; the best run's mask and corners."""
    rows = {}
    for run in runs:
        d = json.loads((RUNS / run / "gold-scores.json").read_text())
        for p in d["photos"]:
            rows.setdefault(p["id"], {})[run] = p
    out = {}
    for pid, by in rows.items():
        why = []
        if len(by) == len(runs):
            ans = next(iter(by.values()))["answer"]
            for f in FIELDS:
                want = ans.get(f)
                reads = {SAME_KEYS.get(p["read"].get(f), p["read"].get(f)) for p in by.values()}
                if want is not None and len(reads) == 1:
                    got = reads.pop()
                    if got is not None and got != SAME_KEYS.get(want, want):
                        why.append(f"{f}: gold '{want}', all {len(runs)} runs read '{got}'")
        best = by.get(runs[0])
        if best:
            if best.get("maskIoU") is not None and best["maskIoU"] < 0.85:
                why.append(f"{runs[0]}'s mask overlaps gold's by {best['maskIoU']:.2f}")
            if best.get("cornerErr") is not None and best["cornerErr"] > 0.06:
                why.append(f"{runs[0]}'s corners are {best['cornerErr']:.3f} off gold's")
        out[pid] = why
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True)
    ap.add_argument("--runs", default="t3,t2-real-last,t2-real,t1-large-dinov3,r6-m11")
    a = ap.parse_args()
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    gold = json.loads((HERE / "gold.json").read_text())
    entries = [(s, e) for s in ("keyboards", "wide", "private") for e in gold[s]]
    dispute = disputes(a.runs.split(","))
    flags, hashes, kinds = [], {}, collections.Counter()

    def flag(s, e, kind, why):
        for w in why:
            flags.append({"id": e["id"], "set": s, "kind": kind, "why": w})
            kinds[kind] += 1

    for s, e in entries:
        af = HERE / "answers" / f"{e['id']}.json"
        answer = json.loads(af.read_text()) if af.exists() else None
        if s == "private" and not photo_path(e).exists():
            flag(s, e, "files", ["private photo not reachable (link missing?)"])
            continue
        why, m = file_checks(e, answer)
        flag(s, e, "files", why)
        if m is not None:
            flag(s, e, "mask", mask_checks(m, answer))
        if answer:
            flag(s, e, "corners", corner_checks(answer, m))
            flag(s, e, "answers", answer_checks(answer))
        flag(s, e, "disputed", dispute.get(e["id"], []))
        if photo_path(e).exists():
            hashes[e["id"]] = dhash(photo_path(e))
    ids = list(hashes)
    for i, x in enumerate(ids):
        for y in ids[i + 1:]:
            d = bin(hashes[x] ^ hashes[y]).count("1")
            if d <= 12:                                  # of 256 bits: keyboard photos all look alike to a coarser hash
                e = next(e for s, e in entries if e["id"] == x)
                flags.append({"id": x, "set": "", "kind": "duplicate", "why": f"near the same photo as {y} ({d} bits)"})
                kinds["duplicate"] += 1
    (out / "gold-flags.jsonl").write_text("".join(json.dumps(f) + "\n" for f in flags))
    flagged = sorted({f["id"] for f in flags})
    (out / "gold-flagged-ids.txt").write_text("\n".join(flagged) + "\n")
    (out / "gold-hashes.json").write_text(json.dumps({k: f"{v:016x}" for k, v in hashes.items()}))
    print(f"{len(entries)} entries, {len(flags)} flags on {len(flagged)} photos: {dict(kinds)}")


if __name__ == "__main__":
    main()
