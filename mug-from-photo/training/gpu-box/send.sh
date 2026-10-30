# Send what train-cutout.py reads to the NVIDIA machine, and nothing else: the training code, the
# labels file and the photos and masks it accepts, every synthetic scene, the gold set, the
# examples' manifest (to keep test photos out) and the run to start from. Run it where the data
# is whole (the MacBook Pro: the reviewed masks are only there).
#     bash gpu-box/send.sh <ssh host> [labels file] [init run]     (from training/)
set -eu
H=$1; LABELS=${2:-labels-teachers-final.jsonl}; INIT=${3:-v17hL-saucers}
cd "$(dirname "$0")/../.."   # mug-from-photo/
LIST=$(mktemp)
python3 - "$LABELS" "$INIT" > "$LIST" <<'PY'
import json, sys
from pathlib import Path
labels, init = sys.argv[1], sys.argv[2]
out = [f"training/{p.name}" for p in Path("training").glob("*.py")] + [f"training/{labels}"]
out += [f"training/runs/{init}/{f}" for f in ("model.pt", "model-last.pt", "metrics.json") if Path(f"training/runs/{init}/{f}").exists()]
for l in Path("training", labels).read_text().splitlines():
    r = json.loads(l)
    if r["status"] == "accepted":
        out += [f"training/data/{r['photo']}", f"training/data/{r['mask']}"]
out += ["training/data/synth/scenes.jsonl"] + [f"training/data/synth/{d}" for d in ("photos", "masks", "handles", "openings")]
gold = json.loads(Path("eval/gold/gold.json").read_text())
out += ["eval/gold/gold.json", "eval/gold/masks", "app/examples/manifest.json"]
out += sorted({f"eval/gold/{g['photo']}" for g in gold["mugs"]})  # the wide set is only named, by gold.json
print("\n".join(dict.fromkeys(out)))
PY
echo "$(wc -l < "$LIST" | tr -d ' ') paths to $H"
ssh -o BatchMode=yes "$H" 'mkdir -p ~/seemugg-gpu/mug-from-photo'
rsync -a -r -L --files-from="$LIST" ./ "$H":seemugg-gpu/mug-from-photo/
rm -f "$LIST"
