# Send what train-reading.py reads to the NVIDIA machine, and nothing else: the training code, the
# catalog's kinds, the scenes' exact readings and the photos and masks of the scenes the run will
# sample (the same options as the run: --max-scenes, --max-hidden and the shares, --steep-share too), the accepted
# real photos with their masks, the not-a-cup photos, the cups for --more-cups, the cut-out model's masks of them,
# the real photos' tilts (real-tilts.json, label-tilts) and the weights an --init run starts from.
#     bash gpu-box/send-reading.sh <ssh host> <real-masks dir> [train-reading.py sampling options]   (from training/)
set -eu
H=$1; MASKS=$2; shift 2
cd "$(dirname "$0")/../.."   # mug-from-photo/
LIST=$(mktemp)
training/.venv/bin/python - "$MASKS" "$@" > "$LIST" <<'PY'
import argparse, importlib.util, json, sys
from pathlib import Path
masks = sys.argv[1]
ap = argparse.ArgumentParser()
for name, default in (("--max-scenes", 10000), ("--max-hidden", 0.35), ("--kinds-share", 0.5), ("--bank-share", 0.0), ("--close-share", 0.0), ("--steep-share", 0.0)):
    ap.add_argument(name, type=type(default), default=default)
ap.add_argument("--init", default="")
a, _ = ap.parse_known_args(sys.argv[2:])
spec = importlib.util.spec_from_file_location("tr", "training/train-reading.py")
tr = importlib.util.module_from_spec(spec)
spec.loader.exec_module(tr)
train, held = tr.scene_sample(a.max_scenes, a.max_hidden, a.kinds_share, a.bank_share, a.close_share, a.steep_share)
out = [f"training/{p.name}" for p in Path("training").glob("*.py")] + ["training/labels.jsonl", "catalog/types.json", "training/data/synth/targets.jsonl"]
out += [f"training/data/synth/{d}/{t['id']}.{x}" for t in train + held for d, x in (("photos", "jpg"), ("masks", "png"))]
for l in Path("training/labels.jsonl").read_text().splitlines():
    r = json.loads(l)
    if r["status"] == "accepted":
        out += [f"training/data/{r['photo']}", f"training/data/{r['mask']}"]
    elif r["status"] == "rejected" and (r.get("review") or {}).get("mugs_in_photo") == 1:  # --more-cups
        out += [f"training/data/{r['photo']}"]
if Path("training/not-cups-manifest.json").exists():
    out += ["training/not-cups-manifest.json"] + [f"training/data/not-cups/{m['id']}.jpg" for m in json.loads(Path("training/not-cups-manifest.json").read_text())]
if Path("training/commons-cups-manifest.json").exists():  # --more-cups
    out += ["training/commons-cups-manifest.json"] + [f"training/data/commons-cups/{m['id']}.jpg" for m in json.loads(Path("training/commons-cups-manifest.json").read_text())]
out += [f"training/data/{masks}/{p.name}" for p in Path("training/data", masks).glob("*.png")]
out += ["training/real-tilts.json"] + ([f"training/runs/{a.init}/model.pt"] if a.init else [])
print("\n".join(p for p in dict.fromkeys(out) if Path(p).exists()))
PY
echo "$(wc -l < "$LIST" | tr -d ' ') paths to $H"
ssh -o BatchMode=yes "$H" 'mkdir -p ~/seemugg-gpu/mug-from-photo'
rsync -a -r -L --files-from="$LIST" ./ "$H":seemugg-gpu/mug-from-photo/
rm -f "$LIST"
