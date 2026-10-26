#!/usr/bin/env bash
# One night of work, in order, with the Mac kept awake. GPU jobs run one at a time; the
# CPU teacher and the DeepSeek reviews run beside them. Every run goes through the time
# log, every DeepSeek call into the token ledger (labeling/deepseek.py). Nothing is
# adopted or committed here: the results are scored and left for a look in the morning.
#
#   bash mug-from-photo/training/overnight.sh            (from the repository root)
set -u
cd "$(dirname "$0")/../.."
T=time-tracking/bin/timelog
PY=mug-from-photo/training/.venv/bin/python
TR=mug-from-photo/training
caffeinate -dimsu -w $$ &

echo "$(date) waiting for the trainings already running"
while pgrep -f "train-(cutout|reading).py" > /dev/null; do sleep 60; done

# Memory: 16 GB, so the trainings take an even sample of the synthetic photos (their
# --max-scenes / --max-synth defaults), not all of them.

# CPU, beside the GPU work: masks for the real photos still without one and the usable
# Openverse photos, then every new mask reviewed.
# The teacher takes ~40 s a photo on the CPU, so the screened Openverse photos go first and
# the cut-out training below starts once they are in (the marker), not after the rest.
READY=$TR/data/night-openverse-labelled
rm -f $READY
(
  $T run --activity "mug-from-photo: teacher labels (openverse)" -- $PY $TR/label-teacher.py --source openverse
  $T run --activity "mug-from-photo: DeepSeek review (openverse)" -- $PY $TR/labeling/review.py --source openverse --workers 6
  $PY $TR/labeling/build-labels.py
  touch $READY
  $T run --activity "mug-from-photo: teacher labels (real, rest)" -- $PY $TR/label-teacher.py
  $T run --activity "mug-from-photo: DeepSeek review (real)" -- $PY $TR/labeling/review.py --source real --workers 6
  $PY $TR/labeling/build-labels.py
) > $TR/data/night-cpu.log 2>&1 &
cpu=$!

echo "$(date) scoring the evening's runs"
$PY $TR/eval-reading.py reading-r1
$PY $TR/predict-gold.py v2b-reviewed && node mug-from-photo/eval/run-gold.mjs --cutout-dir mug-from-photo/eval/out/cutouts-v2b-reviewed --record --note "cut-out v2b-reviewed (reviewed labels + 6000 synthetic, best of 1500 steps: stopped, it was swapping)" | tail -2

echo "$(date) 12000 more synthetic photos (seeds 6000+: new mug families)"
$T run --activity "mug-from-photo: synthetic photos (6000-17999)" -- node $TR/synth/make-synth.mjs --count 12000 --start 6000 | tail -1
node $TR/synth/targets.mjs

echo "$(date) reading model r2 on an even 10000 of the 18000 scenes"
$T run --activity "mug-from-photo: training reading r2" -- $PY $TR/train-reading.py --name reading-r2 --steps 12000 | grep -E "^step|done"
$PY $TR/eval-reading.py reading-r2

echo "$(date) waiting for the Openverse labels"
while [ ! -e $READY ] && kill -0 $cpu 2> /dev/null; do sleep 60; done
echo "$(date) cut-out v3 on every accepted label and 8000 synthetic photos"
$T run --activity "mug-from-photo: training cutout v3-night" -- $PY $TR/train-cutout.py --name v3-night --steps 5000 | grep -E "^step|best"
$PY $TR/predict-gold.py v3-night && node mug-from-photo/eval/run-gold.mjs --cutout-dir mug-from-photo/eval/out/cutouts-v3-night --record --note "cut-out v3-night (all accepted labels + 8000 of 18000 synthetic, 5000 steps)" | tail -2
echo "$(date) waiting for the rest of the real photos' labels"
wait $cpu
node mug-from-photo/publishing/make-about.mjs
echo "$(date) done"
