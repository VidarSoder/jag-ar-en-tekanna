"""The synthetic scenes' table surfaces and rooms (scene.js, from seed 70000): Poly Haven textures'
colour maps (1k) for the table under the mug, and indoor panoramas (their 1k HDR, tone mapped to a
1024 x 512 JPEG) for the light and what glossy glazes reflect, sometimes the backdrop too. All CC0.
Into training/data/synth-assets/ (not in git); the list, with each source's link, is written to
synth/assets-manifest.json (in git), which make-synth.mjs reads.

    mug-from-photo/training/.venv/bin/python -I mug-from-photo/training/synth/make-assets.py
"""

import json
import sys
import urllib.error
import urllib.request
from pathlib import Path

import numpy as np
from PIL import Image

HERE = Path(__file__).resolve().parent
OUT = HERE.parent / "data" / "synth-assets"
MANIFEST = HERE / "assets-manifest.json"
sys.path.insert(0, str(HERE.parent.parent / "publishing"))
read_hdr = __import__("make-scene").read_hdr  # the Radiance reader the viewer's room uses

TABLES = ["wood_table_001", "kitchen_wood", "oak_veneer_01", "walnut_veneer", "plywood", "laminate_floor_02", "marble_01",
          "granite_tile", "concrete_floor_02", "white_plaster_02", "wood_table_worn", "herringbone_parquet", "dark_wood",
          "marble_tiles", "grey_cartago_02", "gingham_check", "hessian_230", "denim_fabric", "fabric_pattern_07", "blue_floor_tiles_01"]
ROOMS = ["kiara_interior", "lebombo", "comfy_cafe", "lythwood_lounge", "studio_small_08", "brown_photostudio_02", "hotel_room",
         "small_empty_room_1", "art_studio", "reading_room", "en_suite", "wooden_lounge", "christmas_photo_studio_04", "veranda",
         "cayley_interior", "white_home_studio", "photo_studio_loft_hall", "modern_bathroom", "pine_attic", "warm_reception_dinner"]
UA = {"User-Agent": "SeeKopp training assets (github.com/VidarSoder/jag-ar-en-tekanna)"}


def fetch(url, path):
    if not path.exists():
        with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=120) as r:
            path.write_bytes(r.read())
    return path


def main():
    (OUT / "tables").mkdir(parents=True, exist_ok=True)
    (OUT / "rooms").mkdir(parents=True, exist_ok=True)
    entries = []
    for name in TABLES:
        try:
            fetch(f"https://dl.polyhaven.org/file/ph-assets/Textures/jpg/1k/{name}/{name}_diff_1k.jpg", OUT / "tables" / f"{name}.jpg")
        except urllib.error.HTTPError as e:  # a texture whose colour map is named otherwise: left out
            print("table", name, "not found:", e.code, flush=True)
            continue
        entries.append({"id": name, "kind": "table", "license": "CC0", "credit": "Poly Haven", "source": f"https://polyhaven.com/a/{name}"})
        print("table", name, flush=True)
    for name in ROOMS:
        jpg = OUT / "rooms" / f"{name}.jpg"
        if not jpg.exists():
            hdr = fetch(f"https://dl.polyhaven.org/file/ph-assets/HDRIs/hdr/1k/{name}_1k.hdr", OUT / "rooms" / f"{name}.hdr")
            c = read_hdr(hdr)
            c = c / (np.percentile(c.mean(-1), 60) * 4 + 1e-6)  # middle grey at about a quarter
            c = c / (1 + c / 4)  # bright windows roll off rather than clip flat
            Image.fromarray((np.clip(c, 0, 1) ** (1 / 2.2) * 255 + 0.5).astype(np.uint8)).resize((1024, 512), Image.LANCZOS).save(jpg, quality=88)
            hdr.unlink()
        entries.append({"id": name, "kind": "room", "license": "CC0", "credit": "Poly Haven", "source": f"https://polyhaven.com/a/{name}"})
        print("room", name, flush=True)
    MANIFEST.write_text(json.dumps({"about": "Poly Haven (CC0) table surfaces and room panoramas for the synthetic scenes from seed 70000; "
                                    "the files are in training/data/synth-assets/ (make-assets.py), not in git.", "assets": entries}, indent=1) + "\n")
    print(f"{len(entries)} assets -> {OUT}")


if __name__ == "__main__":
    main()
