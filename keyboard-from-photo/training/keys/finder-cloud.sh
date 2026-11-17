#!/bin/bash
# The key finder's full run on a rented vast.ai box with several GPUs (the owner's go, 2026-11-02), as the teacher's
# runner did: check the machine (GPUs, upload speed), send the code, the teacher's weights and the data (the sets'
# 1024 px copies, shrink-set.py: from the MacBook Pro's SSD and from the 5070 straight to the box, each machine's key
# attached to the instance; every folder named keys-* in those places is a set), probe the largest batch that fits
# one GPU and its speed, set the steps so training ends within --hours, train under torchrun with a checkpoint at
# every score, and every 10 minutes copy the run back and write a heartbeat. When it is done: fetch it to this
# checkout's training/runs/ and the SSD's runs-keyboard/, score it on the reference boards, delete the machine.
# Exits for a look when something is wrong (lost machine, stalled log, credit under $5); restartable with the same id.
#
#   nohup time-tracking/bin/timelog run --activity "keyboard-from-photo: key finder f1 (rented)" -- \
#     keyboard-from-photo/training/keys/finder-cloud.sh <instance id> [name f1] [hours 6] > /tmp/kb-finder-cloud.log 2>&1 &
#
# NOTE (2026-11-17): the SSD moved from the MacBook Pro to the Mac Studio, and the labelled real photos stayed on the Pro
# at ~/seetangent/real-photos. This cloud script still reads and writes $PRO:$SSD and has not been repointed or run
# since: before the next cloud run, point its SSD uses at the Studio and its real-photos uses at the Pro's home.
set -u
ID=$1; NAME=${2:-f1}; HOURS=${3:-6}
V=~/.vastai-venv/bin/vastai
REPO=$(cd "$(dirname "$0")/../../.." && pwd)
PRO=vidarsoderquist@vidars-macbook-pro
SSD=/Volumes/SSD/seetangent
GPU=vidar@seekopp-gpu
# where the sets' 1024 px copies are: machine and folder whose keys-* folders are sets (photos/, scenes.jsonl, boards/),
# or machine and one set's folder (one with a scenes.jsonl). SOURCES in the environment overrides it, e.g. to leave out a machine
# that is offline, or a set still being copied.
SOURCES=${SOURCES:-"$PRO:$SSD/training-data/keys-1024 $PRO:$SSD/training-data/keys-night-1024 $GPU:seetangent-gpu/keys-night-1024"}
HB=/tmp/kb-finder-heartbeat.log
H=vast-$ID                                       # the mug part's cost watch (vast-watch.sh) deletes a machine no process names
( exec -a "vast-$ID finder-driver" sleep 1209600 ) &
DRIVER=$!
trap 'kill $DRIVER 2>/dev/null' EXIT
ssh_retry() { local rc; for t in 1 2 3 4 5 6; do ssh -o BatchMode=yes -o ConnectTimeout=20 -o ServerAliveInterval=30 "$@"; rc=$?; [ $rc = 255 ] || return $rc; sleep 10; done; return 255; }
SSH=ssh_retry
R=/root/kb/keyboard-from-photo
D=keyboard-from-photo/training/data
log() { echo "$(date '+%m-%d %H:%M') $*" | tee -a $HB; $SSH $PRO "echo '$(date '+%m-%d %H:%M') $*' >> $SSD/finder-heartbeat.log" 2>/dev/null; }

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

