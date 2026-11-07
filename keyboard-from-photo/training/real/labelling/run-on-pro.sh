#!/bin/bash
# The careful labeller on the MacBook Pro (pro-labeller.md): Claude Code, headless, one batch of 25 photos a run,
# again and again until every real photo is reviewed and its mask exact (real-review/DONE), or until real-review/PAUSE
# exists (the owner or the keyboard session pauses it; delete the file and start this again to go on). Runs in the
# Pro's checkout (~/Desktop/develop/jag-ar-en-tekanna), whose hooks record every token in the ledger.
#
#   ssh vidarsoderquist@vidars-macbook-pro 'cd ~/Desktop/develop/jag-ar-en-tekanna && nohup \
#     keyboard-from-photo/training/real/labelling/run-on-pro.sh > /dev/null 2>&1 &'
cd "$(dirname "$0")/../../../.." || exit 1
D=keyboard-from-photo/training/data/real-review
BRIEF=keyboard-from-photo/training/real/labelling/pro-labeller.md
CLAUDE=${CLAUDE:-$HOME/.local/bin/claude}
mkdir -p $D
exec 9> /tmp/kb-pro-labeller.lock
flock -n 9 2>/dev/null || { command -v flock > /dev/null && { echo "already running"; exit 0; }; }
fails=0
while [ ! -f $D/PAUSE ] && [ ! -f $D/DONE ]; do
  echo "$(date '+%m-%d %H:%M') batch starts" >> $D/runner.log
  out=$(mktemp)
  caffeinate -i "$CLAUDE" -p "$(cat $BRIEF)" --permission-mode bypassPermissions --max-turns 600 < /dev/null > "$out" 2>&1
  rc=$?
  cat "$out" >> $D/runner.log
  echo "$(date '+%m-%d %H:%M') batch ended ($rc)" >> $D/runner.log
  if [ $rc -ne 0 ] && grep -qiE "hit your .*limit|usage limit|rate limit" "$out"; then
    rm -f "$out"
    echo "$(date '+%m-%d %H:%M') usage limit: waiting 30 min" >> $D/runner.log
    sleep 1800                                          # a usage limit is not a failure: wait it out, however long
    continue
  fi
  rm -f "$out"
  if [ $rc -ne 0 ]; then
    fails=$((fails + 1))
    [ $fails -ge 5 ] && { echo "$(date '+%m-%d %H:%M') 5 failed batches in a row: stopped" >> $D/runner.log; exit 1; }
    sleep 300                                           # the network or a usage limit: wait, then try again
  else
    fails=0
  fi
done
echo "$(date '+%m-%d %H:%M') stopped: $(ls $D/PAUSE $D/DONE 2>/dev/null)" >> $D/runner.log
