#!/bin/bash
# Sends the RTX 5070's finished path-traced chunks to the Mac Studio as one key set. Runs on the MacBook Pro, the one
# machine both sides trust (the 5070 and the Studio do not know each other's host keys, and we leave that so).
#
#   nohup send-cycles.sh keys-c9b 916000 [last seed, exclusive] > log 2>&1 &
#
# 1. On the 5070: the chunks with a `done` file, from the first seed on and in a row, hard-linked into one set under
#    ~/seetangent-gpu/keys-cycles-sets/ (photos, masks and boards take no new room; scenes.jsonl is joined) and its
#    key labels written, both at the lowest CPU priority so the render keeps its speed.
# 2. To a staging folder on the Pro (~/seetangent/keys-cycles-staging/), capped so the friend's connection stays
#    usable. (The SSD moved to the Studio on 2026-11-17; step 4 puts the set there.)
# 3. To the Studio's data/.incoming/, capped and at the lowest CPU priority beside a trainer and Darkbloom. The name
#    .incoming does not match keys-*, so no run can pick up a half-sent set. Only after the file counts and the
#    checksums of the two big files agree is it moved to data/<set>.
# 4. The Studio copies data/<set> onto its SSD (training-data/keys-cycles-1024/, where reader-studio.sh's KEYSETS finds
#    it). The Pro's staging copy is left for the owner to remove once the SSD has it.
#
# It touches nothing else on the Studio and never stops or restarts anything there. A running trainer's --keys list
# was fixed at its start, so the new set joins the next run. Restartable: a finished stage is skipped, rsync carries on.
set -euo pipefail
SET=${1:?set name, e.g. keys-c9b}; FIRST=${2:?first seed}; LAST=${3:-1000000}
GPU=vidar@seekopp-gpu; STUDIO=vidar@vidars-mac-studio
SSD=$HOME/seetangent/keys-cycles-staging                 # the Pro's staging copy (named SSD before 2026-11-17)
STUDIO_SSD=/Volumes/SSD/seetangent/training-data/keys-cycles-1024
INCOMING=Desktop/develop/keyboard-training/data/.incoming
DATA=Desktop/develop/keyboard-training/data
MIN_FREE_GB=${MIN_FREE_GB:-200}                         # the Studio keeps at least this much after the copy
GPU_KBPS=${GPU_KBPS:-5000}; STUDIO_KBPS=${STUDIO_KBPS:-15000}
SSH="ssh -o BatchMode=yes -o ConnectTimeout=20 -o ServerAliveInterval=60"
log() { echo "$(date '+%m-%d %H:%M') $*"; }

log "$SET: merging on the 5070 from seed $FIRST"
$SSH $GPU "SET=$SET FIRST=$FIRST LAST=$LAST bash -s" <<'REMOTE'
set -euo pipefail
OUT=$HOME/seetangent-gpu/keys-cycles-out; SETS=$HOME/seetangent-gpu/keys-cycles-sets; S=$SETS/$SET
CODE=$HOME/seetangent-gpu/keys-cycles/keyboard-from-photo/training/keys/key-labels.py
if [ ! -d "$S" ]; then
  B=$S.building
  [ ! -e "$B" ] || { echo "$B exists from a run that stopped: look at it first"; exit 3; }
  mkdir -p "$B"/photos "$B"/masks "$B"/boards
  n=0
  for ((seed = FIRST; seed < LAST; seed += 100)); do
    c=$OUT/$(printf "c%06d" "$seed")
    [ -f "$c/done" ] || break
    nice -n 19 cp -al "$c"/photos/. "$B"/photos/
    nice -n 19 cp -al "$c"/masks/. "$B"/masks/
    nice -n 19 cp -al "$c"/boards/. "$B"/boards/
    cat "$c"/scenes.jsonl >> "$B"/scenes.jsonl
    n=$((n + 1))
  done
  [ "$n" -gt 0 ] || { echo "no finished chunk at seed $FIRST"; exit 3; }
  echo "$n chunks, seeds $FIRST to $((FIRST + n * 100))" > "$B"/chunks.txt
  mv "$B" "$S"
fi
cat "$S"/chunks.txt
if [ ! -f "$S"/key-labels.done ]; then
  nice -n 19 "$HOME"/seemugg-gpu/venv/bin/python "$CODE" "$S" | tail -2
  touch "$S"/key-labels.done
fi
REMOTE

log "$SET: copying to the Pro's staging folder"
mkdir -p $SSD
rsync -a --partial --timeout=600 --bwlimit=$GPU_KBPS -e "$SSH" "$GPU:seetangent-gpu/keys-cycles-sets/$SET" $SSD/

COUNT="for d in photos masks boards; do ls \$d | wc -l | tr -d ' '; done; for f in scenes.jsonl key-labels.jsonl; do shasum -a 256 \$f | cut -d' ' -f1; done"
here=$(cd $SSD/$SET && eval "$COUNT")

to_ssd() { $SSH $STUDIO "mkdir -p $STUDIO_SSD && nice -n 19 rsync -a $DATA/$SET $STUDIO_SSD/" && log "$SET: on the Studio's SSD"; }
if $SSH $STUDIO "test -d $DATA/$SET"; then log "$SET: already on the Studio; nothing to send"; to_ssd; exit 0; fi
need=$(du -sk $SSD/$SET | cut -f1)
free=$($SSH $STUDIO "df -k ~ | tail -1 | awk '{print \$4}'")
[ $((free - need)) -gt $((MIN_FREE_GB * 1024 * 1024)) ] || { log "ALERT: the Studio would keep under $MIN_FREE_GB GB; not sending"; exit 4; }

log "$SET: copying to the Studio's holding folder ($((need / 1024 / 1024)) GB)"
$SSH $STUDIO "mkdir -p $INCOMING"
rsync -a --partial --timeout=600 --bwlimit=$STUDIO_KBPS --rsync-path="nice -n 19 /usr/bin/rsync" -e "$SSH" $SSD/$SET $STUDIO:$INCOMING/

there=$($SSH $STUDIO "cd $INCOMING/$SET && nice -n 19 sh" <<< "$COUNT")   # on stdin: inside quotes, \$d was expanded too early
[ "$here" = "$there" ] || { log "ALERT: the copy on the Studio differs; left in .incoming"; echo "$here"; echo "$there"; exit 5; }
$SSH $STUDIO "mv $INCOMING/$SET $DATA/$SET"
log "$SET: on the Studio and checked: $(echo $here | cut -d' ' -f1-3)"
to_ssd
