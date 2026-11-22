#!/bin/bash
# The one model (t2: the reader with the key head, from t1-large-dinov3) on the owner's Mac Studio
# (vidar@vidars-mac-studio: M5 Ultra, 64-core GPU, 256 GB), beside Darkbloom, which runs there all the time and is
# never stopped or restarted by this work. On the Studio everything sits in ~/Desktop/develop:
#   jag-ar-en-tekanna/   this repository (pushed from here; no commits there), runs in keyboard-from-photo/training/runs
#   keyboard-training/   uv, Python, the venv, data/ (linked as the repository's keyboard-from-photo/training/data),
#                        logs/ and trials/ (README.txt there)
# Steps:
#   1. push this checkout's main to the Studio's repository (its work tree follows: receive.denyCurrentBranch
#      updateInstead);
#   2. copy what is missing into the Studio's data: the real key boxes, their photos and the real training photos from
#      the MacBook Pro (the labellers' ~/seetangent/real-photos), the start run's weights, the scene sets and every whole
#      key set from the SSD, which is on the Studio since 2026-11-17 (rsync skips what is there);
#   3. start the run under caffeinate (never beside another trainer), with the GPU memory capped (PYTORCH_MPS_HIGH_WATERMARK_RATIO=CAP of the
#      recommended 240 GB) so an oversized batch fails with an error instead of pushing the Mac (and Darkbloom) into
#      swap, as a batch of 64 + 32 without recomputing did on 2026-11-05;
#   4. every 10 minutes: a heartbeat (the step line, the GPU, Darkbloom up or not) here and on the SSD, and the run
#      copied to the SSD's runs-keyboard/ (on the Studio); a run that ends with an error is resumed from its last
#      checkpoint (3 times at most); a log that stands still for 30 minutes stops the watch for a look;
#   5. when done: fetch the run to training/runs/ here, score gold, the key head on the references, compare the
#      heads with t1 and f1, and check it end to end on every board (eval/end-to-end/check-run.sh, FREE=1: on the
#      5070, or the Pro's CPU while it is away; E2E=0 skips it).
# Restartable: a run already going is watched, not started again; a finished one is fetched and scored.
#
#   nohup time-tracking/bin/timelog run --activity "keyboard-from-photo: one model t2 (Studio)" -- \
#     keyboard-from-photo/training/reader/reader-studio.sh [name t2] > /tmp/kb-reader-studio.log 2>&1 &
#
# MEM=large|medium|small|tiny (below) picks how much memory the run takes against how fast it goes; BATCH, KEY_BATCH,
# WORKERS, ACCUM, RECOMPUTE, FLAGS, STEPS, EVERY, LR, CAP and ROOM in the environment override single settings.
# DRY=1 prints the command and stops.
set -u
# commands (from this Mac; the name defaults to t2):
#   reader-studio.sh [name]           start, or resume from the last checkpoint, and watch (as above)
#   reader-studio.sh stop [name]      the trainer finishes its step, writes checkpoint.pt and ends; nothing is lost
#                                     but the steps since then (none); the watcher, seeing logs/<name>.stop, ends
#                                     without scoring. Start again with the first form: it resumes there.
#   reader-studio.sh pause [name]     freeze it where it is (kill -STOP: the GPU is free, its memory stays held)
#   reader-studio.sh continue [name]  let a paused run go on
#   reader-studio.sh status [name]    the last step line, the last checkpoint's step, the GPU, Darkbloom
case "${1:-}" in
  stop|pause|continue|status) CMD=$1; NAME=${2:-t2} ;;
  *) CMD=run; NAME=${1:-t2} ;;
