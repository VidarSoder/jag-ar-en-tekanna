#!/bin/bash
# make-many.sh on this Mac into a fresh copy of the part (made from the tracked files and the
# scenery), so a set at another size never mixes with training/data/synth.
#
#   nohup time-tracking/bin/timelog run --activity "keyboard-from-photo: synthetic photos, 512 px" -- \
#     keyboard-from-photo/training/synth/make-many-copy.sh /Volumes/SSD/seetangent/r512-m3 48000 2000 512 > /tmp/kb-r512-m3.log 2>&1 &
cd "$(dirname "$0")/../../.."
here=$PWD
copy=$1; first=$2; total=$3; size=${4:-384}
mkdir -p "$copy/keyboard-from-photo/training/data"
git ls-files keyboard-from-photo | grep -v '^keyboard-from-photo/training/runs/' | rsync -a --files-from=- . "$copy/"
rsync -a keyboard-from-photo/training/synth/make-many.sh "$copy/keyboard-from-photo/training/synth/"   # uncommitted edits too
rsync -aL keyboard-from-photo/training/data/scenery "$copy/keyboard-from-photo/training/data/"
PY="$here/mug-from-photo/training/.venv/bin/python" SIZE=$size "$copy/keyboard-from-photo/training/synth/make-many.sh" $first $total 500 3
echo "photos: $(ls "$copy/keyboard-from-photo/training/data/synth/photos" | wc -l)"
