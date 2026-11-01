# Train on the NVIDIA machine: train-cutout.py (or with TRAINER=train-reading.py the reading model)
# under supervise.py, started detached (a dropped connection does not stop it), then waited for
# here, so the time log gets its wall time. Then the run (best, last and kept steps) and its log
# come back to runs/<name>/ and data/.
#     time-tracking/bin/timelog run --activity "mug-from-photo: training <name> on the GPU box" -- \
#       bash mug-from-photo/training/gpu-box/train.sh <ssh host> --name <name> [train-cutout.py options]
# No --contiguous there: that is only for MPS on macOS 14. Another machine set up the same way
# (the MacBook Pro: GPU_HOME=seemugg) takes GPU_HOME, the folder under ~ that holds
# mug-from-photo/ and venv/ (default seemugg-gpu).
set -u
G=${GPU_HOME:-seemugg-gpu}; TRAINER=${TRAINER:-train-cutout.py}
H=$1; shift
NAME=$(printf '%s\n' "$@" | awk 'p { print; exit } $0 == "--name" { p = 1 }')
[ -n "$NAME" ] || { echo "--name is needed"; exit 2; }
T="$(cd "$(dirname "$0")/.." && pwd)"
SSH="ssh -o BatchMode=yes -o ConnectTimeout=20 -o ServerAliveInterval=30"
ARGS=$(printf '%q ' "$@")
$SSH "$H" "cd ~/$G/mug-from-photo/training && nohup ~/$G/venv/bin/python supervise.py --log data/$NAME.log --progress 'step +(\d+)' --min-rate 40 -- ~/$G/venv/bin/python $TRAINER $ARGS --resume > /dev/null 2>&1 & echo started"
sleep 30
# [t]: the pattern must not match the shell that runs pgrep, whose command line holds it too
# until the box itself says the run is over: an unreachable box (this Mac offline, asleep) is
# waited out, not taken for a finished run
until [ "$($SSH "$H" "pgrep -f '[t]rain-${TRAINER#train-} .*--name $NAME' > /dev/null && echo running || echo over")" = over ]; do sleep 120; done
$SSH "$H" "tail -3 ~/$G/mug-from-photo/training/data/$NAME.log"
rsync -a -e "$SSH" "$H":$G/mug-from-photo/training/runs/$NAME/ "$T/runs/$NAME/"
rsync -a -e "$SSH" "$H":$G/mug-from-photo/training/data/$NAME.log "$T/data/"
grep "^best" "$T/data/$NAME.log" | tail -1
