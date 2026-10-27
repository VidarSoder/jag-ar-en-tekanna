#!/usr/bin/env bash
# A long unattended run, in order, with the Mac kept awake. The GPU does one job at a time
# (the teacher and the renders side by side each ran at a third of their speed) and never
# waits on the CPU: the DeepSeek reviews run beside the GPU work. Every run goes through the time log, every
# DeepSeek call into the token ledger (labeling/deepseek.py). Nothing is adopted or
# committed here: the results are scored and left for a look.
#
# Memory: 16 GB, so the trainings take an even sample of the synthetic photos (their
# --max-scenes / --max-synth defaults), not all of them.
#
#   bash mug-from-photo/training/overnight.sh            (from the repository root)
set -u
cd "$(dirname "$0")/../.."
T=time-tracking/bin/timelog
PY=mug-from-photo/training/.venv/bin/python
TR=mug-from-photo/training
caffeinate -dimsu -w $$ &

echo "$(date) waiting for any training already running"
while pgrep -f "train-(cutout|reading).py|label-teacher.py" > /dev/null; do sleep 60; done

echo "$(date) teacher masks: the screened Openverse photos, then the real photos still without one"
$T run --activity "mug-from-photo: teacher labels (openverse)" -- $PY $TR/label-teacher.py --source openverse | tail -1
$T run --activity "mug-from-photo: DeepSeek review (openverse)" -- $PY $TR/labeling/review.py --source openverse --workers 6 > $TR/data/night-review-openverse.log 2>&1 &
review=$!
$T run --activity "mug-from-photo: teacher labels (real, rest)" -- $PY $TR/label-teacher.py | tail -1
wait $review
$T run --activity "mug-from-photo: DeepSeek review (real)" -- $PY $TR/labeling/review.py --source real --workers 6 > $TR/data/night-review-real.log 2>&1
tail -1 $TR/data/night-review-openverse.log $TR/data/night-review-real.log
$PY $TR/labeling/build-labels.py

echo "$(date) cut-out v3 on every accepted label and 8000 synthetic photos"
$T run --activity "mug-from-photo: training cutout v3" -- $PY $TR/train-cutout.py --name v3 --steps 5000 | grep -E "^step|best"
$PY $TR/predict-gold.py v3 && node mug-from-photo/eval/run-gold.mjs --cutout-dir mug-from-photo/eval/out/cutouts-v3 --record --note "cut-out v3 (all accepted labels incl. Openverse + 8000 synthetic, 5000 steps)" | tail -2

# Synthetic photos up to seed 17999 (seeds 6000+: the new mug families), on from the last one made.
FROM=$(($(tail -1 $TR/data/synth/scenes.jsonl | sed 's/.*"seed":\([0-9]*\).*/\1/') + 1))
echo "$(date) synthetic photos $FROM-17999"
$T run --activity "mug-from-photo: synthetic photos ($FROM-17999)" -- node $TR/synth/make-synth.mjs --count $((18000 - FROM)) --start $FROM 2>&1 | tr '\r' '\n' | grep -E "skipped|synthetic photos in|Error" | tail -5
node $TR/synth/targets.mjs
echo "$(date) reading model r3 on an even 10000 of the scenes"
$T run --activity "mug-from-photo: training reading r3" -- $PY $TR/train-reading.py --name reading-r3 --steps 12000 | grep -E "^step|done"
$PY $TR/eval-reading.py reading-r3
node mug-from-photo/publishing/make-about.mjs
echo "$(date) done"
