"""Real photos labelled by the chain where it agrees with itself (eval/end-to-end/README.md): each photo
through step 1 and pass 2 (eval/end-to-end/chain.py), and the aligner's cap-top marks set against the keys
of the layout step 1 named, fitted to them. Where the two agree, the photo's reading is taken as a label;
where they do not, the photo goes to a review list. Never a gold or reference photo (a difference hash
within 6 bits of any, public or private, as check-real.py does).

    # 1. the chain on every photo of the real set (resumable; on the MacBook Pro, where the SSD is)
    python keyboard-from-photo/training/real/pseudo-labels.py judge --real <real photos> --reader r6-m11 --aligner a1 --keys k3 --private-hashes <file>
    # 2. the sets from what it found (cheap: thresholds can change without the networks)
    python keyboard-from-photo/training/real/pseudo-labels.py sets --real <real photos> --label r6-m11+a1+k3

<real photos> holds photos/ (the originals) and train/ (check-real.py's set: scenes.jsonl, 512 px photos and
masks). Both steps write into <real photos>/pseudo-<label>/:

- judged.jsonl: per photo, what the chain read and how well the marks and the layout agree (keysOnMarks:
  the share of the layout's keys with a mark within 0.3 of a key; marksOnKeys: the share of marks with a
  key; agreement: their mean), and every key: its place in the layout, the layout's legends, the key
  reader's reading, where the fit puts its cap top (shares of the photo), and whether a mark confirmed it;
- reader/: train/ again (photos and masks hard-linked) with step 1's layout, size and standard as labels
  where the photo agrees (READER_AGREE) and step 1 was sure (SURE) - for train-reader.py's --extra, with a
  fixed --share, in place of train/;
- keys/: a pass-2 set (photos/, boards/, scenes.jsonl, as synth/describe.py --variety keys makes them) of
  the photos that agree (KEYS_AGREE): only the keys a mark confirmed, each labelled with what the layout and
  the key reader both say (a legend where they differ is left unlabelled: "unsure"), its state complete,
  its cap colour where the key reader and step 1 agree; marks, pressed and worn left unlabelled - for
  train-keys.py's --keys, with a fixed --share;
- aligner/: the same photos and boards where the agreement is high (ALIGN_AGREE), every fitted key marked
  (the layout fills in the caps the aligner missed) - for train-aligner.py's --keys, with a fixed --share;
- review.jsonl: the photos where the chain disagrees with itself, worst first, and why.
"""

import argparse
import json
import os
import sys
import time
from pathlib import Path

import numpy as np
from PIL import Image

HERE = Path(__file__).resolve().parent
PART = HERE.parents[1]
sys.path.insert(0, str(PART / "eval" / "end-to-end"))
import chain  # noqa: E402
from builder import Builder  # noqa: E402
from vocab import VOCAB  # noqa: E402

GOLD = PART / "eval" / "gold"
SURE = 0.6                                                   # step 1 this sure of a name, on a photo that agrees: a label
READER_AGREE = 0.8                                           # agreement for step 1's labels
KEYS_AGREE = 0.6                                             # agreement for a photo's confirmed keys in the key set
ALIGN_AGREE = 0.85                                           # agreement (and each side 0.8) for every fitted key in the aligner set
REVIEW = 0.5                                                 # below this agreement a photo goes to review
COLOUR_AGREE = 0.08                                          # the key reader's cap colour and step 1's within this (mean of RGB, 0-1)


def dhash(photo, size=8):
    g = np.asarray(photo.convert("L").resize((size + 1, size), Image.BILINEAR), np.int16)
    return int("".join("1" if b else "0" for b in (g[:, 1:] > g[:, :-1]).ravel()), 2)


def gold_hashes(private_hashes=None):
    """Every gold photo's difference hash: the public ones from their files, the private ones from the files
    when this Mac has them (eval/gold/private), else from a hash file made where they are."""
    gold = json.loads((GOLD / "gold.json").read_text())
    out = [dhash(Image.open(GOLD / e["photo"])) for e in gold["keyboards"] + gold["wide"] if (GOLD / e["photo"]).exists()]
    private = [e for e in gold.get("private", []) if (GOLD / e["photo"]).exists()]
    if len(private) == len(gold.get("private", [])):
        return out + [dhash(Image.open(GOLD / e["photo"])) for e in private]
    if not private_hashes:
        sys.exit("the private gold photos are not here: give --private-hashes (id -> difference hash, made where they are)")
    known = json.loads(Path(private_hashes).read_text())
    missing = [e["id"] for e in gold["private"] if e["id"] not in known]
    if missing:
        sys.exit(f"--private-hashes lacks {len(missing)} private gold photos, e.g. {missing[:3]}")
    return out + list(known.values())


def like_gold(photo, hashes):
    h = dhash(photo)
    return min(bin(h ^ g).count("1") for g in hashes) <= 6


