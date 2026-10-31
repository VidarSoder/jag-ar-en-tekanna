#!/bin/bash
# train-reader.py on the RTX 5070 (seekopp-gpu, over Tailscale): the reader's code goes there, the
# run starts under nohup in ~/seetangent-gpu (so it outlives this Mac's connection), and this
# script waits for it, so timelog sees the whole run. The data must be there already (rsync
# training/data/<set> to ~/seetangent-gpu/keyboard-from-photo/training/data/). The run's folder
# comes back to training/runs/<name>/ when it ends (without its checkpoint). It always passes
# --resume: after the box went down, the same command carries on from the run's last score.
#
#   nohup time-tracking/bin/timelog run --activity "keyboard-from-photo: reader <name>" -- \
#     keyboard-from-photo/training/reader/train-on-gpu.sh <name> <train-reader.py arguments...> > /tmp/kb-<name>.log 2>&1 &
BOX=vidar@seekopp-gpu
SSH="ssh -o BatchMode=yes -o ConnectTimeout=20"
cd "$(dirname "$0")/../../.."
name=$1; shift
rsync -a --exclude __pycache__ keyboard-from-photo/training/reader/ $BOX:seetangent-gpu/keyboard-from-photo/training/reader/
$SSH $BOX "cd ~/seetangent-gpu && rm -f $name.done && nohup sh -c '~/seemugg-gpu/venv/bin/python -u keyboard-from-photo/training/reader/train-reader.py --name $name --resume $* >> $name.log 2>&1; echo \$? > $name.done' > /dev/null 2>&1 &"
until $SSH $BOX "test -f ~/seetangent-gpu/$name.done" 2> /dev/null; do sleep 300; done
status=$($SSH $BOX "cat ~/seetangent-gpu/$name.done")
rsync -a --exclude checkpoint.pt --exclude '*.tmp' $BOX:seetangent-gpu/keyboard-from-photo/training/runs/$name keyboard-from-photo/training/runs/
$SSH $BOX "tail -3 ~/seetangent-gpu/$name.log"
exit $status
