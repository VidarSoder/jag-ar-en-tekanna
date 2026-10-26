"""More mug photos: Openverse (openly licensed images from Flickr, Wikimedia Commons, museums
and more), searched with the queries in photo-queries.json (written by
labeling/suggest-queries.py). Only CC0, public domain, CC BY and CC BY-SA, at least 400 px,
never a gold photo or one we already have. The licence, creator and source page of every
photo come from Openverse itself and go to openverse-manifest.json (in git); the photos to
data/openverse/ (not in git, scaled to at most 1024 px).

    python3 mug-from-photo/training/collect-openverse.py [--per-query 40] [--limit 2000]
"""

import io
import json
import sys
import time
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

HERE = Path(__file__).resolve().parent
OUT = HERE / "data" / "openverse"
UA = {"User-Agent": "mug-from-photo-dev/0.1 (training data, local)"}
LICENCES = {"cc0": "CC0", "pdm": "Public domain", "by": "CC BY", "by-sa": "CC BY-SA"}


def get(url, as_json=True):
    for attempt in range(5):
        try:
            data = urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=30).read()
            return json.loads(data) if as_json else data
        except Exception:
            time.sleep(3 + attempt * 5)
    return None


def main():
    arg = lambda name, d: int(sys.argv[sys.argv.index(name) + 1]) if name in sys.argv else d
    per_query, limit = arg("--per-query", 40), arg("--limit", 2000)
    queries = json.loads((HERE / "photo-queries.json").read_text())["queries"]
    manifest_path = HERE / "openverse-manifest.json"
    manifest = json.loads(manifest_path.read_text()) if manifest_path.exists() else []
    seen = {m["source"] for m in manifest}
    for other in ("real-manifest.json", "lvis-manifest.json"):
        if (HERE / other).exists():
            seen |= {m["source"] for m in json.loads((HERE / other).read_text())}
    seen |= {g["source"] for g in json.loads((HERE.parent / "eval" / "gold" / "gold.json").read_text())["mugs"]}
    OUT.mkdir(parents=True, exist_ok=True)

    candidates = []
    for q in queries:
        for page in range(1, per_query // 20 + 1):
            d = get("https://api.openverse.org/v1/images/?" + urllib.parse.urlencode(
                {"q": q, "license": ",".join(LICENCES), "page_size": 20, "page": page, "mature": "false"}))
            time.sleep(1.5)
            if not d:
                break
            for r in d.get("results", []):
                if r["foreign_landing_url"] in seen or min(r.get("width") or 0, r.get("height") or 0) < 400:
                    continue
                seen.add(r["foreign_landing_url"])
                candidates.append((q, r))
            if page >= (d.get("page_count") or 0):
                break
        print(f"{q!r}: {len(candidates)} candidates so far", flush=True)
    candidates = candidates[: max(0, limit - len(manifest))]

    from PIL import Image  # only needed for the downloads

    def one(item):
        q, r = item
        data = get(r["url"], as_json=False)
        if not data:
            return None
        try:
            im = Image.open(io.BytesIO(data)).convert("RGB")
        except Exception:
            return None
        im.thumbnail((1024, 1024))
        return q, r, im

    with ThreadPoolExecutor(6) as pool:
        for i, got in enumerate(pool.map(one, candidates), 1):
            if got:
                q, r, im = got
                pid = f"v{len(manifest):04d}"
                im.save(OUT / f"{pid}.jpg", quality=90)
                version = f" {r['license_version']}" if r.get("license_version") and r["license"] not in ("cc0", "pdm") else ""
                manifest.append({"id": pid, "title": r.get("title") or "", "source": r["foreign_landing_url"],
                                 "license": LICENCES[r["license"]] + version, "credit": r.get("creator") or "unknown",
                                 "provider": r.get("provider"), "query": q})
            if i % 50 == 0 or i == len(candidates):
                manifest_path.write_text(json.dumps(manifest, indent=1, ensure_ascii=False))
                print(f"{i}/{len(candidates)} -> {len(manifest)}", flush=True)
    manifest_path.write_text(json.dumps(manifest, indent=1, ensure_ascii=False))
    print(len(manifest), "Openverse photos")


if __name__ == "__main__":
    main()
