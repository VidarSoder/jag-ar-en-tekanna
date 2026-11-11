"""A folder of real photos judged on its own (import-owner-photos.py, then mask-real.py and mask-second.py with --root,
judge-kind.py and check-real.py with KB_REAL) merged into the main real photos, so the careful labeller, mask-auto.py
and make-reviewed-set.py take its photos as they take the others: its train/ photos join train/, unreviewed.

Judging it on its own leaves the main set's verdicts and train/ as they were (a check-real.py run over everything
would judge every photo again while the labeller works through train/). Its photos were kept from repeating the main
set's when it was made (import-owner-photos.py, check-real.py's repeat rule).

Photos the judges did not pass only because the two teachers or the reader disagree (or that were near an edge of a
measure: "doubtful") are the ones a model still gets wrong, the most worth teaching (the owner, 2026-11-10: send them to
review, don't throw them away). They go to review-only/ in the main set (512 px letterboxed photo and lite's mask, as
check-real.py writes train/, and a scenes row saying why), never to train/, which the trainer reads by default;
photo-review.py's pull puts them on the review desk with train/'s photos, and a review gives each one its exact mask.
Photos failing anything else (not one keyboard, cut off by the frame, too small, in pieces, gold, a repeat) stay out.
--review-all sends every doubtful or bad photo to review-only/, for a folder whose judges cannot be trusted on its
pictures: the odd shapes (2026-11-10: 415 of 425 judged bad, the kind judge calling split boards "several" and ortho and
Alice boards "piano" or "label", t3 never having seen those shapes), which a reviewer settles by eye.
--rejudged takes a copy of a folder the main set already holds, judged again (the main real photos with t3 as the
second teacher, 2026-11-10): its ids are the main set's, so nothing is copied or appended; only its photos that are
good, doubtful or bad only because the judges disagree, and are neither in train/ nor in review-only/ yet, go to
review-only/. The copy may hold only those photos and masks (checks.jsonl lists them all); rows without a photo here
are counted and skipped.

Copies photos/, masks/, teacher/, masks-<second>/, teacher-<second>/ and train/photos, train/masks; appends its rows
of fetched.jsonl, kind.jsonl, checks.jsonl and train/scenes.jsonl (each file written whole to a temporary name and
moved into place, as the labeller syncs train/ while it works). Stops, changing nothing, if any of its ids is
already in the main set. Says what it would do with --dry-run.

    python3 keyboard-from-photo/training/real/merge-real-folder.py /Volumes/SSD/seetangent/real-photos-owner \
        /Volumes/SSD/seetangent/real-photos [--second t3] [--review-all | --rejudged] [--dry-run]
"""

import argparse
import json
import os
import shutil
import sys
from pathlib import Path

from PIL import Image

ROWS = ("fetched.jsonl", "kind.jsonl", "checks.jsonl", "train/scenes.jsonl")
SIDE = 512                                                   # check-real.py's letterbox
DISAGREE = {"agree", "reader"}                               # check-real.py's reasons that are only the judges disagreeing


