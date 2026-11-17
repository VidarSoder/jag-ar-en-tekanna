#!/bin/bash
# The one model (t2: the reader with the key head, from t1-large-dinov3) on a rented vast.ai box with several GPUs,
# as the teacher's and the finder's runners did (keys/finder-cloud.sh). It never rents: the instance id comes from
# the owner's go. Steps:
#   1. check the box (GPUs, disk, upload speed from here; a box that fails is deleted before anything is sent);
#   2. send the code (the reader, keys/, catalog/, description/) and the public gold from this Mac, and let the
#      MacBook Pro send t1's weights, the scene sets, the key sets' 1024 px copies and the real key boxes straight
#      to the box (its ssh key attached to the instance). Only key sets whose copy is whole are sent;
#   3. probe the largest --key-batch (8, 6, 4 at 1024 px, checkpointing) next to --batch 16 on one GPU;
#   4. run 150 steps under torchrun on every GPU (a 2× 5090 box died in NCCL at step one on 2026-11-02); if that
#      fails, once more with NCCL_P2P_DISABLE=1; if that fails too, stop for a look (the box is kept);
#   5. set the steps from the measured speed so training ends within HOURS (STEPS in the environment overrides
#      it), train under nohup with a checkpoint at every score (--every 1250);
#   6. every 10 minutes copy the run to the SSD's runs-keyboard/ and write a heartbeat (here and on the SSD);
#      stop for a look when the box is lost, the log stalls for 20 minutes or the credit falls under $5;
#   7. when done: fetch the run to training/runs/ and the SSD, delete the box (only after a clean end), score gold,
#      the key head on the references, and compare the heads with t1 and f1.
# Restartable with the same id: each step leaves a mark on the box (ready, probe, nccl, steps) and is skipped next time.
#
#   nohup time-tracking/bin/timelog run --activity "keyboard-from-photo: one model t2 (rented)" -- \
#     keyboard-from-photo/training/reader/reader-cloud.sh <instance id> [name t2] [hours 5.5] > /tmp/kb-reader-cloud.log 2>&1 &
#
# DRY=1 checks the sets on the Pro and prints the arguments, without touching any box.
#
# NOTE (2026-11-17): the SSD moved from the MacBook Pro to the Mac Studio, and the labelled real photos stayed on the Pro
# at ~/seetangent/real-photos. This cloud script still reads and writes $PRO:$SSD and has not been repointed or run
# since: before the next cloud run, point its SSD uses at the Studio and its real-photos uses at the Pro's home.
set -u
ID=${1:?instance id}; NAME=${2:-t2}; HOURS=${3:-5.5}
V=~/.vastai-venv/bin/vastai
REPO=$(cd "$(dirname "$0")/../../.." && pwd)
PRO=vidarsoderquist@vidars-macbook-pro
SSD=/Volumes/SSD/seetangent
DATA=$SSD/training-data
FROM=t1-large-dinov3
# the key sets: folders on the Pro whose keys-* folders are sets (photos/, scenes.jsonl, boards/). KEYSETS in the
# environment overrides it.
KEYSETS=${KEYSETS:-"keys-1024 keys-night-1024 keys-day-1024 keys-desk-1024 keys-ctl-1024"}
SCENES="synth512v2 synth512e meshes"                # under $DATA; real-photos/train goes as real-train
HB=/tmp/kb-reader-heartbeat.log
H=vast-$ID
ssh_retry() { local rc; for t in 1 2 3 4 5 6; do ssh -o BatchMode=yes -o ConnectTimeout=20 -o ServerAliveInterval=30 "$@"; rc=$?; [ $rc = 255 ] || return $rc; sleep 10; done; return 255; }
SSH=ssh_retry
R=/root/kb/keyboard-from-photo
D=keyboard-from-photo/training/data                 # relative to /root/kb, where everything runs
log() { echo "$(date '+%m-%d %H:%M') $*" | tee -a $HB; $SSH $PRO "echo '$(date '+%m-%d %H:%M') $*' >> $SSD/reader-heartbeat.log" 2>/dev/null; }

