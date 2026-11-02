"""Real photos labelled by several witnesses (training/real/labelling/): step 1 by the big teacher
(t1-large-dinov3) with r6-m11 as a second opinion and the catalogue's facts, the layout's geometry checked by
the aligner's cap-top marks, the language by the caps' own legends, and every legend on a ladder (the layout
expects it, the key reader confirms it, an independent reader settles a dispute). Every value keeps its
sources and a status, and only what is confirmed is trained on. Never a gold or reference photo (a difference
hash within 6 bits of any, public or private, as check-real.py does).

    # 1. step 1 by both readers, on the RTX 5070 (read-step1.py), copied next to the real photos
    python keyboard-from-photo/training/real/read-step1.py --photos <real photos>/train/photos --out <step1.jsonl>
    # 2. the rest of the chain from those readings (resumable; on the MacBook Pro, where the SSD is)
    python keyboard-from-photo/training/real/pseudo-labels.py judge --real <real photos> --step1 <step1.jsonl> \
        --aligner a1 --keys k3 --private-hashes <file> [--catalogue <catalog-labels.jsonl>]
    # 3. the disputed keys read by the independent reader (on the 5070; labelling/bench-readers.py chose it)
    python keyboard-from-photo/training/real/labelling/bench-readers.py read --crops <real photos>/pseudo-<label>/disputes --list keys.jsonl --model <model>
    # 4. the sets from what they found (cheap: thresholds can change without the networks)
    python keyboard-from-photo/training/real/pseudo-labels.py sets --real <real photos> --label <label> [--independent <model>]
    # 5. every settled value kept for good, and the photos that are complete
    python keyboard-from-photo/training/real/pseudo-labels.py settled --real <real photos> [--independent <model>]

<real photos> holds photos/ (the originals), train/ (check-real.py's set: scenes.jsonl, 512 px photos and
masks) and fetched.jsonl (each photo's source id, which joins it to the catalogue). Both steps write into
<real photos>/pseudo-<label>/ (label: t1+r6+a1+k3):

- judged.jsonl: per photo the settled fields (labelling/fields.py: value, status, sources, why), the
  language's evidence from the legends, the marks' agreement with the layout, and every key: its place,
  the legends the layout expects, the key reader's reading, where the fit puts its cap top (shares of the
  photo), whether a mark confirmed it, and its legends on the ladder (labelling/legends.py);
- disputes/: the disputed keys' crops and keys.jsonl, for the independent reader (its answers come back as
  disputes/read-<model>.jsonl);
- reader/: train/ again (photos and masks hard-linked) with every confirmed field as a label, the colours
  both readers agree on, and the corners where both readers put them (as shares of the 512 px square) - for
  train-reader.py's --extra, with a fixed --share, in place of train/;
- keys/: a pass-2 set (photos/, boards/, scenes.jsonl) of the photos whose marks fit the layout (KEYS_AGREE):
  the keys a mark confirmed, each legend labelled where the ladder confirmed it (so a changed cap is labelled
  as what is on it), everything else unsure - for train-keys.py's --keys, with a fixed --share;
- aligner/: the same photos and boards where the agreement is high (ALIGN_AGREE), every fitted key marked -
  for train-aligner.py's --keys, with a fixed --share;
- review.jsonl: the photos where a witness contradicts the others, or the chain disagrees with itself, and why;
- labels-settled.jsonl: per photo every field and every placed key's legends, "final" (with its sources) or
  "open" (never filled in; it waits for a later round, e.g. labelling/claude-reads.py), a value final once
  staying final; complete.jsonl: the photos whose placed keys are all settled and whose board fields
  (BOARD_FIELDS) are all final.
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
sys.path.insert(0, str(HERE))
import chain  # noqa: E402
import matching  # noqa: E402
from builder import Builder  # noqa: E402
from labelling import fields, legends  # noqa: E402
from vocab import VOCAB  # noqa: E402

GOLD = PART / "eval" / "gold"
KEYS_AGREE = 0.6                                             # agreement for a photo's confirmed keys in the key set
ALIGN_AGREE = 0.85                                           # agreement (and each side 0.8) for every fitted key in the aligner set
REVIEW = 0.5                                                 # below this agreement a photo goes to review
COLOUR_AGREE = 0.08                                          # the key reader's cap colour and step 1's within this (mean of RGB, 0-1)
CANDIDATE = 0.05                                             # a language either reader gives this much: a candidate the legends may pick
CROP_HEIGHT, CROP_MARGIN, CROP_ASPECT = 128, 1.15, 4.0       # a disputed key's crop, as bench-readers.py cuts the references'
LABEL = "t1+r6+a1+k3"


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


def cut_key(photo, quad):
    """A key's cap top (a quad in photo px, back-left first) and a little round it, straightened at its own
    shape (CROP_HEIGHT px high), for the independent reader."""
    q = np.asarray(quad, float)
    c = q.mean(0)
    q = c + (q - c) * CROP_MARGIN
    bw = (np.linalg.norm(q[1] - q[0]) + np.linalg.norm(q[2] - q[3])) / 2
    bh = (np.linalg.norm(q[3] - q[0]) + np.linalg.norm(q[2] - q[1])) / 2
    w = int(round(CROP_HEIGHT * min(CROP_ASPECT, max(1 / CROP_ASPECT, bw / max(bh, 1e-6)))))
    m = matching.homography([[0, 0], [w, 0], [w, CROP_HEIGHT], [0, CROP_HEIGHT]], q)   # crop px -> photo px
    return photo.transform((w, CROP_HEIGHT), Image.PERSPECTIVE, tuple(m.ravel()[:8]), Image.BICUBIC, fillcolor=(128, 128, 128))


def candidates(row, chosen):
    """The languages the legends may pick between: the chain's, and any either reader gives CANDIDATE or more."""
    out = [chosen]
    for reader in (fields.SECOND, fields.PRIMARY):
        for lang, p in row["readers"][reader]["top"]["language"]:
            if p >= CANDIDATE and lang not in out:
                out.append(lang)
    return out


