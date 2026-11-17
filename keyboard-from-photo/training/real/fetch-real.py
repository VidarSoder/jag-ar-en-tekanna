"""Real keyboard photos for training, from the owner's lists (photo_lists.py: real-photos.csv, 7,710
openly licensed photos; the 2026-11-01 photo list's 726 more; the catalogue's 14,279 pictures, kept
private: the owner's call, 2026-11-01). Downloads each
one, politely (one request a second per host, hosts in parallel), into training/data/real/photos/
(a link to the SSD), the longest side at most 1600 px, EXIF stripped, as JPEG.

Every licence in the list is used, no-derivatives (ND) ones too: the owner allows them for
training (2026-10-30). Left out, and said why in the manifest:
- a photo the gold set holds (same Commons file, Flickr photo or page): gold is never trained on.
  check-real.py also compares the pictures themselves with the gold photos, for re-uploads.

Writes training/data/real/fetched.jsonl (one line per photo: id, file, status, why). A restart
carries on where it stopped.

    mug-from-photo/training/.venv/bin/python keyboard-from-photo/training/real/fetch-real.py [--limit N]
"""

import argparse
import hashlib
import io
import json
import re
import threading
import time
import urllib.parse
import urllib.error
import urllib.request
from collections import defaultdict
from pathlib import Path

from PIL import Image, ImageOps

from photo_lists import rows as listed

HERE = Path(__file__).resolve().parent
PART = HERE.parents[1]
GOLD = PART / "eval" / "gold" / "gold.json"
OUT = PART / "training" / "data" / "real"
REFERENCE = PART / "training" / "data" / "reference" / "photos"          # the catalogue's pictures, if already saved
SHOPS = next((p for p in (Path("/Volumes/SSD/seetangent/retail-photo-search/photos"),       # the shops' pictures, saved by
                         Path.home() / "seetangent/retail-photo-search/photos") if p.is_dir()),  # retail.py: on the SSD, or
             Path.home() / "seetangent/retail-photo-search/photos")                            # the Pro's copy (2026-11-17)
AGENT = "keyboard-from-photo/0.1 (training data for an open-source photo-to-3D keyboard tool; https://github.com/VidarSoder/jag-ar-en-tekanna)"
LONGEST = 1600
PACE = {"upload.wikimedia.org": 2.0, "staticflickr.com": 3.0}                         # seconds between requests to a host (default 1)


def host_of(url):
    """The host a request is paced by: Flickr's many image servers count as one (paced apart, they still drew
    "429 Too Many Requests" for most of the Open Images photos)."""
    host = urllib.parse.urlparse(url).netloc
    return "staticflickr.com" if host.endswith("staticflickr.com") else host


def file_id(row):
    """A safe file name for a row: its source prefix and a short hash of its id."""
    return re.sub(r"[^a-z0-9]+", "-", row["source"].lower()).strip("-")[:24] + "-" + hashlib.sha1(row["id"].encode()).hexdigest()[:12]


def keys_of(url):
    """What identifies a photo across sites: a Commons file name, a Flickr photo number, the page."""
    url = urllib.parse.unquote(url or "").lower()
    keys = {re.sub(r"^https?://(www\.)?", "", url).rstrip("/")}
    m = re.search(r"(?:file:|/commons/(?:thumb/)?[0-9a-f]/[0-9a-f]{2}/)([^/?#]+?\.(?:jpe?g|png|tiff?|webp|gif))", url)
    if m:
        keys.add("commons:" + m.group(1).replace(" ", "_"))
    m = re.search(r"flickr\.com/photos/[^/]+/(\d+)", url) or re.search(r"staticflickr\.com/\d+/(\d+)_", url)
    if m:
        keys.add("flickr:" + m.group(1))
    return keys


def gold_keys():
    gold = json.loads(GOLD.read_text())
    keys = set()
    for e in gold["keyboards"] + gold["wide"] + gold.get("private", []):   # the private references are gold too
        keys |= keys_of(e.get("source", "")) | keys_of(e.get("image", ""))   # the page, and a private entry's image URL
    return keys


