"""The owner's MugData photos with no masks yet (catalog.csv on the external disk), for the
teacher to label (label-teacher.py --source mugdata): copied to data/mugdata/ as JPEG of at
most 1024 px a side with all metadata stripped, listed in mugdata-manifest.json with their
licence, author and source.

Only licences we may train on and credit: CC0 and public domain (PD12M, Megalith) and CC BY
(CommonCatalog, ABO with credit to Amazon). IKEA's photos (non-commercial only) and anything
the catalog rejected are left out.

    python3 mug-from-photo/training/collect-mugdata.py [--from /Volumes/SSD/MugData]
"""

import csv
import json
import sys
from pathlib import Path

from PIL import Image, ImageOps

HERE = Path(__file__).resolve().parent
ROOT = Path(sys.argv[sys.argv.index("--from") + 1]) if "--from" in sys.argv else Path("/Volumes/SSD/MugData")
SOURCES = {"pd12m", "megalith-10m", "commoncatalog-cc-by", "abo"}
OUT = HERE / "data" / "mugdata"


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    manifest = []
    for row in csv.DictReader(open(ROOT / "catalog.csv", encoding="utf-8")):
        if row["source_dataset"] not in SOURCES or row["noncommercial"] or row["quality"] == "reject":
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
                         "license": row["license"], "credit": row["author"] or "anges inte", "mugdata": row["source_dataset"]})
    (HERE / "mugdata-manifest.json").write_text(json.dumps(manifest, indent=1, ensure_ascii=False) + "\n")
    print(f"{len(manifest)} MugData photos -> {OUT}")


if __name__ == "__main__":
    main()
