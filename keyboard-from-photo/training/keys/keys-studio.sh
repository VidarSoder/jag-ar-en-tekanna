#!/bin/bash
# A key reader run (train-keys.py) on the owner's Mac Studio, beside Darkbloom, which runs there all the time and is
# never stopped or restarted by this work; from this Mac (the owner's Air), as reader-studio.sh runs the reader. Since
# 2026-11-16: the key reader is where the product loses most (legends, end to end), and the Studio's GPU takes the
# big teacher's ConvNeXt-Large as its backbone (k6: train-keys.py --backbone convnext_large_dinov3 --backbone-from t13).
#   1. push this checkout's main to the Studio's repository (its work tree follows);
#   2. the sets must be in the Studio's keyboard-training/data already (SETS, names there), the backbone's run in its
#      training/runs (reader-studio.sh leaves every reader run there);
#   3. start the run under caffeinate, the GPU memory capped (PYTORCH_MPS_HIGH_WATERMARK_RATIO=CAP of the recommended
#      240 GB) so it cannot push the Mac, and Darkbloom, into swap; never beside another trainer;
#   4. every 10 minutes: a heartbeat (the step line, the GPU, Darkbloom up or not); a run that ends with an error is
#      resumed from its checkpoint (train-keys.py --resume; 3 times at most); a log standing still for 30 minutes
#      stops the watch for a look;
#   5. when done: fetch the run to training/runs/ here and to the SSD (runs-keyboard/, on the Studio since 2026-11-17), then check it end to
#      end on every board (eval/end-to-end/check-run.sh keys NAME, FREE=1: on the 5070, or the Pro's CPU while it is
#      away; E2E=0 skips it).
#
#   nohup time-tracking/bin/timelog run --activity "keyboard-from-photo: key reader k6 (Studio)" -- \
#     keyboard-from-photo/training/keys/keys-studio.sh k6 > /tmp/kb-keys-studio.log 2>&1 &
#
# ARGS (the trainer's own arguments, without --name, --keys, --share and --resume) and SETS, SHARES ("<set>=<share>"),
# CAP in the environment override the defaults below (k5's sets and mix, the backbone from t13). DRY=1 prints the
# command and stops.
set -u
NAME=${1:?usage: keys-studio.sh NAME}
REPO=$(cd "$(dirname "$0")/../../.." && pwd)
H=vidar@vidars-mac-studio
PRO=vidarsoderquist@vidars-macbook-pro
SSD=/Volumes/SSD/seetangent
DEV=Desktop/develop
R=$DEV/jag-ar-en-tekanna
T=$DEV/keyboard-training
D=keyboard-from-photo/training/data
SETS=${SETS:-"keys-c keys-d keys-f keys-sp1-0 keys-sp1-1 keys-sp1-2 keys-sp1-3 keys-sp2-0 keys-sp2-1 keys-sp2-2 keys-sp2-3 real-keys-settled"}
SHARES=${SHARES:-"real-keys-settled=0.1"}
ARGS=${ARGS:-"--backbone convnext_large_dinov3 --backbone-from t13 --body-lr 0.1 --steps 30000 --batch 8 --per-photo 32 --lr 0.0005 --every 1000 --held 200 --workers 4 --amp --seed 0"}
CAP=${CAP:-0.25}
SSH="ssh -o BatchMode=yes -o ConnectTimeout=20 -o ServerAliveInterval=60"
HB=/tmp/kb-keys-heartbeat-studio.log
log() { echo "$(date '+%m-%d %H:%M') $*" | tee -a $HB; }
PYRUN="train-key[s].py --name $NAME "
ANY="train-key[s].py|train-reade[r].py"
CMD="PYTORCH_ENABLE_MPS_FALLBACK=0 PYTORCH_MPS_HIGH_WATERMARK_RATIO=$CAP PYTORCH_MPS_LOW_WATERMARK_RATIO=$(python3 -c "print(round(0.8 * $CAP, 2))") \
/Users/vidar/$T/venv/bin/python keyboard-from-photo/training/keys/train-keys.py --name $NAME --resume $ARGS \
--keys $(for s in $SETS; do printf '%s/%s ' $D $s; done) $(for s in $SHARES; do printf -- '--share %s/%s ' $D $s; done)"
if [ -n "${DRY:-}" ]; then echo "$CMD"; exit 0; fi

[ -n "${NO_PUSH:-}" ] || git -C $REPO push -q $H:$R main || { log "ALERT: push to the Studio failed (its work tree changed?)"; exit 3; }
missing=$($SSH $H "cd ~/$R && for s in $SETS; do test -f $D/\$s/scenes.jsonl || echo \$s; done")
[ -z "$missing" ] || { log "ALERT: not on the Studio: $missing"; exit 3; }

