"""Apply a reviewer's choices on review-candidates.py's sheets to the labels: B puts the model's
mask in the label's place (kept in data/reviewed-masks/), "neither" drops the photo (status
rejected), A and "unsure" keep the label as it was. Every choice is recorded on its label
(review_sheet: who, choice, note; an earlier pass's moved to review_history) and the result written as a new labels file, the old one left
as it was.

    .../python -I mug-from-photo/training/labeling/review-apply.py --labels labels-teachers-clean.jsonl \\
        --review data/review-sonnet --decisions labeling/reviews-sonnet-2026-10-29.jsonl \\
        --out labels-teachers-reviewed.jsonl

decisions: one line per photo: {"id", "choice": "A" | "B" | "neither" | "unsure", "note"}, or from
the quicker pass over every other label (review-candidates.py --all), "keep" (as A) or "drop" (as
neither). --decisions may be given more than once.
"""

import argparse
import hashlib
import json
import shutil
from collections import Counter
from pathlib import Path

HERE = Path(__file__).resolve().parent.parent  # training/


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--labels", required=True)
    ap.add_argument("--review", required=True)
    ap.add_argument("--decisions", required=True, action="append")
    ap.add_argument("--out", required=True)
    ap.add_argument("--reviewer", default="Claude Sonnet (subagent), 2026-10-29")
    ap.add_argument("--candidates", default="candidates.json", help="which sheets' list (its run names the model)")
    ap.add_argument("--masks", default="model-masks", help="the model's masks for B, in --review")
    args = ap.parse_args()
    review = HERE / args.review
    cand = json.loads((review / args.candidates).read_text())
    decisions = {d["id"]: d for f in args.decisions for d in (json.loads(l) for l in (HERE / f).read_text().splitlines() if l.strip())}
    (HERE / "data" / "reviewed-masks").mkdir(parents=True, exist_ok=True)
    rows = [json.loads(l) for l in (HERE / args.labels).read_text().splitlines() if l.strip()]
    counts = Counter()
    for r in rows:
        d = decisions.get(r["id"])
        if not d:
            continue
        choice = {"keep": "A", "drop": "neither", "both": "A"}.get(d["choice"], d["choice"])
        counts[choice] += 1
        if "review_sheet" in r:  # an earlier pass: kept, oldest first
            r.setdefault("review_history", []).append(r["review_sheet"])
        r["review_sheet"] = {"by": args.reviewer, "model": cand["run"], "choice": choice, "note": d.get("note", "")}
        if choice == "B":
            dst = HERE / "data" / "reviewed-masks" / f"{r['id']}.png"
            shutil.copyfile(review / args.masks / f"{r['id']}.png", dst)
            r["mask"] = f"reviewed-masks/{r['id']}.png"
            r["mask_hash"] = hashlib.sha256(dst.read_bytes()).hexdigest()[:16]
            r["mask_from"] = f"model: {cand['run']}, chosen over the teachers' in review"
        elif choice == "neither":
            r["status"] = "rejected"
            r["reason"] = f"review: neither outline is right ({d.get('note', '')})"
    (HERE / args.out).write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows))
    print(f"{sum(counts.values())} of {len(decisions)} decisions applied: {dict(counts)} -> {args.out}")


if __name__ == "__main__":
    main()
