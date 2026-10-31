# The ship rule (docs/handoff.md) for a candidate, from score-ship.sh's files: per set the photos
# read and the mean IoU; the refusals; every photo the base reads at 80 % or better that the
# candidate turns away or reads under 80 % ("stops reading"); and the photos newly read.
#   python3 mug-from-photo/eval/compare-ship.py <base label> <candidate label>
import re
import sys
from pathlib import Path

D = Path(__file__).resolve().parent / "out" / "ship"
LINE = re.compile(r"^(\S+)\s+(mug|reject)\s+iou\s+([\d.]+)%")


def photos(label, s):
    out = {}
    for line in (D / label / f"{s}.txt").read_text().splitlines():
        m = LINE.match(line)
        if m:
            out[m[1]] = (m[2], float(m[3]))
    return out


def summary(label, s):
    text = (D / label / f"{s}.txt").read_text()
    if s == "refuse":
        m = re.search(r"refused correctly: (\d+)/(\d+)", text)
        return f"refused {m[1]}/{m[2]}"
    m = re.search(r"^read (\d+)/(\d+)\s+mean IoU ([\d.]+)%", text, re.M)
    return f"read {m[1]}/{m[2]}, mean {m[3]} %"


old, new = sys.argv[1], sys.argv[2]
lost, gained = [], []
for s in ("main", "ycb", "wide", "extra", "band", "refuse"):
    print(f"{s:7s} {old}: {summary(old, s):24s} {new}: {summary(new, s)}")
    if s == "refuse":
        continue
    a, b = photos(old, s), photos(new, s)
    for pid, (status, iou) in a.items():
        nst, niou = b.get(pid, ("missing", 0.0))
        if status == "mug" and iou >= 80 and (nst != "mug" or niou < 80):
            lost.append(f"  {s}: {pid} {iou:.1f} % -> {nst} {niou:.1f} %")
        if (status != "mug" or iou < 80) and nst == "mug" and niou >= 80:
            gained.append(f"  {s}: {pid} {status} {iou:.1f} % -> {niou:.1f} %")
for s in ("measured", "examples"):
    print(f"{s}:\n  {old}: {(D / old / f'{s}.txt').read_text().strip().splitlines()[-1]}\n  {new}: {(D / new / f'{s}.txt').read_text().strip().splitlines()[-1]}")
print(f"stops reading ({len(lost)}):", *lost, sep="\n")
print(f"newly read at 80 % or better ({len(gained)}):", *gained, sep="\n")
