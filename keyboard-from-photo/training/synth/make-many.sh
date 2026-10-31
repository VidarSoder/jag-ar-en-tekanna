#!/bin/bash
# Synthetic photos in chunks, so the GLBs never pile up: describe.py builds a chunk of boards,
# make-synth.mjs draws them (removing each GLB when drawn), then the next chunk.
#
#   keyboard-from-photo/training/synth/make-many.sh <first seed> <boards> [chunk 500] [views 3]
#   (PY=<python> NODE=<node> for another machine's, SIZE=512 for larger photos than 384 px,
#   LOOK=v1 for the look before 2026-10-31; v2 by default)
# A restart carries on: describe.py skips boards it has, make-synth.mjs photos it has drawn; a
# drawing that fails (Chrome not starting on a busy machine) is tried again, up to three times.
set -e
cd "$(dirname "$0")/../../.."
PY=${PY:-mug-from-photo/training/.venv/bin/python}; NODE=${NODE:-node}   # another machine passes its own
SIZE=${SIZE:-384}; LOOK=${LOOK:-v2}
first=$1; total=$2; chunk=${3:-500}; views=${4:-3}
for ((at = first; at < first + total; at += chunk)); do
  n=$(( first + total - at < chunk ? first + total - at : chunk ))
  $PY keyboard-from-photo/training/synth/describe.py --start $at --count $n --jobs 6 | tail -3
  for try in 1 2 3; do
    $NODE keyboard-from-photo/training/synth/make-synth.mjs --views $views --size $SIZE --look $LOOK > /tmp/make-synth-$$.log 2>&1 && break
    echo "drawing failed (try $try): $(tail -1 /tmp/make-synth-$$.log)"; sleep 20
  done
  tail -1 /tmp/make-synth-$$.log
done
