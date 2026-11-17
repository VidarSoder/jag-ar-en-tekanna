#!/bin/bash
# The Studio's training data lives on the SSD (on the Studio since 2026-11-17); its data/ holds only the sets a run is
# working with. This parks the rest: each set in ~/Desktop/develop/keyboard-training/data that no running process
# names (a trainer's command line lists every set it reads) and no KEEP pattern matches is checked against its copy on
# the SSD and only then removed here. reader-studio.sh's launch brings every set a run names back from the SSD.
#
#   ssh vidar@vidars-mac-studio 'bash ~/Desktop/develop/jag-ar-en-tekanna/keyboard-from-photo/training/reader/studio-data.sh [park] [keep pattern ...]'
#   e.g. ... studio-data.sh park 'keys-o*'        (the next run's sets stay); "list" (the default) only says what it would do
#
# Where a set's copy is: training-data/<set>, training-data/<group>/<set> (key sets: keys-1024/keys-a, ...) or the
# SSD's seetangent/<set>. A set with no copy there is copied to training-data/<set> first. It is removed here only when
# `rsync -c` (every file's checksum) finds nothing in it missing or different on the SSD; otherwise it stays and is
# named. Runs at low priority beside Darkbloom. Only folders are parked: the small files in data/ (markers, hash lists)
# stay.
set -u
MODE=list; [ "${1:-}" = park ] || [ "${1:-}" = list ] && { MODE=$1; shift; }
D=$HOME/Desktop/develop/keyboard-training/data
S=/Volumes/SSD/seetangent
DATA=$S/training-data
[ -d $DATA ] || { echo "the SSD is not mounted here"; exit 1; }
RUNNING=$(ps -axo command | grep -v "studio-data.sh" )
say() { echo "$(date '+%m-%d %H:%M') $*"; }
parked=0; kept=0
cd $D
for n in *; do
  [ -d "$n" ] && [ ! -L "$n" ] || continue
  hold=""
  for k in "$@"; do case $n in $k) hold="kept by the caller";; esac; done
  echo "$RUNNING" | grep -qE "data/$n([ /=,]|$)" && hold="in use by a running process"
  if [ -n "$hold" ]; then say "$n: stays ($hold)"; kept=$((kept + 1)); continue; fi
  copy=""
  for c in "$DATA/$n" "$DATA"/*/"$n" "$S/$n"; do [ -d "$c" ] && { copy=$c; break; }; done
  size=$(du -sk "$n" | cut -f1)
  if [ "$MODE" = list ]; then say "$n: would park ($((size / 1048576)) GB; SSD copy: ${copy:-none yet, would copy to $DATA/$n})"; continue; fi
  if [ -z "$copy" ]; then
    copy=$DATA/$n
    say "$n: no copy on the SSD; copying ($((size / 1048576)) GB)"
    nice -n 19 taskpolicy -b rsync -a "$n/" "$copy/" || { say "$n: ALERT copy failed; stays"; continue; }
  fi
  out=$(nice -n 19 taskpolicy -b rsync -anci "$n/" "$copy/"); rc=$?     # an rsync that fails prints nothing too
  if [ $rc -ne 0 ]; then say "$n: stays: the check against $copy failed (rsync exit $rc)"; kept=$((kept + 1)); continue; fi
  diff=$(echo "$out" | grep -v '^\.d' | grep . | head -5)
  if [ -n "$diff" ]; then say "$n: stays: the SSD copy ($copy) differs or misses files, e.g. $(echo "$diff" | head -1)"; kept=$((kept + 1)); continue; fi
  rm -rf "$n" && say "$n: parked ($((size / 1048576)) GB; on the SSD at ${copy#$S/})" && parked=$((parked + 1))
done
say "$MODE: $parked parked, $kept kept; data/ now $(du -sh $D | cut -f1), $(df -h ~ | awk 'NR==2{print $4}') free"