def alternatives(builder, reading, keys, langs):
    """{language: {key index: [main, shift]}}: what each candidate language prints on the chain's layout
    (a language whose layout has other keys is left out)."""
    chosen = reading["picked"]["language"]
    out = {chosen: {k["index"]: [k["layoutMain"], k["layoutShift"]] for k in keys}}
    for lang in langs[1:]:
        try:
            full, _ = builder.expand(chain.read_photo.describe(builder, dict(reading["picked"], language=lang), reading["colours"], LABEL))
        except (ValueError, RuntimeError):
            continue
        if len(full["keys"]) == len(keys):
            out[lang] = {i: [(k.get("legend") or {}).get("main") or "", (k.get("legend") or {}).get("shift") or ""]
                         for i, k in enumerate(full["keys"])}
    return out


def judge(a):
    real = Path(a.real)
    out = real / f"pseudo-{LABEL}"
    (out / "disputes" / "crops").mkdir(parents=True, exist_ok=True)
    step1 = {r["id"]: r for r in map(json.loads, Path(a.step1).open()) if "readers" in r}
    catalogue = fields.Catalogue(real / "fetched.jsonl", a.catalogue, VOCAB) if a.catalogue else None
    readers = chain.Readers(LABEL, a.aligner, a.keys, load_reader=False)
    rows = [json.loads(line) for line in (real / "train" / "scenes.jsonl").read_text().splitlines() if line.strip()]
    rows = rows[:a.limit] if a.limit else rows
    judged = out / "judged.jsonl"
    done = {json.loads(line)["id"] for line in judged.read_text().splitlines()} if judged.exists() else set()
    hashes = gold_hashes(a.private_hashes)
    started, n = time.time(), 0
    with Builder() as builder, judged.open("a") as f, (out / "disputes" / "keys.jsonl").open("a") as disputes:
        for row in rows:
            if row["id"] in done:
                continue
            photo = Image.open(real / "photos" / f"{row['id']}.jpg").convert("RGB")
            if like_gold(photo, hashes):
                f.write(json.dumps({"id": row["id"], "verdict": "gold"}) + "\n")
                continue
            s1 = step1.get(row["id"])
            if s1 is None:
                f.write(json.dumps({"id": row["id"], "verdict": "unread"}) + "\n")
                continue
            s1 = fields.unletterboxed(s1, photo.size)
            facts = catalogue.facts(row["id"]) if catalogue else {}
            reading = fields.chain_reading(s1, facts)
            try:
                got = chain.run(photo, readers, builder, pass2=True, outline=False, reading=reading)
                alts = alternatives(builder, reading, got["keys"], candidates(s1, reading["picked"]["language"]))
            except Exception as err:                         # noqa: BLE001 - a photo the chain cannot read is said and skipped
                f.write(json.dumps({"id": row["id"], "verdict": "failed", "why": f"{type(err).__name__}: {err}"[:300]}) + "\n")
                continue
            w, h = photo.size
            share = lambda q: (np.asarray(q, float) / [w, h]).round(5).tolist()   # noqa: E731
            keys = [{"i": k["index"], "u": k["u"], "main": k["layoutMain"], "shift": k["layoutShift"], "cap": k["cap"],
                     **({"top": share(k["fitQuad"]), "onMark": k["onMark"]} if "fitQuad" in k else {}),
                     **({"read": k["read"]} if "read" in k else {})} for k in got["keys"]]
            second = got.get("secondPass", {"fit": False})
            evidence = legends.language_evidence(keys, alts)
            settled = fields.settle(s1, facts, second.get("agreement") if second.get("fit") else None, evidence)
            lang = settled["language"]
            if lang["value"] in alts and lang["value"] != reading["picked"]["language"]:   # the caps' language: what they should print
                for k in keys:
                    k["main"], k["shift"] = alts[lang["value"]][k["i"]]
            for k in keys:
                if not k.get("onMark") or "read" not in k:
                    continue
                same_everywhere = len({tuple(alt.get(k["i"], ())) for alt in alts.values()}) == 1
                k["layoutOk"] = lang["status"] == "confirmed" or same_everywhere
                k["legends"] = legends.ladder(k, k["layoutOk"])
                if any(v["status"] == "disputed" for v in k["legends"].values()):
                    name = f"{row['id']}--{k['i']}.png"
                    cut_key(photo, got["keys"][k["i"]]["fitQuad"]).save(out / "disputes" / "crops" / name)
                    disputes.write(json.dumps({"board": row["id"], "key": k["i"], "crop": name, "main": k["main"], "shift": k["shift"]},
                                              ensure_ascii=False) + "\n")
            f.write(json.dumps({"id": row["id"], "size": [w, h], "fields": settled, "picked": reading["picked"], "colours": reading["colours"],
                                "corners": share(got["reading"]["cornersPx"]), "caseMm": [round(v, 2) for v in got["case"]],
                                "languageEvidence": evidence, **second, "keys": keys}, ensure_ascii=False) + "\n")
            f.flush()
            disputes.flush()
            n += 1
            if n % 25 == 0:
                print(f"{n} judged, {(time.time() - started) / n:.1f} s each", flush=True)
    print(f"done: {n} judged in {time.time() - started:.0f} s; {judged}")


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


