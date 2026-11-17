#!/bin/bash
# t2 carried on from the Studio's checkpoint on a rented vast.ai box (several RTX 5090s), one box at a time, every
# step kept (the owner, 2026-11-06: "test to start running steps on some of them", "make sure you save checkpoints so
# we dont just waste money"). It never rents: the instance id comes from the owner's go.
#
#   reader-cloud-continue.sh <instance id> trial   # check the box, send a slice (about 8.5 GB), train ~400 real steps
#   reader-cloud-continue.sh <instance id> full    # send the rest, train to the end, fetch, delete the box, score
#
# The run is t2 itself with the Studio's plan (the same global batch, 32 scene + 16 key photos a step split over the
# GPUs, the same learning rate and 70,000 steps), so the steps go on exactly where the Studio stopped and a checkpoint
# from either machine carries on on the other. Checkpoints: every 100 steps in the trial, every 500 in the full run;
# the Pro copies the run (checkpoint included) to the SSD's runs-keyboard/t2 every 10 minutes; the Studio gets the
# latest checkpoint every 30 minutes and whenever the rented run stops or ends, and each scored model (model.pt and
# metrics.json, every 5,000 steps) goes to the Studio and this Mac's training/runs/t2 as soon as it is written (the
# owner: "send things home that are done").
# trial: a box that fails its checks or does not train is deleted (exit 2); a good one is kept, marked trial-ok (exit 0).
# full: watches every 10 minutes; under $3 credit it copies the checkpoint back and deletes the box (exit 7); a box
# lost or a log stalled for 20 minutes exits (5, 6) with the last checkpoint on the SSD.
#
# NOTE (2026-11-17): the SSD moved from the MacBook Pro to the Mac Studio, and the labelled real photos stayed on the Pro
# at ~/seetangent/real-photos. This cloud script still reads and writes $PRO:$SSD and has not been repointed or run
# since: before the next cloud run, point its SSD uses at the Studio and its real-photos uses at the Pro's home.
set -u
ID=${1:?instance id}; MODE=${2:?trial or full}; NAME=t2
V=~/.vastai-venv/bin/vastai
REPO=$(cd "$(dirname "$0")/../../.." && pwd)
PRO=vidarsoderquist@vidars-macbook-pro
STUDIO=vidar@vidars-mac-studio
STUDIO_RUN=Desktop/develop/jag-ar-en-tekanna/keyboard-from-photo/training/runs/$NAME
SSD=/Volumes/SSD/seetangent
DATA=$SSD/training-data
FROM=t1-large-dinov3
KEYSETS=${KEYSETS:-"keys-1024 keys-night-1024 keys-day-1024 keys-desk-1024 keys-ctl-1024 keys-cycles-1024 keys-odd-1024"}
SLICE_KEYS="keys-ctl-1024/keys-n1 keys-ctl-1024/keys-n10 keys-night-1024/keys-g8"   # the trial's key sets
TRIAL_STEPS=${TRIAL_STEPS:-400}
HB=/tmp/kb-reader-heartbeat.log
H=vast-$ID
ssh_retry() { local rc; for t in 1 2 3 4 5 6; do ssh -o BatchMode=yes -o ConnectTimeout=20 -o ServerAliveInterval=30 "$@"; rc=$?; [ $rc = 255 ] || return $rc; sleep 10; done; return 255; }
SSH=ssh_retry
R=/root/kb/keyboard-from-photo
D=keyboard-from-photo/training/data
log() { echo "$(date '+%m-%d %H:%M') $*" | tee -a $HB; $SSH $PRO "echo '$(date '+%m-%d %H:%M') $*' >> $SSD/reader-heartbeat.log" 2>/dev/null; }
credit() { $V show user --raw 2>/dev/null | python3 -c "import json,sys; print(round(json.load(sys.stdin).get('credit',0),2))"; }

( exec -a "vast-$ID reader-driver" sleep 1209600 ) &   # the mug part's cost watch deletes a box no process names
DRIVER=$!
trap 'kill $DRIVER 2>/dev/null' EXIT

