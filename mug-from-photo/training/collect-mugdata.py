"""The owner's MugData photos with no masks yet (catalog.csv on the external disk), for the
teacher to label (label-teacher.py --source mugdata): copied to data/mugdata/ as JPEG of at
most 1024 px a side with all metadata stripped, listed in mugdata-manifest.json with their
licence, author and source.

Licences we may train on and credit (LICENSES.md): CC0 and public domain (PD12M, Megalith), CC BY
(CommonCatalog, ABO with credit to Amazon), and the Open Images and COCO photos the other
collectors did not take (CC BY, and for COCO also Flickr's non-commercial licences: SeeKopp is
free). A photo already in openimages-manifest.json or lvis-manifest.json is skipped. IKEA's
photos are left out: their terms allow private training only, and the model is published.
Anything the catalog rejected is left out too.

    python3 mug-from-photo/training/collect-mugdata.py [--from /Volumes/SSD/MugData]
"""

import csv
import json
import sys
from pathlib import Path

from PIL import Image, ImageOps

HERE = Path(__file__).resolve().parent
ROOT = Path(sys.argv[sys.argv.index("--from") + 1]) if "--from" in sys.argv else Path("/Volumes/SSD/MugData")
SOURCES = {"pd12m", "megalith-10m", "commoncatalog-cc-by", "abo", "openimages_v7", "coco2017+lvis_v1"}
OUT = HERE / "data" / "mugdata"


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    # Photos the other collectors took, by their dataset's own image id.
    taken = {f"oi_{m['openimages']['image_id']}" for m in json.loads((HERE / "openimages-manifest.json").read_text())}
    taken |= {f"coco_{m['lvis']['image_id']}" for m in json.loads((HERE / "lvis-manifest.json").read_text())}
    manifest = []
    for row in csv.DictReader(open(ROOT / "catalog.csv", encoding="utf-8")):
        if row["source_dataset"] not in SOURCES or row["quality"] == "reject" or row["id"] in taken:
            continue
        photo = ROOT / row["local_path"]
        if not photo.exists():
            continue
        pid = f"md-{row['id']}".replace("/", "-")
        out = OUT / f"{pid}.jpg"
        if not out.exists():
            im = ImageOps.exif_transpose(Image.open(photo)).convert("RGB")
            im.thumbnail((1024, 1024), Image.LANCZOS)
            im.save(out, quality=90)  # a fresh JPEG: no EXIF, GPS or other metadata
        manifest.append({"id": pid, "title": (row["description"] or "")[:200], "source": row["source_url"],
                         "license": row["license"], "credit": row["author"] or "anges inte", "mugdata": row["source_dataset"],
                         "noncommercial": bool(row["noncommercial"])})
    (HERE / "mugdata-manifest.json").write_text(json.dumps(manifest, indent=1, ensure_ascii=False) + "\n")
    print(f"{len(manifest)} MugData photos -> {OUT}")


if __name__ == "__main__":
    main()