def judge(a):
    real = Path(a.real)
    readers = chain.Readers(a.reader, a.aligner, a.keys)
    out = real / f"pseudo-{readers.label}"
    out.mkdir(exist_ok=True)
    rows = [json.loads(line) for line in (real / "train" / "scenes.jsonl").read_text().splitlines() if line.strip()]
    if a.limit:
        rows = rows[:a.limit]
    judged = out / "judged.jsonl"
    done = {json.loads(line)["id"] for line in judged.read_text().splitlines()} if judged.exists() else set()
    hashes = gold_hashes(a.private_hashes)
    started, n = time.time(), 0
    with Builder() as builder, judged.open("a") as f:
        for row in rows:
            if row["id"] in done:
                continue
            photo = Image.open(real / "photos" / f"{row['id']}.jpg").convert("RGB")
            if like_gold(photo, hashes):
                f.write(json.dumps({"id": row["id"], "verdict": "gold"}) + "\n")
                continue
            try:
                got = chain.run(photo, readers, builder, pass2=True, outline=False)
            except Exception as err:                         # noqa: BLE001 - a photo the chain cannot read is said and skipped
                f.write(json.dumps({"id": row["id"], "verdict": "failed", "why": f"{type(err).__name__}: {err}"[:300]}) + "\n")
                continue
            w, h = photo.size
            share = lambda q: (np.asarray(q, float) / [w, h]).round(5).tolist()   # noqa: E731
            keys = [{"i": k["index"], "u": k["u"], "main": k["layoutMain"], "shift": k["layoutShift"], "cap": k["cap"],
                     **({"top": share(k["fitQuad"]), "onMark": k["onMark"]} if "fitQuad" in k else {}),
                     **({"read": k["read"]} if "read" in k else {})} for k in got["keys"]]
            f.write(json.dumps({"id": row["id"], "size": [w, h], "picked": got["reading"]["picked"], "sure": got["reading"]["sure"],
                                "colours": got["reading"]["colours"], "corners": share(got["reading"]["cornersPx"]),
                                "caseMm": [round(v, 2) for v in got["case"]], **got.get("secondPass", {"fit": False}), "keys": keys},
                               ensure_ascii=False) + "\n")
            f.flush()
            n += 1
            if n % 25 == 0:
                print(f"{n} judged, {(time.time() - started) / n:.1f} s each", flush=True)
    print(f"done: {n} judged in {time.time() - started:.0f} s; {out / 'judged.jsonl'}")


def link(src, dst):
    """dst as a hard link to src (the same SSD; survives rsync as a file), else a copy."""
    dst.parent.mkdir(parents=True, exist_ok=True)
    if dst.exists():
        return
    try:
        os.link(src, dst)
    except OSError:
        import shutil
        shutil.copyfile(src, dst)


def rgb(h):
    return np.array([int(h[i:i + 2], 16) / 255 for i in (1, 3, 5)])


def key_label(k):
    """A confirmed key's labels for the key reader: each legend where the layout and the key reader say the
    same (blank counts), else unsure; its cap colour where the key reader's and step 1's agree (their mean)."""
    read = k.get("read") or {}
    shows, unsure = {}, ["pressed", "worn", "marks", "legendColour"]
    for which in ("main", "shift"):
        said = (read.get(which) or [None])[0]
        if said is not None and said == (k[which] or ""):
            shows[which] = said
        else:
            unsure.append(which)
    cap = None
    if read.get("cap") and k.get("cap") and np.abs(rgb(read["cap"]) - rgb(k["cap"])).mean() <= COLOUR_AGREE:
        cap = "#" + "".join(f"{round(v * 255):02x}" for v in (rgb(read["cap"]) + rgb(k["cap"])) / 2)
    else:
        unsure.append("cap")
    return {"index": k["i"], "u": k["u"], "legend": {"main": k["main"], "shift": k["shift"]}, "shows": shows, "state": "complete",
            "kind": "key", "pressed": False, "marks": [], "cap": cap, "legendColour": None, "unsure": unsure}


def letterboxed(corners, size, side=512):
    """Corners (shares of the photo) in check-real.py's 512 px letterboxed square (shares of it)."""
    w, h = size
    s = side / max(w, h)
    ox, oy = (side - round(w * s)) // 2, (side - round(h * s)) // 2
    return [[round((x * w * s + ox) / side, 5), round((y * h * s + oy) / side, 5)] for x, y in corners]


