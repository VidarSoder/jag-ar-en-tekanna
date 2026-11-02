"""How varied a pass-2 set is for the key finder (finder.py): per board its layout's odd shapes and its caps'
profile and build, per key what is on it or done to it, per photo what hides or blurs keys. Plain Python (no
packages), so it runs where the sets are.

    python3 keyboard-from-photo/training/keys/finder-variety.py <set folder> [more sets] [--json out.json]

Prints a table: each trait's share of boards (or keys, or photos), set by set.
"""

import argparse
import json
from collections import Counter
from pathlib import Path

SEEN = 0.5                                                    # finder.py: a key at least this visible is one to find


def board_traits(board):
    """A board's traits (each counted once per board) and its keys' (each counted per key)."""
    kb = board["keyboard"]
    ref = kb["layout"].get("ref", "")
    keys = board.get("keys") or []
    b = Counter({"boards": 1})
    b[f"profile {kb['keycaps']['profile']}"] += 1
    b[f"build {kb['internals']['resolution']['build']}"] += 1
    b["iso"] += kb["layout"].get("standard") == "iso"
    b["split"] += kb["form"].get("split") == "split"
    b["ortholinear"] += kb["form"].get("arrangement") == "ortholinear"
    b["product layout"] += ref.startswith(("catalog:", "kle:"))
    b["owner's catalogue"] += ref.startswith("qmk:keyboards/")
    b["101/102 wkl"] += ref.endswith("_wkl")
    b["apple"] += "apple-" in ref
    b["case decals"] += bool(kb["case"].get("decals"))
    bottom = max((k["u"][1] for k in keys), default=0)
    spaces = [k for k in keys if k["u"][1] == bottom and k["u"][2] >= 2.75 or k.get("role") == "space" and k["u"][2] < 5]
    b["split spacebar"] += len(spaces) >= 2
    b["stepped key"] += any(e.get("stepped") for e in kb.get("keys") or [])
    b["tall key (ISO Enter, numpad +)"] += any(k["u"][3] >= 1.75 for k in keys)
    b["rotated keys"] += any(k.get("r") for k in kb.get("keys") or [])
    k = Counter()
    for key in keys:
        k["keys"] += 1
        k["no cap top"] += key.get("top") is None
        k["custom legend"] += bool(key.get("custom"))
        k["custom icon"] += any("icon" in g for g in key.get("custom") or [])
        k["sticker"] += bool(key.get("stickers"))
        k["artisan"] += bool(key.get("artisan"))
        k["cap from another profile"] += bool(key.get("profile"))
        k["other typeface"] += bool(key.get("font"))
        k["blank"] += not (key.get("legend") or {}).get("main") and not key.get("custom")
        k["knob"] += key.get("kind") == "encoder"
        k["worn"] += bool((key.get("legend") or {}).get("worn"))
        k["marks"] += bool(key.get("marks"))
        k["pressed"] += key.get("pressed", False)
        k[f"state {key.get('state')}"] += key.get("state") != "complete"
        k[f"capSwap {key.get('capSwap')}"] += bool(key.get("capSwap"))
        k["wide (>= 1.75u)"] += key["u"][2] >= 1.75
    return b, k


def scene_traits(row):
    s = Counter({"photos": 1})
    keys = row.get("keys") or []
    s["things on the desk"] += (row.get("things") or 0) > 0
    s["cropped"] += bool((row.get("camera") or {}).get("cropped"))
    s["glossy caps (rough < 0.3)"] += ((row.get("surface") or {}).get("capRough") or 1) < 0.3
    s["low quality (< 0.5)"] += (row.get("quality") or 1) < 0.5
    s["steep (elevation < 35)"] += ((row.get("camera") or {}).get("elevationDeg") or 90) < 35
    s["a key hidden (seen < 0.5)"] += any(k["seen"] < SEEN for k in keys)
    s["10+ keys hidden"] += sum(k["seen"] < SEEN for k in keys) >= 10
    px = sorted(k.get("px", 0) for k in keys if k["seen"] >= SEEN)
    s["small keys (median < 40 px)"] += bool(px) and px[len(px) // 2] < 40
    return s


def survey(folder):
    folder = Path(folder)
    boards, keys, scenes = Counter(), Counter(), Counter()
    for path in sorted((folder / "boards").glob("*.json")):
        b, k = board_traits(json.loads(path.read_text()))
        boards += b
        keys += k
    for line in (folder / "scenes.jsonl").read_text().splitlines() if (folder / "scenes.jsonl").exists() else []:
        if line.strip():
            scenes += scene_traits(json.loads(line))
    return {"boards": dict(boards), "keys": dict(keys), "photos": dict(scenes)}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("sets", nargs="+")
    ap.add_argument("--json", type=Path)
    a = ap.parse_args()
    out = {Path(s).name: survey(s) for s in a.sets}
    names = list(out)
    print("trait".ljust(38) + "".join(n.rjust(10) for n in names))
    for kind, total in (("boards", "boards"), ("keys", "keys"), ("photos", "photos")):
        traits = sorted({t for n in names for t in out[n][kind]} - {total})
        print(f"-- share of {kind} " + "".join(str(out[n][kind].get(total, 0)).rjust(10) for n in names))
        for t in traits:
            print(t[:37].ljust(38) + "".join(f"{100 * out[n][kind].get(t, 0) / max(1, out[n][kind].get(total, 0)):9.2f}%" for n in names))
    if a.json:
        a.json.write_text(json.dumps(out, indent=1) + "\n")


if __name__ == "__main__":
    main()
