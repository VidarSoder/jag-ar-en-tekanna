"""A real photo's board fields settled from several witnesses: the big teacher (t1-large-dinov3), the
shipped-size reader as a second opinion (r6-m11), the catalogue's facts about the product in the photo,
the aligner's marks (does the layout's geometry fit the caps?) and, for the language, the key reader.

Every field comes out as {"value", "status", "sources", "why"}: status "confirmed" (trained on),
"uncertain" (left out) or "rejected" (a witness contradicts the others: the photo goes to review). The rules
were measured on the 65 public reference photos (both readers through read-step1.py, 2026-11-02):

| field | confirmed when | right there |
|---|---|---|
| ref, size, standard | t1 = r6, both at least BOTH_SURE, and the marks fit the layout (agreement at least MARKS) | 0.83 (most misses name a generic layout of the same shape: qmk:75_ansi for an Asus Azoth), 0.95, 0.92 |
| split | t1 = r6, both at least BOTH_SURE | 1.00 |
| language | t1 = r6, both at least LANGUAGE_SURE; or the key reader's legends pick it (legends.language_evidence) | 1.00 (23 of 23) |
| build, exposure, profile, model | only the catalogue (both readers share confident mistakes: build 0.71-0.80, exposure 0.71-0.79, profile 0.22-0.60) | |
| colours | t1's and r6's within COLOUR_AGREE (mean of RGB, 0-1) | |
| corners | t1's and r6's (each reader's best_corners) within CORNERS_AGREE (worst corner, share of the photo) and every heat map's peak holding PEAK_MASS | on the 317 public gold photos: 184 confirmed, t1's worst corner 0.031 off there (9 more than 0.1) |

The catalogue (catalog-labels.jsonl, joined to a photo through fetched.jsonl's id for its file) is a fact
about the product, but the photo may show another board: against two readers that agree it rejects (review);
with one reader it confirms; alone it confirms only the fields the readers cannot be trusted on.
"""

import json
from pathlib import Path

import numpy as np

PRIMARY, SECOND = "t1-large-dinov3", "r6-m11"
BOTH_SURE = 0.9
LANGUAGE_SURE = 0.97
MARKS = 0.8
COLOUR_AGREE = 0.08
CORNERS_AGREE = 0.02
PEAK_MASS = 0.5
QUAD_MARGIN = 0.02                                            # the peak's corners taken when their quad fits the mask this much better
GEOMETRY = ("ref", "size", "standard")                       # what the marks can check
TRUSTED = GEOMETRY + ("split", "language")                    # what the readers may confirm
CATALOGUE_ONLY = ("build", "exposure", "profile", "model")


class Catalogue:
    """The catalogue's facts per photo: fetched.jsonl maps a photo's file to its source id, catalog-labels.jsonl
    gives that id's labels (vocab indices) and the catalogue text they came from."""

    def __init__(self, fetched, labels, vocab):
        by_id = {}
        for line in Path(labels).read_text().splitlines():
            if line.strip():
                r = json.loads(line)
                if r["labels"]:
                    by_id[r["id"]] = {k: (vocab[k][v], r["from"].get(k, "")) for k, v in r["labels"].items() if k in vocab}
        self.by_photo = {}
        for line in Path(fetched).read_text().splitlines():
            if line.strip():
                r = json.loads(line)
                if r.get("file") and r["id"] in by_id:
                    self.by_photo[Path(r["file"]).stem] = by_id[r["id"]]

    def facts(self, photo_id):
        return self.by_photo.get(photo_id, {})


def best_corners(r):
    """A reader's corners: the soft-argmax, or the peak's window where its quad covers the reader's own mask
    better (read-step1.py's quadMaskIoU; on the 317 public gold photos it takes r6-m11's corners more than 0.1
    off from 88 photos to 80, and is neutral on the mean)."""
    q = r.get("quadMaskIoU")
    return r["cornersPeak"] if q and q["peak"] > q["soft"] + QUAD_MARGIN else r["corners"]


def rgb(h):
    return np.array([int(h[i:i + 2], 16) / 255 for i in (1, 3, 5)])