until line=$($V show instances --raw 2>/dev/null | python3 -c "
import json,sys
for x in json.load(sys.stdin):
    p = (x.get('ports') or {}).get('22/tcp')
    if x['id'] == $ID and x.get('actual_status') == 'running' and p: print(x['public_ipaddr'], p[0]['HostPort'])") && [ -n "$line" ]; do sleep 20; done
set -- $line
IP=$1; PORT=$2
grep -q "^Host $H\$" ~/.ssh/config.d/seekopp-vast || printf 'Host %s\n  HostName %s\n  Port %s\n  User root\n  StrictHostKeyChecking accept-new\n  ServerAliveInterval 30\n\n' $H $IP $PORT >> ~/.ssh/config.d/seekopp-vast
for i in $(seq 1 30); do $SSH $H true 2>/dev/null && break; sleep 20; done
$SSH $H true 2>/dev/null || { log "ALERT: $H does not answer; left as it is"; exit 5; }
NGPU=$($SSH $H 'nvidia-smi --query-gpu=name --format=csv,noheader | wc -l' 2>/dev/null)
CPUS=$($SSH $H nproc 2>/dev/null)
WORKERS=$(( ${CPUS:-8} / ${NGPU:-1} - 1 )); [ $WORKERS -gt 4 ] && WORKERS=4   # each loader holds every set's rows (about 2.2 GB): 4 GPUs x 2 kinds x 4; [ $WORKERS -lt 2 ] && WORKERS=2
reject() { log "REJECTED $H: $1; deleting it"; $V destroy instance $ID -y > /dev/null; exit 2; }
send() {   # send <path on the Pro> <folder on the box>: three tries, resuming
  local t; for t in 1 2 3; do
    $SSH $PRO "rsync -a --partial -e 'ssh -p $PORT -o StrictHostKeyChecking=accept-new' $1 root@$IP:$2" && return 0
    log "upload of $1: try $t failed"; sleep 60
  done
  log "ALERT: upload of $1 failed"; exit 3
}
back() {   # the box's run to the SSD (checkpoint included), then that checkpoint to the Studio
  $SSH $PRO "mkdir -p $SSD/runs-keyboard/$NAME && rsync -a --partial-dir=.rsync-partial --timeout=300 --exclude '*.tmp' --exclude model-last.pt \
    -e 'ssh -p $PORT' root@$IP:$R/training/runs/$NAME/ $SSD/runs-keyboard/$NAME/" 2>/dev/null || { log "copy back from $H failed"; return 1; }
  [ "${1:-}" = studio ] && $SSH $PRO "rsync -a --partial-dir=.rsync-partial $SSD/runs-keyboard/$NAME/checkpoint.pt $STUDIO:$STUDIO_RUN/" 2>/dev/null && \
    log "checkpoint (the last save before step $(saved_step)) on the SSD and the Studio"
  return 0
}
home() {   # a new score's model.pt and metrics.json (already on the SSD) to the Studio and this Mac
  local m; m=$($SSH $PRO "stat -f %m $SSD/runs-keyboard/$NAME/model.pt" 2>/dev/null)
  [ -n "$m" ] && [ "$m" != "${HOME_MODEL:-}" ] || return 0
  $SSH $PRO "rsync -a $SSD/runs-keyboard/$NAME/model.pt $SSD/runs-keyboard/$NAME/metrics.json $STUDIO:$STUDIO_RUN/" 2>/dev/null && \
    mkdir -p $REPO/keyboard-from-photo/training/runs/$NAME && \
    rsync -a $PRO:$SSD/runs-keyboard/$NAME/model.pt $PRO:$SSD/runs-keyboard/$NAME/metrics.json $REPO/keyboard-from-photo/training/runs/$NAME/ && \
    { HOME_MODEL=$m; log "scored model home (Studio, this Mac): $(python3 -c "import json; h=json.load(open('$REPO/keyboard-from-photo/training/runs/$NAME/metrics.json'))['history'][-1]; print('step', h['step'], 'gold mask', h.get('goldMaskIoU'), 'ref', h.get('refAcc'))" 2>/dev/null)"; }
}
saved_step() { $SSH $H "grep -E '^step [0-9]+ ' /root/kb/$NAME.log | tail -1 | awk '{print \$2}'" 2>/dev/null; }

ARGS() {   # the Studio's plan, split over the GPUs; $1: --keys list, $2: scene sets, $3: save every
  echo "--from-run $FROM --backbone convnext_large_dinov3 --heads keyboard --input 512 --amp --amp-dtype bfloat16 --checkpointing \
    --lr 0.000424 --workers $WORKERS --seed 1 $2 --extra $D/real-train --share $D/real-train=0.1 \
    --keys $1 --key-input 1024 --key-share 0.5 --key-held 30 --key-real $D/real-finder/finder-boxes.jsonl \
    --batch $((32 / NGPU)) --key-batch $((16 / NGPU)) --steps 70000 --every 5000 --save-every $3"
}
launch() {   # $1: args; plain ssh, never retried (a resent launch starts a second run)
  ssh -n -o BatchMode=yes -o ConnectTimeout=20 $H "cd /root/kb; rm -f $NAME.done; nohup sh -c '${NCCL:-NCCL_DEBUG=WARN} torchrun --nproc_per_node=$NGPU \
    $R/training/reader/train-reader.py --name $NAME --resume $1 >> $NAME.log 2>&1; echo \$? > $NAME.done' < /dev/null > /dev/null 2>&1 &"
}
stop_run() {   # under torchrun SIGTERM does not save: wait for the next checkpoint, then stop
  local before; before=$($SSH $H "stat -c %Y $R/training/runs/$NAME/checkpoint.pt" 2>/dev/null)
  for i in $(seq 1 120); do
    [ "$($SSH $H "stat -c %Y $R/training/runs/$NAME/checkpoint.pt" 2>/dev/null)" != "$before" ] && break; sleep 10
  done
  sleep 20; $SSH $H "pkill -f 'torchru[n]'; pkill -f 'train-reade[r].py'; sleep 15; pgrep -f 'train-reade[r].py' > /dev/null && pkill -9 -f 'train-reade[r].py'; true"
}

if [ $MODE = trial ]; then
  gpu=$($SSH $H 'nvidia-smi --query-gpu=name,memory.total --format=csv,noheader | head -1' 2>/dev/null)
  free=$($SSH $H "df -BG --output=avail /root | tail -1 | tr -dc 0-9" 2>/dev/null)
  [ "${NGPU:-0}" -ge 2 ] && [ $((16 % NGPU)) = 0 ] || reject "$NGPU GPUs (the plan's batch splits over 2 or 4)"
  [ "${free:-0}" -ge 130 ] || reject "${free} GB free"
  key=$(ssh -o BatchMode=yes $PRO 'cat ~/.ssh/id_ed25519.pub 2>/dev/null || cat ~/.ssh/id_rsa.pub')
  [ -n "$key" ] || { log "ALERT: the Pro has no ssh key to send data with"; exit 3; }
  $V attach ssh $ID "$key" > /dev/null; sleep 15
  # the Pro sends nearly all the data, so its upload to the box is what counts (200 MB)
  speed=$($SSH $PRO "t0=\$(python3 -c 'import time; print(time.time())'); dd if=/dev/zero bs=1048576 count=200 2>/dev/null | \
    ssh -o StrictHostKeyChecking=accept-new -o ConnectTimeout=20 -p $PORT root@$IP 'cat > /dev/null' && python3 -c \"import time; print(round(200 / (time.time() - \$t0), 1))\"" 2>/dev/null)
  log "$H: ${NGPU}× $gpu, $CPUS CPUs, ${free} GB free, upload from the Pro ${speed:-?} MB/s"
  python3 -c "import sys; sys.exit(0 if float('${speed:-0}') >= 8 else 1)" || reject "upload from the Pro ${speed:-?} MB/s"
  $SSH $H "which rsync > /dev/null || { apt-get update -qq && apt-get install -y -qq rsync > /dev/null; }; pip install -q timm==1.0.30 scipy pillow jsonschema 2>&1 | tail -1; python -c 'import torch; print(torch.__version__, torch.cuda.get_device_name(0))'" | tee -a $HB
  $SSH $H "mkdir -p $R/training/runs/$FROM $R/training/runs/$NAME $R/training/data/real-finder $R/eval/gold"
  rsync -a --exclude __pycache__ --exclude '*.sh' $REPO/keyboard-from-photo/training/reader $REPO/keyboard-from-photo/training/keys $H:$R/training/
  rsync -a $REPO/keyboard-from-photo/catalog $REPO/keyboard-from-photo/description $H:$R/
  rsync -a $REPO/keyboard-from-photo/eval/gold/gold.json $REPO/keyboard-from-photo/eval/gold/photos $REPO/keyboard-from-photo/eval/gold/masks $H:$R/eval/gold/
  # the Studio's latest checkpoint onto the SSD first (kept there as checkpoint-<step>.pt too), then to the box
  $SSH $PRO "set -e; mkdir -p $SSD/runs-keyboard/$NAME; rsync -a $STUDIO:$STUDIO_RUN/ $SSD/runs-keyboard/$NAME/; cd $SSD/runs-keyboard/$NAME; \
    s=\$(ssh $STUDIO \"grep -E '^stopped at step|^step [0-9]+ ' Desktop/develop/keyboard-training/logs/$NAME.log | tail -1\" | grep -oE '[0-9]+' | head -1); \
    [ -f checkpoint-\$s.pt ] || cp checkpoint.pt checkpoint-\$s.pt; echo \$s" > /tmp/kb-cloud-start-step || { log "ALERT: no checkpoint from the Studio"; exit 3; }
  START=$(cat /tmp/kb-cloud-start-step)
  send "$SSD/runs-keyboard/$NAME/checkpoint.pt $SSD/runs-keyboard/$NAME/metrics.json" $R/training/runs/$NAME/
  send $SSD/runs-keyboard/$FROM/model.pt $R/training/runs/$FROM/
  send $SSD/real-photos/finder-boxes.jsonl $R/training/data/real-finder/
  $SSH $PRO "cd $SSD/real-photos && python3 -c \"import json; print('\\n'.join(json.loads(l)['photo'] for l in open('finder-boxes.jsonl')))\" > /tmp/reader-real.txt && \
    rsync -a --files-from=/tmp/reader-real.txt -e 'ssh -p $PORT' . root@$IP:$R/training/data/real-finder/" || { log "ALERT: upload of the real photos failed"; exit 3; }
  send $SSD/real-photos/train/ $R/training/data/real-train
  for s in synth512v2 meshes $SLICE_KEYS; do send $DATA/$s $R/training/data/; done
  log "slice sent to $H (from step $START): synth512v2, meshes, real-train, $(echo $SLICE_KEYS | wc -w | tr -d ' ') key sets"
  keys=$(for s in $SLICE_KEYS; do printf "$D/%s " $(basename $s); done)
  for NCCL in "NCCL_DEBUG=WARN" "NCCL_DEBUG=WARN NCCL_P2P_DISABLE=1"; do
    $SSH $H "rm -f /root/kb/$NAME.log"
    launch "$(ARGS "$keys" "--synth $D/synth512v2 --extra $D/meshes" 100)"
    log "trial on $H: $NGPU GPUs, batch $((32 / NGPU)) + key batch $((16 / NGPU)) each, $NCCL"
    first=""; t_first=0; last=""; t_last=0
    for i in $(seq 1 240); do                         # 40 minutes at most, startup included
      sleep 10
      s=$(saved_step)
      if [ -n "$s" ]; then
        [ -z "$first" ] && { first=$s; t_first=$(date +%s); }
        last=$s; t_last=$(date +%s)
        [ $((last - START)) -ge $TRIAL_STEPS ] && break
      fi
      $SSH $H "test -f /root/kb/$NAME.done" && break
    done
    resumed=$($SSH $H "grep -m1 '^resumed at step' /root/kb/$NAME.log | awk '{print \$4}'")
    if [ -n "$last" ] && [ "$resumed" = "$START" ] && [ $((last - START)) -ge $TRIAL_STEPS ]; then break; fi
    log "trial with $NCCL did not train: $($SSH $H "grep -v '^\s*$' /root/kb/$NAME.log | tail -2 | cut -c1-200" | tr '\n' ' ')"
    $SSH $H "pkill -f 'torchru[n]'; pkill -f 'train-reade[r].py'; sleep 10"; last=""
  done
  [ -n "$last" ] || { back studio; reject "no steps on $NGPU GPUs"; }
  pace=$(python3 -c "print(round(($t_last - $t_first) / max(1, $last - $first), 3))")
  losses=$($SSH $H "grep -E '^step [0-9]+ ' /root/kb/$NAME.log | tail -1 | cut -d' ' -f4-")
  gpus=$($SSH $H "nvidia-smi --query-gpu=utilization.gpu,memory.used --format=csv,noheader | tr '\n' ';'")
  stop_run; back studio
  hours=$(python3 -c "print(round((70000 - $last) * $pace / 3600, 1))")
  log "TRIAL OK on $H: resumed at $START, now step $(saved_step), $pace s/step on $NGPU GPUs (Studio about 3.1); the rest about $hours h; $losses; GPUs $gpus; credit \$$(credit)"
  $SSH $H "echo '$pace' > /root/kb/trial-ok"
  exit 0
fi

# full: the rest of the data, then the run to its end
[ "$($SSH $H 'cat /root/kb/trial-ok 2>/dev/null')" ] || { log "ALERT: $H has no good trial; run the trial first"; exit 2; }
NCCL=${NCCL:-NCCL_DEBUG=WARN}
if [ "$($SSH $H 'test -f /root/kb/ready && echo yes || echo no')" = no ]; then
  send $DATA/synth512e $R/training/data/
  sets=$($SSH $PRO "cd $DATA && for f in $KEYSETS; do for s in \$f/keys-*; do [ -f \$s/scenes.jsonl ] && [ -f \$s/key-labels.jsonl ] && echo \$s; done; done")
  for s in $sets; do send $DATA/$s $R/training/data/; done
  $SSH $H "touch /root/kb/ready"; log "all data on $H: $(echo $sets | wc -w | tr -d ' ') key sets"
fi
# carry on from the box's own checkpoint (the trial's)
KEYS=$($SSH $H "cd /root/kb && ls -d $D/keys-* | tr '\n' ' '")
state=$($SSH $H "pgrep -f 'train-reade[r].py --name $NAME' > /dev/null && echo running || echo idle")
if [ "$state" = idle ]; then
  launch "$(ARGS "$KEYS" "--synth $D/synth512v2 --extra $D/synth512e --extra $D/meshes" 500)"
  log "started $NAME on $H: $NGPU GPUs, all $(echo $KEYS | wc -w | tr -d ' ') key sets, checkpoint every 500 steps"
fi
LOCAL=$REPO/keyboard-from-photo/training/runs/$NAME
last=""; still=0; n=0
while true; do
  sleep 600; n=$((n + 1))
  if ! $SSH $H true 2>/dev/null; then
    log "$H does not answer; waiting"
    for t in 1 2 3 4 5 6; do sleep 150; $SSH $H true 2>/dev/null && break; done
    $SSH $H true 2>/dev/null || { log "ALERT: $H lost; the last checkpoint is on the SSD (runs-keyboard/$NAME)"; exit 5; }
  fi
  if [ $((n % 3)) = 0 ]; then back studio; else back; fi
  home
  now=$($SSH $H "grep -E '^step [0-9]+ ' /root/kb/$NAME.log | tail -1 | cut -d' ' -f1-4; nvidia-smi --query-gpu=utilization.gpu --format=csv,noheader | tr '\n' ' '" 2>/dev/null | tr '\n' ' ')
  c=$(credit)
  log "$NAME: $now| credit \$$c"
  if [ "$now" = "$last" ]; then still=$((still + 1)); else still=0; fi
  last=$now
  if $SSH $H "test -f /root/kb/$NAME.done" 2>/dev/null; then
    status=$($SSH $H "cat /root/kb/$NAME.done")
    back studio; mkdir -p $LOCAL
    rsync -a --exclude '*.tmp' --exclude checkpoint.pt --exclude model-last.pt $H:$R/training/runs/$NAME/ $LOCAL/
    $SSH $H "tail -3 /root/kb/$NAME.log" | tee -a $HB
    if [ "$status" = 0 ] && [ -f $LOCAL/model.pt ] && $SSH $H "grep -q '^step 70000 ' /root/kb/$NAME.log"; then
      $V destroy instance $ID -y > /dev/null && log "$NAME done; fetched; deleted $H"
      PY=$REPO/mug-from-photo/training/.venv/bin/python
      cd $REPO
      time-tracking/bin/timelog run --activity "keyboard-from-photo: gold score $NAME" -- \
        $PY keyboard-from-photo/training/reader/score-gold.py $NAME 2>&1 | tail -14 | tee -a $HB
      time-tracking/bin/timelog run --activity "keyboard-from-photo: key head $NAME on the references" -- \
        $PY keyboard-from-photo/training/keys/score-finder.py $LOCAL --references --gold $REPO/keyboard-from-photo/eval/gold 2>&1 | tail -3 | tee -a $HB
      $PY keyboard-from-photo/training/reader/compare-heads.py --one $NAME --step1 $FROM --keys f1 2>&1 | tee -a $HB
      exit 0
    fi
    log "ALERT: $NAME ended with $status before its end; box kept for a look, checkpoint on the SSD and the Studio"; exit 4
  fi
  [ $still -ge 2 ] && { back studio; log "ALERT: $NAME's log has not moved for 20 minutes; checkpoint on the SSD and the Studio"; exit 6; }
  if python3 -c "import sys; sys.exit(0 if float('${c:-0}') < 3 else 1)"; then
    stop_run; back studio; $V destroy instance $ID -y > /dev/null
    log "ALERT: credit \$$c: stopped at a checkpoint (step $(saved_step), on the SSD and the Studio) and deleted $H"; exit 7
  fi
done