esac
REPO=$(cd "$(dirname "$0")/../../.." && pwd)
H=vidar@vidars-mac-studio
PRO=vidarsoderquist@vidars-macbook-pro
SSD=/Volumes/SSD/seetangent                         # on the Studio since 2026-11-17 (the Pro before): training data, run copies
DATA=$SSD/training-data
LABELS=seetangent/real-photos                       # the labelled real photos: on the Pro, under its home, where the labellers run
# MASKS=<folder> (MASK_SHARE, default 0.1): a second real set of mask-only photos (no labels) drawn on its own share, so
# it does not thin out the labelled REAL set (t4, 2026-11-11: one set of 1,139 labelled + 1,772 mask-only photos at
# 0.2 cut labelled real draws from 20 % to 8 % and lost language, build and profile on gold)
FROM=${FROM:-t1-large-dinov3}                       # the run to start from; REAL, REAL_SHARE and KEY_SHARE below override the real set and the mix, KEY_REAL the real key boxes' file (finder-boxes-clean.jsonl: clean-real-boxes.py)
KEYSETS=${KEYSETS:-"keys-1024 keys-night-1024 keys-day-1024 keys-desk-1024 keys-ctl-1024 keys-cycles-1024 keys-shapes-1024 keys-odd-1024 keys-sp1 keys-sp2 keys-sp3-1024"}   # keys-odd-1024 (keys-o1..o10, the odd shapes) was missing here until 2026-11-17, so no run before t16 had it   # keys-cycles-1024: the 5070's path-traced chunks merged (keys-c9a, ...)
SCENES="synth512v2 synth512e meshes"                # under $DATA; real-photos/train goes as real-train
# EXTRA: more scene sets in the Studio's data/ (brought from the SSD's training-data/ when parked there, studio-data.sh) (names, space-separated: EXTRA="synth512f"), each an --extra
# that joins the synthetic draws by its size; SHARES="<set>=<share> ..." gives sets their own share of the draws instead
# (SHARES="synth768a=0.4": the 768 px renders drawn 40 % of the time, whatever their size against the 512 px sets)
# INPUT: the scene photos' side (default 512); the sets drawn at another size are resized to it (train-reader Scenes)
DEV=Desktop/develop
R=$DEV/jag-ar-en-tekanna                            # paths relative to the Studio's home
T=$DEV/keyboard-training
D=keyboard-from-photo/training/data                 # relative to the repository, where everything runs
# MEM: how much of the Studio a run takes, one knob. Every size learns the same (each update sees BATCH + KEY_BATCH
# photos: --accum draws them in parts and adds the gradients), only the speed and the memory differ:
#   large   fastest. t8's settings (2026-11-13): no recompute, 4 loaders each for the scene and key batches, the GPU
#           capped at 0.36 of its recommended 240 GB (86 GB; the batches peaked at 84): the trainer 96 GB, about
#           117 GB in all with the loaders (before the shared rows), 2.04 s a step. Over the owner's 107 GB budget
#           beside Darkbloom's Sandbox jobs (2026-11-06) when all three run; the memory guard holds the run then.
#           t9 (2026-11-14) ran out of MPS memory four times at large (77 GB of the 86 GB cap, on synth512g's draws).
#   medium  the default: the batches in 2 parts (--accum 2), about half the activations, the cap at 0.24 (58 GB);
#           measured on t9's last 1,500 steps: 2.00 s a step, as fast as large, never out of memory
#   small   in 4 parts, 3 loaders each, the cap at 0.15 (36 GB)
#   tiny    small, plus recomputing the activations in the backward pass (--checkpointing: 1.45x slower, measured
#           2026-11-05), 2 loaders each, the cap at 0.12 (29 GB)
# small and tiny's caps are estimates until a run of each has shown its peak (the guard's log has it): a cap
# too low ends the run with an MPS out-of-memory error at its first key batch, never pushes the Mac into swap.
# ACCUM, WORKERS, CAP, RECOMPUTE (1: --checkpointing) and ROOM (GB available before the guard starts a held run)
# override a size's own.
MEM=${MEM:-medium}
case $MEM in
  large)  M_ACCUM=1; M_WORKERS=4; M_CAP=0.36; M_RECOMPUTE=0; M_ROOM=115 ;;
  medium) M_ACCUM=2; M_WORKERS=4; M_CAP=0.24; M_RECOMPUTE=0; M_ROOM=85 ;;
  small)  M_ACCUM=4; M_WORKERS=3; M_CAP=0.15; M_RECOMPUTE=0; M_ROOM=60 ;;
  tiny)   M_ACCUM=4; M_WORKERS=2; M_CAP=0.12; M_RECOMPUTE=1; M_ROOM=50 ;;
  *) echo "MEM is large, medium, small or tiny, not $MEM"; exit 2 ;;
