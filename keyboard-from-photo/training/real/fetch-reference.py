"""The catalogue's pictures (training/sources/keyboard-catalog-2026-11-01.csv: one per keyboard model,
14,279 in all), kept on the SSD so they are fetched once: training/data/reference/ (a link to
/Volumes/SSD/seetangent/reference). Most are shop, retailer and forum pictures: **reference only, never
trained on** (the free ones are fetched for training by fetch-real.py). They are for looking a board up
and checking a reading against it.

Politely, as fetch-real.py does it (one request a second per host, hosts in parallel), the longest side
at most 1600 px, EXIF stripped. Writes data/reference/fetched.jsonl (id, file, status, why); a restart
carries on and tries failures again.

    mug-from-photo/training/.venv/bin/python keyboard-from-photo/training/real/fetch-reference.py [--limit N]
"""

import argparse
import csv
import importlib.util
import io
import json
import threading
import time
from collections import defaultdict
from pathlib import Path

from PIL import Image, ImageOps

HERE = Path(__file__).resolve().parent
PART = HERE.parents[1]
LIST = PART / "training" / "sources" / "keyboard-catalog-2026-11-01.csv"
OUT = PART / "training" / "data" / "reference"
spec = importlib.util.spec_from_file_location("fetch_real", HERE / "fetch-real.py")
fetch_real = importlib.util.module_from_spec(spec)
spec.loader.exec_module(fetch_real)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--limit", type=int, default=0)
    a = ap.parse_args()
    (OUT / "photos").mkdir(parents=True, exist_ok=True)
    manifest = OUT / "fetched.jsonl"
    seen = [json.loads(line) for line in manifest.read_text().splitlines() if line.strip()] if manifest.exists() else []
    done = {r["id"] for r in seen if r["status"] == "fetched"}
    rows = [r for r in csv.DictReader(LIST.open(newline="", encoding="utf-8")) if r["image_url"] and r["id"] not in done]
    if a.limit:
        rows = rows[:a.limit]
    lock = threading.Lock()
    counts = defaultdict(int)

    def record(row, status, why="", file=None):
        with lock:
            with manifest.open("a") as f:
                f.write(json.dumps({"id": row["id"], "file": file, "status": status, "why": why}, ensure_ascii=False) + "\n")
            counts[status] += 1

    by_host = defaultdict(list)
    for row in rows:
        try:
            by_host[fetch_real.host_of(row["image_url"])].append(row)
        except ValueError as err:                             # a malformed link in the catalogue: said, not fatal
            record(row, "failed", f"bad link: {err}")

    def worker(rows):
        pace = fetch_real.PACE.get(fetch_real.host_of(rows[0]["image_url"]), 1.0)
        for row in rows:
            started = time.time()
            name = row["id"] + ".jpg"
            try:
                photo = ImageOps.exif_transpose(Image.open(io.BytesIO(fetch_real.fetch(row["image_url"])))).convert("RGB")
                photo.thumbnail((fetch_real.LONGEST, fetch_real.LONGEST), Image.LANCZOS)
                photo.save(OUT / "photos" / name, quality=90)
                record(row, "fetched", file=name)
            except Exception as err:                              # noqa: BLE001 - a dead link or a broken file: said, not fatal
                record(row, "failed", f"{type(err).__name__}: {err}"[:200])
            time.sleep(max(0.0, pace - (time.time() - started)))

    threads = [threading.Thread(target=worker, args=(rows,), daemon=True) for rows in by_host.values()]
    print(f"{len(rows)} to fetch from {len(by_host)} hosts; {len(done)} done before", flush=True)
    for t in threads:
        t.start()
    while any(t.is_alive() for t in threads):
        time.sleep(60)
        print(dict(counts), flush=True)
    print("done", dict(counts), flush=True)


if __name__ == "__main__":
    main()
