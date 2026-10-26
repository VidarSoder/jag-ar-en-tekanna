"""Collect openly licensed photos from Wikimedia Commons for training the cut-out model.

Two sets: mug photos (the default), and backgrounds — tables, counters, desks, cafés,
shelves, walls, with no mug in them — for the synthetic photos (synth/) to put mugs in
front of. Only CC0, public domain, CC BY and CC BY-SA files; never the gold photos (the
gold set must stay unseen). Photos go to data/real/ or data/backgrounds/ (not in git:
they can be fetched again); every source and licence goes to real-manifest.json or
backgrounds-manifest.json (in git).

    python3 mug-from-photo/training/collect-photos.py [--set backgrounds] [--limit 600]
"""

import html
import json
import re
import sys
import time
import urllib.parse
import urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent
UA = {"User-Agent": "mug-from-photo-dev/0.1 (training data, local)"}
QUERIES = [
    "mug", "coffee mug", "tea mug", "ceramic mug", "porcelain mug", "stoneware mug", "pottery mug", "enamel mug",
    "souvenir mug", "Moomin mug", "Arabia Moomin", "Muumimuki", "Mug AM", "Mug museum", "tankard", "beer mug",
    "Becher Porzellan", "Kaffeebecher", "Tasse", "mugg", "kopp med öra", "krus keramik", "kubek", "taza cerámica", "tazza", "mug isolated",
]
BACKGROUND_QUERIES = [
    "kitchen counter", "kitchen table", "wooden table", "table top", "dining table", "desk office", "coffee table", "cafe interior",
    "cafe table", "kitchen interior", "breakfast table", "tablecloth", "countertop", "bookshelf", "windowsill", "living room interior",
    "workbench", "picnic table", "restaurant interior", "marble surface", "wood texture", "kitchen shelf", "home office", "bar counter",
]
SETS = {
    "mugs": {"queries": QUERIES, "out": "real", "manifest": "real-manifest.json", "prefix": "r", "skip": r"mug ?shot|booking|mugger|portrait|cups? and saucers|coffee beans"},
    "backgrounds": {"queries": BACKGROUND_QUERIES, "out": "backgrounds", "manifest": "backgrounds-manifest.json", "prefix": "b",
                    "skip": r"mug|cup|tasse|becher|kopp|taza|tazza|kubek|portrait|people|person|logo|map|diagram"},
}
LICENCE = re.compile(r"^(CC0|Public domain|CC BY( \d\.\d)?|CC BY-SA( \d\.\d)?)$", re.I)


def get(url, as_json=True):
    for attempt in range(6):
        try:
            data = urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=30).read()
            return json.loads(data) if as_json else data
        except Exception:
            time.sleep(4 + attempt * 6)
    raise RuntimeError(url)


def main():
    limit = int(sys.argv[sys.argv.index("--limit") + 1]) if "--limit" in sys.argv else 600
    which = SETS[sys.argv[sys.argv.index("--set") + 1] if "--set" in sys.argv else "mugs"]
    skip, out = re.compile(which["skip"], re.I), HERE / "data" / which["out"]
    gold = json.loads((HERE.parent / "eval" / "gold" / "gold.json").read_text())
    excluded = {g["source"] for g in gold["mugs"]}
    manifest_path = HERE / which["manifest"]
    manifest = json.loads(manifest_path.read_text()) if manifest_path.exists() else []
    seen = {m["source"] for m in manifest} | excluded
    out.mkdir(parents=True, exist_ok=True)
    for q in which["queries"]:
        for offset in (0, 50):
            if len(manifest) >= limit:
                break
            url = "https://commons.wikimedia.org/w/api.php?" + urllib.parse.urlencode({
                "action": "query", "format": "json", "generator": "search", "gsrnamespace": 6, "gsrlimit": 50, "gsroffset": offset,
                "gsrsearch": f"{q} filetype:bitmap", "prop": "imageinfo", "iiprop": "url|size|extmetadata", "iiurlwidth": 512})
            pages = (get(url).get("query") or {}).get("pages", {})
            time.sleep(1.5)
            for p in pages.values():
                ii = p["imageinfo"][0]
                m = ii.get("extmetadata", {})
                title = p["title"][5:]
                lic = m.get("LicenseShortName", {}).get("value", "")
                if ii["descriptionurl"] in seen or not LICENCE.match(lic) or skip.search(title) or min(ii["width"], ii["height"]) < 300:
                    continue
                pid = f"{which['prefix']}{len(manifest):04d}"
                try:
                    (out / f"{pid}.jpg").write_bytes(get(ii["thumburl"], as_json=False))
                except RuntimeError:
                    continue
                seen.add(ii["descriptionurl"])
                artist = " ".join(re.sub(r"<[^>]+>", "", html.unescape(m.get("Artist", {}).get("value", ""))).split())[:120]
                manifest.append({"id": pid, "title": title, "source": ii["descriptionurl"], "license": lic, "credit": artist or "unknown", "query": q})
                time.sleep(0.8)
            manifest_path.write_text(json.dumps(manifest, indent=1, ensure_ascii=False))
            print(q, offset, "->", len(manifest), flush=True)
    print(len(manifest), "photos")


if __name__ == "__main__":
    main()
