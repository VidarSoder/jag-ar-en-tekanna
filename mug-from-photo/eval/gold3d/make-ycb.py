"""Gold mugs with exact 3D truth, from the YCB mug (025_mug, CC BY 4.0): real photos from a
calibrated rig, each with the rig's own mask, the true camera tilt at the mug (from the
calibration), and the true profile and proportions (measured from the mesh, ycb-025-mug.json).

Cameras N1 (17°) and N2 (39°) look at the mug from the side: those must be read. N3 (59°)
is beyond what the reader searches, and N4/N5 (79°, 84°) look straight down: those must be
turned away. Photos are cropped around the mug and scaled down, so the set stays small.

    mug-from-photo/training/.venv/bin/python mug-from-photo/eval/gold3d/make-ycb.py
"""

import json
from pathlib import Path

import h5py
import numpy as np
from PIL import Image

HERE = Path(__file__).resolve().parent
SRC = HERE.parents[1] / "training" / "data" / "3d" / "ycb" / "photos"
OUT = HERE / "ycb"
PLAN = {"N1": ([0, 45, 90, 135, 180, 225, 270, 315], "read"), "N2": ([0, 45, 90, 135, 180, 225, 270, 315], "read"),
        "N3": ([0, 90, 180, 270], "edge"), "N4": ([0, 180], "refuse"), "N5": ([0], "refuse")}
MAX_SIDE = 800


def camera_tilts():
    cal = h5py.File(SRC / "calibration.h5", "r")
    tt = h5py.File(SRC / "poses" / "turntable.h5", "r")
    centre, normal = tt["center"][()].ravel(), tt["normal"][()].ravel()
    tilts = {}
    for cam in PLAN:
        H = cal[f"H_{cam}_from_NP5"][()]
        c = -H[:3, :3].T @ H[:3, 3]
        d = centre - c
        tilts[cam] = float(np.degrees(np.arcsin(abs(d @ normal) / np.linalg.norm(d) / np.linalg.norm(normal))))
    return tilts


def main():
    truth = json.loads((HERE / "ycb-025-mug.json").read_text())
    tilts = camera_tilts()
    (OUT / "photos").mkdir(parents=True, exist_ok=True)
    (OUT / "masks").mkdir(parents=True, exist_ok=True)
    mugs = []
    for cam, (angles, expect) in PLAN.items():
        for a in angles:
            mug = np.array(Image.open(SRC / "masks" / f"{cam}_{a}_mask.pbm").convert("L")) < 128  # the rig's masks are black on white
            ys, xs = np.nonzero(mug)
            y0, y1, x0, x1 = ys.min(), ys.max(), xs.min(), xs.max()
            size = max(y1 - y0, x1 - x0)
            cy, cx = (y0 + y1) / 2, (x0 + x1) / 2
            half = size * 1.1  # room around the mug, like a photo someone would take
            box = [int(max(cx - half * 1.2, 0)), int(max(cy - half, 0)), int(min(cx + half * 1.2, mug.shape[1])), int(min(cy + half, mug.shape[0]))]
            photo = Image.open(SRC / f"{cam}_{a}.jpg").convert("RGB").crop(box)
            mask = Image.fromarray((mug * 255).astype(np.uint8)).crop(box)
            scale = MAX_SIDE / max(photo.size)
            if scale < 1:
                photo = photo.resize((round(photo.width * scale), round(photo.height * scale)), Image.LANCZOS)
                mask = mask.resize(photo.size, Image.NEAREST)
            gid = f"ycb-{cam.lower()}-{a:03d}"
            photo.save(OUT / "photos" / f"{gid}.jpg", quality=90)
            mask.save(OUT / "masks" / f"{gid}.png", optimize=True)
            mugs.append({"id": gid, "photo": f"photos/{gid}.jpg", "mask": f"masks/{gid}.png", "background": "rig", "handle": None,
                         "expect": expect, "tags": ["ycb", cam],
                         "truth": {"tilt_deg": round(tilts[cam], 2), "profile": truth["profile"], "height_mm": truth["height_mm"],
                                   "max_diameter_mm": truth["max_diameter_mm"]}})
    (OUT / "gold.json").write_text(json.dumps({
        "about": "YCB mug (025_mug) photos from a calibrated rig: masks from the rig, true camera tilt from the calibration, true profile from the mesh. Handle side is not scored (the handle turns with the turntable and is often hidden).",
        "source": "https://registry.opendata.aws/ycb-benchmarks", "license": "CC BY 4.0",
        "credit": "Calli et al., The YCB Object and Model Set (Yale, CMU, Berkeley)", "mugs": mugs}, indent=1))
    print(len(mugs), "YCB gold photos;", {k: round(v, 1) for k, v in tilts.items()})


if __name__ == "__main__":
    main()
