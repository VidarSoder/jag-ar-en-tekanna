#!/bin/bash
# A finished run checked end to end on every reference board (score.py), from this Mac (the owner's Air): every
# board, the 52 private ones too, on the RTX 5070 (seekopp-gpu, the networks on CUDA, in ~/seetangent-gpu/e2e; since
# 2026-11-13: the Pro's memory stays the labeller's, and the owner trusts the box with the private gold: "we can send
# thigns to his box"), or with E2E_HOST=pro the public ones on the MacBook Pro (~/seetangent/e2e, on the CPU) and the
# private ones here with PRIVATE=1 (the Air runs out of memory), or with E2E_HOST=pro-all every board on the Pro's CPU
# (about an hour for all 117, the private gold synced there as to the 5070; the owner, 2026-11-15: the Pro or the Studio
# for anything model-sized, never the Air), while the 5070 is away, or with E2E_HOST=studio every board on the Mac
# Studio's CPU (since 2026-11-17, when Spotlight stopped indexing its SSD and left the CPU free; the networks stay off
# its GPU, which trains; nice 10, so Darkbloom comes first; node and scikit-image copied from the Pro to
# ~/seetangent-studio; its e2e tree seeded from the Pro's, since this script sends the code, the runs and the private
# gold but not the public gold, eval/references or the training sources a new host also needs); merged into results/<label>.json and copied to
# training/runs/<run>/end-to-end.json. Private photos and sheets are never committed (only the numbers are).
# The run takes its place in the live chain: a reader run is read with a1 and k7, an aligner run with t11 and k7, a
# key reader run with t11 and a1 (READER, ALIGNER, KEYS override the companions). FREE=1 (the default) also scores the free key
# array from the reader's key head (placings free and auto; label +free). The train-on-gpu.sh scripts call it
# when a run ends (E2E=0 skips it).
#
#   keyboard-from-photo/eval/end-to-end/check-run.sh reader|aligner|keys <run>
#   keyboard-from-photo/eval/end-to-end/check-run.sh reader t11,t15,t14   (several step-1 runs as one teacher)
case ${E2E_HOST:-gpu} in      # where the public boards are scored: its ssh name, folder (from its home), python, PATH
  gpu) HOST=seekopp-gpu; BASE=seetangent-gpu/e2e; RPY='~/seemugg-gpu/venv/bin/python'; SET=all; TIDY=1   # a friend's box: cleared after each check (below)
       RENV='PATH=$HOME/seetangent-gpu/tools/node-v22.10.0-linux-x64/bin:$PATH OMP_NUM_THREADS=4' ;;
  pro) HOST=vidarsoderquist@vidars-macbook-pro; BASE=seetangent/e2e; RPY='~/seemugg/venv/bin/python'; SET=public
       RENV='PATH=$HOME/.nvm/versions/node/v22.10.0/bin:$PATH PYTHONPATH=$HOME/seetangent/pylib OMP_NUM_THREADS=4' ;;
  pro-all) HOST=vidarsoderquist@vidars-macbook-pro; BASE=seetangent/e2e; RPY='~/seemugg/venv/bin/python'; SET=all
       RENV='PATH=$HOME/.nvm/versions/node/v22.10.0/bin:$PATH PYTHONPATH=$HOME/seetangent/pylib OMP_NUM_THREADS=6' ;;
  studio) HOST=vidar@vidars-mac-studio; BASE=seetangent-studio/e2e; RPY='~/Desktop/develop/keyboard-training/venv/bin/python'; SET=all
       RENV='PATH=$HOME/seetangent-studio/tools/node/bin:$PATH PYTHONPATH=$HOME/seetangent-studio/pylib OMP_NUM_THREADS=8'
       DEVICE=${DEVICE:-mps} ;;   # its GPU (2026-11-25: the 4 smoke boards scored as on its CPU, 87 s a board, ~2.8 h for all)
  *) echo "E2E_HOST is gpu, pro, pro-all or studio"; exit 2 ;;
