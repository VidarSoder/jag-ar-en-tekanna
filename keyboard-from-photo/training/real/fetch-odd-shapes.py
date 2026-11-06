"""Real photos of the popular keyboards that are not a plain rectangle (split, bowls, Alice, curved), for the
real training set. The owner, 2026-11-06: "how many photos do we have of keyboards with not rectangular shapes?
i believe there's many that are popular", then "Yes, fetch them": of the 966 real photos read, about 45 were such
boards and none had a confirmed split label, while the synthetic sets hold about 37,000.

The boards and their search words: training/sources/odd-shape-boards-2026-11-06.csv. Three sources:
- shops on Shopify (the makers and the stores that sell these boards): every product whose title matches a
  board (and is not a keycap set, switch, cable or other part), all its gallery pictures; private, for training
  only (the owner's rule of 2026-11-01), never committed or shown;
- Wikimedia Commons (File namespace) and Openverse: openly licensed photos for the search words, every licence
  the project allows (no-derivatives included, for training).

    /opt/homebrew/bin/python3 keyboard-from-photo/training/real/fetch-odd-shapes.py find [--board NAME]
    /opt/homebrew/bin/python3 keyboard-from-photo/training/real/fetch-odd-shapes.py fetch [--limit N]
    /opt/homebrew/bin/python3 keyboard-from-photo/training/real/fetch-odd-shapes.py stats

Works in KB_ODD_SEARCH (default /Volumes/SSD/seetangent/odd-shape-photo-search: candidates.jsonl, photos/,
fetched.jsonl, find.log), never in the repository. Polite: robots.txt for every URL, one request a second per host,
an honest User-Agent, a host that answers 403 or 429 twice is left for the run. Restartable. Left out at find: what
known.txt (catalogue-photo-search: every photo already ours, and the gold photos) already names, and duplicates.
Left out at fetch: pictures under 600 px on the long side, and any whose dHash is within 6 bits of a private gold
photo's (private-gold-hashes.json). check-real.py then judges the photos like any others (kind, masks, gold) before
they join real-photos/train.
"""

import argparse
import csv
import hashlib
import io
import json
import os
import re
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import urllib.robotparser
from collections import Counter, defaultdict
from pathlib import Path

from PIL import Image, ImageOps

HERE = Path(__file__).resolve().parent
BOARDS = HERE.parents[0] / "sources" / "odd-shape-boards-2026-11-06.csv"
SSD = Path("/Volumes/SSD/seetangent")
WORK = Path(os.environ.get("KB_ODD_SEARCH", SSD / "odd-shape-photo-search"))
KNOWN = SSD / "catalogue-photo-search" / "known.txt"
GOLD_HASHES = SSD / "private-gold-hashes.json"
UA = "seetangent-keyboard-research/1.0 (private non-commercial research; https://github.com/VidarSoder/jag-ar-en-tekanna)"
SHOPS = ["moergo.com", "splitkb.com", "boardsource.xyz", "mechboards.co.uk", "typeractive.xyz", "holykeebs.com",
         "keebmaker.com", "littlekeyboards.com", "customkbd.com", "keychron.com", "divinikey.com", "dygma.com",
         "shop.keyboard.io", "x-bows.com", "novelkeys.com", "kinesis-ergo.com", "beekeeb.com", "keebd.com",
         "42keebs.eu", "cannonkeys.com", "kbdfans.com", "candykeys.com", "keeb.io", "lowprokb.ca", "ergomech.store",
         "keyhive.xyz", "goldtouch.com", "zsa.io", "mechwild.com", "keycapsss.com", "shop.beekeeb.com"]
# checked on the title before any " with ..." (a board "with Silent Switches & Travel Case" is a board) and on the
# product type
NOT_A_BOARD = re.compile(r"keycap|switch|cable|wrist|palm ?rest|stabili|desk ?mat|mouse|sticker|foam|o-ring|lube|"
                         r"carrying|\bbag\b|sleeve|\bcase\b|\bplate\b|tenting|\bpcb\b|gift card|spare|replacement|"
                         r"\bknob\b|battery|screw|\btool\b|poster|t-shirt|hoodie|\bmug\b|skin|cover|puck|add-on|upgrade", re.I)