def key_label(k, ladder):
    """A confirmed key's labels for the key reader: each legend the ladder confirmed (the layout's, or what is
    on a changed cap), the rest unsure; its cap colour where the key reader's and step 1's agree (their mean)."""
    read = k.get("read") or {}
    shows = {which: v["value"] for which, v in ladder.items() if v["status"] == "confirmed"}
    unsure = ["pressed", "worn", "marks", "legendColour"] + [which for which in legends.WHICH if which not in shows]
    cap = None
    if read.get("cap") and k.get("cap") and np.abs(rgb(read["cap"]) - rgb(k["cap"])).mean() <= COLOUR_AGREE:
        cap = "#" + "".join(f"{round(v * 255):02x}" for v in (rgb(read["cap"]) + rgb(k["cap"])) / 2)
    else:
        unsure.append("cap")
    return {"index": k["i"], "u": k["u"], "legend": {which: shows.get(which, "") for which in legends.WHICH}, "shows": shows,
            "state": "complete", "kind": "key", "pressed": False, "marks": [], "cap": cap, "legendColour": None, "unsure": unsure}


def letterboxed(corners, size, side=512):
    """Corners (shares of the photo) in check-real.py's 512 px letterboxed square (shares of it)."""
    w, h = size
    s = side / max(w, h)
    ox, oy = (side - round(w * s)) // 2, (side - round(h * s)) // 2
    return [[round((x * w * s + ox) / side, 5), round((y * h * s + oy) / side, 5)] for x, y in corners]


def reader_labels(row, j, tally):
    """The reader set's row: every confirmed field as a vocab index, the agreed colours, the agreed corners."""
    labels = dict(row.get("labels") or {})
    for name, v in j["fields"].items():
        if name in VOCAB and v["status"] == "confirmed" and v["value"] in VOCAB[name] and name not in labels:
            labels[name] = VOCAB[name].index(v["value"])
            tally["fieldsConfirmed"][name] = tally["fieldsConfirmed"].get(name, 0) + 1
    out = {**row, "labels": labels}
    colours = j["fields"]["colours"]
    if colours["status"] == "confirmed":
        labels["colours"] = colours["value"]
        tally["fieldsConfirmed"]["colours"] = tally["fieldsConfirmed"].get("colours", 0) + 1
    corners = j["fields"]["corners"]
    if corners["status"] == "confirmed":
        out["corners"] = letterboxed(corners["value"], j["size"])
        tally["fieldsConfirmed"]["corners"] = tally["fieldsConfirmed"].get("corners", 0) + 1
    return out