esac
[ -n "${LETTER_LANGUAGE:-}" ] && RENV="$RENV LETTER_LANGUAGE=$LETTER_LANGUAGE"   # chain.py's switches reach the host's score.py
[ -n "${CASE_KINDS:-}" ] && RENV="$RENV CASE_KINDS=$CASE_KINDS"   # and mask_case.py's outlines tried
[ -n "${CASE_HEIGHTS:-}" ] && RENV="$RENV CASE_HEIGHTS=$CASE_HEIGHTS"   # and the case heights by kind
[ -n "${ACCENTS:-}" ] && RENV="$RENV ACCENTS=$ACCENTS"   # and the accent caps
[ -n "${SPLIT_VIEWS:-}" ] && RENV="$RENV SPLIT_VIEWS=$SPLIT_VIEWS"   # and a split board seen through one view per half
[ -n "${DESCRIPTIONS:-}" ] && RENV="$RENV DESCRIPTIONS=$DESCRIPTIONS"   # score.py keeps each board's description there (on the host)
SSH="ssh -o BatchMode=yes -o ConnectTimeout=20"
cd "$(dirname "$0")/../../.."
MAIN=$(cd "$(git rev-parse --git-common-dir)/.." && pwd)        # the main checkout, which holds the venv in a worktree too
PY=${PY:-$MAIN/mug-from-photo/training/.venv/bin/python}
kind=$1; run=$2
READER=${READER:-t11}; ALIGNER=${ALIGNER:-a1}; KEYS=${KEYS:-k7}   # the live chain's companions (k7 since 2026-11-17: 0.8960 vs k5 0.8959, nordic +0.27)
case $kind in
  reader) READER=$run ;; aligner) ALIGNER=$run ;; keys) KEYS=$run ;;
  *) echo "usage: check-run.sh reader|aligner|keys <run>"; exit 2 ;;
