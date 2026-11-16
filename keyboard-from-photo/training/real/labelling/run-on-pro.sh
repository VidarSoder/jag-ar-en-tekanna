#!/bin/bash
# The careful labeller on the MacBook Pro (pro-labeller.md): Claude Code, headless, one batch of 12 photos a run,
# again and again until every real photo is reviewed and its mask exact (real-review/DONE), or until real-review/PAUSE
# exists (the owner or the keyboard session pauses it; delete the file and start this again to go on). Runs in the
# Pro's checkout (~/Desktop/develop/jag-ar-en-tekanna), whose hooks record every token in the ledger.
#
# Start it from a Terminal on the Pro itself (Claude Code and Cursor keep their logins in the keychain, which is locked
# over ssh: started over ssh, every batch fails "Not logged in", and the runner now stops on that):
#   cd ~/Desktop/develop/jag-ar-en-tekanna && nohup caffeinate -i \
#     keyboard-from-photo/training/real/labelling/run-on-pro.sh > /dev/null 2>&1 < /dev/null &
#
# It must keep going with nobody watching (the Air may be off for days): a usage limit is waited out, other failures
# (the network, a crash) back off 5 min, then 30 min, then an hour at a time, and it never gives up on its own.
# A second copy started by mistake exits (pid file); a copy started while a batch of an older copy still runs waits
# for that batch to end, so the runner can be swapped without losing a batch.
cd "$(dirname "$0")/../../../.." || exit 1
D=keyboard-from-photo/training/data/real-review
BRIEF=keyboard-from-photo/training/real/labelling/pro-labeller.md
CLAUDE=${CLAUDE:-$HOME/.local/bin/claude}
# ENGINE=cursor: the batches run the same model through Cursor's CLI on the owner's Cursor credits, each run's exact
# usage going to the ledger, until Cursor stops giving usable runs (credits gone, an error); then Claude Code takes over.
# Cursor keeps its login in the keychain, which is locked over ssh: start this from a Terminal on the Pro itself.
# REPLACE=1 takes over from a runner already going (a batch of its still in progress is waited for).
ENGINE=${ENGINE:-claude}
CURSOR=${CURSOR:-$HOME/.local/bin/cursor-agent}
CURSOR_MODEL=${CURSOR_MODEL:-claude-opus-5-5-high}
CURSOR_BRIEF=keyboard-from-photo/training/real/labelling/pro-labeller-cursor.md
RECORD=keyboard-from-photo/training/real/labelling/record-cursor-usage.py
PIDS=/tmp/kb-pro-labeller.pid
# photo-review.py next claims each batch's photos under this name (claims.jsonl), so this runs beside the Codex runner
# (run-codex-on-pro.sh, KB_LABELLER=codex) without the two getting the same photo (2026-11-16)
export KB_LABELLER=claude-code
mkdir -p $D
log() { echo "$(date '+%m-%d %H:%M') $*" >> $D/runner.log; }
if [ -f $PIDS ] && kill -0 "$(cat $PIDS)" 2>/dev/null; then
  if [ -z "${REPLACE:-}" ]; then echo "already running ($(cat $PIDS))"; exit 0; fi
  old=$(cat $PIDS); waiting=$(pgrep -P "$old" sleep)
  kill "$old"; [ -z "$waiting" ] || kill $waiting
  while kill -0 "$old" 2>/dev/null; do sleep 1; done
  log "runner $old replaced (engine $ENGINE)"
fi
echo $$ > $PIDS
while pgrep -f "# The careful labeller|# This run is through Cursor" > /dev/null; do sleep 60; done   # an older runner's batch
fails=0
while [ ! -f $D/PAUSE ] && [ ! -f $D/DONE ]; do
  log "batch starts ($ENGINE)"
  out=$(mktemp)
  if [ "$ENGINE" = cursor ]; then
    KB_LABELLER=cursor; mkdir -p $D/cursor-streams
    stream=$D/cursor-streams/$(date +%m%d-%H%M%S).jsonl
    caffeinate -i "$CURSOR" -p "$(cat $CURSOR_BRIEF $BRIEF)" --model "$CURSOR_MODEL" --output-format stream-json --force --trust \
      --workspace "$PWD" < /dev/null > "$stream" 2> "$out"
    rc=$?
    /usr/bin/python3 $RECORD "$stream" >> $D/runner.log 2>> "$out"
    recorded=$?
    if [ $rc -ne 0 ] || [ $recorded -ne 0 ]; then
      log "Cursor stopped (exit $rc, usage $recorded): $(tail -3 "$out" | cut -c1-300); Claude Code takes over"
      rm -f "$out"; ENGINE=claude; continue
    fi
    log "batch ended (cursor)"; rm -f "$out"; fails=0; continue
  fi
  KB_LABELLER=claude-code
  caffeinate -i "$CLAUDE" -p "$(cat $BRIEF)" --permission-mode bypassPermissions --max-turns 600 < /dev/null > "$out" 2>&1
  rc=$?
  cat "$out" >> $D/runner.log
  log "batch ended ($rc)"
  if [ $rc -ne 0 ] && grep -qiE "hit your .*limit|usage limit|rate limit" "$out"; then
    rm -f "$out"; log "usage limit: waiting 30 min"; sleep 1800; continue     # not a failure: wait it out
  fi
  if [ $rc -ne 0 ] && grep -q "Not logged in" "$out"; then   # started over ssh: the keychain with the login is locked
    rm -f "$out"; log "Claude Code is not logged in (started over ssh?): start this from a Terminal on the Pro itself"; exit 1
  fi
  rm -f "$out"
  if [ $rc -ne 0 ]; then
    fails=$((fails + 1))
    if [ $fails -le 3 ]; then wait=300; elif [ $fails -le 6 ]; then wait=1800; else wait=3600; fi
    log "failure $fails in a row: waiting $((wait / 60)) min"
    sleep $wait
  else
    fails=0
  fi
done
log "stopped: $(ls $D/PAUSE $D/DONE 2>/dev/null)"
rm -f $PIDS
