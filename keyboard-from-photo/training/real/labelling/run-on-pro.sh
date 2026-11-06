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
  caffeinate -i "$CLAUDE" -p "$(cat $BRIEF)" --permission-mode bypassPermissions --max-turns 600 < /dev/null >> $D/runner.log 2>&1
  rc=$?
  echo "$(date '+%m-%d %H:%M') batch ended ($rc)" >> $D/runner.log
  if [ $rc -ne 0 ]; then
    fails=$((fails + 1))
    [ $fails -ge 5 ] && { echo "$(date '+%m-%d %H:%M') 5 failed batches in a row: stopped" >> $D/runner.log; exit 1; }
    sleep 300                                           # the network or a usage limit: wait, then try again
  else
    fails=0
  fi
done
echo "$(date '+%m-%d %H:%M') stopped: $(ls $D/PAUSE $D/DONE 2>/dev/null)" >> $D/runner.log