LICENCES = re.compile(r"^(cc0|pdm|public ?domain|cc[- ]by(-sa|-nc|-nc-sa|-nd|-nc-nd)?)( ?\d(\.\d)?)?$", re.I)
OV_LICENCES = {"cc0", "pdm", "by", "by-sa", "by-nc", "by-nc-sa", "by-nd", "by-nc-nd"}
SHOP_GAP = float(os.environ.get("SHOP_GAP", 5))            # seconds between a shop's requests
PER_QUERY = 60                                             # Commons and Openverse photos per search word, at most


def keys_of(url):                                          # as fetch-real.py and known_keys.py
    url = urllib.parse.unquote(url or "").lower()
    keys = {re.sub(r"^https?://(www\.)?", "", url).rstrip("/")}
    m = re.search(r"(?:file:|/commons/(?:thumb/)?[0-9a-f]/[0-9a-f]{2}/)([^/?#]+?\.(?:jpe?g|png|tiff?|webp|gif))", url)
    if m:
        keys.add("commons:" + m.group(1).replace(" ", "_"))
    m = re.search(r"flickr\.com/photos/[^/]+/(\d+)", url) or re.search(r"staticflickr\.com/\d+/(\d+)_", url)
    if m:
        keys.add("flickr:" + m.group(1))
    return keys


class Polite:
    """One request a second per host, robots.txt, and hosts that refuse us left alone."""

    def __init__(self, gap=1.0):
        self.last, self.robots, self.refused, self.lock, self.gap = {}, {}, Counter(), threading.Lock(), gap

    def allowed(self, url):
        host = urllib.parse.urlsplit(url).netloc
        if host not in self.robots:
            rp = urllib.robotparser.RobotFileParser()
            try:
                with self.open(f"https://{host}/robots.txt", check=False) as r:
                    rp.parse(r.read().decode("utf-8", "replace").splitlines())
            except Exception:                              # noqa: BLE001 - no robots.txt: everything allowed
                rp.parse([])
            self.robots[host] = rp
        return self.robots[host].can_fetch(UA, url)

    def open(self, url, check=True, timeout=40):
        # robots.txt is for crawling pages: the shops' product lists are checked against it; Commons' and Openverse's
        # public APIs (made for programs, with a User-Agent naming us) are not (Commons' robots.txt disallows /w/ to
        # crawlers, the API's own home)
        check = check and not url.startswith(("https://commons.wikimedia.org/w/api.php", "https://api.openverse.org/"))
        host = urllib.parse.urlsplit(url).netloc
        if self.refused[host] >= 2:
            raise PermissionError(f"{host} refused us twice")
        if check and not self.allowed(url):
            raise PermissionError(f"robots.txt disallows {url}")
        with self.lock:
            wait = self.last.get(host, 0) + self.gap - time.time()
            self.last[host] = time.time() + max(wait, 0)
        if wait > 0:
            time.sleep(wait)
        for attempt in range(3):
            try:
                return urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": UA}), timeout=timeout)
            except urllib.error.HTTPError as e:
                if e.code == 429 and attempt == 0:          # Shopify rate-limits its product lists: a minute, once
                    time.sleep(60)
                    continue
                if e.code in (403, 429):
                    self.refused[host] += 1
                    raise
                if e.code >= 500 and attempt < 2:
                    time.sleep(5 * (attempt + 1))
                    continue
                raise
            except (urllib.error.URLError, TimeoutError):
                if attempt < 2:
                    time.sleep(5 * (attempt + 1))
                    continue
                raise

    def json(self, url):
        with self.open(url) as r:
            return json.loads(r.read().decode("utf-8", "replace"))


def boards(only=None):
    rows = list(csv.DictReader(BOARDS.open()))
    return [r for r in rows if not only or r["board"] == only]


def log(msg):
    line = f"{time.strftime('%m-%d %H:%M:%S')} {msg}"
    print(line, flush=True)
    with (WORK / "find.log").open("a") as f:
        f.write(line + "\n")


