#!/bin/bash
# Keeps a copy of a Studio training run on the SSD while the Air (which runs reader-studio.sh, the watcher) is off:
# every 10 minutes it has the Studio copy the run's folder to /Volumes/SSD/seetangent/runs-keyboard/<name>/ (the SSD is
# on the Studio since 2026-11-17; as the watcher does) and writes a line to the same heartbeat log there. It never starts, stops or resumes training:
# the memory guard on the Studio does that. When the run is done (or stopped by hand) it copies once more, with the last
# checkpoint, and ends; the gold scores are then the Air watcher's to run (reader-studio.sh <name> with NO_SEND=1).
#
#   ssh vidarsoderquist@vidars-macbook-pro 'cd ~/Desktop/develop/jag-ar-en-tekanna && nohup \
#     keyboard-from-photo/training/reader/studio-copy-on-pro.sh t2 > /dev/null 2>&1 < /dev/null &'
NAME=${1:?usage: studio-copy-on-pro.sh <run name>}
H=vidar@vidars-mac-studio
R=Desktop/develop/jag-ar-en-tekanna
T=Desktop/develop/keyboard-training
SSD=/Volumes/SSD/seetangent
SAFE=$SSD/runs-keyboard/$NAME
HB=$SSD/reader-heartbeat-studio.log
SSH="ssh -n -o BatchMode=yes -o ConnectTimeout=20 -o ServerAliveInterval=60"
PIDS=/tmp/kb-studio-copy-$NAME.pid
# the line goes on stdin (any quote in it is safe); kept here too, so a Studio that does not answer still leaves a trace
log() { local l="$(date '+%m-%d %H:%M') [pro] $*"; echo "$l" >> /tmp/kb-studio-copy-$NAME.log
  echo "$l" | ssh -o BatchMode=yes -o ConnectTimeout=20 $H "cat >> $HB" 2>/dev/null || true; }
if [ -f $PIDS ] && kill -0 "$(cat $PIDS)" 2>/dev/null; then echo "already running ($(cat $PIDS))"; exit 0; fi
echo $$ > $PIDS
copy() { $SSH $H "mkdir -p $SAFE && rsync -a --partial-dir=.rsync-partial --exclude '*.tmp' $* ~/$R/keyboard-from-photo/training/runs/$NAME/ $SAFE/"; }
log "$NAME: copying to $SAFE every 10 min while the Air is away"
while true; do
  if ! $SSH $H true 2>/dev/null; then log "$NAME: the Studio does not answer; trying again in 10 min"; sleep 600; continue; fi
  # ended: done with 0, or neither the trainer nor its memory guard runs (a failure the guard restarts is not an end)
  if $SSH $H "test \"\$(cat ~/$T/logs/$NAME.done 2>/dev/null)\" = 0 || ! pgrep -f 'train-reade[r].py|studio-memory-guar[d]' > /dev/null"; then
    if copy; then
      bad=""
      for f in model.pt model-last.pt; do                # the weights checked byte for byte, not only by size and time
        a=$($SSH $H "shasum -a 256 $R/keyboard-from-photo/training/runs/$NAME/$f 2>/dev/null" | cut -d' ' -f1)
        b=$($SSH $H "shasum -a 256 $SAFE/$f 2>/dev/null" | cut -d' ' -f1)
        [ -n "$a" ] && [ "$a" = "$b" ] || bad="$bad $f"
      done
      if [ -z "$bad" ]; then
        log "$NAME: ended ($($SSH $H "cat ~/$T/logs/$NAME.done 2>/dev/null || echo 'no trainer, no guard'")); last copy in $SAFE, model.pt and model-last.pt checked (sha-256); the Studio is free"
        break
      fi
      log "$NAME: ended, but the copy of$bad differs from the Studio's: copying again"
      $SSH $H "rm -f $(for f in $bad; do echo $SAFE/$f; done)"
    fi
  else
    copy --exclude model-last.pt
    log "$NAME: $($SSH $H "grep '^step' ~/$T/logs/$NAME.log | tail -1 | cut -d' ' -f1-4") (copied)"
  fi
  sleep 600
done
rm -f $PIDS