def sets(a):
    real = Path(a.real)
    out = real / f"pseudo-{a.label}"
    judged = [json.loads(line) for line in (out / "judged.jsonl").read_text().splitlines() if line.strip()]
    by_id = {j["id"]: j for j in judged}
    train = [json.loads(line) for line in (real / "train" / "scenes.jsonl").read_text().splitlines() if line.strip()]
    tally = {"photos": len(train), "judged": len(judged), "gold": 0, "failed": 0, "readerLabelled": 0, "keysPhotos": 0, "keysKeys": 0,
             "alignerPhotos": 0, "review": 0, "conflicts": 0}
    reader_rows, key_rows, align_rows, review = [], [], [], []
    for row in train:
        j = by_id.get(row["id"])
        if j is None or j.get("verdict") in ("gold", "failed"):
            if j is not None:
                tally[j["verdict"]] += 1
            if j is None or j["verdict"] == "failed":       # not judged yet, or unreadable: as check-real left it
                reader_rows.append(row)
            continue
        agree, fitted = j.get("agreement", 0.0), j.get("fit", False)
        why = []
        if not fitted:
            why.append("no fit")
        elif agree < REVIEW:
            why.append(f"agreement {agree}")
        if j["sure"]["ref"] < 0.3:
            why.append(f"layout unsure {j['sure']['ref']}")
        labels = dict(row.get("labels") or {})
        if fitted and agree >= READER_AGREE and j.get("keysOnMarks", 0) >= 0.75 and j.get("marksOnKeys", 0) >= 0.75:
            for name in ("ref", "size", "standard"):
                if j["sure"][name] < SURE:
                    continue
                want = VOCAB[name].index(j["picked"][name])
                if name in labels and labels[name] != want:   # the catalogue says otherwise: a person should look
                    why.append(f"{name}: catalogue {VOCAB[name][labels[name]]}, chain {j['picked'][name]}")
                    tally["conflicts"] += 1
                    labels.pop(name)
                    continue
                labels.setdefault(name, want)
            if any(n in labels and n not in (row.get("labels") or {}) for n in ("ref", "size", "standard")):
                tally["readerLabelled"] += 1
        reader_rows.append({**row, "labels": labels})
        if why:
            review.append({"id": row["id"], "agreement": agree, "why": why, "picked": j["picked"], "sure": j["sure"]})
        if not fitted or agree < KEYS_AGREE:
            continue
        seed = row["seed"]
        confirmed = [k for k in j["keys"] if k.get("onMark") and k.get("read")]
        board = {"seed": seed, "id": row["id"], "pseudo": a.label, "sizeMm": j["caseMm"][:2], "picked": j["picked"],
                 "keys": [key_label(k) for k in j["keys"]]}
        board["keys"] = sorted(board["keys"], key=lambda k: k["index"])
        scene = {"id": row["id"], "seed": seed, "corners": j["corners"],
                 "keys": [{"i": k["i"], "top": k["top"], "seen": 1.0} for k in confirmed]}
        in_keys = len(confirmed) >= 10
        in_aligner = agree >= ALIGN_AGREE and j["keysOnMarks"] >= 0.8 and j["marksOnKeys"] >= 0.8
        if in_keys:
            key_rows.append(scene)
            tally["keysKeys"] += len(confirmed)
        if in_aligner:
            align_rows.append({**scene, "keys": [{"i": k["i"], "top": k["top"], "seen": 1.0} for k in j["keys"] if "top" in k]})
        if in_keys or in_aligner:
            link(real / "photos" / f"{row['id']}.jpg", out / "keys" / "photos" / f"{row['id']}.jpg")
            (out / "keys" / "boards").mkdir(parents=True, exist_ok=True)
            (out / "keys" / "boards" / f"{seed}.json").write_text(json.dumps(board, ensure_ascii=False))
    for row in reader_rows:
        for kind, ext in (("photos", "jpg"), ("masks", "png")):
            link(real / "train" / kind / f"{row['id']}.{ext}", out / "reader" / kind / f"{row['id']}.{ext}")
    (out / "reader").mkdir(exist_ok=True)
    (out / "reader" / "scenes.jsonl").write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in reader_rows))
    (out / "keys").mkdir(exist_ok=True)
    (out / "keys" / "scenes.jsonl").write_text("".join(json.dumps(r) + "\n" for r in key_rows))
    (out / "aligner").mkdir(exist_ok=True)                   # the key set's photos and boards, its own scene rows
    for kind in ("photos", "boards"):
        target = out / "aligner" / kind
        if not target.exists():
            target.symlink_to(Path("..") / "keys" / kind)
    (out / "aligner" / "scenes.jsonl").write_text("".join(json.dumps(r) + "\n" for r in align_rows))
    review.sort(key=lambda r: r["agreement"])
    (out / "review.jsonl").write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in review))
    tally.update(keysPhotos=len(key_rows), alignerPhotos=len(align_rows), review=len(review),
                 thresholds={"sure": SURE, "readerAgree": READER_AGREE, "keysAgree": KEYS_AGREE, "alignAgree": ALIGN_AGREE, "review": REVIEW})
    (out / "sets.json").write_text(json.dumps(tally, indent=1) + "\n")
    print(json.dumps(tally))


def main():
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="step", required=True)
    j = sub.add_parser("judge")
    j.add_argument("--real", required=True)
    j.add_argument("--reader", default="r6-m11")
    j.add_argument("--aligner", default="a1")
    j.add_argument("--keys", default="k3")
    j.add_argument("--private-hashes", help="id -> difference hash of each private gold photo, when they are not on this Mac")
    j.add_argument("--limit", type=int)
    s = sub.add_parser("sets")
    s.add_argument("--real", required=True)
    s.add_argument("--label", default="r6-m11+a1+k3")
    a = ap.parse_args()
    (judge if a.step == "judge" else sets)(a)


if __name__ == "__main__":
    main()
