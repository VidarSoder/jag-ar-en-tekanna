"""SeeTangent's example keyboards, from the 3D gold (eval/references/boards/): for each, the photo
(WebP, at most 1280 px) and a thumbnail, the reference model on the gaming desk (model.glb: the
reference merged into app/scene/setting.glb, still building itself) and
the trace the page draws while it "reads" the photo: the outline of the keyboard and every key's
four corners, as shares of the photo's width and height. app/examples/examples.json lists them
with their Swedish names, key counts and the photos' credits and licences.

    mug-from-photo/training/.venv/bin/python keyboard-from-photo/publishing/make-examples.py
"""

import hashlib
import json
import shutil
import sys
from pathlib import Path

import numpy as np
from PIL import Image
from scipy import ndimage

PART = Path(__file__).resolve().parent.parent
REFS = PART / "eval" / "references"
GOLD = PART / "eval" / "gold"
OUT = PART / "app" / "examples"
sys.path.insert(0, str(REFS))
sys.path.insert(0, str(REFS / "measuring"))

import importlib.util  # noqa: E402

spec = importlib.util.spec_from_file_location("make_reference", REFS / "make-reference.py")
make_reference = importlib.util.module_from_spec(spec)
spec.loader.exec_module(make_reference)
sys.path.insert(0, str(REFS / "building"))
from merge_setting import merge  # noqa: E402

SETTING = PART / "app" / "scene" / "setting.glb"   # the gaming desk every example is shown on (make-setting.py)

# The examples, in the order the page shows them (Swedish first).
EXAMPLES = ["swedish-office-grey", "apple-wireless-keyboard-swedish", "logitech-k835-norwegian",
            "raspberry-pi-keyboard-norwegian", "office-black-100"]


def build_of(glb):
    """The build animation's beats and length, from the model's scene extras (glb.py), for the page
    to narrate it."""
    data = glb.read_bytes()
    n = int.from_bytes(data[12:16], "little")
    a = json.loads(data[20:20 + n])["scenes"][0]["extras"]["assembly"]
    return {"internals": a.get("internals"), "beats": a.get("beats", []), "durationS": a.get("durationS"),
            "liftMm": a.get("liftMm", {})}


def outline(mask, points=80):
    """The mask's outer edge, as about `points` points (shares of width and height)."""
    m = np.asarray(mask) > 127
    m = ndimage.binary_fill_holes(m)
    edge = m & ~ndimage.binary_erosion(m)
    ys, xs = np.nonzero(edge)
    cy, cx = ys.mean(), xs.mean()
    order = np.argsort(np.arctan2(ys - cy, xs - cx))
    xs, ys = xs[order], ys[order]
    pick = np.linspace(0, len(xs) - 1, points).astype(int)
    h, w = m.shape
    return [[round(float(xs[i]) / w, 4), round(float(ys[i]) / h, 4)] for i in pick]


def main():
    gold = json.loads((GOLD / "gold.json").read_text())
    entries = {e["id"]: e for e in gold["keyboards"] + gold["wide"]}
    if OUT.exists():
        shutil.rmtree(OUT)
    OUT.mkdir(parents=True)
    listing = []
    for id_ in EXAMPLES:
        e, board = entries[id_], REFS / "boards" / id_
        fit = json.loads((board / "keys.json").read_text())
        check = json.loads((board / "check.json").read_text())
        photo = Image.open(GOLD / e["photo"]).convert("RGB")
        W, H = photo.size
        d = OUT / id_
        d.mkdir()
        small = photo.copy()
        small.thumbnail((1280, 1280))
        small.save(d / "photo.webp", quality=84, method=6)
        thumb = photo.copy()
        side = min(W, H)
        thumb = thumb.crop(((W - side) // 2, (H - side) // 2, (W + side) // 2, (H + side) // 2)).resize((96, 96), Image.LANCZOS)
        thumb.save(d / "thumb.webp", quality=82, method=6)
        (d / "model.glb").write_bytes(merge((board / "model.glb").read_bytes(), SETTING))
        ph = make_reference.Photo(fit)
        keys = []
        for k in fit["keys"]:
            x, y, w, h = k["x"], k["y"], k["w"], k["h"]
            q = ph.to_photo([[x, y], [x + w, y], [x + w, y + h], [x, y + h]])
            keys.append([[round(float(px) / W, 4), round(float(py) / H, 4)] for px, py in q])
        trace = {"aspect": round(W / H, 5), "outline": outline(Image.open(GOLD / "masks" / f"{id_}.png")), "keys": keys}
        (d / "trace.json").write_text(json.dumps(trace, separators=(",", ":")))
        listing.append({"id": id_, "name": e["title_sv"], "keys": check["keys"], "aspect": trace["aspect"],
                        "credit": e["credit"], "license": e["license"], "source": e["source"],
                        "iou": check["iou"], "build": build_of(board / "model.glb"), "footprintMm": check["footprintMm"],
                        "v": hashlib.sha256((d / "model.glb").read_bytes() + (d / "trace.json").read_bytes()).hexdigest()[:10]})
        print(id_, check["keys"], "keys", (d / "model.glb").stat().st_size // 1024, "KB")
    (OUT / "examples.json").write_text(json.dumps(listing, indent=1, ensure_ascii=False) + "\n")


if __name__ == "__main__":
    main()
