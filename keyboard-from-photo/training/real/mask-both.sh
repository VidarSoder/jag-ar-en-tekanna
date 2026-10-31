#!/bin/bash
# The real photos' masks on both Macs at once: the MacBook Pro (over Tailscale) takes the photos
# whose name hashes to 0 of 2, this Mac the rest. Photos go to the Pro and its masks come back
# every five minutes until both are done. Start it under nohup and timelog, from the repository:
#
#   nohup time-tracking/bin/timelog run --activity "keyboard-from-photo: real photos, masks" -- \
#     keyboard-from-photo/training/real/mask-both.sh > /tmp/kb-maskboth.log 2>&1 &
PRO=vidarsoderquist@vidars-macbook-pro
SSH="ssh -o BatchMode=yes -o ConnectTimeout=20"
cd "$(dirname "$0")/../../.."
REAL=keyboard-from-photo/training/data/real
$SSH $PRO 'mkdir -p ~/seetangent/real/photos ~/seetangent/keyboard-from-photo/training/real ~/seetangent/keyboard-from-photo/eval/gold'
rsync -a keyboard-from-photo/training/real/mask-real.py $PRO:seetangent/keyboard-from-photo/training/real/
rsync -a keyboard-from-photo/eval/gold/make-masks.py $PRO:seetangent/keyboard-from-photo/eval/gold/
rsync -a $REAL/photos/ $PRO:seetangent/real/photos/
rsync -a $REAL/masks $REAL/teacher $PRO:seetangent/real/                  # what is done already is not done again
$SSH $PRO 'cd ~/seetangent && rm -f mask.done && nohup sh -c "HF_HOME=~/seemugg/mug-from-photo/training/models/hf ~/seemugg/venv/bin/python -u keyboard-from-photo/training/real/mask-real.py --root ~/seetangent/real --part 0/2 --watch > mask.log 2>&1; echo \$? > mask.done" > /dev/null 2>&1 &'
mug-from-photo/training/.venv/bin/python -u keyboard-from-photo/training/real/mask-real.py --part 1/2 --watch > /tmp/kb-mask-air.log 2>&1 &
here=$!
while true; do
  rsync -a $REAL/photos/ $PRO:seetangent/real/photos/ || true
  rsync -a $PRO:seetangent/real/masks $PRO:seetangent/real/teacher $REAL/ || true
  if ! kill -0 $here 2>/dev/null && $SSH $PRO 'test -f ~/seetangent/mask.done'; then break; fi
  sleep 300
done
rsync -a $PRO:seetangent/real/masks $PRO:seetangent/real/teacher $REAL/
echo "masks: $(ls $REAL/masks | wc -l) of $(ls $REAL/photos | wc -l) photos; here: $(tail -1 /tmp/kb-mask-air.log); Pro: $($SSH $PRO 'tail -1 ~/seetangent/mask.log')"
