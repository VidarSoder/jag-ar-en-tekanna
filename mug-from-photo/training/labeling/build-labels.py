"""Every training photo's label in one place: training/labels.jsonl (in git), rebuilt from
the sources' manifests, the masks' automatic checks, the DeepSeek reviews (reviews.jsonl)
and decisions made by eye (decisions.jsonl, which always win). Training uses only photos
whose status is `accepted`.

Status, in order:
  decided by eye   decisions.jsonl says so (accepted or rejected, with the reason)
                   (a decision may instead give only the kind, "type", which then wins over the review's)
  unreviewed       no review of this exact mask yet
  rejected         the review says the outline is wrong, is not one mug, or it is not a mug;
                   or a photo we could not build a proper mug from (the rules below)
  needs-look       the review says exact, but the automatic checks flag it: look by eye
  by agreement     (masks drawn by people, Open Images, not reviewed) accepted when the person's
                   mask has no piece the cut-out model lacks (over 2 % of the cup: most often a
                   filled-in handle hole) and the cup is 3-85 % of the crop; otherwise rejected.
                   The model's extra pieces don't count: they are its own mistakes (saucers,
                   plates), which is what these photos teach it (labeling/agreement.py).
  accepted         the review says exact, or small errors with no problem named (several
                   mugs in the photo is fine, and useful, as long as exactly one is outlined)

The rules (2026-10-27, after a look at all 590 accepted by eye; 112 by-eye rejections in
decisions.jsonl): a label is accepted only if a whole mug can be built from it.
  - seen from the side or from above at an angle: straight down or from below shows no profile
  - no problem named by the review: a missing piece of body or handle, another object, a
    saucer, background, a shadow or the frame cutting the mug all teach wrong pixels
  - the mask stays clear of the frame: touching three or four edges, or filling it, means
    the mug is cut off

    mug-from-photo/training/.venv/bin/python mug-from-photo/training/labeling/build-labels.py
"""

import hashlib
import json
from collections import Counter
from pathlib import Path

HERE = Path(__file__).resolve().parent
TRAINING = HERE.parent
DATA = TRAINING / "data"
OUT = TRAINING / "labels.jsonl"

# source -> (manifest, photo path, mask path, where the masks come from), paths relative to training/data
SOURCES = {
    "real": ("real-manifest.json", "real/{id}.jpg", "real-masks/{id}.png", "teacher: BiRefNet-lite"),
    "lvis": ("lvis-manifest.json", "lvis/photos/{id}.jpg", "lvis/masks/{id}.png", "people: LVIS v1 polygons"),
    "openverse": ("openverse-manifest.json", "openverse/{id}.jpg", "openverse-masks/{id}.png", "teacher: BiRefNet-lite"),
    "own": ("own-manifest.json", "own/{id}.jpg", "own-masks/{id}.png", "teacher: BiRefNet-lite"),
    "openimages": ("openimages-manifest.json", "openimages/{id}.jpg", "openimages-masks/{id}.png", "people: Open Images v7 (CC BY 4.0)"),
}
AGREE_ONLY_THEIRS, AGREE_SHARE = 0.02, (0.03, 0.85)


UNBUILDABLE_VIEWS = {"straight down", "below"}
CUT_OFF_FLAGS = {"touches 3 edges", "touches 4 edges", "fills the frame"}


TYPE_IDS = {t["id"] for t in json.loads((TRAINING.parent / "catalog" / "types.json").read_text())["types"]}


def jsonl(path):
    return [json.loads(l) for l in path.read_text().splitlines() if l.strip()] if path.exists() else []


def main():
    reviews = {}
    for r in jsonl(HERE / "reviews.jsonl"):
        reviews[(r["source"], r["id"], r["mask"])] = r  # the latest review of each mask
    decisions = {(d["source"], d["id"]): d for d in jsonl(HERE / "decisions.jsonl")}
    flags = {src: json.loads((TRAINING / f"{src}-labels.json").read_text()) for src in ("real", "openverse", "own", "openimages", "lvis") if (TRAINING / f"{src}-labels.json").exists()}
    records = []
    for source, (manifest, photo, mask, mask_from) in SOURCES.items():
        if not (TRAINING / manifest).exists():
            continue
        for e in json.loads((TRAINING / manifest).read_text()):
            p, m = photo.format(id=e["id"]), mask.format(id=e["id"])
            if not (DATA / p).exists() or not (DATA / m).exists():
                continue
            digest = hashlib.sha256((DATA / m).read_bytes()).hexdigest()[:16]
            review = reviews.get((source, e["id"], digest))
            answer = (review or {}).get("answer") or {}
            auto = (flags.get(source, {}).get(e["id"]) or {}).get("flag")
            decision = decisions.get((source, e["id"]))
            if decision and decision.get("status"):
                status, reason = decision["status"], f"by eye ({decision.get('by', '?')}): {decision['reason']}"
            elif not review and (agree := (flags.get(source, {}).get(e["id"]) or {}).get("agreement")):
                fine = agree["onlyTheirs"] <= AGREE_ONLY_THEIRS and AGREE_SHARE[0] <= agree["share"] <= AGREE_SHARE[1]
                status = "accepted" if fine else "rejected"
                reason = (f"agrees with the cut-out model {agree['run']} (no piece it lacks)" if fine else
                          f"the mask has a piece the cut-out model lacks ({100 * agree['onlyTheirs']:.0f} % of the cup)" if agree["onlyTheirs"] > AGREE_ONLY_THEIRS
                          else f"the cup is {100 * agree['share']:.0f} % of the crop")
            elif not review:
                status, reason = "unreviewed", "no review of this mask yet"
            elif not answer:
                status, reason = "needs-look", "the review's answer could not be read"
            elif answer.get("outline") == "wrong" or answer.get("outlined_is_one_mug") is False or "not a mug" in answer.get("problems", []):
                status, reason = "rejected", "; ".join(answer.get("problems") or []) or answer.get("note") or "outline wrong"
            elif answer.get("view") in UNBUILDABLE_VIEWS:
                status, reason = "rejected", f"seen {answer['view']}: no profile to build from"
            elif answer.get("problems"):
                status, reason = "rejected", "; ".join(answer["problems"])
            elif auto in CUT_OFF_FLAGS:
                status, reason = "rejected", f"cut off: {auto}"
            elif auto and answer.get("outline") == "exact":
                status, reason = "needs-look", f"review says exact, automatic check says {auto}"
            else:
                status, reason = "accepted", answer.get("outline", "")
            records.append({"source": source, "id": e["id"], "photo": p, "mask": m, "mask_hash": digest, "mask_from": mask_from,
                            "licence": e.get("license"), "credit": e.get("credit"), "url": e.get("source"),
                            "auto_flag": auto, "review": answer or None, "status": status, "reason": reason,
                            # a decision by eye may set only the kind, and that wins over the review's
                            "type": (decision or {}).get("type") or (answer.get("type") if answer.get("type") in TYPE_IDS else None)})
    OUT.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in records))
    counts = Counter((r["source"], r["status"]) for r in records)
    for (source, status), n in sorted(counts.items()):
        print(f"{source:5s} {status:11s} {n}")


if __name__ == "__main__":
    main()