def letterbox(im, fill, side=SIDE):
    """check-real.py's letterbox."""
    w, h = im.size
    s = side / max(w, h)
    out = Image.new(im.mode, (side, side), fill)
    out.paste(im.resize((round(w * s), round(h * s)), Image.BILINEAR if im.mode == "RGB" else Image.NEAREST),
              ((side - round(w * s)) // 2, (side - round(h * s)) // 2))
    return out


def for_review(row, everything=False):
    """A check row whose photo goes to review-only/: doubtful, or bad only because the judges disagree (with everything:
    any doubtful or bad photo; good ones join train/, gold, repeats and unjudged ones stay out)."""
    if everything:
        return row.get("verdict") in ("doubtful", "bad")
    return row.get("verdict") == "doubtful" or (row.get("verdict") == "bad" and row.get("why") and set(row["why"]) <= DISAGREE)


def rejudged(a):
    """--rejudged: the copy's good and for-review photos that main has on neither train/ nor review-only/."""
    have = {p.stem for p in (a.main / "train" / "photos").glob("*.jpg")} | \
        {p.stem for p in (a.main / "review-only" / "photos").glob("*.jpg")}
    rows = [r for r in jsonl(a.folder / "checks.jsonl") if (r.get("verdict") == "good" or for_review(r)) and r["id"] not in have]
    there = [r for r in rows if (a.folder / "photos" / f"{r['id']}.jpg").exists() and (a.folder / "masks" / f"{r['id']}.png").exists()]
    print(f"review-only: {len(there)} photos ({len(rows) - len(there)} without a photo or mask here; "
          f"{sum(r['verdict'] == 'good' for r in there)} good, {sum(r['verdict'] != 'good' for r in there)} doubtful or disagreeing)")
    if not a.dry_run:
        to_review_only(a.folder, a.main, there)
        print("merged")


def to_review_only(folder, main, rows):
    """Each row's photo and mask letterboxed into main's review-only/, with a scenes row saying why."""
    out = main / "review-only"
    for d in ("photos", "masks"):
        (out / d).mkdir(parents=True, exist_ok=True)
    scenes = []
    for r in rows:
        letterbox(Image.open(folder / "photos" / f"{r['id']}.jpg").convert("RGB"), (128, 128, 128)).save(out / "photos" / f"{r['id']}.jpg", quality=90)
        letterbox(Image.open(folder / "masks" / f"{r['id']}.png").convert("L"), 0).save(out / "masks" / f"{r['id']}.png", optimize=True)
        scenes.append({"id": r["id"], "seed": int(r["id"].rsplit("-", 1)[1], 16), "labels": {}, "area": r.get("share"),
                       "corners": None, "reviewOnly": f"{r['verdict']}: " + ", ".join(r.get("why") or [])})
    if scenes:
        target = out / "scenes.jsonl"
        tmp = target.with_name("scenes.jsonl.merge-tmp")
        tmp.write_text((target.read_text() if target.exists() else "") + "".join(json.dumps(x, ensure_ascii=False) + "\n" for x in scenes))
        os.replace(tmp, target)


def jsonl(path):
    return [json.loads(line) for line in path.read_text().splitlines() if line.strip()] if path.exists() else []


def row_id(name, row):
    """The photo a row is about: fetched.jsonl rows by their file, the others by id."""
    return Path(row["file"]).stem if name == "fetched.jsonl" and row.get("file") else row.get("id")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("folder", type=Path)
    ap.add_argument("main", type=Path)
    ap.add_argument("--second", default="t3")
    ap.add_argument("--review-all", action="store_true", help="every doubtful or bad photo to review-only/")
    ap.add_argument("--rejudged", action="store_true", help="a judged-again copy of a folder main holds: only review-only/")
    ap.add_argument("--dry-run", action="store_true")
    a = ap.parse_args()
    if a.rejudged:
        rejudged(a)
        return
    dirs = ["photos", "masks", "teacher", f"masks-{a.second}", f"teacher-{a.second}", "train/photos", "train/masks"]
    ours = {p.stem for p in (a.folder / "photos").glob("*.jpg")}
    theirs = {p.stem for p in (a.main / "photos").glob("*.jpg")}
    clash = sorted(ours & theirs)
    if clash:
        sys.exit(f"{len(clash)} ids already in {a.main} (first: {clash[:3]}): nothing merged")
    plan = []
    for d in dirs:
        files = sorted((a.folder / d).glob("*.*")) if (a.folder / d).exists() else []
        files = [f for f in files if not (a.main / d / f.name).exists()]
        plan.append((d, files))
        print(f"{d}: {len(files)} files")
    appends = {}
    for name in ROWS:
        rows = [r for r in jsonl(a.folder / name) if row_id(name, r) in ours or name == "fetched.jsonl"]
        have = {json.dumps(r, sort_keys=True) for r in jsonl(a.main / name)} if name == "fetched.jsonl" else \
            {row_id(name, r) for r in jsonl(a.main / name)}
        rows = [r for r in rows if (json.dumps(r, sort_keys=True) if name == "fetched.jsonl" else row_id(name, r)) not in have]
        appends[name] = rows
        print(f"{name}: {len(rows)} rows to append")
    checks = jsonl(a.folder / "checks.jsonl")
    review = [r for r in checks if for_review(r, a.review_all) and not (a.main / "review-only" / "photos" / f"{r['id']}.jpg").exists()]
    print(f"review-only: {len(review)} photos (of {len(checks)} judged; {sum(r.get('verdict') == 'good' for r in checks)} good)")
    if a.dry_run:
        return
    for d, files in plan:
        (a.main / d).mkdir(parents=True, exist_ok=True)
        for f in files:
            shutil.copy2(f, a.main / d / f.name)
    for name, rows in appends.items():
        if not rows:
            continue
        target = a.main / name
        tmp = target.with_name(target.name + ".merge-tmp")
        old = target.read_bytes() if target.exists() else b""
        with tmp.open("wb") as f:
            f.write(old if old.endswith(b"\n") or not old else old + b"\n")
            f.write("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows).encode())
        os.replace(tmp, target)
    to_review_only(a.folder, a.main, review)
    print("merged")


if __name__ == "__main__":
    main()
