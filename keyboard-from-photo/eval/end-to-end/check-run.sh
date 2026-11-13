#!/bin/bash
# A finished run checked end to end on every reference board (score.py), from this Mac (the owner's Air): the
# public boards on the MacBook Pro (~5 s a board, in ~/seetangent/e2e), the private ones here only with PRIVATE=1
# (their photos never leave this Mac, and the Air runs out of memory), the two halves merged into results/<label>.json and copied to training/runs/<run>/end-to-end.json.
# The run takes its place in the live chain: a reader run is read with a1 and k3, an aligner run with r3 and k3, a
# key reader run with r3 and a1 (READER, ALIGNER, KEYS override the companions). FREE=1 also scores the free key
# array from the reader's key head (placings free and auto; label +free). The train-on-gpu.sh scripts call it
# when a run ends (E2E=0 skips it).
#
#   keyboard-from-photo/eval/end-to-end/check-run.sh reader|aligner|keys <run>
PRO=vidarsoderquist@vidars-macbook-pro
SSH="ssh -o BatchMode=yes -o ConnectTimeout=20"
cd "$(dirname "$0")/../../.."
MAIN=$(cd "$(git rev-parse --git-common-dir)/.." && pwd)        # the main checkout, which holds the venv in a worktree too
PY=${PY:-$MAIN/mug-from-photo/training/.venv/bin/python}
kind=$1; run=$2
READER=${READER:-r3}; ALIGNER=${ALIGNER:-a1}; KEYS=${KEYS:-k3}
case $kind in
  reader) READER=$run ;; aligner) ALIGNER=$run ;; keys) KEYS=$run ;;
  *) echo "usage: check-run.sh reader|aligner|keys <run>"; exit 2 ;;
esac
label=$READER+$ALIGNER+$KEYS
FREEARG=""
if [ "${FREE:-0}" = 1 ]; then FREEARG="--free"; label=$label+free; fi   # also the free key array (docs/free-shapes.md)
PART=keyboard-from-photo
REMOTE=seetangent/e2e/$PART
# the code (no data) and the three runs' weights to the Pro
rsync -a --exclude __pycache__ $PART/eval/end-to-end/ $PRO:$REMOTE/eval/end-to-end/ --exclude sheets --exclude results
rsync -a --exclude __pycache__ $PART/building/ $PRO:$REMOTE/building/
rsync -a $PART/app/src/building/ $PRO:$REMOTE/app/src/building/      # the builder cli.mjs calls
rsync -a $PART/app/src/reading/ $PRO:$REMOTE/app/src/reading/        # its describe() (a copy from 2 Nov failed every split reading)
rsync -a --exclude __pycache__ $PART/description/ $PRO:$REMOTE/description/   # its layout library, profiles, the schema
rsync -a --exclude __pycache__ $PART/catalog/ $PRO:$REMOTE/catalog/
rsync -a --exclude __pycache__ $PART/training/reader/ $PRO:$REMOTE/training/reader/ --exclude readings
rsync -a --exclude __pycache__ $PART/training/keys/ $PRO:$REMOTE/training/keys/
for r in $READER $ALIGNER $KEYS; do
  $SSH $PRO "mkdir -p $REMOTE/training/runs/$r"
  rsync -aL $PART/training/runs/$r/model.pt $PART/training/runs/$r/metrics.json $PRO:$REMOTE/training/runs/$r/ || exit 1
done
# the public boards on the Pro, under nohup (it outlives a dropped connection)
$SSH $PRO "cd ~/seetangent/e2e && rm -f check-$label.done && nohup sh -c 'export PATH=~/.nvm/versions/node/v22.10.0/bin:\$PATH PYTHONPATH=~/seetangent/pylib OMP_NUM_THREADS=4; \
  nice -n 10 ~/seemugg/venv/bin/python -u $PART/eval/end-to-end/score.py --reader $READER --aligner $ALIGNER --keys $KEYS $FREEARG --set public \
  --out results-public-$label.json > check-$label.log 2>&1; echo \$? > check-$label.done' > /dev/null 2>&1 &"
# the private boards here, meanwhile, only with PRIVATE=1: the owner (2026-11-12) wants nothing heavy on the Air, and
# the private photos never leave it, so by default a run is checked on the public boards alone
tmp=$(mktemp -d)
if [ "${PRIVATE:-0}" = 1 ] && [ -d $PART/eval/gold/private/photos ]; then
  nice $PY $PART/eval/end-to-end/score.py --reader $READER --aligner $ALIGNER --keys $KEYS $FREEARG --set private --out $tmp/private.json || exit 1
fi
until $SSH $PRO "test -f ~/seetangent/e2e/check-$label.done" 2> /dev/null; do sleep 60; done
[ "$($SSH $PRO "cat ~/seetangent/e2e/check-$label.done")" = 0 ] || { $SSH $PRO "tail -5 ~/seetangent/e2e/check-$label.log"; exit 1; }
scp -q $PRO:seetangent/e2e/results-public-$label.json $tmp/public.json || exit 1
$PY $PART/eval/end-to-end/score.py --merge $tmp/public.json $(ls $tmp/private.json 2>/dev/null) || exit 1
cp $PART/eval/end-to-end/results/$label.json $PART/training/runs/$run/end-to-end${FREEARG:+-free}.json
rm -rf $tmp
