"""Does the Cycles share draw what look v2 draws? The same boards drawn both ways (scenes.jsonl in two
folders): every scene choice both record (desk, cable, things, camera, surface, phone effects) must agree,
and the labels (case corners, every key's cap top, how much of it shows) must land in the same place.
Prints the mismatches and the largest label differences, in photo pixels.

    python keyboard-from-photo/training/synth/cycles/check-port.py <v2 folder> <cycles folder> [photo size 1024]
"""

import json
import sys

import numpy as np


def rows(folder):
    return {r["id"]: r for r in (json.loads(line) for line in open(f"{folder}/scenes.jsonl") if line.strip())}


v2, cy = rows(sys.argv[1]), rows(sys.argv[2])
size = int(sys.argv[3]) if len(sys.argv) > 3 else 1024
bad, corner, top, seen = [], [], [], []
for i, c in sorted(cy.items()):
    a = v2[i]
    for k in ("ground", "cable", "things", "quality"):
        if a[k] != c[k]:
            bad.append((i, k, a[k], c[k]))
    for k in ("fov", "elevationDeg", "azimuthDeg", "yawDeg", "aspect", "fill", "cropped"):
        if abs(float(a["camera"][k]) - float(c["camera"][k])) > 0.02:
            bad.append((i, "camera." + k, a["camera"][k], c["camera"][k]))
    for k in ("caps", "capRough", "caseRough"):
        if a["surface"][k] != c["surface"][k]:
            bad.append((i, "surface." + k, a["surface"][k], c["surface"][k]))
    for k in ("k1", "aperturePx", "motionPx", "iso", "sharpen", "evBias", "contrast", "saturation"):
        if abs(a["effects"][k] - c["effects"][k]) > 0.011:
            bad.append((i, "effects." + k, a["effects"][k], c["effects"][k]))
    corner.append(np.abs(np.array(a["corners"]) - np.array(c["corners"])).max() * size)
    if a.get("keys"):
        top.append(max(np.abs(np.array(x["top"]) - np.array(y["top"])).max() for x, y in zip(a["keys"], c["keys"])) * size)
        seen += [abs(x["seen"] - y["seen"]) for x, y in zip(a["keys"], c["keys"])]
for b in bad:
    print("differs:", *b)
seen = np.array(seen)
print(f"{len(cy)} photos compared, {len(bad)} scene choices differ")
print(f"case corners: largest difference {max(corner):.2f} px; key tops: largest {max(top):.2f} px")
print(f"seen: mean difference {seen.mean():.4f}, {np.mean(seen > 0.1):.2%} of keys differ by more than 0.1")
