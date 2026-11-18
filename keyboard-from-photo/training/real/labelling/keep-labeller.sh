#!/bin/bash
# Keeps one labeller runner going on the MacBook Pro: `claude` (run-on-pro.sh, Claude Code) or `codex`
# (run-codex-on-pro.sh, SANDBOX=off). Started at login by a launchd agent (install-labeller-agents.sh) through Terminal,
# so it starts by itself once the owner is logged in after a restart (the Pro has restarted on its own: a watchdog
# reset on 2026-11-17). Terminal, because the checkout is under ~/Desktop, which macOS keeps from launchd's own jobs
# (bash there: "Operation not permitted"), and because Claude Code's login in the keychain works in its session. The owner (2026-11-18): "can you run
# these things instead? to make sure you can properly restart".
#
# - a runner started by hand (its pid file alive) is left alone and watched; when it is gone, this starts one;
# - real-review/PAUSE or DONE: nothing starts, and this exits (to go on: remove PAUSE, then
#   `launchctl kickstart gui/$(id -u)/com.seetangent.labeller-<which>`, which opens a keeper again);
# - a runner that ends by itself otherwise (Codex after 6 failures in a row, Claude Code not logged in) is started
#   again after 30 min.
# Log: real-review/keeper.log.
#
#   keyboard-from-photo/training/real/labelling/keep-labeller.sh claude|codex
which=$1
cd "$(dirname "$0")/../../../.." || exit 1
D=keyboard-from-photo/training/data/real-review
L=keyboard-from-photo/training/real/labelling
case $which in
  claude) RUN=$L/run-on-pro.sh; PIDS=/tmp/kb-pro-labeller.pid ;;
  codex) RUN=$L/run-codex-on-pro.sh; PIDS=/tmp/kb-codex-labeller.pid; export SANDBOX=off ;;
  *) echo "usage: keep-labeller.sh claude|codex"; exit 2 ;;
esac
log() { echo "$(date '+%m-%d %H:%M') [$which] $*" >> $D/keeper.log; }
stopped() { [ -f $D/PAUSE ] || [ -f $D/DONE ]; }
KP=/tmp/kb-keeper-$which.pid                      # one keeper of each: a second one (a second Terminal window) leaves
if [ -f $KP ] && kill -0 "$(cat $KP)" 2>/dev/null; then echo "a $which keeper is going already ($(cat $KP))"; exit 0; fi
echo $$ > $KP
log "keeper started (pid $$)"
while true; do
  if stopped; then log "PAUSE or DONE in real-review: not starting"; exit 0; fi
  if [ -f $PIDS ] && kill -0 "$(cat $PIDS)" 2>/dev/null; then sleep 120; continue; fi
  log "no runner going: starting $RUN"
  caffeinate -i $RUN > /dev/null 2>&1 < /dev/null
  rc=$?
  log "runner ended ($rc)"
  if stopped; then exit 0; fi
  sleep 1800
done
