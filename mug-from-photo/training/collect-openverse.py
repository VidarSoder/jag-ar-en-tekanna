"""More mug photos: Openverse (openly licensed images from Flickr, Wikimedia Commons, museums
and more), searched with the queries in photo-queries.json (written by
labeling/suggest-queries.py). Only CC0, public domain, CC BY and CC BY-SA, at least 400 px,
never a gold photo or one we already have. The licence, creator and source page of every
photo come from Openverse itself and go to openverse-manifest.json (in git); the photos to
data/openverse/ (not in git, scaled to at most 1024 px).

    mug-from-photo/training/.venv/bin/python mug-from-photo/training/collect-openverse.py [--per-query 40] [--limit 2000]

--not-cups: things a cup photo could be mistaken for (teapots, jugs, vases, bowls, jars, ...),
searched with not-cup-queries.json, for the reading model's cup check: photos to
data/not-cups/, sources and licences to not-cups-manifest.json (ids n0000...).

--cups: cups from the same places (cup-queries.json), for the cup check's other side, so a clean
product photo is not taken to mean "not a cup": photos to data/commons-cups/, sources and licences
to commons-cups-manifest.json (ids c0000...).

--commons searches Wikimedia Commons itself instead of Openverse (the same licences, the
licence and author from each file's own page): for when Openverse is slow or down.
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
NOT_CUPS, CUPS = "--not-cups" in sys.argv, "--cups" in sys.argv
SET = "not-cups" if NOT_CUPS else "commons-cups" if CUPS else None
OUT = HERE / "data" / (SET or "openverse")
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


COMMONS_LICENCES = {"cc0": "cc0", "public domain": "pdm", "pd": "pdm", "cc by": "by", "cc by-sa": "by-sa"}


def commons(q, per_query):
    """Wikimedia Commons' files for a query, as Openverse describes its results."""
    import html
    import re
    out, offset = [], 0
    while len(out) < per_query and offset is not None:
        d = get("https://commons.wikimedia.org/w/api.php?" + urllib.parse.urlencode({
            "action": "query", "generator": "search", "gsrsearch": f"{q} filetype:bitmap", "gsrnamespace": 6, "gsrlimit": 50,
            "gsroffset": offset, "prop": "imageinfo", "iiprop": "url|extmetadata|size", "iiurlwidth": 1024, "format": "json"}))
        if not d:
            break
        offset = (d.get("continue") or {}).get("gsroffset")
        for page in (d.get("query") or {}).get("pages", {}).values():
            info = (page.get("imageinfo") or [{}])[0]
            meta = info.get("extmetadata") or {}
            name = (meta.get("LicenseShortName") or {}).get("value", "").strip().lower()
            m = re.fullmatch(r"(cc0|public domain|pd|cc by|cc by-sa)(?:[ -](\d\.\d))?(?: \w+)?", name)
            if not m or not info.get("thumburl"):
                continue
            out.append({"foreign_landing_url": info["descriptionurl"], "url": info["thumburl"], "title": page["title"],
                        "license": COMMONS_LICENCES[m.group(1)], "license_version": m.group(2),
                        "creator": html.unescape(re.sub(r"<[^>]+>", "", (meta.get("Artist") or {}).get("value", ""))).strip() or None,
                        "provider": "wikimedia", "width": info.get("width"), "height": info.get("height")})
        time.sleep(0.5)
    return out[:per_query]


def main():
    arg = lambda name, d: int(sys.argv[sys.argv.index(name) + 1]) if name in sys.argv else d
    per_query, limit = arg("--per-query", 40), arg("--limit", 2000)
    queries = json.loads((HERE / ("not-cup-queries.json" if NOT_CUPS else "cup-queries.json" if CUPS else "photo-queries.json")).read_text())["queries"]
    manifest_path = HERE / (f"{SET}-manifest.json" if SET else "openverse-manifest.json")
    manifest = json.loads(manifest_path.read_text()) if manifest_path.exists() else []
    seen = {m["source"] for m in manifest}
    for other in ("real-manifest.json", "lvis-manifest.json", "openverse-manifest.json", "not-cups-manifest.json", "commons-cups-manifest.json"):
        if (HERE / other).exists():
            seen |= {m["source"] for m in json.loads((HERE / other).read_text())}
    gold = json.loads((HERE.parent / "eval" / "gold" / "gold.json").read_text())
    scored = [g["source"] for k in ("mugs", "wide", "extra", "refuse") for g in gold.get(k, [])]
    seen |= set(scored)  # never a photo we score on, by its page or (Wikimedia's pages have two forms) its file name
    scored_files = {urllib.parse.unquote(u.split("File:", 1)[1]).replace("_", " ").lower() for u in scored if "File:" in u}
    OUT.mkdir(parents=True, exist_ok=True)

    candidates = []
    for q in queries if "--commons" in sys.argv else []:
        for r in commons(q, per_query):
            if r["foreign_landing_url"] in seen or r["title"].removeprefix("File:").lower() in scored_files or min(r.get("width") or 0, r.get("height") or 0) < 400:
                continue
            seen.add(r["foreign_landing_url"])
            candidates.append((q, r))
        print(f"{q!r}: {len(candidates)} candidates so far", flush=True)
    for q in [] if "--commons" in sys.argv else queries:
        for page in range(1, per_query // 20 + 1):
            d = get("https://api.openverse.org/v1/images/?" + urllib.parse.urlencode(
                {"q": q, "license": ",".join(LICENCES), "page_size": 20, "page": page, "mature": "false"}))
            time.sleep(1.5)
            if not d:
                break
            for r in d.get("results", []):
                if r["foreign_landing_url"] in seen or (r.get("title") or "").removeprefix("File:").lower() in scored_files or min(r.get("width") or 0, r.get("height") or 0) < 400:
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
                pid = f"{'n' if NOT_CUPS else 'c' if CUPS else 'v'}{len(manifest):04d}"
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
