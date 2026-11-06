#!/bin/bash
# Keeps the path-traced key set drawing on the RTX 5070 (seekopp-gpu, WSL), from cron every 5 minutes:
#
#   */5 * * * * $HOME/seetangent-gpu/keys-cycles/keyboard-from-photo/training/synth/cycles/keep-cycles.sh
#
# If make-cycles.sh is not running, it starts it again over the whole path-traced range (seeds 900000-999999:
# 1,000 chunks of 100 boards) into ~/seetangent-gpu/keys-cycles-out; make-cycles.sh skips finished chunks and
# carries on a half-drawn one from its last photo, so a crash, a WSL restart or a reboot of the PC loses at most
# the photo being drawn. Named boards are drawn 70 % (KB_NAMED_SHARE); from seed 917000 half, and 80 % of the rest
# are unusual shapes (layout_mix.ODD_*). It never starts a second copy (flock), stops
# starting when the range is done or under MIN_GB free, and starts nothing while ~/seetangent-gpu/keys-cycles-out/STOP
# exists (to stop on purpose: touch that file, then pkill -f make-cycles.sh; remove it to go on). Log: keep.log there.
set -u
OUT=$HOME/seetangent-gpu/keys-cycles-out
COPY=$HOME/seetangent-gpu/keys-cycles
FIRST=900000; CHUNKS=1000; PER=100; MIN_GB=${MIN_GB:-60}
exec 9> /tmp/keep-cycles.lock
flock -n 9 || exit 0
log() { echo "$(date '+%F %T') $*" >> $OUT/keep.log; }
[ -f $OUT/STOP ] && exit 0
pgrep -f "make-cycles.sh $OUT " > /dev/null && exit 0
left=0
for ((c = 0; c < CHUNKS; c++)); do
  d=$OUT/$(printf "c%06d" $((FIRST + c * PER)))
  [ -f $d/done ] || [ -f $d/skipped ] || { left=$((CHUNKS - c)); break; }
done
[ $left = 0 ] && exit 0
free=$(df -Pk $OUT | tail -1 | awk '{print int($4 / 1048576)}')
[ "$free" -lt $MIN_GB ] && { log "only $free GB free: not starting"; exit 0; }
cd $COPY || { log "no code copy in $COPY"; exit 1; }
export PATH=$HOME/seetangent-gpu/tools/node-v22.10.0-linux-x64/bin:/usr/local/bin:/usr/bin:/bin
export KB_NAMED_SHARE=0.7 PY="env PYTHONPATH=$HOME/seetangent-gpu/pylib $HOME/seemugg-gpu/venv/bin/python" \
  BLENDER=$HOME/seetangent-gpu/tools/blender.sh SIZE=1024 VIEWS=2 SAMPLES=128 DEVICE=CUDA
log "make-cycles.sh was not running: started again ($left chunks to go, $free GB free)"
nohup keyboard-from-photo/training/synth/cycles/make-cycles.sh $OUT $FIRST $CHUNKS $PER >> $OUT/run.log 2>&1 < /dev/null 9>&- &
