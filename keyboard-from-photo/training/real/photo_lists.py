"""The owner's lists of real keyboard photos (training/sources/, each CSV kept as given), read as one:

- real-photos.csv (2026-10-30): 7,710 openly licensed photos.
- keyboard-photos-2026-11-01.csv: the same 7,710 and 726 more from Open Images (Flickr, CC BY); same ids.
- keyboard-catalog-2026-11-01.csv: 20,067 keyboard models, 14,279 with one picture each. 225 are openly
  licensed; the rest are shop, retailer and forum pictures, which the owner allowed for training on
  2026-11-01 as long as they stay private: never committed, shown or used as test photos (their licence
  reads "none: private training only").
- keyboard-photos-datasets-2026-11-02.csv: keyboard photos in public datasets (COCO 2017, LVIS v1, Open Images V7,
  Openverse; find-dataset-photos.py, written by Codex), with each keyboard's box; a photo whose largest keyboard
  covers under 4 % of it is left out (check-real.py's share check drops those anyway).
- shop-photos-2026-11-02.csv: the shops' own product pictures of catalogue models (retail.py, written by Codex),
  already saved on the SSD; private, as the catalogue's.
- odd-shape-photos-2026-11-06.csv (when there): photos of the popular boards that are not a rectangle (split,
  bowls, Alice, curved), found by fetch-odd-shapes.py; shop pictures kept private.
- catalogue-photo-finds-2026-11-02.csv: more pictures of catalogue models found on Wikimedia Commons and product
  pages (the catalogue photo search, written by Codex); private unless openly licensed.
- owner-keyboard-dataset-2026-11-10.csv (when there): the owner's own photo collection, 7,031 photos with no pages or
  licences (private training only); nothing to download (image_url is empty): import-owner-photos.py made its photos.
A shop or catalogue-find id carries its catalogue model ("shop:COM-00029-1", "catfind:COM-01660:wc:147610174"),
so the pictures of the models held out for checking can be held out too.

Each row comes back as {id, source, image_url, landing_page_url, licence, author}; an id, or in the later
lists a photo (the same Commons file, Flickr photo or page) seen in an earlier list, is not repeated.
The catalogue gives no author: a CC BY one is credited from its file page.
"""

import csv
import re
from pathlib import Path

SOURCES = Path(__file__).resolve().parents[1] / "sources"
MIN_BOX_SHARE = 0.04                                         # check-real.py's smallest keyboard share


def _read(name):
    return list(csv.DictReader((SOURCES / name).open(newline="", encoding="utf-8")))


def rows(keys_of=None):
    """Every listed training photo, in list order. keys_of (fetch-real.py's) drops a photo another list
    already holds under another id."""
    out, ids, seen = [], set(), set()

    def add(row, first=False, by_page=True):
        keys = (keys_of(row["image_url"]) | (keys_of(row["landing_page_url"]) if by_page else set())) if keys_of else set()
        if row["id"] in ids or (keys & seen and not first):           # the first list stays as it was trained on
            return
        ids.add(row["id"])
        seen.update(keys)
        out.append(row)

    for r in _read("real-photos.csv"):
        add({"id": r["id"], "source": r["source"], "image_url": r["image_url"], "landing_page_url": r["landing_page_url"],
             "licence": r["licence"], "author": r["author"]}, first=True)
    for r in _read("keyboard-photos-2026-11-01.csv"):
        add({"id": r["id"], "source": r["source"], "image_url": r["image_url"], "landing_page_url": r["page_url"],
             "licence": r["licence"], "author": r["author"]})
    for r in _read("keyboard-catalog-2026-11-01.csv"):
        if r["image_url"]:
            page = re.search(r"https?://\S+", r["image_source"])        # a Commons picture's own file page, where given
            add({"id": "catalog:" + r["id"], "source": r["image_source"].split(" http")[0] or "catalogue", "image_url": r["image_url"],
                 "landing_page_url": page.group(0) if page else r["source_url"],
                 "licence": r["image_licence"] if r["image_usable_for_training"] == "TRUE" else "none: private training only", "author": ""},
                by_page=False)                                      # several models can share one source page
    for r in _read("keyboard-photos-datasets-2026-11-02.csv"):
        if r["box_share"] and float(r["box_share"]) < MIN_BOX_SHARE:
            continue
        add({"id": r["id"], "source": r["source"], "image_url": r["image_url"], "landing_page_url": r["page_url"],
             "licence": r["licence"], "author": r["author"]})
    for r in _read("shop-photos-2026-11-02.csv"):
        add({"id": r["id"], "source": r["host"], "image_url": r["image_url"], "landing_page_url": r["page_url"],
             "licence": "none: private training only", "author": ""}, by_page=False)   # one product page, many pictures
    for r in _read("catalogue-photo-finds-2026-11-02.csv"):
        add({"id": f"catfind:{r['catalog_id']}:{r['id']}", "source": r["source"], "image_url": r["image_url"],
             "landing_page_url": r["landing_page_url"], "licence": r["licence"] or "none: private training only",
             "author": r["author"]})
    if (SOURCES / "odd-shape-photos-2026-11-06.csv").exists():   # fetch-odd-shapes.py: the boards that are not a rectangle
        for r in _read("odd-shape-photos-2026-11-06.csv"):
            shop = r["source"].startswith("shop:")
            add({"id": r["id"], "source": r["source"], "image_url": r["image_url"], "landing_page_url": r["page_url"],
                 "licence": r["licence"] if not shop else "none: private training only", "author": r["author"]},
                by_page=not shop)                                       # a shop's product page holds many pictures
    if (SOURCES / "owner-keyboard-dataset-2026-11-10.csv").exists():   # import-owner-photos.py: no links, private
        for r in _read("owner-keyboard-dataset-2026-11-10.csv"):
            add({"id": r["id"], "source": r["source"], "image_url": "", "landing_page_url": "", "licence": r["licence"],
                 "author": ""}, by_page=False)
    return out