def unletterboxed(row, size):
    """A step-1 row read on a letterboxed copy of the photo (check-real.py's 512 px train/photos) with its
    corners as shares of the original photo of this size; a row read on the original comes back as it is."""
    side = row["size"]
    if list(side) == list(size) or side[0] != side[1]:
        return row
    w, h = size
    s = side[0] / max(w, h)
    nw, nh = round(w * s), round(h * s)
    ox, oy = (side[0] - nw) // 2, (side[0] - nh) // 2
    back = lambda pts: [[round((x * side[0] - ox) / nw, 4), round((y * side[0] - oy) / nh, 4)] for x, y in pts]   # noqa: E731
    readers = {name: {**r, "corners": back(r["corners"]), "cornersPeak": back(r["cornersPeak"])} for name, r in row["readers"].items()}
    return {**row, "size": list(size), "readers": readers}


def chain_reading(row, facts=None):
    """The reading the chain runs with: the teacher's corners, colours and names, but the second reader's
    language (the teacher is weaker there: 0.611 vs 0.712 on gold), and the catalogue's facts for the fields
    no reader is trusted on."""
    t, s = row["readers"][PRIMARY], row["readers"][SECOND]
    picked = dict(t["picked"], language=s["picked"]["language"])
    for name, (value, _) in (facts or {}).items():
        if name in CATALOGUE_ONLY:
            picked[name] = value
    return {"picked": picked, "sure": dict(t["sure"], language=s["sure"]["language"]), "colours": t["colours"], "corners": best_corners(t)}


def settle(row, facts=None, marks=None, language=None):
    """Every field of one photo: {name: {"value", "status", "sources", "why"}}. marks: pass 2's agreement for
    the layout the chain built (None before pass 2: geometry fields stay uncertain); language: the key
    reader's evidence (legends.language_evidence), or None."""
    t, s = row["readers"][PRIMARY], row["readers"][SECOND]
    facts = facts or {}
    out = {}
    for name in t["picked"]:
        a, b = t["picked"][name], s["picked"][name]
        sure = min(t["sure"][name], s["sure"][name])
        sources = {PRIMARY: [a, t["sure"][name]], SECOND: [b, s["sure"][name]]}
        fact = facts.get(name)
        if fact:
            sources["catalogue"] = [fact[0], fact[1]]
        value, status, why = (a if name != "language" else b), "uncertain", []
        if name in TRUSTED:
            need = LANGUAGE_SURE if name == "language" else BOTH_SURE
            readers_agree = agreed = a == b and sure >= need
            if name in GEOMETRY:
                sources["marks"] = marks
                if agreed and (marks is None or marks < MARKS):
                    agreed, why = False, why + [f"marks {marks}"]
            if name == "language" and language:
                sources["keys"] = language
                if language.get("strong"):                    # the caps' own legends decide between the languages
                    if readers_agree and language["pick"] != a:
                        status, why = "rejected", why + [f"readers {a}, legends {language['pick']}"]
                    else:
                        value, agreed = language["pick"], True
            if status != "rejected":
                if fact and readers_agree and fact[0] != value:
                    status, why = "rejected", why + [f"catalogue {fact[0]}, readers {value}"]
                elif fact and fact[0] in (a, b) and (name not in GEOMETRY or (marks or 0) >= MARKS):
                    value, status = fact[0], "confirmed"
                elif agreed:
                    status = "confirmed"
                elif a != b:
                    why.append(f"{a} or {b}")
                elif sure < need:
                    why.append(f"sure {sure}")
        elif name in CATALOGUE_ONLY and fact:
            value, status = fact[0], "confirmed"
        else:
            why.append("readers alone are not trusted here")
        out[name] = {"value": value, "status": status, "sources": sources, "why": why}
    out["colours"] = colours(t, s)
    out["corners"] = corners(t, s)
    return out


def colours(t, s):
    value, status = {}, {}
    for k, ca in t["colours"].items():
        cb = s["colours"].get(k)
        if ca and cb and np.abs(rgb(ca) - rgb(cb)).mean() <= COLOUR_AGREE:
            value[k] = "#" + "".join(f"{round(v * 255):02x}" for v in (rgb(ca) + rgb(cb)) / 2)
    return {"value": value, "status": "confirmed" if value else "uncertain", "sources": {PRIMARY: t["colours"], SECOND: s["colours"]},
            "why": [k for k in t["colours"] if k not in value]}


def corners(t, s):
    gap = float(np.linalg.norm(np.array(best_corners(t)) - np.array(best_corners(s)), axis=1).max())
    mass = min(t["peakMass"] + s["peakMass"])
    ok = gap <= CORNERS_AGREE and mass >= PEAK_MASS
    return {"value": best_corners(t), "status": "confirmed" if ok else "uncertain", "sources": {"gap": round(gap, 4), "peakMass": mass},
            "why": [] if ok else [f"gap {gap:.3f}, peak mass {mass}"]}
