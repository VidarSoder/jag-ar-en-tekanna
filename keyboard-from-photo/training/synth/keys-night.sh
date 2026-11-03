#!/bin/bash
# The key finder's sets drawn one after another, unattended (the overnight renders of 2026-11-02), on the machine
# itself from a copy of this part (keys-night-start.sh makes the copy and starts it). Each set is a range of seeds:
#
#   keyboard-from-photo/training/synth/keys-night.sh <out folder> <name>:<first seed>:<boards> ...
#
# - macOS (the MacBook Pro): make-many.sh in chunks of 500 boards straight into <out folder>/<name> (data/keys
#   points there); a chunk still drawing after 30 minutes is taken as hung (a headless Chrome that stopped
#   answering, as set E's loop saw): it is stopped, said and skipped.
# - Linux (the 5070's WSL, Chrome on its GPU through D3D12): make-many-linux.sh, PARTS parts at once, into
#   data/<name>-<part>/ here (its drawing is stopped after 20 minutes a chunk of 100).
#
# Each set ends with <out folder>/<name>.done (0, or the failing step's code), and then gets a copy at 1024 px for
# training in <out folder>-1024/<name> (or <name>-<part>; shrink-set.py) with its key-labels.jsonl, made while the next set draws. The loop
# stops before the next chunk when <out folder>/keys-night.stop exists or less than MIN_GB is free there, and ends
# with keys-night.done.
# A restart carries on (finished boards and photos are kept); a set with its .done is passed over.
cd "$(dirname "$0")/../../.."
OUT=$1; shift
MIN_GB=${MIN_GB:-30}; PARTS=${PARTS:-4}
mkdir -p "$OUT"
rm -f "$OUT/keys-night.done"
free_gb() { df -Pk "$OUT" | tail -1 | awk '{print int($4 / 1048576)}'; }
stop() { [ -f "$OUT/keys-night.stop" ] && { echo "$(date +%H:%M) stop file: stopping"; return 0; }
         [ "$(free_gb)" -lt "$MIN_GB" ] && { echo "$(date +%H:%M) under $MIN_GB GB free: stopping"; return 0; }; return 1; }
for spec in "$@"; do
  IFS=: read -r name first boards <<< "$spec"
  [ -f "$OUT/$name.done" ] && continue
  stop && break
  echo "$(date +%H:%M) $name: seeds $first-$((first + boards - 1))"
  if [ "$(uname)" = Linux ]; then
    keyboard-from-photo/training/synth/make-many-linux.sh "$name" "$first" "$boards" "$PARTS" > "$OUT/$name.log" 2>&1
    status=$(cat "$name.done" 2>/dev/null || echo 1)
    n=$(cat keyboard-from-photo/training/data/$name-*/scenes.jsonl 2>/dev/null | wc -l)
  else
    mkdir -p "$OUT/$name"
    rm -rf keyboard-from-photo/training/data/keys
    ln -s "$OUT/$name" keyboard-from-photo/training/data/keys
    status=0
    for ((at = first; at < first + boards; at += 500)); do
      stop && { status=2; break; }
      m=$(( first + boards - at < 500 ? first + boards - at : 500 ))
      PURPOSE=keys keyboard-from-photo/training/synth/make-many.sh $at $m 500 2 > "$OUT/$name-chunk.log" 2>&1 &
      pid=$!
      for ((t = 0; t < 1800; t += 30)); do kill -0 $pid 2> /dev/null || break; sleep 30; done
      if kill -0 $pid 2> /dev/null; then
        echo "$(date +%H:%M) $name: seeds $at-$((at + m - 1)) hung after 30 minutes: stopped, skipped"
        pkill -f "make-synth.mjs"; pkill -f "headless=new --remote-debugging-port"; pkill -P $pid; kill $pid
      fi
      wait $pid 2> /dev/null
      echo "$(date +%H:%M) $name: $(tail -1 "$OUT/$name-chunk.log")"
    done
    n=$(ls "$OUT/$name/photos" 2>/dev/null | wc -l)
  fi
  echo $status > "$OUT/$name.done"
  echo "$(date +%H:%M) $name done ($status): $n photos; $(free_gb) GB free"
  # its 1024 px copy for training (shrink-set.py), then that copy's key labels (key-labels.py), beside the next set's drawing
  for folder in "$OUT/$name" keyboard-from-photo/training/data/$name-*; do
    copy="$OUT-1024/$(basename "$folder")"
    [ -d "$folder/photos" ] && { nice -n 10 $PY keyboard-from-photo/training/keys/shrink-set.py "$folder" "$copy" &&
      nice -n 10 $PY keyboard-from-photo/training/keys/key-labels.py "$copy"; } >> "$OUT/$name-1024.log" 2>&1 &
  done
done
wait
touch "$OUT/keys-night.done"
