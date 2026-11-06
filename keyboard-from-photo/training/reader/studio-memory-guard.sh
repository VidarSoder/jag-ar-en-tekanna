#!/bin/bash
# Runs on the Mac Studio beside a reader run, so the run neither starves the owner's Darkbloom nor crawls when
# Darkbloom's sandbox VMs take memory (on the night of 2026-11-05 two macOS VMs ran jobs from 01:30 to 08:07; free
# memory fell to 0.1 GB with 93 GB compressed, and t2 went from 3.06 to 3.7 s/step until it was restarted).
# reader-studio.sh starts it (nohup) with the run; it keeps working while the laptop that watches the run sleeps.
#
#   studio-memory-guard.sh NAME
#
# Every CHECK seconds it reads the memory (vm_stat: available = free + inactive + speculative + purgeable pages,
# and what the compressor holds) and the run's step, and:
# - squeeze: available under LOW GB with more than COMP GB compressed for SQUEEZE minutes -> it writes
#   logs/NAME.hold and stops the run with SIGTERM (train-reader.py saves a checkpoint at that step and ends);
# - held: once HOLD minutes have passed and ROOM GB have been available for ROOM_MIN minutes, it starts the run
#   again from logs/NAME.cmd (the launch command reader-studio.sh wrote) and removes the hold;
# - slow: the last hour's s/step SLOW times the best hour's since the run started, for SLOW_MIN minutes, with at
#   least 20 GB available -> a clean restart (stop, start) to get the memory back out of the compressor; at most
#   once every 3 hours;
# - crashed: logs/NAME.done not 0, no hold, no stop -> it starts the run again, at most 3 times (then it stops
#   for a look); the watching laptop leaves resuming to the guard while the guard runs.
# It never starts a run while any other trainer runs, never touches Darkbloom, and ends when the run is stopped
# by hand (logs/NAME.stop) or finishes (done 0). Log: logs/NAME.guard.log (a line every 5 minutes, with the
# biggest processes, and every action).
set -u
NAME=${1:?name}
T=${T:-$HOME/Desktop/develop/keyboard-training}; L=$T/logs; R=${R:-$HOME/Desktop/develop/jag-ar-en-tekanna}
CHECK=${CHECK:-60}; LOW=${LOW:-10}; COMP=${COMP:-40}; SQUEEZE=${SQUEEZE:-5}
HOLD=${HOLD:-20}; ROOM=${ROOM:-115}; ROOM_MIN=${ROOM_MIN:-15}; SLOW=${SLOW:-1.25}; SLOW_MIN=${SLOW_MIN:-30}
TRAINER="train-reade[r].py --name $NAME "               # any process of this run
ANY=${ANY:-"train-reade[r].py"}                          # any trainer at all
PYRUN="^$T/venv/bin/python keyboard-from-photo/training/reader/$TRAINER"
GLOG=$L/$NAME.guard.log
PIDF=$L/$NAME.guard.pid
if [ -f $PIDF ] && kill -0 "$(cat $PIDF)" 2>/dev/null && ps -o command= -p "$(cat $PIDF)" | grep -q "studio-memory-guar[d].sh $NAME"; then
  exit 0                                                  # one guard per run