esac
BATCH=${BATCH:-32}; KEY_BATCH=${KEY_BATCH:-16}; WORKERS=${WORKERS:-$M_WORKERS}; ACCUM=${ACCUM:-$M_ACCUM}
RECOMPUTE=${RECOMPUTE:-$M_RECOMPUTE}; ROOM=${ROOM:-$M_ROOM}
# the first two stages frozen (2.5 % of the weights, 22 % faster) and the blocks' LayerNorm in bf16 (8 % faster
# blocks, the same outputs): docs/studio-speed.md. FLAGS replaces these
FLAGS=${FLAGS:-"--amp-dtype bfloat16 --freeze-stages 2 --ln-bf16"}
FLAGS="$FLAGS --accum $ACCUM$([ "$RECOMPUTE" = 1 ] && echo ' --checkpointing')"
# as much training as the rented plan (35,000 steps of 64 scene photos and 32 key photos over 4 GPUs, half each),
# at this batch: the key photos (1024 px) set the count
STEPS=${STEPS:-$(( 35000 * 32 / KEY_BATCH ))}
EVERY=${EVERY:-5000}                                # a score (held-out, gold, keys) and model.pt
SAVE_EVERY=${SAVE_EVERY:-500}                       # a checkpoint between scores (about 25 minutes)
LR=${LR:-$(python3 -c "print(round(3e-4 * ($BATCH / 16) ** 0.5, 6))")}   # --lr-scale sqrt from the batch of 16
CAP=${CAP:-$M_CAP}                                  # of the GPU's recommended 240 GB (MEM above)
SSH="ssh -o BatchMode=yes -o ConnectTimeout=20 -o ServerAliveInterval=60"
HB=/tmp/kb-reader-heartbeat-studio.log
log() { echo "$(date '+%m-%d %H:%M') $*" | tee -a $HB; $SSH $H "echo '$(date '+%m-%d %H:%M') $*' >> $SSD/reader-heartbeat-studio.log" 2>/dev/null; }

RUN=$R/keyboard-from-photo/training/runs/$NAME
TRAINER="train-reade[r].py --name $NAME "           # any process of the run (caffeinate, sh, python)
PYRUN="^/Users/vidar/$T/venv/bin/python keyboard-from-photo/training/reader/train-reade[r].py --name $NAME "   # python itself
case $CMD in
  stop)
    $SSH $H "touch ~/$T/logs/$NAME.stop; pkill -TERM -f '$PYRUN' || { echo 'no $NAME running'; exit 0; }
      for i in \$(seq 1 180); do pgrep -f '$TRAINER' > /dev/null || break; sleep 5; done
      pgrep -f '$TRAINER' > /dev/null && echo 'still running after 15 minutes' || grep -v '^\s*$' ~/$T/logs/$NAME.log | tail -1"
    exit $? ;;
  pause|continue)
    sig=$([ $CMD = pause ] && echo STOP || echo CONT)
    $SSH $H "p=\$(pgrep -f '$PYRUN') || { echo 'no $NAME running'; exit 1; }; kill -$sig \$p \$(pgrep -P \$p); echo '$NAME: ${CMD}d'"
    exit $? ;;
  status)
    $SSH $H "grep '^step' ~/$T/logs/$NAME.log | tail -1 | cut -d' ' -f1-4; ls -l ~/$RUN/checkpoint.pt 2>/dev/null | awk '{print \"checkpoint written\", \$6, \$7, \$8}'; \
      ps -o stat= -p \$(pgrep -f '$PYRUN' | head -1) 2>/dev/null | grep -q T && echo paused; pgrep -f '$TRAINER' > /dev/null && echo running || echo 'not running'; \
      ioreg -r -d 1 -c IOAccelerator | grep -o '\"Device Utilization %\"=[0-9]*' | head -1 | sed 's/.*=/GPU /;s/\$/ %/'; \
      pgrep -q -f 'darkbloom start|darkbloom-sandbox agent' && echo 'darkbloom up' || echo 'darkbloom DOWN'; \
      test -f ~/$T/logs/$NAME.hold && echo \"held by the memory guard: \$(cat ~/$T/logs/$NAME.hold)\"; \
      pgrep -f 'studio-memory-guar[d].sh $NAME' > /dev/null && echo \"guard up: \$(tail -1 ~/$T/logs/$NAME.guard.log)\" || echo 'guard DOWN'"
    exit 0 ;;
