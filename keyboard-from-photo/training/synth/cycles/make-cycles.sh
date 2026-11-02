#!/bin/bash
# The path-traced key set, continuously: chunks of boards, each a key set of its own (photos/, masks/,
# scenes.jsonl, boards/ as the keys-* sets have them, so train-finder.py --keys reads it), finished with a
# `done` file. describe.py builds a chunk's boards, render.py (Blender Cycles) and develop.py (the phone,
# the labels) draw them side by side, then the GLBs and the work files go. A restart carries on: finished
# chunks are skipped, a half-drawn one goes on from its last photo. A chunk that hangs past CHUNK_HOURS is
# stopped and tried once more, then skipped (said in make-cycles.log). With BACKUP=<rsync target>, each
# finished chunk is copied there (no --delete).
#
#   keyboard-from-photo/training/synth/cycles/make-cycles.sh <root> <first seed> <chunks> [boards per chunk 100]
#   PY=<python with torch and Pillow> BLENDER=<blender> SIZE=1024 VIEWS=2 SAMPLES=128 DEVICE=CUDA THREADS=2 JOBS=2
#   CHUNK_HOURS=3 BACKUP=host:/path/keys-cycles
set -u
cd "$(dirname "$0")/../../../.."
here=keyboard-from-photo/training/synth
root=$1; first=$2; chunks=$3; per=${4:-100}
PY=${PY:-mug-from-photo/training/.venv/bin/python}; BLENDER=${BLENDER:-blender}
SIZE=${SIZE:-1024}; VIEWS=${VIEWS:-2}; SAMPLES=${SAMPLES:-128}; DEVICE=${DEVICE:-CUDA}; THREADS=${THREADS:-2}; JOBS=${JOBS:-2}
mkdir -p "$root"
log() { echo "$(date '+%F %T') $*" >> "$root/make-cycles.log"; }

draw_chunk() {   # one chunk's boards, renders and photos
  local dir=$1 start=$2
  $PY $here/describe.py --variety keys --start "$start" --count "$per" --jobs "$JOBS" --out "$dir" >> "$dir/describe.log" 2>&1 || return 1
  $BLENDER -b -P $here/cycles/render.py -- --boards "$dir" --out "$dir" --size "$SIZE" --views "$VIEWS" --samples "$SAMPLES" \
    --device "$DEVICE" --threads "$THREADS" >> "$dir/render.log" 2>&1 &
  local rp=$!
  $PY $here/cycles/develop.py --out "$dir" --render-pid $rp >> "$dir/develop.log" 2>&1
  wait $rp
}

for ((c = 0; c < chunks; c++)); do
  start=$((first + c * per)); name=$(printf "c%06d" "$start"); dir=$root/$name
  [ -f "$dir/done" ] || [ -f "$dir/skipped" ] && continue
  mkdir -p "$dir"
  for try in 1 2; do
    began=$(date +%s)
    export -f draw_chunk; export PY BLENDER SIZE VIEWS SAMPLES DEVICE THREADS JOBS per here
    timeout --kill-after=60 "${CHUNK_HOURS:-3}h" bash -c "draw_chunk '$dir' $start"
    status=$?
    left=$(ls "$dir/work"/*.json 2>/dev/null | wc -l)
    if [ $status -eq 0 ] && [ -f "$dir/work/render.done" ] && [ "$left" -eq 0 ]; then break; fi
    log "$name: try $try failed (status $status, $left views waiting)"
    pkill -f "render.py -- --boards $dir" ; pkill -f "develop.py --out $dir"
    status=1
  done
  if [ $status -ne 0 ]; then log "$name: skipped after two tries"; touch "$dir/skipped"; continue; fi
  photos=$(ls "$dir/photos" | wc -l)
  rm -rf "$dir/glb" "$dir/work"
  echo "{\"first\": $start, \"boards\": $per, \"photos\": $photos, \"seconds\": $(( $(date +%s) - began )), \"size\": $SIZE, \"samples\": $SAMPLES}" > "$dir/done"
  log "$name: $photos photos in $(( $(date +%s) - began )) s"
  if [ -n "${BACKUP:-}" ]; then
    for d in "$root"/c*/done; do   # this chunk, and any whose backup failed before
      d=$(dirname "$d"); [ -f "$d/backed-up" ] && continue
      if rsync -a -e "ssh -o BatchMode=yes -o ConnectTimeout=20" "$d" "$BACKUP/"; then touch "$d/backed-up"; log "$(basename "$d"): backed up"
      else log "$(basename "$d"): backup failed (tried again after the next chunk)"; fi
    done
  fi
done
log "all $chunks chunks from $first done"