fi
echo $$ > $PIDF
log() { echo "$(date '+%m-%d %H:%M:%S') $*" >> $GLOG; }
mem() {   # available GB, compressed GB (what the compressor occupies)
  vm_stat | awk '/Pages free/ {f=$3} /Pages inactive/ {i=$3} /Pages speculative/ {s=$3} /Pages purgeable/ {p=$3}
    /occupied by compressor/ {c=$5} END {printf "%d %d\n", (f+i+s+p)*16384/2^30, c*16384/2^30}'
}
step() { tail -n 200 $L/$NAME.log 2>/dev/null | grep '^step' | tail -1 | awk '{print $2}'; }
running() { pgrep -f "$TRAINER" > /dev/null; }
stop_run() {   # $1: why; the hold first, so the watcher never takes the stop for the end
  echo "$1" > $L/$NAME.hold; log "stopping $NAME: $1"
  pkill -TERM -f "$PYRUN"
  for i in $(seq 1 180); do running || break; sleep 5; done
  running && log "ALERT: $NAME still running 15 minutes after SIGTERM" || log "stopped: $(grep -v '^\s*$' $L/$NAME.log | tail -1)"
}
start_run() {   # $1: why
  [ -f $L/$NAME.cmd ] || { log "ALERT: no $L/$NAME.cmd; cannot start $NAME"; return 1; }
  pgrep -f "$ANY" > /dev/null && { log "a trainer is running; not starting $NAME"; return 1; }
  rm -f $L/$NAME.done
  (cd $R && nohup caffeinate -i sh $L/$NAME.cmd < /dev/null > /dev/null 2>&1 &)
  rm -f $L/$NAME.hold; started=$(date +%s); samples=(); best=""
  log "started $NAME again: $1"
}
started=$(date +%s); held_at=0; squeeze=0; room=0; slow=0; last_restart=$started; crashes=0; n=0
samples=(); best=""                                       # "epoch step" a minute apart; the best hour's s/step
log "guard for $NAME up (squeeze: under $LOW GB available with over $COMP GB compressed for $SQUEEZE min; resume at $ROOM GB for $ROOM_MIN min)"
while true; do
  read avail comp <<< "$(mem)"
  now=$(date +%s); s=$(step)
  if [ -f $L/$NAME.hold ]; then
    [ $held_at = 0 ] && held_at=$now
    [ -f $L/$NAME.stop ] && { rm -f $L/$NAME.hold; log "$NAME stopped by hand while held; guard ends"; rm -f $PIDF; exit 0; }
    [ "$avail" -ge $ROOM ] && room=$((room + 1)) || room=0
    if [ $(( (now - held_at) / 60 )) -ge $HOLD ] && [ $((room * CHECK / 60)) -ge $ROOM_MIN ] && ! running; then
      start_run "memory back ($avail GB available, $comp GB compressed) after $(( (now - held_at) / 60 )) min held" && held_at=0 && room=0
    fi
  elif running; then
    held_at=0
    if [ "$avail" -lt $LOW ] && [ "$comp" -gt $COMP ]; then squeeze=$((squeeze + 1)); else squeeze=0; fi
    if [ $((squeeze * CHECK / 60)) -ge $SQUEEZE ]; then
      stop_run "squeeze: $avail GB available, $comp GB compressed for $SQUEEZE min (step $s)"; squeeze=0; continue
    fi
    if [ -n "$s" ]; then                                  # the last hour's pace against the best hour's
      # a run resumed from a checkpoint trained elsewhere (the rented box: 18,838 to 21,000 on 2026-11-06) jumps in
      # the log, as does one started again further back: either starts the measuring over, or that jump reads as a
      # best hour of 1.1 s/step and every honest hour after it as slow
      if [ ${#samples[@]} -gt 0 ]; then
        read tp sp <<< "${samples[${#samples[@]}-1]}"
        if [ "$s" -lt "$sp" ] || { [ $((s - sp)) -gt 500 ] && [ $(( (s - sp) * 2 )) -gt $(( now - tp + CHECK )) ]; }; then
          log "step $sp to $s in $((now - tp)) s: not training here at that pace; measuring the pace again"; samples=(); best=""; slow=0
        fi
      fi
      samples+=("$now $s"); [ ${#samples[@]} -gt $((3600 / CHECK + 1)) ] && samples=("${samples[@]:1}")
      read t0 s0 <<< "${samples[0]}"
      if [ $((now - t0)) -ge 3500 ] && [ "$s" -gt "$s0" ]; then
        pace=$(echo "($now - $t0) / ($s - $s0)" | bc -l)
        [ -z "$best" ] || [ "$(echo "$pace < $best" | bc)" = 1 ] && best=$pace
        if [ "$(echo "$pace > $SLOW * $best" | bc)" = 1 ]; then slow=$((slow + 1)); else slow=0; fi
        if [ $((slow * CHECK / 60)) -ge $SLOW_MIN ] && [ $((now - last_restart)) -ge 10800 ] && [ "$avail" -ge 20 ]; then
          log "slow: $(printf %.2f $pace) s/step over the last hour against the best $(printf %.2f $best); a clean restart"
          stop_run "slow restart (step $s)"; last_restart=$(date +%s); slow=0
          start_run "after the slow restart"; continue
        fi
      fi
    fi
  else
    [ -f $L/$NAME.stop ] && { log "$NAME stopped by hand; guard ends"; rm -f $PIDF; exit 0; }
    if [ -f $L/$NAME.done ]; then
      status=$(cat $L/$NAME.done)
      [ "$status" = 0 ] && { log "$NAME finished; guard ends"; rm -f $PIDF; exit 0; }
      crashes=$((crashes + 1))
      [ $crashes -gt 3 ] && { log "ALERT: $NAME ended with $status a fourth time; stopped for a look"; rm -f $PIDF; exit 4; }
      log "$NAME ended with $status: $(grep -v '^\s*$' $L/$NAME.log | tail -1)"
      start_run "after ending with $status ($crashes of 3)"
    fi
  fi
  n=$((n + 1))
  if [ $((n * CHECK % 300)) -lt $CHECK ]; then
    top3=$(top -l 1 -o mem -n 4 -stats command,mem 2>/dev/null | tail -4 | awk '{printf "%s %s, ", $1, $2}')
    log "step ${s:-?}, $avail GB available, $comp GB compressed$([ -f $L/$NAME.hold ] && echo ', HELD')${best:+, best $(printf %.2f $best) s/step}; $top3"
  fi
  sleep $CHECK
done