if [ "$($SSH $H 'test -f /root/kb/ready && echo yes || echo no' 2>/dev/null)" = no ]; then
  gpu=$($SSH $H 'nvidia-smi --query-gpu=name,memory.total --format=csv,noheader; nproc; df -h /root | tail -1' 2>/dev/null | tr '\n' ' ')
  t0=$(python3 -c "import time; print(time.time())")
  dd if=/dev/zero bs=1048576 count=100 2>/dev/null | $SSH $H 'cat > /dev/null' 2>/dev/null
  speed=$(python3 -c "import time; print(round(100 / (time.time() - $t0), 1))")
  log "$H: $NGPU GPUs ($gpu), upload from here ${speed} MB/s"
  if [ "${NGPU:-0}" -lt 1 ] || ! python3 -c "import sys; sys.exit(0 if $speed >= 8 else 1)"; then
    log "REJECTED $H; deleting it"; $V destroy instance $ID -y; exit 2
  fi
  $SSH $H "pip install -q timm==1.0.30 scipy pillow 2>&1 | tail -1; python -c 'import torch; print(torch.__version__, torch.cuda.get_device_name(0))'" | tee -a $HB
  for m in $PRO $(for src in $SOURCES; do echo ${src%%:*}; done | sort -u | grep -vx "$PRO"); do   # the machines send the data themselves
    key=$(ssh $m 'cat ~/.ssh/id_ed25519.pub 2>/dev/null || cat ~/.ssh/id_rsa.pub')
    [ -n "$key" ] || { log "ALERT: $m has no ssh key to send data with"; exit 3; }
    $V attach ssh $ID "$key" > /dev/null
  done
  $SSH $H "mkdir -p $R/training/keys $R/training/reader $R/training/runs/t1-large-dinov3 $R/training/data"
  rsync -a --exclude __pycache__ $REPO/keyboard-from-photo/training/keys/ $H:$R/training/keys/
  rsync -a --exclude __pycache__ $REPO/keyboard-from-photo/training/reader/model.py $REPO/keyboard-from-photo/training/reader/vocab.py $REPO/keyboard-from-photo/training/reader/vocab.json $H:$R/training/reader/
  rsync -a $REPO/keyboard-from-photo/catalog $REPO/keyboard-from-photo/description $H:$R/          # the vocab reads catalog/looks.json
  for item in "$SSD/runs-keyboard/t1-large-dinov3/model.pt:$R/training/runs/t1-large-dinov3/" \
              "$SSD/real-photos/finder-boxes.jsonl:$R/training/data/real-finder/"; do
    $SSH $H "mkdir -p ${item#*:}"
    $SSH $PRO "rsync -a -e 'ssh -p $PORT -o StrictHostKeyChecking=accept-new' ${item%%:*} root@$IP:${item#*:}" || { log "upload of ${item%%:*} failed"; exit 3; }
  done
  # the real photos the boxes name, then every set's copy (photos, scenes, boards: the colour and sticker labels)
  $SSH $PRO "cd $SSD/real-photos && python3 -c \"import json; print('\\n'.join(json.loads(l)['photo'] for l in open('finder-boxes.jsonl')))\" > /tmp/finder-real.txt && \
    rsync -a --files-from=/tmp/finder-real.txt -e 'ssh -p $PORT' . root@$IP:$R/training/data/real-finder/" || { log "upload of the real photos failed"; exit 3; }
  for src in $SOURCES; do
    m=${src%%:*}; folder=${src#*:}
    if $SSH $m "test -f $folder/scenes.jsonl"; then  # a set itself (a folder of sets can be named keys-* too)
      sets=$(basename $folder); folder=$(dirname $folder)
    else
      sets=$($SSH $m "cd $folder 2>/dev/null && ls -d keys-*")
    fi
    for s in $sets; do
      ok=0; for t in 1 2 3; do
        $SSH $m "cd $folder && rsync -a --partial -e 'ssh -p $PORT -o StrictHostKeyChecking=accept-new' $s root@$IP:$R/training/data/" && { ok=1; break; }
        log "upload of $s from $m: try $t failed"; sleep 60
      done
      [ $ok = 1 ] || { log "upload of $s from $m failed"; exit 3; }
      log "sent $s ($($SSH $H "ls $R/training/data/$s/photos | wc -l") photos)"
    done
  done
  $SSH $H "touch /root/kb/ready"
fi

KEYS=$($SSH $H "cd /root/kb && ls -d $D/keys-* | tr '\n' ' '")
ARGS="--keys $KEYS --real $D/real-finder/finder-boxes.jsonl --share real=0.1 --init keyboard-from-photo/training/runs/t1-large-dinov3/model.pt \
  --input 1024 --amp --checkpointing --lr 0.0002 --lr-scale sqrt --every 2500 --held 30 --workers 6 --seed 1"
probe=$($SSH $H "cat /root/kb/probe 2>/dev/null")
if [ -z "$probe" ]; then                          # the largest batch that fits one GPU, and its speed
  for b in 10 8 6 4; do
    out=$($SSH $H "cd /root/kb && timeout 1200 python -u $R/training/keys/train-finder.py --name probe-$b --runs /root/kb/probes $ARGS --batch $b --steps 120 --every 100000 --held 1 2>&1 | grep '^step' | tail -1")
    if [ -n "$out" ]; then probe="$b $(echo $out | awk '{print $3}')"; break; fi
  done
  [ -z "$probe" ] && { log "ALERT: no batch fits"; exit 4; }
  $SSH $H "echo '$probe' > /root/kb/probe; rm -rf /root/kb/probes"
  log "probe: batch $probe s/step on one GPU"
fi
read -r batch secs <<< "$probe"
# steps so that training (about 15 % slower on several GPUs, plus scoring) ends within HOURS
steps=$($SSH $H "cat /root/kb/steps 2>/dev/null")
[ -z "$steps" ] && { steps=$(python3 -c "print(int($HOURS * 3600 / ($secs * 1.15 + 0.02)) // 2500 * 2500)"); $SSH $H "echo $steps > /root/kb/steps"; }
state=$($SSH $H "pgrep -f 'train-finde[r].py --name $NAME' > /dev/null && echo running || { test -f /root/kb/$NAME.done && echo done || echo idle; }")
if [ "$state" = idle ]; then                      # only a clear "not running": an unanswered check never launches
  ssh -n -o BatchMode=yes -o ConnectTimeout=20 $H "cd /root/kb && nohup sh -c 'torchrun --nproc_per_node=$NGPU $R/training/keys/train-finder.py --name $NAME --resume \
    --runs $R/training/runs $ARGS --batch $batch --steps $steps >> $NAME.log 2>&1; echo \$? > $NAME.done' < /dev/null > /dev/null 2>&1 &"
  log "started $NAME: $NGPU GPUs, batch $batch each, $steps steps (about $HOURS h)"
fi

SAFE=$SSD/runs-keyboard/$NAME
LOCAL=$REPO/keyboard-from-photo/training/runs/$NAME
last=""; still=0
while true; do
  sleep 600
  if ! $SSH $H true 2>/dev/null; then
    log "$H does not answer; waiting"
    for t in 1 2 3 4 5 6; do sleep 150; $SSH $H true 2>/dev/null && break; done
    $SSH $H true 2>/dev/null || { log "ALERT: $H lost; the last checkpoint is in $SAFE"; exit 5; }
  fi
  $SSH $PRO "mkdir -p $SAFE && rsync -a --partial-dir=.rsync-partial --timeout=300 --exclude '*.tmp' --exclude model-last.pt -e 'ssh -p $PORT' root@$IP:$R/training/runs/$NAME/ $SAFE/" 2>/dev/null
  now=$($SSH $H "grep -v '^{' /root/kb/$NAME.log | tail -1; grep '^{' /root/kb/$NAME.log | tail -1 | cut -c1-200; nvidia-smi --query-gpu=utilization.gpu,memory.used --format=csv,noheader | head -1" 2>/dev/null | tr '\n' ' ')
  credit=$($V show user --raw 2>/dev/null | python3 -c "import json,sys; print(round(json.load(sys.stdin).get('credit',0),2))")
  log "$NAME: $now | credit \$$credit"
  if [ "$now" = "$last" ]; then still=$((still + 1)); else still=0; fi
  last=$now
  if $SSH $H "test -f /root/kb/$NAME.done" 2>/dev/null; then
    status=$($SSH $H "cat /root/kb/$NAME.done")
    mkdir -p $LOCAL
    rsync -a --exclude '*.tmp' --exclude checkpoint.pt $H:$R/training/runs/$NAME/ $LOCAL/ && \
      $SSH $PRO "rsync -a --exclude '*.tmp' -e 'ssh -p $PORT' root@$IP:$R/training/runs/$NAME/ $SAFE/"
    log "$NAME ended ($status); fetched to $LOCAL and $SAFE"
    if [ "$status" = 0 ] && [ -f $LOCAL/model.pt ]; then
      $V destroy instance $ID -y && log "deleted $H"
      (cd $REPO && time-tracking/bin/timelog run --activity "keyboard-from-photo: key finder $NAME on the references" -- \
        mug-from-photo/training/.venv/bin/python keyboard-from-photo/training/keys/score-finder.py $LOCAL --references \
        --gold /Users/vidar/personal/jag-ar-en-tekanna/keyboard-from-photo/eval/gold 2>&1 | tail -3 | tee -a $HB)
    else
      log "ALERT: $NAME ended with $status; machine kept for a look"
    fi
    exit 0
  fi
  [ $still -ge 2 ] && { log "ALERT: $NAME's log has not moved for 20 minutes"; exit 6; }
  python3 -c "import sys; sys.exit(0 if float('${credit:-0}') >= 5 else 1)" || { log "ALERT: credit \$$credit, under \$5"; exit 7; }
done