# the key sets whose 1024 px copy is finished, as folder/set pairs: keys-night.sh writes a copy's key-labels.jsonl
# last (shrink-set.py, then key-labels.py), and no shrink or labelling still names the set
whole_sets() {
  $SSH $PRO "cd $DATA && for f in $KEYSETS; do for s in \$f/keys-*; do [ -f \$s/scenes.jsonl ] || continue; \
    if [ -f \$s/key-labels.jsonl ] && ! pgrep -f \"(shrink-set|key-labels).py.*\$s\" > /dev/null; then echo \$s; \
    else echo \"skip \$s (its copy is not finished)\" >&2; fi; done; done"
}

if [ "${DRY:-0}" = 1 ]; then
  sets=$(whole_sets)
  echo "key sets: $(echo $sets | wc -w | tr -d ' ') ($(echo $sets | tr '\n' ' '))"
  $SSH $PRO "cd $SSD && du -sch $(printf 'training-data/%s ' $SCENES $sets) real-photos/train | tail -1; \
    ls runs-keyboard/$FROM/model.pt real-photos/finder-boxes.jsonl"
  echo "gold: $(du -sh $REPO/keyboard-from-photo/eval/gold/photos $REPO/keyboard-from-photo/eval/gold/masks | awk '{print $1}' | tr '\n' ' ')"
  for r in f1 $FROM; do ls $REPO/keyboard-from-photo/training/runs/$r/*.json > /dev/null || echo "missing: runs/$r"; done
  exit 0
fi

( exec -a "vast-$ID reader-driver" sleep 1209600 ) &   # the mug part's cost watch (vast-watch.sh) deletes a box no process names
DRIVER=$!
trap 'kill $DRIVER 2>/dev/null' EXIT

until line=$($V show instances --raw 2>/dev/null | python3 -c "
import json,sys
for x in json.load(sys.stdin):
    p = (x.get('ports') or {}).get('22/tcp')
    if x['id'] == $ID and x.get('actual_status') == 'running' and p: print(x['public_ipaddr'], p[0]['HostPort'])") && [ -n "$line" ]; do sleep 30; done
set -- $line
IP=$1; PORT=$2
grep -q "^Host $H\$" ~/.ssh/config.d/seekopp-vast || printf 'Host %s\n  HostName %s\n  Port %s\n  User root\n  StrictHostKeyChecking accept-new\n  ServerAliveInterval 30\n\n' $H $IP $PORT >> ~/.ssh/config.d/seekopp-vast
for i in $(seq 1 30); do $SSH $H true 2>/dev/null && break; sleep 20; done
$SSH $H true 2>/dev/null || { log "ALERT: $H does not answer; left as it is"; exit 5; }   # silence is never a reason to delete
NGPU=$($SSH $H 'nvidia-smi --query-gpu=name --format=csv,noheader | wc -l' 2>/dev/null)
CPUS=$($SSH $H nproc 2>/dev/null)
WORKERS=$(( ${CPUS:-8} / ${NGPU:-1} - 1 )); [ $WORKERS -gt 8 ] && WORKERS=8; [ $WORKERS -lt 2 ] && WORKERS=2

# 1-2. the box, then the code and the data
if [ "$($SSH $H 'test -f /root/kb/ready && echo yes || echo no' 2>/dev/null)" = no ]; then
  gpu=$($SSH $H 'nvidia-smi --query-gpu=name,memory.total --format=csv,noheader | head -1' 2>/dev/null)
  free=$($SSH $H "df -BG --output=avail /root | tail -1 | tr -dc 0-9" 2>/dev/null)
  t0=$(python3 -c "import time; print(time.time())")
  dd if=/dev/zero bs=1048576 count=100 2>/dev/null | $SSH $H 'cat > /dev/null' 2>/dev/null
  speed=$(python3 -c "import time; print(round(100 / (time.time() - $t0), 1))")
  log "$H: $NGPU× $gpu, $CPUS CPUs, ${free} GB free, upload from here ${speed} MB/s"
  # about 70 GB of data, the runs and the checkpoints: 120 GB free
  if [ "${NGPU:-0}" -lt 1 ] || [ "${free:-0}" -lt 120 ] || ! python3 -c "import sys; sys.exit(0 if $speed >= 8 else 1)"; then
    log "REJECTED $H; deleting it"; $V destroy instance $ID -y; exit 2
  fi
  $SSH $H "pip install -q timm==1.0.30 scipy pillow 2>&1 | tail -1; python -c 'import torch; print(torch.__version__, torch.cuda.get_device_name(0))'" | tee -a $HB
  key=$(ssh -o BatchMode=yes $PRO 'cat ~/.ssh/id_ed25519.pub 2>/dev/null || cat ~/.ssh/id_rsa.pub')
  [ -n "$key" ] || { log "ALERT: the Pro has no ssh key to send data with"; exit 3; }
  $V attach ssh $ID "$key" > /dev/null
  $SSH $H "mkdir -p $R/training/runs/$FROM $R/training/data/real-finder $R/eval/gold"
  rsync -a --exclude __pycache__ --exclude '*.sh' $REPO/keyboard-from-photo/training/reader $REPO/keyboard-from-photo/training/keys $H:$R/training/
  rsync -a $REPO/keyboard-from-photo/catalog $REPO/keyboard-from-photo/description $H:$R/          # the vocab reads catalog/looks.json
  rsync -a $REPO/keyboard-from-photo/eval/gold/gold.json $REPO/keyboard-from-photo/eval/gold/photos $REPO/keyboard-from-photo/eval/gold/masks $H:$R/eval/gold/
  send() {                                          # send <folder on the Pro> <folder on the box>: three tries, resuming
    local ok=0 t; for t in 1 2 3; do
      $SSH $PRO "rsync -a --partial -e 'ssh -p $PORT -o StrictHostKeyChecking=accept-new' $1 root@$IP:$2" && { ok=1; break; }
      log "upload of $1: try $t failed"; sleep 60
    done
    [ $ok = 1 ] || { log "ALERT: upload of $1 failed"; exit 3; }
  }
  send $SSD/runs-keyboard/$FROM/model.pt $R/training/runs/$FROM/
  send $SSD/real-photos/finder-boxes.jsonl $R/training/data/real-finder/
  $SSH $PRO "cd $SSD/real-photos && python3 -c \"import json; print('\\n'.join(json.loads(l)['photo'] for l in open('finder-boxes.jsonl')))\" > /tmp/reader-real.txt && \
    rsync -a --files-from=/tmp/reader-real.txt -e 'ssh -p $PORT' . root@$IP:$R/training/data/real-finder/" || { log "ALERT: upload of the real photos failed"; exit 3; }
  send $SSD/real-photos/train/ $R/training/data/real-train
  for s in $SCENES; do send $DATA/$s $R/training/data/; log "sent $s"; done
  sets=$(whole_sets 2>> $HB)
  [ -n "$sets" ] || { log "ALERT: no whole key set on the Pro"; exit 3; }
  for s in $sets; do                                # each set keeps its own name (keys-a, keys-m1, ...), so they sit side by side
    send $DATA/$s $R/training/data/
    log "sent $s ($($SSH $H "ls $R/training/data/$(basename $s)/photos | wc -l") photos)"
  done
  $SSH $H "touch /root/kb/ready"
fi

KEYS=$($SSH $H "cd /root/kb && ls -d $D/keys-* | tr '\n' ' '")
ARGS="--from-run $FROM --backbone convnext_large_dinov3 --heads keyboard --input 512 --amp --checkpointing \
  --lr 0.0003 --lr-scale sqrt --workers $WORKERS --seed 1 \
  --synth $D/synth512v2 --extra $D/synth512e --extra $D/meshes --extra $D/real-train --share $D/real-train=0.1 \
  --keys $KEYS --key-input 1024 --key-share 0.5 --key-held 30 --key-real $D/real-finder/finder-boxes.jsonl --batch 16"
# a short run's speed: the mean s/step at step 150 (scene and key batches mixed), or nothing if it failed. The run
# goes to a log in the background and is stopped once the line is there (a pipe into grep -m1 does not stop it
# where SIGPIPE is ignored); 40 minutes at most, startup included
trial() {                                           # trial <name> <env> <launcher> <key batch>
  $SSH $H "cd /root/kb && rm -rf $R/training/runs/$1 && \
    ( $2 timeout 2400 $3 $R/training/reader/train-reader.py --name $1 $ARGS --key-batch $4 --steps 1000000 --every 1000000 \
      > /root/kb/$1.log 2>&1 < /dev/null & ); sleep 30; \
    for i in \$(seq 1 480); do grep -q '^step 150 ' $1.log && break; pgrep -f 'train-reade[r].py --name $1 ' > /dev/null || break; sleep 5; done; \
    grep -m1 '^step 150 ' $1.log | awk '{print \$3}'; pkill -f 'train-reade[r].py --name $1 '; sleep 10; rm -rf $R/training/runs/$1"
}

# 3. the largest key batch that fits one GPU
probe=$($SSH $H "cat /root/kb/probe 2>/dev/null")
if [ -z "$probe" ]; then
  for kb in 8 6 4; do
    secs=$(trial probe-$kb "" python $kb)
    if [ -n "$secs" ]; then probe="$kb $secs"; break; fi
    log "probe: key batch $kb does not fit ($($SSH $H "tail -1 /root/kb/probe-$kb.log | cut -c1-160"))"
  done
  [ -z "$probe" ] && { log "ALERT: no key batch fits one GPU"; exit 4; }
  $SSH $H "echo '$probe' > /root/kb/probe"
  log "probe: key batch $probe s/step on one GPU"
fi
read -r kb secs1 <<< "$probe"

# 4. every GPU together, before the long run
NCCL=$($SSH $H "cat /root/kb/nccl 2>/dev/null")
if [ -z "$NCCL" ]; then
  for env in "NCCL_DEBUG=WARN" "NCCL_DEBUG=WARN NCCL_P2P_DISABLE=1"; do
    secs=$(trial ddp-test "$env" "torchrun --nproc_per_node=$NGPU" $kb)
    if [ -n "$secs" ]; then NCCL="$env $secs"; break; fi
    log "torchrun on $NGPU GPUs failed with $env ($($SSH $H "tail -1 /root/kb/ddp-test.log | cut -c1-160"))"
  done
  [ -z "$NCCL" ] && { log "ALERT: torchrun fails on $H; kept for a look (one GPU at $secs1 s/step, or another box)"; exit 8; }
  $SSH $H "echo '$NCCL' > /root/kb/nccl"
  log "torchrun on $NGPU GPUs: ${NCCL##* } s/step ($NCCL)"
fi
secs=${NCCL##* }; ENV=${NCCL% *}

# 5. the steps, and the run
steps=$($SSH $H "cat /root/kb/steps 2>/dev/null")
if [ -z "$steps" ]; then                          # scoring every 1250 steps: about a tenth on top
  steps=${STEPS:-$(python3 -c "print(max(1250, int($HOURS * 3600 / ($secs * 1.1)) // 1250 * 1250))")}
  $SSH $H "echo $steps > /root/kb/steps"
fi
state=$($SSH $H "pgrep -f 'train-reade[r].py --name $NAME' > /dev/null && echo running || { test -f /root/kb/$NAME.done && echo done || echo idle; }")
if [ "$state" = idle ]; then                      # only a clear "not running": an unanswered check never launches
  # plain ssh, never retried (a resent launch starts a second run), stdin closed so ssh returns at once
  ssh -n -o BatchMode=yes -o ConnectTimeout=20 $H "cd /root/kb && nohup sh -c '$ENV torchrun --nproc_per_node=$NGPU $R/training/reader/train-reader.py --name $NAME --resume \
    $ARGS --key-batch $kb --steps $steps --every 1250 >> $NAME.log 2>&1; echo \$? > $NAME.done' < /dev/null > /dev/null 2>&1 &"
  log "started $NAME: $NGPU GPUs, batch 16 + key batch $kb each, $steps steps at $secs s/step (about $HOURS h), $(echo $KEYS | wc -w | tr -d ' ') key sets"
fi

# 6-7. watch, copy back, finish
SAFE=$SSD/runs-keyboard/$NAME
LOCAL=$REPO/keyboard-from-photo/training/runs/$NAME
last=""; still=0
while true; do
  sleep 600
  if ! $SSH $H true 2>/dev/null; then             # a blip on either side: up to 15 minutes before it counts as lost
    log "$H does not answer; waiting"
    for t in 1 2 3 4 5 6; do sleep 150; $SSH $H true 2>/dev/null && break; done
    $SSH $H true 2>/dev/null || { log "ALERT: $H lost; the last checkpoint is in $SAFE"; exit 5; }
  fi
  $SSH $PRO "mkdir -p $SAFE && rsync -a --partial-dir=.rsync-partial --timeout=300 --exclude '*.tmp' --exclude model-last.pt -e 'ssh -p $PORT' root@$IP:$R/training/runs/$NAME/ $SAFE/" 2>/dev/null
  now=$($SSH $H "grep '^step' /root/kb/$NAME.log | tail -1; nvidia-smi --query-gpu=utilization.gpu,memory.used --format=csv,noheader | head -1" 2>/dev/null | tr '\n' ' ')
  credit=$($V show user --raw 2>/dev/null | python3 -c "import json,sys; print(round(json.load(sys.stdin).get('credit',0),2))")
  log "$NAME: $now | credit \$$credit"
  if [ "$now" = "$last" ]; then still=$((still + 1)); else still=0; fi
  last=$now
  if $SSH $H "test -f /root/kb/$NAME.done" 2>/dev/null; then
    status=$($SSH $H "cat /root/kb/$NAME.done")
    mkdir -p $LOCAL
    rsync -a --exclude '*.tmp' --exclude checkpoint.pt --exclude model-last.pt $H:$R/training/runs/$NAME/ $LOCAL/ && \
      $SSH $PRO "rsync -a --exclude '*.tmp' -e 'ssh -p $PORT' root@$IP:$R/training/runs/$NAME/ $SAFE/"
    $SSH $H "tail -3 /root/kb/$NAME.log" | tee -a $HB
    log "$NAME ended ($status); fetched to $LOCAL and $SAFE"
    if [ "$status" = 0 ] && [ -f $LOCAL/model.pt ]; then
      $V destroy instance $ID -y && log "deleted $H"
      PY=$REPO/mug-from-photo/training/.venv/bin/python
      cd $REPO
      time-tracking/bin/timelog run --activity "keyboard-from-photo: gold score $NAME" -- \
        $PY keyboard-from-photo/training/reader/score-gold.py $NAME 2>&1 | tail -14 | tee -a $HB
      time-tracking/bin/timelog run --activity "keyboard-from-photo: key head $NAME on the references" -- \
        $PY keyboard-from-photo/training/keys/score-finder.py $LOCAL --references --gold $REPO/keyboard-from-photo/eval/gold 2>&1 | tail -3 | tee -a $HB
      $PY keyboard-from-photo/training/reader/compare-heads.py --one $NAME --step1 $FROM --keys f1 2>&1 | tee -a $HB
    else
      log "ALERT: $NAME ended with $status; box kept for a look"
    fi
    exit 0
  fi
  [ $still -ge 2 ] && { log "ALERT: $NAME's log has not moved for 20 minutes"; exit 6; }
  python3 -c "import sys; sys.exit(0 if float('${credit:-0}') >= 5 else 1)" || { log "ALERT: credit \$$credit, under \$5"; exit 7; }
done