def sets(a):
    real = Path(a.real)
    out = real / f"pseudo-{a.label}"
    judged = [json.loads(line) for line in (out / "judged.jsonl").read_text().splitlines() if line.strip()]
    by_id = {j["id"]: j for j in judged}
    independent = {}
    if a.independent:
        for line in (out / "disputes" / f"read-{a.independent}.jsonl").read_text().splitlines():
            r = json.loads(line)
            independent[(r["board"], r["key"])] = r
    train = [json.loads(line) for line in (real / "train" / "scenes.jsonl").read_text().splitlines() if line.strip()]
    tally = {"photos": len(train), "judged": len(judged), "gold": 0, "failed": 0, "unread": 0, "readerRows": 0, "fieldsConfirmed": {},
             "fieldsRejected": {}, "keysPhotos": 0, "keysKeys": 0, "alignerPhotos": 0, "review": 0,
             "legends": {"confirmed": 0, "changed": 0, "disputed": 0, "uncertain": 0}}
    reader_rows, key_rows, align_rows, review = [], [], [], []
    for row in train:
        j = by_id.get(row["id"])
        if j is None or "verdict" in j:
            if j is not None:
                tally[j["verdict"]] += 1
            if j is None or j["verdict"] in ("failed", "unread"):   # not judged yet, or unreadable: as check-real left it
                reader_rows.append(row)
            continue
        agree, fitted = j.get("agreement", 0.0), j.get("fit", False)
        why = [f"{name}: {'; '.join(v['why'])}" for name, v in j["fields"].items() if v["status"] == "rejected"]
        for name, v in j["fields"].items():
            if v["status"] == "rejected":
                tally["fieldsRejected"][name] = tally["fieldsRejected"].get(name, 0) + 1
        if not fitted:
            why.append("no fit")
        elif agree < REVIEW:
            why.append(f"agreement {agree}")
        reader_rows.append(reader_labels(row, j, tally))
        if why:
            review.append({"id": row["id"], "agreement": agree, "why": why, "picked": j["picked"]})
        if not fitted or agree < KEYS_AGREE:
            continue
        seed = row["seed"]
        confirmed, labelled = [], []
        for k in j["keys"]:
            if "legends" not in k:
                continue
            ladder = legends.ladder(k, k.get("layoutOk", False))     # again, as the rules stand now
            if any(v["status"] == "disputed" for v in ladder.values()) and (row["id"], k["i"]) in independent:
                ladder = legends.ladder(k, k.get("layoutOk", False), independent[(row["id"], k["i"])])
            for which, v in ladder.items():
                status = v["status"]
                tally["legends"][status] += 1
                if status == "confirmed" and not legends.same(v["value"], k[which] or ""):
                    tally["legends"]["changed"] += 1
            confirmed.append(k)
            labelled.append(key_label(k, ladder))
        board = {"seed": seed, "id": row["id"], "pseudo": a.label, "sizeMm": j["caseMm"][:2], "picked": j["picked"],
                 "keys": sorted(labelled, key=lambda k: k["index"])}
        scene = {"id": row["id"], "seed": seed, "corners": j["corners"], "keys": [{"i": k["i"], "top": k["top"], "seen": 1.0} for k in confirmed]}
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
    tally.update(readerRows=len(reader_rows), keysPhotos=len(key_rows), alignerPhotos=len(align_rows), review=len(review),
                 independent=a.independent, thresholds={"keysAgree": KEYS_AGREE, "alignAgree": ALIGN_AGREE, "review": REVIEW})
    (out / "sets.json").write_text(json.dumps(tally, indent=1) + "\n")
    print(json.dumps(tally))


BOARD_FIELDS = ("ref", "size", "standard", "split", "language", "colours", "corners")   # a photo is complete with these final
NEARLY = 0.9                                                 # nearly complete: this share of its placed keys settled


