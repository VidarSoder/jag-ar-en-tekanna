#!/bin/bash
# Start keys-night.sh on the MacBook Pro or the 5070 from this checkout, and wait for it, so timelog sees the
# whole night: the part's tracked files (and these scripts, committed or not) go to a fresh copy there, with the
# scenery; the loop starts under nohup, after WAIT (a file there) exists if given, and this script waits for its
# keys-night.done.
#
#   nohup time-tracking/bin/timelog run --activity "keyboard-from-photo: key finder night renders (Pro)" -- \
#     keyboard-from-photo/training/synth/keys-night-start.sh pro keys-night /Volumes/SSD/seetangent/training-data/keys-night \
#     keys-g3:608000:3000 keys-g4:620000:3000 ... > /tmp/kb-night-pro.log 2>&1 &
#   WAIT=seetangent-gpu/keys-g2/keys-g2.done ... keys-night-start.sh 5070 keys-night seetangent-gpu/keys-night keys-x1:700000:1000 ...
#
# <copy> is a folder in ~/seetangent (Pro) or ~/seetangent-gpu (5070); <out> takes the sets on the Pro (the SSD); on
# the 5070 the sets stay in the copy (data/<name>-<part>/) and <out> is the copy itself. To stop after the current
# chunk (Pro) or set (5070): touch <out>/keys-night.stop there. PARTS: the 5070's Chromes at once (6: its GPU is
# far from busy, each Chrome is held up by a CPU core).
cd "$(dirname "$0")/../../.."
machine=$1; copy=$2; out=$3; shift 3
case $machine in
  pro)  H=vidarsoderquist@vidars-macbook-pro; home=seetangent
        ENV="PATH=\$HOME/.nvm/versions/node/v22.10.0/bin:\$PATH PYTHONPATH=\$HOME/seetangent/pylib PY=\$HOME/seemugg/venv/bin/python SIZE=2048" ;;
  5070) H=vidar@seekopp-gpu; home=seetangent-gpu
        ENV="PY=\"env PYTHONPATH=\$HOME/seetangent-gpu/pylib \$HOME/seemugg-gpu/venv/bin/python\" TOOLS=\$HOME/seetangent-gpu/tools PARTS=${PARTS:-6}" ;;
  *) echo "pro or 5070"; exit 2 ;;
esac
SSH="ssh -o BatchMode=yes -o ConnectTimeout=20 -o ServerAliveInterval=60"
git ls-files keyboard-from-photo | grep -v '^keyboard-from-photo/training/runs/' > /tmp/kb-night-files.txt
$SSH $H "mkdir -p ~/$home/$copy/keyboard-from-photo/training/data"
rsync -a --files-from=/tmp/kb-night-files.txt . $H:$home/$copy/ || exit 3
rsync -a keyboard-from-photo/training/synth/ $H:$home/$copy/keyboard-from-photo/training/synth/ --exclude vendor --exclude review || exit 3
rsync -aL keyboard-from-photo/training/data/scenery $H:$home/$copy/keyboard-from-photo/training/data/ || exit 3
case $out in /*) ;; *) out="\$HOME/$out" ;; esac
wait_for=${WAIT:+"until [ -f \$HOME/$WAIT ]; do sleep 300; done; "}
$SSH -n $H "cd ~/$home/$copy && rm -f $out/keys-night.done && nohup sh -c '$wait_for env $ENV keyboard-from-photo/training/synth/keys-night.sh $out $* >> keys-night.log 2>&1' < /dev/null > /dev/null 2>&1 &"
echo "started on $machine: ~/$home/$copy, sets in $out: $*"
until $SSH -n $H "test -f $out/keys-night.done" 2> /dev/null; do sleep 300; done
$SSH -n $H "tail -4 ~/$home/$copy/keys-night.log"
