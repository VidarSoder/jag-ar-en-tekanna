"""The owner's own keyboard photo collection (given 2026-11-10: 7,031 photos with community tags, no source pages or
licences), made into a folder of real photos like fetch-real.py's, so the judges (mask-real.py, mask-second.py,
judge-kind.py, check-real.py with KB_REAL or --root) and the careful labeller can take it as they take the others.

The photos have no licence and no source page, so they are private training data (the owner's rule for such
pictures, 2026-11-01): never committed, never shown on a page, never gold; credited as "used for training, not
shared". The originals are kept as given on the SSD (/Volumes/SSD/seetangent/owner-keyboard-dataset/); this writes
a copy of each the way fetch-real.py saves a photo: upright, the longest side at most 1600 px, EXIF stripped, JPEG at 90.

Left out, with the reason in the manifest: a photo that is the same picture as one already among the real photos
(--main: a difference hash within 4 bits, check-real.py's repeat rule), so nothing is reviewed or weighted twice.
check-real.py drops gold photos itself (within 6 bits), as for every source.

Writes <out>/photos/<file>.jpg and <out>/fetched.jsonl (id, file, status, why), and the list of the collection
(id, file, the collection's tags and title; no photos) to training/sources/owner-keyboard-dataset-2026-11-10.csv.
A rerun carries on.

    python3 keyboard-from-photo/training/real/import-owner-photos.py --dataset /Volumes/SSD/seetangent/owner-keyboard-dataset \
        --out /Volumes/SSD/seetangent/real-photos-owner --main /Volumes/SSD/seetangent/real-photos/photos [--jobs 4]
"""

import argparse
import csv
import hashlib
import json
import re
from multiprocessing import Pool
from pathlib import Path

import numpy as np
from PIL import Image, ImageOps

HERE = Path(__file__).resolve().parent
LIST = HERE.parent / "sources" / "owner-keyboard-dataset-2026-11-10.csv"
SOURCE = "owner keyboard dataset"
LICENCE = "none: private training only"
LONGEST = 1600
REPEAT = 4                                                   # check-real.py: the same picture as one before it


def file_id(row_id):
    """fetch-real.py's file name rule (its source prefix and a short hash of the id), copied so this runs without
    the photo lists."""
    return re.sub(r"[^a-z0-9]+", "-", SOURCE.lower()).strip("-")[:24] + "-" + hashlib.sha1(row_id.encode()).hexdigest()[:12]


def dhash(photo, size=8):
    """check-real.py's difference hash."""
    g = np.asarray(photo.convert("L").resize((size + 1, size), Image.BILINEAR), np.int16)
    return int("".join("1" if b else "0" for b in (g[:, 1:] > g[:, :-1]).ravel()), 2)


def hash_file(path):
    try:
        return path.name, dhash(ImageOps.exif_transpose(Image.open(path)).convert("RGB"))
    except Exception:                                        # noqa: BLE001 - a broken file in the main set: not ours to judge
        return path.name, None


def prepare(job):
    """One photo: (row, status, why, its hash) after saving the copy."""
    entry, dataset, out = job
    row_id = f"owner-kd:{entry['id']}"
    name = file_id(row_id) + ".jpg"
    try:
        photo = ImageOps.exif_transpose(Image.open(dataset / entry["file"])).convert("RGB")
        photo.thumbnail((LONGEST, LONGEST), Image.LANCZOS)
        h = dhash(photo)
        return row_id, name, photo, h, ""
    except Exception as err:                                 # noqa: BLE001 - a broken file: said, not fatal
        return row_id, name, None, None, f"{type(err).__name__}: {err}"[:200]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dataset", type=Path, required=True)
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--main", type=Path, help="the main real photos (fetch-real.py's photos/), for repeats")
    ap.add_argument("--jobs", type=int, default=4)
    ap.add_argument("--list", type=Path, default=LIST, help="where the collection's list goes (default the repository's sources/)")
    ap.add_argument("--list-only", action="store_true", help="write the list and stop")
    a = ap.parse_args()
    entries = json.loads((a.dataset / "dataset.json").read_text())["images"]
    with a.list.open("w", newline="", encoding="utf-8") as f:     # the collection's list: what it says, no photos
        w = csv.writer(f)
        w.writerow(["id", "source", "image_url", "landing_page_url", "licence", "author", "file", "tags", "title"])
        for e in entries:
            row_id = f"owner-kd:{e['id']}"
            w.writerow([row_id, SOURCE, "", "", LICENCE, "", file_id(row_id) + ".jpg",
                        ";".join(t for t in e["tags"] if t != "keyboard"), e.get("title", "")])
    if a.list_only:
        return
    (a.out / "photos").mkdir(parents=True, exist_ok=True)
    manifest = a.out / "fetched.jsonl"
    done = {json.loads(line)["id"] for line in manifest.read_text().splitlines() if line.strip()} if manifest.exists() else set()

    todo = [e for e in entries if f"owner-kd:{e['id']}" not in done]
    print(f"{len(todo)} to prepare, {len(done)} done before", flush=True)
    main_hashes = {}
    if a.main and todo:
        cache = a.out / "main-hashes.json"                     # the main photos' hashes, made once
        if cache.exists():
            main_hashes = json.loads(cache.read_text())
        missing = [p for p in sorted(a.main.glob("*.jpg")) if p.name not in main_hashes]
        if missing:
            with Pool(a.jobs) as pool:
                main_hashes.update(pool.map(hash_file, missing, chunksize=64))
            cache.write_text(json.dumps(main_hashes))
        print(f"{len(main_hashes)} main photos hashed", flush=True)
    by_top = {}
    for name, h in main_hashes.items():
        if h is not None:
            by_top.setdefault(h >> 56, []).append((h, name))
    counts = {}
    with Pool(a.jobs) as pool, manifest.open("a") as m:
        for n, (row_id, name, photo, h, err) in enumerate(pool.imap(prepare, [(e, a.dataset, a.out) for e in todo], chunksize=8)):
            if photo is None:
                status, why, file = "failed", err, None
            else:
                twin = next((other for g, other in by_top.get(h >> 56, []) if bin(h ^ g).count("1") <= REPEAT), None)
                if twin:
                    status, why, file = "left-out", f"the same picture as {twin} among the real photos", None
                else:
                    photo.save(a.out / "photos" / name, quality=90)   # saved without EXIF
                    status, why, file = "fetched", "", name
            m.write(json.dumps({"id": row_id, "file": file, "status": status, "why": why}, ensure_ascii=False) + "\n")
            counts[status] = counts.get(status, 0) + 1
            if n % 500 == 499:
                m.flush()
                print(n + 1, counts, flush=True)
    print("done", counts, flush=True)


if __name__ == "__main__":
    main()