launch() {
  $SSH $H "mkdir -p ~/$T/logs && echo '$CMD >> /Users/vidar/$T/logs/$NAME.log 2>&1; echo \$? > /Users/vidar/$T/logs/$NAME.done' > ~/$T/logs/$NAME.cmd"
  ssh -n -o BatchMode=yes -o ConnectTimeout=20 $H "cd ~/$R && rm -f ~/$T/logs/$NAME.done && nohup caffeinate -i sh ~/$T/logs/$NAME.cmd < /dev/null > /dev/null 2>&1 &"
}
state=$($SSH $H "pgrep -f '$PYRUN' > /dev/null && echo running || { pgrep -f '$ANY' > /dev/null && echo other || { test -f ~/$T/logs/$NAME.done && echo done || echo idle; }; }")
[ "$state" = other ] && { log "ALERT: another trainer is running on the Studio; not starting $NAME"; exit 2; }
if [ "$state" = idle ]; then launch; log "started $NAME on the Studio: $ARGS, cap $CAP"; fi

SAFE=$SSD/runs-keyboard/$NAME
LOCAL=$REPO/keyboard-from-photo/training/runs/$NAME
last=""; still=0; resumed=0
while true; do
  [ "$state" = done ] || sleep 600
  state=watching
  if ! $SSH $H true 2>/dev/null; then
    log "the Studio does not answer; waiting"; sleep 900
    $SSH $H true 2>/dev/null || { log "ALERT: the Studio is unreachable"; exit 5; }
  fi
  now=$($SSH $H "grep '^step' ~/$T/logs/$NAME.log | tail -1 | cut -d' ' -f1-4; ioreg -r -d 1 -c IOAccelerator | grep -o '\"Device Utilization %\"=[0-9]*' | head -1 | sed 's/.*=/GPU /;s/\$/ %/'; \
    pgrep -q -f 'darkbloom start|darkbloom-sandbox agent' && echo 'darkbloom up' || echo 'darkbloom DOWN'; \
    vm_stat | awk '/Pages free/ {f=\$3} END {printf \"free %.1f GB\", f*16384/2^30}'" 2>/dev/null | tr '\n' ' ')
  log "$NAME: $now"
  step_now=${now%% s/step*}
  if [ "$step_now" = "$last" ]; then still=$((still + 1)); else still=0; fi
  last=$step_now
  if $SSH $H "test -f ~/$T/logs/$NAME.done" 2>/dev/null; then
    status=$($SSH $H "cat ~/$T/logs/$NAME.done")
    if [ "$status" != 0 ]; then
      $SSH $H "grep -v '^\s*$' ~/$T/logs/$NAME.log | tail -3" | tee -a $HB
      [ $resumed -lt 3 ] || { log "ALERT: $NAME ended with $status a fourth time; stopped for a look"; exit 4; }
      $SSH $H "pgrep -f '$ANY' > /dev/null" && { log "ALERT: a trainer is still running after $NAME ended"; exit 2; }
      resumed=$((resumed + 1)); launch; log "$NAME ended with $status; resumed from its checkpoint ($resumed of 3)"; still=0; continue
    fi
    mkdir -p $LOCAL
    rsync -a --exclude '*.tmp' --exclude checkpoint.pt --exclude model-last.pt $H:$R/keyboard-from-photo/training/runs/$NAME/ $LOCAL/ && \
      $SSH $H "mkdir -p $SAFE && rsync -a --exclude '*.tmp' --exclude checkpoint.pt ~/$R/keyboard-from-photo/training/runs/$NAME/ $SAFE/"
    log "$NAME done; fetched to $LOCAL and $SAFE: $(python3 -c "import json; print(json.dumps(json.load(open('$LOCAL/metrics.json')).get('best'))[:300])")"
    cd $REPO
    if [ "${E2E:-1}" != 0 ]; then
      e2e_host=pro-all; ssh -o BatchMode=yes -o ConnectTimeout=8 seekopp-gpu true 2> /dev/null && e2e_host=gpu
      E2E_HOST=$e2e_host FREE=1 time-tracking/bin/timelog run --activity "keyboard-from-photo: end to end $NAME ($e2e_host)" -- \
        keyboard-from-photo/eval/end-to-end/check-run.sh keys $NAME 2>&1 | tail -3 | tee -a $HB
    fi
    exit 0
  fi
  [ $still -ge 3 ] && { log "ALERT: $NAME's log has not moved for 30 minutes"; exit 6; }
done