def keep_settled(a):
    """Every settled value kept, per photo, so a later run never takes it away: labels-settled.jsonl (each
    value "final" with its sources, or "open": never filled in, waiting for a later round) and complete.jsonl
    (the photos whose placed keys are all settled and whose board fields are all final). A value final in
    an earlier labels-settled.jsonl stays final."""
    out = Path(a.real) / f"pseudo-{a.label}"
    independent = {}
    if a.independent:
        for line in (out / "disputes" / f"read-{a.independent}.jsonl").read_text().splitlines():
            r = json.loads(line)
            independent[(r["board"], r["key"])] = r
    path = out / "labels-settled.jsonl"
    before = {r["id"]: r for r in map(json.loads, path.read_text().splitlines())} if path.exists() else {}
    keep = lambda old, new: old if old and old["status"] == "final" and new["status"] != "final" else new
    rows, complete, tally = [], [], {"photos": 0, "complete": 0, "nearly": 0, "keysPlaced": 0, "keysSettled": 0, "legendsFinal": 0,
                                     "legendsOpen": 0, "fieldsFinal": {}}
    for line in (out / "judged.jsonl").read_text().splitlines():
        j = json.loads(line)
        if "verdict" in j:
            continue
        old = before.get(j["id"], {})
        fields_ = {}
        for name, v in j["fields"].items():
            new = {"value": v["value"] if v["status"] == "confirmed" else None, "status": "final" if v["status"] == "confirmed" else "open",
                   "sources": v.get("sources"), "why": v.get("why")}
            fields_[name] = keep((old.get("fields") or {}).get(name), new)
            if fields_[name]["status"] == "final":
                tally["fieldsFinal"][name] = tally["fieldsFinal"].get(name, 0) + 1
        old_keys = {k["i"]: k for k in old.get("keys") or []}
        keys = []
        for k in j["keys"]:
            if "legends" not in k:
                continue
            ladder = legends.ladder(k, k.get("layoutOk", False))
            if any(v["status"] == "disputed" for v in ladder.values()) and (j["id"], k["i"]) in independent:
                ladder = legends.ladder(k, k.get("layoutOk", False), independent[(j["id"], k["i"])])
            was = (old_keys.get(k["i"]) or {}).get("legends") or {}
            got = {which: keep(was.get(which), {"value": v["value"] if v["status"] == "confirmed" else None,
                                                "status": "final" if v["status"] == "confirmed" else "open", "sources": v["sources"]})
                   for which, v in ladder.items()}
            keys.append({"i": k["i"], "u": k["u"], "top": k["top"], "onMark": k.get("onMark"), "legends": got})
            done = all(v["status"] == "final" for v in got.values())
            tally["keysSettled"] += done
            tally["legendsFinal"] += sum(v["status"] == "final" for v in got.values())
            tally["legendsOpen"] += sum(v["status"] != "final" for v in got.values())
        tally["keysPlaced"] += len(keys)
        share = sum(all(v["status"] == "final" for v in k["legends"].values()) for k in keys) / len(keys) if keys else 0.0
        board = all((fields_.get(f) or {}).get("status") == "final" for f in BOARD_FIELDS)
        rows.append({"id": j["id"], "label": a.label, "independent": a.independent, "agreement": j.get("agreement"), "fields": fields_,
                     "keys": keys, "keysSettled": round(share, 4), "boardFinal": board})
        tally["photos"] += 1
        if keys and share == 1.0 and board:
            complete.append({"id": j["id"], "keys": len(keys), "fields": {f: fields_[f]["value"] for f in BOARD_FIELDS}})
        tally["nearly"] += bool(keys) and share >= NEARLY
    tally["complete"] = len(complete)
    tally["nearlyWithBoardFinal"] = sum(r["boardFinal"] and r["keys"] and r["keysSettled"] >= NEARLY for r in rows)
    tally["keysOnlyComplete"] = sum(bool(r["keys"]) and r["keysSettled"] == 1.0 for r in rows)
    path.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows))
    (out / "complete.jsonl").write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in complete))
    print(json.dumps(tally))


def main():
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="step", required=True)
    j = sub.add_parser("judge")
    j.add_argument("--real", required=True)
    j.add_argument("--step1", required=True, help="read-step1.py's file for these photos (t1-large-dinov3 and r6-m11)")
    j.add_argument("--aligner", default="a1")
    j.add_argument("--keys", default="k3")
    j.add_argument("--catalogue", help="catalog-labels.jsonl: the catalogue's facts, joined through <real>/fetched.jsonl")
    j.add_argument("--private-hashes", help="id -> difference hash of each private gold photo, when they are not on this Mac")
    j.add_argument("--limit", type=int)
    s = sub.add_parser("sets")
    s.add_argument("--real", required=True)
    s.add_argument("--label", default=LABEL)
    s.add_argument("--independent", help="the independent reader whose answers on the disputed keys settle them (disputes/read-<model>.jsonl)")
    t = sub.add_parser("settled")
    t.add_argument("--real", required=True)
    t.add_argument("--label", default=LABEL)
    t.add_argument("--independent")
    a = ap.parse_args()
    {"judge": judge, "sets": sets, "settled": keep_settled}[a.step](a)


if __name__ == "__main__":
    main()