esac

ARGS="--from-run $FROM --backbone convnext_large_dinov3 --heads keyboard --input ${INPUT:-512} --amp $FLAGS --lr $LR --workers $WORKERS --seed 1 \
  --synth $D/synth512v2 --extra $D/synth512e --extra $D/meshes --extra $D/${REAL:-real-train} --share $D/${REAL:-real-train}=${REAL_SHARE:-0.1} \
  ${MASKS:+--extra $D/$MASKS --share $D/$MASKS=${MASK_SHARE:-0.1}} \
  $(for e in ${EXTRA:-}; do printf -- '--extra %s ' $D/$e; done) \
  $(for e in ${SHARES:-}; do printf -- '--share %s ' $D/$e; done) \
  --keys KEYS --key-input 1024 --key-share ${KEY_SHARE:-0.5} --key-held 30 --key-real $D/real-finder/${KEY_REAL:-finder-boxes.jsonl} \
  --batch $BATCH --key-batch $KEY_BATCH --steps $STEPS --every $EVERY --save-every $SAVE_EVERY"
ENV="PYTORCH_ENABLE_MPS_FALLBACK=0 PYTORCH_MPS_HIGH_WATERMARK_RATIO=$CAP PYTORCH_MPS_LOW_WATERMARK_RATIO=$(python3 -c "print(round(0.8 * $CAP, 2))")"
if [ -n "${DRY:-}" ]; then echo "$ENV train-reader.py --name $NAME --resume $ARGS"; exit 0; fi

# 1. the code (NO_PUSH=1 skips it: the Studio's trainer is already the one to run)
# A file the push adds that already lies untracked in the Studio's work tree (a run's metrics.json, written there by
# its training and committed here) stops updateInstead; one identical to this checkout's is cleared and the push
# tried once more (2026-11-18: k7's metrics.json kept t16 from starting for nine hours). A different one stays.
push_code() {
  git -C $REPO push -q $H:$R main 2>/dev/null && return 0
  local there; there=$($SSH $H "git -C ~/$R rev-parse HEAD") || return 1
  git -C $REPO diff --name-only --diff-filter=A $there main | while read -r f; do echo "$(git -C $REPO rev-parse "main:$f") $f"; done \
    | $SSH $H "cd ~/$R && while read -r b f; do [ -f \"\$f\" ] && ! git ls-files --error-unmatch \"\$f\" > /dev/null 2>&1 \
        && [ \"\$(git hash-object \"\$f\")\" = \"\$b\" ] && rm \"\$f\" && echo \"cleared \$f (the same as the push's)\"; done; true" | tee -a $HB
  git -C $REPO push -q $H:$R main
}
[ -n "${NO_PUSH:-}" ] || push_code || { log "ALERT: push to the Studio failed (its work tree changed?)"; exit 3; }
$SSH $H "mkdir -p ~/$T/logs ~/$R/keyboard-from-photo/training/runs/$FROM; test -L ~/$R/$D || ln -s ../../../keyboard-training/data ~/$R/$D"

