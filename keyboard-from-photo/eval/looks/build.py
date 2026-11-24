"""Each kept description (score.py's DESCRIPTIONS, check-photos.py's --descriptions) built into a GLB in out/, to look at
the model beside its photo: out/look-<id>.glb, and where mask_case logged its tries (caseShaped.outlines), also
out/look-<id>-rect.glb and out/look-<id>-smooth.glb with the best try of each kind as the case.

    python3 keyboard-from-photo/eval/looks/build.py <descriptions folder> [<id> ...]
"""
import copy
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1] / "building"))
from builder import Builder  # noqa: E402


def variants(row):
    """(suffix, description): as kept, then the best rect and smooth try's case where they were logged."""
    out = [("", row["description"])]
    cs = row.get("caseShaped") or {}
    for kind in ("rect", "smooth"):
        tries = [i for i, k in enumerate(cs.get("kinds") or []) if k == kind and (cs.get("outlines") or [None] * 99)[i]]
        if tries:
            i = max(tries, key=lambda i: cs["iou"][i])
            d = copy.deepcopy(row["description"])
            d.setdefault("case", {}).update(outline="polygon", outlineMm=cs["outlines"][i])
            out.append((f"-{kind}", d))
    return out


def main():
    src, only = Path(sys.argv[1]), set(sys.argv[2:])
    (HERE / "out").mkdir(exist_ok=True)
    with Builder() as b:
        for f in sorted(src.glob("*.json")):
            row = json.loads(f.read_text())
            if only and row["id"] not in only:
                continue
            for suffix, d in variants(row):
                (HERE / "out" / f"look-{row['id']}{suffix}.glb").write_bytes(b.build(d, desk=False).glb)
            print(row["id"], row.get("placing", "-"), len(variants(row)), "built", flush=True)


if __name__ == "__main__":
    main()
