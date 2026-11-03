#!/bin/bash
# train-keys.py or train-aligner.py on the RTX 5070, as reader/train-on-gpu.sh runs the reader: the key reader's code (and the
# synth modules it loads, straighten.py and legend_layouts.py) goes there, the run starts under nohup, this script waits for
# it and brings the run's folder back (without its checkpoint), then checks it end to end (eval/end-to-end/check-run.sh). The pass-2 set must be there already
# (rsync photos/, boards/, scenes.jsonl to ~/seetangent-gpu/keyboard-from-photo/training/data/<set>/).
#
#   nohup time-tracking/bin/timelog run --activity "keyboard-from-photo: key reader <name>" -- \
#     keyboard-from-photo/training/keys/train-on-gpu.sh train-keys.py <name> --keys keyboard-from-photo/training/data/<set> [...] > /tmp/kb-<name>.log 2>&1 &
BOX=vidar@seekopp-gpu
SSH="ssh -o BatchMode=yes -o ConnectTimeout=20"
cd "$(dirname "$0")/../../.."
script=$1; name=$2; shift 2
rsync -a --exclude __pycache__ keyboard-from-photo/training/keys/ $BOX:seetangent-gpu/keyboard-from-photo/training/keys/
rsync -a keyboard-from-photo/training/synth/straighten.py keyboard-from-photo/training/synth/legend_layouts.py $BOX:seetangent-gpu/keyboard-from-photo/training/synth/
$SSH $BOX "cd ~/seetangent-gpu && rm -f $name.done && nohup sh -c 'PYTHONPATH=~/seetangent-gpu/pylib ~/seemugg-gpu/venv/bin/python -u keyboard-from-photo/training/keys/$script --name $name --resume $* >> $name.log 2>&1; echo \$? > $name.done' > /dev/null 2>&1 &"
until $SSH $BOX "test -f ~/seetangent-gpu/$name.done" 2> /dev/null; do sleep 300; done
status=$($SSH $BOX "cat ~/seetangent-gpu/$name.done")
rsync -a --exclude checkpoint.pt --exclude '*.tmp' $BOX:seetangent-gpu/keyboard-from-photo/training/runs/$name keyboard-from-photo/training/runs/
$SSH $BOX "tail -3 ~/seetangent-gpu/$name.log"
if [ "$status" = 0 ] && [ "${E2E:-1}" != 0 ]; then                # the run checked end to end on the references (E2E=0 skips it)
  keyboard-from-photo/eval/end-to-end/check-run.sh $([ "$script" = train-aligner.py ] && echo aligner || echo keys) $name || echo "the end-to-end check failed (the run itself is done)"
fi
exit $status