# 2. the data (NO_SEND=1 skips it: nothing new to send, a resume within minutes): the labelled real photos from the Pro,
#    then the start run, the scene sets and the key sets from the SSD beside the Studio (only key sets whose 1024 px copy
#    is whole: key labels written, no shrink running)
[ -n "${NO_SEND:-}" ] || $SSH $PRO "set -e; S=$H; L=\$HOME/$LABELS; send() { for t in 1 2 3; do rsync -a --partial \"\$1\" \"\$S:\$2\" && return 0; sleep 60; done; return 1; }
  send \$L/finder-boxes.jsonl $T/data/real-finder/
  cd \$L && python3 -c \"import json; print('\\n'.join(json.loads(l)['photo'] for l in open('finder-boxes.jsonl')))\" > /tmp/studio-real.txt
  rsync -a --files-from=/tmp/studio-real.txt . \$S:$T/data/real-finder/
  send \$L/train/ $T/data/real-train
  rsync -a \$L/ \$S:$SSD/real-photos/ || echo 'the real photos could not be backed up to the SSD'" \
  || { log "ALERT: the Pro could not send the real photos"; exit 3; }
# (the Pro's ~/seetangent/real-photos is the labelled photos' working copy since 2026-11-17; the line above keeps the
# SSD's real-photos a backup of it, at every launch)
[ -n "${NO_SEND:-}" ] || $SSH $H "set -e; test -d $DATA || { echo 'the SSD is not mounted on the Studio'; exit 1; }
  rsync -a $SSD/runs-keyboard/$FROM/model.pt ~/$R/keyboard-from-photo/training/runs/$FROM/
  for s in $SCENES; do rsync -a $DATA/\$s ~/$T/data/; done
  cd $DATA; for s in ${EXTRA:-} ${MASKS:-} ${REAL:-}; do [ -d \$s ] && rsync -aR \$s ~/$T/data/; done; true   # -R: synth512h/synth512h-0 lands at data/synth512h/synth512h-0
  cd $DATA; for f in $KEYSETS; do for s in \$f/keys-*; do [ -f \$s/scenes.jsonl ] || continue
    if [ -f \$s/key-labels.jsonl ] && ! pgrep -f \"(shrink-set|key-labels).py.*\$s\" > /dev/null; then rsync -a $DATA/\$s ~/$T/data/; fi; done; done" \
  || { log "ALERT: the Studio could not copy the data from its SSD"; exit 3; }
KEYS=$($SSH $H "cd ~/$R && ls -d $D/keys-* | tr '\n' ' '")
ARGS=${ARGS/--keys KEYS/--keys $KEYS}
log "data on the Studio: $(echo $KEYS | wc -w | tr -d ' ') key sets, $($SSH $H "du -shL ~/$T/data | cut -f1")"

# 3. the run (never a second copy: only a clear "not running" launches)
# the launch command, kept on the Studio (logs/NAME.cmd) so studio-memory-guard.sh can start the run again itself
write_cmd() {
  $SSH $H "echo '$ENV /Users/vidar/$T/venv/bin/python keyboard-from-photo/training/reader/train-reader.py --name $NAME --resume $ARGS \
    >> /Users/vidar/$T/logs/$NAME.log 2>&1; echo \$? > /Users/vidar/$T/logs/$NAME.done' > ~/$T/logs/$NAME.cmd"
}
GUARD="studio-memory-guar[d].sh $NAME"
guard() {   # the memory guard beside the run (one per run; it ends with the run)
  ssh -n -o BatchMode=yes -o ConnectTimeout=20 $H "pgrep -f '$GUARD' > /dev/null || { cd ~/$R && ROOM=$ROOM nohup keyboard-from-photo/training/reader/studio-memory-guard.sh $NAME \
    < /dev/null > /dev/null 2>&1 & }"
}
launch() {
  write_cmd
  ssh -n -o BatchMode=yes -o ConnectTimeout=20 $H "cd ~/$R && rm -f ~/$T/logs/$NAME.done ~/$T/logs/$NAME.stop ~/$T/logs/$NAME.hold && nohup caffeinate -i sh ~/$T/logs/$NAME.cmd \
    < /dev/null > /dev/null 2>&1 &"
  guard
}
state=$($SSH $H "pgrep -f 'train-reade[r].py --name $NAME ' > /dev/null && echo running || { pgrep -f 'train-reade[r].py' > /dev/null && echo other || \
  { test -f ~/$T/logs/$NAME.done && ! test -f ~/$T/logs/$NAME.stop && echo done || echo idle; }; }")   # stopped by hand: resume