esac
label=$READER+$ALIGNER+$KEYS
FREEARG=""
if [ "${FREE:-1}" = 1 ]; then FREEARG="--free"; label=$label+free; fi   # also the free key array (docs/free-shapes.md); on by
# default since 2026-11-18: the live chain places keys "auto" (free or fitted), which needs it; FREE=0 leaves it out
label=$label${TAG:++$TAG}   # TAG: a second result for the same runs (another chain), beside the first
PART=keyboard-from-photo
REMOTE=$BASE/$PART
# the code (no data) and the three runs' weights to the scoring machine
rsync -a --exclude __pycache__ $PART/eval/end-to-end/ $HOST:$REMOTE/eval/end-to-end/ --exclude sheets --exclude results
rsync -a --exclude __pycache__ $PART/building/ $HOST:$REMOTE/building/
rsync -a $PART/app/src/building/ $HOST:$REMOTE/app/src/building/      # the builder cli.mjs calls
rsync -a $PART/app/src/reading/ $HOST:$REMOTE/app/src/reading/        # its describe() (a copy from 2 Nov failed every split reading)
rsync -a --exclude __pycache__ $PART/description/ $HOST:$REMOTE/description/   # its layout library, profiles, the schema
rsync -a --exclude __pycache__ $PART/catalog/ $HOST:$REMOTE/catalog/
rsync -a --exclude __pycache__ $PART/training/reader/ $HOST:$REMOTE/training/reader/ --exclude readings
rsync -a --exclude __pycache__ $PART/training/keys/ $HOST:$REMOTE/training/keys/
rsync -a --include '*/' --include key-units.json --exclude '*' $PART/eval/references/boards/ $HOST:$REMOTE/eval/references/boards/   # sizes in u where a reference draws caps as seen
[ $SET = public ] || rsync -aL $PART/eval/gold/private/ $HOST:$REMOTE/eval/gold/private/ || exit 1   # the private gold too
for r in ${READER//,/ } $ALIGNER $KEYS; do   # READER may be several runs joined by commas (chain.Teachers)
  $SSH $HOST "mkdir -p $REMOTE/training/runs/$r"
  rsync -aL $PART/training/runs/$r/model.pt $PART/training/runs/$r/metrics.json $HOST:$REMOTE/training/runs/$r/ || exit 1
done
[ "${SYNC_ONLY:-0}" = 1 ] && { echo "the code and runs are on $HOST (SYNC_ONLY): nothing scored"; exit 0; }   # e.g. before check-photos there
# On the Pro (16 GB; a watchdog reset on 2026-11-17 with a check, verify-history and the labellers' SAM 3 at once) a check
# waits until no other heavy job runs there and at least FREE_MIN % of its memory is free. The owner (2026-11-18):
# heavy jobs may run there, but never overload it.
if [ "${HOST#*@}" = vidars-macbook-pro ]; then
  until $SSH $HOST "! pgrep -f 'end-to-end/score[.]py|tokenledger verify-history|train-(reader|keys|finder|aligner)[.]py' > /dev/null && \
      [ \$(memory_pressure | awk '/free percentage/ {print \$NF+0}') -ge ${FREE_MIN:-40} ]" 2> /dev/null; do
    echo "$(date '+%H:%M') the Pro is busy or short of memory: waiting"; sleep 300
  done
fi
# the boards there, under nohup (it outlives a dropped connection)
$SSH $HOST "cd ~/$BASE && rm -f check-$label.done && nohup sh -c 'export $RENV; \
  nice -n 10 $RPY -u $PART/eval/end-to-end/score.py --reader $READER --aligner $ALIGNER --keys $KEYS $FREEARG --set $SET ${TIDY:+--no-sheets} ${DEVICE:+--device $DEVICE} \
  --out results-public-$label.json > check-$label.log 2>&1; echo \$? > check-$label.done' > /dev/null 2>&1 &"
# with E2E_HOST=pro, the private boards here, meanwhile, only with PRIVATE=1: the owner (2026-11-12) wants nothing
# heavy on the Air
tmp=$(mktemp -d)
if [ $SET = public ] && [ "${PRIVATE:-0}" = 1 ] && [ -d $PART/eval/gold/private/photos ]; then
  nice $PY $PART/eval/end-to-end/score.py --reader $READER --aligner $ALIGNER --keys $KEYS $FREEARG --set private --out $tmp/private.json || exit 1
fi
until $SSH $HOST "test -f ~/$BASE/check-$label.done" 2> /dev/null; do sleep 60; done
[ "$($SSH $HOST "cat ~/$BASE/check-$label.done")" = 0 ] || { $SSH $HOST "tail -5 ~/$BASE/check-$label.log"; exit 1; }
scp -q $HOST:$BASE/results-public-$label.json $tmp/public.json || exit 1
$PY $PART/eval/end-to-end/score.py --merge $tmp/public.json $(ls $tmp/private.json 2>/dev/null) \
  --out $PART/eval/end-to-end/results/$label.json || exit 1   # named with TAG (the merge alone names it without)
[ -d $PART/training/runs/$run ] && cp $PART/eval/end-to-end/results/$label.json $PART/training/runs/$run/end-to-end${FREEARG:+-free}${TAG:+-$TAG}.json   # not for a group of teachers
rm -rf $tmp
# TIDY (the 5070, a friend's box; the owner, 2026-11-18: nothing left lying there that is not needed): once the result
# is here, the box keeps only the code and the weights of runs a check may use again. Its result and log go, the private
# gold (sent again by the next check), and every run this check did not use, unless another check is scoring there.
if [ -n "${TIDY:-}" ]; then
  $SSH $HOST bash -s <<EOF
cd ~/$BASE && rm -f "results-public-$label.json" "check-$label.log" "check-$label.done"
rm -rf ~/$REMOTE/eval/gold/private ~/$REMOTE/eval/end-to-end/sheets
if ! pgrep -f "end-to-end/score[.]py" > /dev/null; then
  cd ~/$REMOTE/training/runs && for r in *; do case " ${READER//,/ } $ALIGNER $KEYS " in *" \$r "*) ;; *) rm -rf "\$r" ;; esac; done
fi
EOF
fi
