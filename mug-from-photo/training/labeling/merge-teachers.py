"""The training list with the two-teacher masks: training/labels-teachers.jsonl.

The Open Images crops (their people's masks are coarse polygons) and the MugData photos were
labelled again by two teachers (on the MacBook Pro): BiRefNet-lite's edge kept inside SAM 3's
cup ("mug"/"cup"), measured to agree 98.9 % with masks neither teacher drew (YCB, the
references), against 87.1 % for BiRefNet-lite alone. Their labels and masks:
teachers-labels.json and data/relabel/{combined,lite,sam3}/.

  - every accepted label in labels.jsonl that is not Open Images stays as it is;
  - an Open Images or MugData photo the teachers agree on (no flag) gets the combined mask;
  - a flagged one goes by labeling/teachers-decisions.json (a review of its picture with the
    three outlines): "combined", "sam3" or "lite" picks that mask, "reject" leaves it out;
    one not reviewed yet is left out;
  - a photo whose mask the app's own reader turns away (labeling/shapes/, made by
    labeling/shape-check.mjs: seen from above, a teapot or a glass, a cup cut off by the frame)
    is left out, and so is one not checked yet.

    python3 mug-from-photo/training/labeling/merge-teachers.py
"""

import json
from pathlib import Path

HERE = Path(__file__).resolve().parents[1]
FROM = {"combined": "teachers: BiRefNet-lite within SAM 3", "sam3": "teacher: SAM 3", "lite": "teacher: BiRefNet-lite"}


def main():
    labels = [json.loads(l) for l in (HERE / "labels.jsonl").read_text().splitlines() if l.strip()]
    teachers = json.loads((HERE / "teachers-labels.json").read_text())
    decisions_path = HERE / "labeling" / "teachers-decisions.json"
    decisions = json.loads(decisions_path.read_text()) if decisions_path.exists() else {}
    shapes = {k: v for f in sorted((HERE / "labeling" / "shapes").glob("*.json")) for k, v in json.loads(f.read_text()).items()}
    manifests = {m["id"]: m for f in ("openimages-manifest.json", "mugdata-manifest.json") for m in json.loads((HERE / f).read_text())}
    out = [l for l in labels if l["status"] == "accepted" and l["source"] != "openimages"]
    counts = {"kept": len(out), "agreed": 0, "reviewed": 0, "rejected": 0, "unreviewed": 0, "not read as a cup": 0}
    for pid, t in teachers.items():
        if t["flag"] != "no cup" and (shapes.get(pid) or {}).get("status") != "mug":
            counts["not read as a cup"] += 1
            continue
        use = "combined" if not t["flag"] else (decisions.get(pid) or {}).get("use")
        if use is None:
            counts["unreviewed"] += 1
            continue
        if use == "reject":
            counts["rejected"] += 1
            continue
        counts["agreed" if not t["flag"] else "reviewed"] += 1
        m = manifests[pid]
        out.append({"source": t["source"], "id": pid, "photo": f"{t['source']}/{pid}.jpg", "mask": f"relabel/{use}/{pid}.png",
                    "mask_from": FROM[use], "licence": m.get("license"), "credit": m.get("credit"), "url": m.get("source"),
                    "teachers": {"agree": t["agree"], "flag": t["flag"], "decision": (decisions.get(pid) or {}).get("why"), "tilt": shapes[pid]["tilt"]},
                    "status": "accepted"})
    (HERE / "labels-teachers.jsonl").write_text("".join(json.dumps(l, ensure_ascii=False) + "\n" for l in out))
    print(f"{len(out)} accepted -> labels-teachers.jsonl", counts)


if __name__ == "__main__":
    main()