# one trainer at a time on the Studio: two at once (each capped at 180 GB) took nearly all 256 GB on 2026-11-05
[ "$state" = other ] && { log "ALERT: another trainer is running on the Studio; not starting $NAME"; exit 2; }
if [ "$state" = idle ]; then
  launch
  log "started $NAME on the Studio (MEM=$MEM): batch $BATCH + key batch $KEY_BATCH, $FLAGS, cap $CAP, lr $LR, $STEPS steps, scored every $EVERY"
else
  $SSH $H "test -f ~/$T/logs/$NAME.cmd" || write_cmd; guard   # watching a run already going: its guard too
fi

# 4-5. watch, copy, resume, finish
SAFE=$SSD/runs-keyboard/$NAME
LOCAL=$REPO/keyboard-from-photo/training/runs/$NAME
last=""; still=0; resumed=0
while true; do
  sleep 600
  if ! $SSH $H true 2>/dev/null; then
    log "the Studio does not answer; waiting"
    for t in 1 2 3 4 5 6; do sleep 150; $SSH $H true 2>/dev/null && break; done
    $SSH $H true 2>/dev/null || { log "ALERT: the Studio is unreachable; the last copy is in $SAFE"; exit 5; }
  fi
  $SSH $H "mkdir -p $SAFE && rsync -a --partial-dir=.rsync-partial --exclude '*.tmp' --exclude model-last.pt ~/$R/keyboard-from-photo/training/runs/$NAME/ $SAFE/" 2>/dev/null
  now=$($SSH $H "grep '^step' ~/$T/logs/$NAME.log | tail -1 | cut -d' ' -f1-4; ioreg -r -d 1 -c IOAccelerator | grep -o '\"Device Utilization %\"=[0-9]*' | head -1 | sed 's/.*=/GPU /;s/\$/ %/'; \
    pgrep -q -f 'darkbloom start|darkbloom-sandbox agent' && echo 'darkbloom up' || echo 'darkbloom DOWN'; \
    vm_stat | awk '/Pages free/ {f=\$3} /occupied by compressor/ {c=\$5} /Swapouts/ {s=\$2} END {printf \"free %.1f GB, compressed %.1f GB, swapouts %d\", f*16384/2^30, c*16384/2^30, s}'; \
    sysctl -n vm.swapusage | awk '{print \", swap used\", \$6}'" 2>/dev/null | tr '\n' ' ')
  log "$NAME: $now"
  step_now=${now%% s/step*}
  if [ "$step_now" = "$last" ]; then still=$((still + 1)); else still=0; fi
  last=$step_now
  if hold=$($SSH $H "cat ~/$T/logs/$NAME.hold" 2>/dev/null); then   # stopped by the memory guard: it starts it again
    log "$NAME held by the memory guard ($hold): $($SSH $H "tail -1 ~/$T/logs/$NAME.guard.log")"; still=0; continue
  fi
  if $SSH $H "test -f ~/$T/logs/$NAME.stop" 2>/dev/null && ! $SSH $H "pgrep -f '$TRAINER' > /dev/null"; then
    log "$NAME stopped by hand: $($SSH $H "grep -v '^\s*$' ~/$T/logs/$NAME.log | tail -1")"; exit 0
  fi
  if $SSH $H "test -f ~/$T/logs/$NAME.done" 2>/dev/null; then
    status=$($SSH $H "cat ~/$T/logs/$NAME.done")
    if [ "$status" != 0 ]; then
      $SSH $H "grep -v '^\s*$' ~/$T/logs/$NAME.log | tail -3" | tee -a $HB
      if $SSH $H "pgrep -f '$GUARD' > /dev/null"; then log "$NAME ended with $status; its memory guard starts it again"; still=0; continue; fi
      if [ $resumed -lt 3 ]; then
        $SSH $H "pgrep -f 'train-reade[r].py' > /dev/null" && { log "ALERT: a trainer is still running after $NAME ended; not resuming"; exit 2; }
        resumed=$((resumed + 1)); launch; log "$NAME ended with $status; resumed from its checkpoint ($resumed of 3)"; still=0; continue
      fi
      log "ALERT: $NAME ended with $status a fourth time; stopped for a look"; exit 4
    fi
    mkdir -p $LOCAL
    rsync -a --exclude '*.tmp' --exclude checkpoint.pt --exclude model-last.pt --exclude steps $H:$R/keyboard-from-photo/training/runs/$NAME/ $LOCAL/ && \
      $SSH $H "mkdir -p $SAFE && rsync -a --exclude '*.tmp' ~/$R/keyboard-from-photo/training/runs/$NAME/ $SAFE/"
    log "$NAME done; fetched to $LOCAL and $SAFE"
    PY=$REPO/mug-from-photo/training/.venv/bin/python
    cd $REPO
    # the scores run on the Studio, not here: the owner's Air runs out of memory with the model loaded (2026-11-12).
    # gold.json's photos are all public and in the Studio's checkout; the key head's private boards live only on the
    # Air, so they are left out (score-finder skips a board whose photo is missing).
    SPY="~/$T/venv/bin/python"; RUNS=keyboard-from-photo/training/runs
    time-tracking/bin/timelog run --activity "keyboard-from-photo: gold score $NAME (Studio)" -- \
      $SSH $H "cd ~/$R && $SPY keyboard-from-photo/training/reader/score-gold.py $NAME" 2>&1 | tail -14 | tee -a $HB
    time-tracking/bin/timelog run --activity "keyboard-from-photo: key head $NAME on the references (Studio)" -- \
      $SSH $H "cd ~/$R && $SPY keyboard-from-photo/training/keys/score-finder.py $RUNS/$NAME --references --gold keyboard-from-photo/eval/gold" 2>&1 | tail -3 | tee -a $HB
    rsync -a $H:$R/$RUNS/$NAME/gold-scores.json $H:$R/$RUNS/$NAME/finder-scores.json $LOCAL/
    $PY keyboard-from-photo/training/reader/compare-heads.py --one $NAME --step1 $FROM --keys f1 2>&1 | tee -a $HB
    # end to end, the product's own score (the owner, 2026-11-16, handing over the product: judge a run by what the
    # built keyboard gets right): every board with the live chain's companions, on the 5070 when it answers, else on
    # the Pro's CPU (about an hour); E2E=0 skips it
    if [ "${E2E:-1}" != 0 ]; then
      e2e_host=pro-all; ssh -o BatchMode=yes -o ConnectTimeout=8 seekopp-gpu true 2> /dev/null && e2e_host=gpu
      E2E_HOST=$e2e_host FREE=1 time-tracking/bin/timelog run --activity "keyboard-from-photo: end to end $NAME ($e2e_host)" -- \
        keyboard-from-photo/eval/end-to-end/check-run.sh reader $NAME 2>&1 | tail -3 | tee -a $HB
    fi
    exit 0
  fi
  [ $still -ge 3 ] && { log "ALERT: $NAME's log has not moved for 30 minutes"; exit 6; }
done