def shop_candidates(net, rows, add):
    """Every Shopify shop's product list (products.json), the products whose titles match a board."""
    pats = [(r, re.compile(r["title_regex"], re.I)) for r in rows]
    def one(host):
        found = 0
        for page in range(1, 41):
            url = f"https://{host}/products.json?limit=250&page={page}"
            try:
                products = net.json(url).get("products", [])
            except Exception as e:                         # noqa: BLE001 - not Shopify, refused or gone: said once
                if page == 1:
                    log(f"shop {host}: no product list ({type(e).__name__}: {str(e)[:80]})")
                break
            if not products:
                break
            for p in products:
                title = f"{p.get('title', '')} {p.get('handle', '')} {p.get('product_type', '')}"
                if NOT_A_BOARD.search(re.split(r"\bwith\b", p.get("title", ""), flags=re.I)[0]) or \
                        NOT_A_BOARD.search(p.get("product_type") or ""):
                    continue
                for r, pat in pats:
                    if pat.search(title):
                        for i, im in enumerate(p.get("images") or []):
                            found += add({"board": r["board"], "kind": r["kind"], "source": f"shop:{host}",
                                          "title": p.get("title", ""), "page_url": f"https://{host}/products/{p.get('handle')}",
                                          "image_url": im.get("src", ""), "position": i + 1, "width": im.get("width"),
                                          "height": im.get("height"), "licence": "shop picture, training only (private)"})
                        break
        log(f"shop {host}: {found} pictures")
    # one shop at a time, SHOP_GAP seconds between requests: Shopify limits product lists per address across all
    # its shops (asking some 30 shops at once on 2026-11-06 got 429 from nearly all of them, also after a minute)
    for h in SHOPS:
        one(h)


def commons_candidates(net, rows, add):
    api = "https://commons.wikimedia.org/w/api.php"
    for r in rows:
        for q in r["queries"].split(";"):
            found = 0
            params = {"action": "query", "format": "json", "generator": "search", "gsrnamespace": 6,
                      "gsrsearch": f"{q} filetype:bitmap", "gsrlimit": min(PER_QUERY, 50), "prop": "imageinfo",
                      "iiprop": "url|size|extmetadata", "iiurlwidth": 1600}
            try:
                pages = net.json(api + "?" + urllib.parse.urlencode(params)).get("query", {}).get("pages", {})
            except Exception as e:                         # noqa: BLE001
                log(f"commons {q!r}: {type(e).__name__}")
                continue
            for p in pages.values():
                ii = (p.get("imageinfo") or [{}])[0]
                meta = ii.get("extmetadata", {})
                lic = meta.get("LicenseShortName", {}).get("value", "")
                if not LICENCES.match(lic.strip()) or max(ii.get("width", 0), ii.get("height", 0)) < 800:
                    continue
                found += add({"board": r["board"], "kind": r["kind"], "source": "commons", "title": p.get("title", ""),
                              "page_url": ii.get("descriptionurl", ""), "image_url": ii.get("thumburl") or ii.get("url", ""),
                              "width": ii.get("width"), "height": ii.get("height"), "licence": lic,
                              "author": re.sub("<[^>]+>", "", meta.get("Artist", {}).get("value", ""))[:200], "query": q})
            log(f"commons {q!r}: {found}")


def openverse_candidates(net, rows, add):
    for r in rows:
        for q in r["queries"].split(";"):
            found = 0
            for page in (1, 2, 3):
                url = "https://api.openverse.org/v1/images/?" + urllib.parse.urlencode({"q": q, "page_size": 20, "page": page})
                try:
                    res = net.json(url).get("results", [])
                except Exception as e:                     # noqa: BLE001
                    log(f"openverse {q!r} page {page}: {type(e).__name__}")
                    break
                for x in res:
                    if x.get("license") not in OV_LICENCES or max(x.get("width") or 0, x.get("height") or 0) < 800:
                        continue
                    found += add({"board": r["board"], "kind": r["kind"], "source": f"openverse:{x.get('source', '')}",
                                  "title": x.get("title", ""), "page_url": x.get("foreign_landing_url", ""),
                                  "image_url": x.get("url", ""), "width": x.get("width"), "height": x.get("height"),
                                  "licence": f"cc {x.get('license')} {x.get('license_version') or ''}".strip(),
                                  "author": x.get("creator", ""), "query": q})
                if len(res) < 20 or found >= PER_QUERY:
                    break
            log(f"openverse {q!r}: {found}")


def find(args):
    WORK.mkdir(parents=True, exist_ok=True)
    known = set(KNOWN.read_text().split("\n")) if KNOWN.exists() else set()
    out = WORK / "candidates.jsonl"
    seen = set()
    if out.exists():
        for line in out.read_text().splitlines():
            seen |= keys_of(json.loads(line)["image_url"])
    lock, net, rows = threading.Lock(), Polite(), boards(args.board)
    skipped = Counter()

    def add(c):
        if not c["image_url"]:
            return 0
        ks = keys_of(c["image_url"]) | keys_of(c["page_url"])
        with lock:
            if ks & known:
                skipped["already ours or gold"] += 1
                return 0
            if keys_of(c["image_url"]) & seen:
                return 0
            seen.update(keys_of(c["image_url"]))
            c["id"] = "odd-" + hashlib.sha1(c["image_url"].encode()).hexdigest()[:12]
            with out.open("a") as f:
                f.write(json.dumps(c) + "\n")
        return 1

    for name, step in (("shops", shop_candidates), ("commons", commons_candidates), ("openverse", openverse_candidates)):
        if args.source in (None, name):
            step(Polite(SHOP_GAP) if name == "shops" else net, rows, add)
    log(f"find done; left out: {dict(skipped)}")