def fetch(url, tries=4):
    """The file, waiting and trying again when the host says too many requests (429) or the
    network drops."""
    for attempt in range(tries):
        try:
            request = urllib.request.Request(url, headers={"User-Agent": AGENT})
            with urllib.request.urlopen(request, timeout=60) as r:
                return r.read()
        except (urllib.error.HTTPError, urllib.error.URLError) as err:
            busy = isinstance(err, urllib.error.HTTPError) and err.code in (429, 503)
            dropped = isinstance(err, urllib.error.URLError) and not isinstance(err, urllib.error.HTTPError)
            if attempt == tries - 1 or not (busy or dropped):
                raise
            time.sleep(30 * (attempt + 1))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--limit", type=int, default=0)
    a = ap.parse_args()
    (OUT / "photos").mkdir(parents=True, exist_ok=True)
    manifest = OUT / "fetched.jsonl"
    seen = [json.loads(line) for line in manifest.read_text().splitlines() if line.strip()] if manifest.exists() else []
    # ND photos left out by an earlier run (before the owner allowed them) are fetched now
    # tried again on a later run: ND photos left out before the owner allowed them, and failures
    # (most are a dropped network or Wikimedia's 429, not dead links)
    again = {r["id"] for r in seen if r["why"].startswith("no-derivatives") or r["status"] == "failed"}
    done = ({r["id"] for r in seen} - again) | {r["id"] for r in seen if r["status"] == "fetched"}
    rows = listed(keys_of)
    if a.limit:
        rows = rows[:a.limit]
    gold = gold_keys()
    lock = threading.Lock()
    counts = defaultdict(int)

    def record(row, status, why="", file=None):
        with lock:
            with manifest.open("a") as f:
                f.write(json.dumps({"id": row["id"], "file": file, "status": status, "why": why}, ensure_ascii=False) + "\n")
            counts[status] += 1

    by_host = defaultdict(list)
    for row in rows:
        if row["id"] in done:
            continue
        if not row["image_url"]:                              # nothing to download: the owner's collection (import-owner-photos.py)
            continue
        if (keys_of(row["landing_page_url"]) | keys_of(row["image_url"])) & gold:
            record(row, "left-out", "in the gold set (same source)")
            continue
        try:
            by_host[host_of(row["image_url"])].append(row)
        except ValueError as err:                             # a malformed link in the catalogue: said, not fatal
            record(row, "failed", f"bad link: {err}")

    def worker(rows):
        pace = PACE.get(host_of(rows[0]["image_url"]), 1.0)
        for row in rows:
            started = time.time()
            name = file_id(row) + ".jpg"
            try:
                kept = REFERENCE / (row["id"].removeprefix("catalog:") + ".jpg") if row["id"].startswith("catalog:") else \
                    SHOPS / (row["id"].removeprefix("shop:") + ".jpg") if row["id"].startswith("shop:") else None
                data = kept.read_bytes() if kept and kept.exists() else fetch(row["image_url"])   # saved by fetch-reference.py, retail.py
                photo = ImageOps.exif_transpose(Image.open(io.BytesIO(data))).convert("RGB")
                photo.thumbnail((LONGEST, LONGEST), Image.LANCZOS)
                photo.save(OUT / "photos" / name, quality=90)        # saved without EXIF
                record(row, "fetched", file=name)
            except Exception as err:                              # noqa: BLE001 - a dead link or a broken file: said, not fatal
                record(row, "failed", f"{type(err).__name__}: {err}"[:200])
            time.sleep(max(0.0, pace - (time.time() - started)))  # one request a second per host (Wikimedia: one in two)

    threads = [threading.Thread(target=worker, args=(rows,), daemon=True) for rows in by_host.values()]
    print(f"{sum(len(r) for r in by_host.values())} to fetch from {len(by_host)} hosts; {len(done)} done before", flush=True)
    for t in threads:
        t.start()
    while any(t.is_alive() for t in threads):
        time.sleep(30)
        print(dict(counts), flush=True)
    print("done", dict(counts), flush=True)


if __name__ == "__main__":
    main()
