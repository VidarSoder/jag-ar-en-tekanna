"""Which real photos' fitted tilts the reading model may learn from (label-tilts.mjs rows): the fit
alone found a mug that explains the outline well (fit at most KEEP_FIT % of its height) and its
error rises clearly 8 degrees either side (SHARP; 99 = no mug there at all). On the 30 hand-made
references this keeps 18 of 26, mean error 4.6 degrees, and drops the two ~15 degree misses.
    python3 mug-from-photo/training/pick-tilts.py <label-tilts.mjs rows.jsonl>... > mug-from-photo/training/real-tilts.json"""
import json, sys

KEEP_FIT, SHARP = 1.2, 1.15
rows = [json.loads(l) for f in sys.argv[1:] for l in open(f) if l.strip()]
out, why = {}, {"no mug": 0, "fit": 0, "flat": 0, "kept": 0}
for r in rows:
    if r.get("tilt") is None: why["no mug"] += 1; continue
    if r["fit"] > KEEP_FIT: why["fit"] += 1; continue
    sides = [s for s in (r.get("below"), r.get("above")) if s is not None]
    if not sides or min(sides) < SHARP * r["fit"]: why["flat"] += 1; continue
    out[r["id"]] = r["tilt"]; why["kept"] += 1
print(json.dumps(out, sort_keys=True))
print(why, file=sys.stderr)
