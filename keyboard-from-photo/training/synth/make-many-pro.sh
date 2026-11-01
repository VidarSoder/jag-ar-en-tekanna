#!/bin/bash
# make-many.sh on the MacBook Pro (over Tailscale), into its own copy of this part
# (~/seetangent/<folder>/keyboard-from-photo, made fresh from this checkout's tracked files and
# the scenery), so a new set never mixes with older photos. It waits until the Pro has no masking
# running (mask-both.sh), then draws, and this script waits for it, so timelog sees the whole run.
# The photos stay on the Pro: rsync training/data/synth from there to wherever they train.
#
#   nohup time-tracking/bin/timelog run --activity "keyboard-from-photo: synthetic photos, 512 px" -- \
#     keyboard-from-photo/training/synth/make-many-pro.sh r512 40000 8000 512 > /tmp/kb-r512.log 2>&1 &
# PURPOSE=keys draws the second pass's boards and photos instead (2048 px and two views unless given;
# into training/data/keys there), e.g. PURPOSE=keys ...make-many-pro.sh keys-a 200000 6000
PRO=vidarsoderquist@vidars-macbook-pro
SSH="ssh -o BatchMode=yes -o ConnectTimeout=20"
cd "$(dirname "$0")/../../.."
folder=$1; first=$2; total=$3; PURPOSE=${PURPOSE:-photo}
if [ "$PURPOSE" = keys ]; then size=${4:-2048}; views=2; data=keys; else size=${4:-384}; views=3; data=synth; fi
git ls-files keyboard-from-photo | grep -v '^keyboard-from-photo/training/runs/' > /tmp/kb-pro-files.txt
$SSH $PRO "mkdir -p ~/seetangent/$folder/keyboard-from-photo/training/data"
rsync -a --files-from=/tmp/kb-pro-files.txt . $PRO:seetangent/$folder/
rsync -a keyboard-from-photo/training/synth/make-many.sh $PRO:seetangent/$folder/keyboard-from-photo/training/synth/   # uncommitted edits too
rsync -aL keyboard-from-photo/training/data/scenery $PRO:seetangent/$folder/keyboard-from-photo/training/data/
$SSH $PRO "cd ~/seetangent/$folder && rm -f make.done && nohup sh -c 'while pgrep -f \"mask-real.py|compare-teachers.py\" > /dev/null; do sleep 60; done; \
  PATH=~/.nvm/versions/node/v22.10.0/bin:\$PATH PYTHONPATH=~/seetangent/pylib PY=~/seemugg/venv/bin/python SIZE=$size PURPOSE=$PURPOSE \
  keyboard-from-photo/training/synth/make-many.sh $first $total 500 $views > make.log 2>&1; echo \$? > make.done' > /dev/null 2>&1 &"
until $SSH $PRO "test -f ~/seetangent/$folder/make.done"; do sleep 300; done
status=$($SSH $PRO "cat ~/seetangent/$folder/make.done")
echo "photos: $($SSH $PRO "ls ~/seetangent/$folder/keyboard-from-photo/training/data/$data/photos | wc -l"); exit $status"
exit $status