def dhash(photo, size=8):                                  # as check-real.py's
    g = photo.convert("L").resize((size + 1, size), Image.BILINEAR)
    px = list(g.getdata())
    bits = [px[y * (size + 1) + x + 1] > px[y * (size + 1) + x] for y in range(size) for x in range(size)]
    return int("".join("1" if b else "0" for b in bits), 2)


def fetch(args):
    cands = [json.loads(l) for l in (WORK / "candidates.jsonl").read_text().splitlines()]
    done_file = WORK / "fetched.jsonl"
    done = {json.loads(l)["id"] for l in done_file.read_text().splitlines()} if done_file.exists() else set()
    gold = list(json.loads(GOLD_HASHES.read_text()).values()) if GOLD_HASHES.exists() else []
    (WORK / "photos").mkdir(exist_ok=True)
    todo = [c for c in cands if c["id"] not in done][: args.limit or None]
    by_host = defaultdict(list)
    for c in todo:
        by_host[urllib.parse.urlsplit(c["image_url"]).netloc].append(c)
    net, lock = Polite(), threading.Lock()
    kept = defaultdict(list)                               # the dHashes fetched per board: a shop's copies of a listing

    def record(c, status, why=""):
        with lock, done_file.open("a") as f:
            f.write(json.dumps({"id": c["id"], "file": f"{c['id']}.jpg" if status == "fetched" else None,
                                "status": status, "why": why, "board": c["board"]}) + "\n")

    def one(cs):
        for c in cs:
            try:
                with net.open(c["image_url"], timeout=60) as r:
                    data = r.read()
                im = ImageOps.exif_transpose(Image.open(io.BytesIO(data))).convert("RGB")
            except Exception as e:                         # noqa: BLE001 - said in the manifest
                record(c, "failed", f"{type(e).__name__}: {str(e)[:80]}")
                continue
            if max(im.size) < 600:
                record(c, "left-out", f"small ({im.size[0]}x{im.size[1]})")
                continue
            h = dhash(im)
            if any(bin(h ^ g).count("1") <= 6 for g in gold):
                record(c, "left-out", "like a private gold photo")
                continue
            with lock:
                twin = any(bin(h ^ k).count("1") <= 2 for k in kept[c["board"]])
                if not twin:
                    kept[c["board"]].append(h)
            if twin:
                record(c, "left-out", "the same picture as one fetched")
                continue
            im.thumbnail((1600, 1600), Image.LANCZOS)
            im.save(WORK / "photos" / f"{c['id']}.jpg", "JPEG", quality=92)   # a new file: no EXIF carried over
            record(c, "fetched")
    threads = [threading.Thread(target=one, args=(cs,)) for cs in by_host.values()]
    [t.start() for t in threads]
    [t.join() for t in threads]
    stats(args)


def stats(args):
    cands = [json.loads(l) for l in (WORK / "candidates.jsonl").read_text().splitlines()] if (WORK / "candidates.jsonl").exists() else []
    got = [json.loads(l) for l in (WORK / "fetched.jsonl").read_text().splitlines()] if (WORK / "fetched.jsonl").exists() else []
    ok = Counter(g["board"] for g in got if g["status"] == "fetched")
    c = Counter(x["board"] for x in cands)
    src = Counter(x["source"].split(":")[0] for x in cands)
    print(f"candidates {len(cands)} ({dict(src)}); fetched {sum(ok.values())}; {dict(Counter(g['status'] for g in got))}")
    for b in boards():
        print(f"  {b['board']:34} {b['kind']:7} candidates {c[b['board']]:5d} fetched {ok[b['board']]:5d}")


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    f = sub.add_parser("find")
    f.add_argument("--board")
    f.add_argument("--source", choices=["shops", "commons", "openverse"])
    g = sub.add_parser("fetch")
    g.add_argument("--limit", type=int)
    sub.add_parser("stats")
    a = ap.parse_args()
    {"find": find, "fetch": fetch, "stats": stats}[a.cmd](a)
