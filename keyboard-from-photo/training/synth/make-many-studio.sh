#!/bin/bash
# make-many.sh on the owner's Mac Studio (beside a t-run and Darkbloom, at nice 10), into its own copy of this part
# (~/Desktop/develop/keyboard-training/render/<folder>/keyboard-from-photo, made fresh from this checkout's tracked
# files and the scenery), so a new set never mixes with older photos. Its node is the Pro's v22.10.0 binary, copied to
# ~/Desktop/develop/keyboard-training/tools/v22.10.0/bin/node (the Studio has no node of its own); Chrome is the
# Studio's; describe.py runs in the training venv (numpy, jsonschema). This script waits for the drawing, so timelog
# sees the whole run. The photos stay in the copy: move them into keyboard-training/data/ to train on them.
#
#   time-tracking/bin/timelog run --activity "keyboard-from-photo: synthetic photos, 768 px (Studio)" -- \
#     keyboard-from-photo/training/synth/make-many-studio.sh synth768a 1560000 20000 768
STUDIO=vidar@vidars-mac-studio
SSH="ssh -o BatchMode=yes -o ConnectTimeout=20 -o ServerAliveInterval=60"
BASE=Desktop/develop/keyboard-training
cd "$(dirname "$0")/../../.."
folder=$1; first=$2; total=$3; size=${4:-512}; PURPOSE=${PURPOSE:-photo}
[ -n "$total" ] || { echo "usage: make-many-studio.sh <folder> <first seed> <boards> [size]"; exit 2; }
git ls-files keyboard-from-photo | grep -v '^keyboard-from-photo/training/runs/' > /tmp/kb-studio-files.txt
$SSH $STUDIO "mkdir -p ~/$BASE/render/$folder/keyboard-from-photo/training/data"
rsync -a --files-from=/tmp/kb-studio-files.txt . $STUDIO:$BASE/render/$folder/
rsync -aL keyboard-from-photo/training/data/scenery $STUDIO:$BASE/render/$folder/keyboard-from-photo/training/data/
$SSH $STUDIO "cd ~/$BASE/render/$folder && rm -f make.done && nohup sh -c 'PATH=~/$BASE/tools/v22.10.0/bin:\$PATH \
  PY=~/$BASE/venv/bin/python NODE=~/$BASE/tools/v22.10.0/bin/node SIZE=$size PURPOSE=$PURPOSE \
  nice -n 10 keyboard-from-photo/training/synth/make-many.sh $first $total 500 > make.log 2>&1; echo \$? > make.done' > /dev/null 2>&1 &"
until $SSH $STUDIO "test -f ~/$BASE/render/$folder/make.done" 2> /dev/null; do sleep 300; done
status=$($SSH $STUDIO "cat ~/$BASE/render/$folder/make.done")
data=$([ "$PURPOSE" = keys ] && echo keys || echo synth)
echo "photos: $($SSH $STUDIO "ls ~/$BASE/render/$folder/keyboard-from-photo/training/data/$data/photos | wc -l"); exit $status"
exit $status
