"""Collect openly licensed mug photos from Wikimedia Commons for training the cut-out model.

Only CC0, public domain, CC BY and CC BY-SA files; never the gold photos (the gold set must
stay unseen). Photos go to data/real/ (not in git: they can be fetched again); every
source and licence goes to real-manifest.json (in git).

    python3 mug-from-photo/training/collect-photos.py [--limit 600]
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
OUT = HERE / "data" / "real"
UA = {"User-Agent": "mug-from-photo-dev/0.1 (training data, local)"}
QUERIES = [
    "mug", "coffee mug", "tea mug", "ceramic mug", "porcelain mug", "stoneware mug", "pottery mug", "enamel mug",
    "souvenir mug", "Moomin mug", "Arabia Moomin", "Muumimuki", "Mug AM", "Mug museum", "tankard", "beer mug",
    "Becher Porzellan", "Kaffeebecher", "Tasse", "mugg", "kopp med öra", "krus keramik", "kubek", "taza cerámica", "tazza", "mug isolated",
]
LICENCE = re.compile(r"^(CC0|Public domain|CC BY( \d\.\d)?|CC BY-SA( \d\.\d)?)$", re.I)
NOT_MUGS = re.compile(r"mug ?shot|booking|mugger|portrait|cups? and saucers|coffee beans", re.I)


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
    gold = json.loads((HERE.parent / "eval" / "gold" / "gold.json").read_text())
    excluded = {g["source"] for g in gold["mugs"]}
    manifest_path = HERE / "real-manifest.json"
    manifest = json.loads(manifest_path.read_text()) if manifest_path.exists() else []
    seen = {m["source"] for m in manifest} | excluded
    OUT.mkdir(parents=True, exist_ok=True)
    for q in QUERIES:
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
                if ii["descriptionurl"] in seen or not LICENCE.match(lic) or NOT_MUGS.search(title) or min(ii["width"], ii["height"]) < 300:
                    continue
                pid = f"r{len(manifest):04d}"
                try:
                    (OUT / f"{pid}.jpg").write_bytes(get(ii["thumburl"], as_json=False))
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
