#!/bin/bash
# Pass-2 photos on a Linux box with no display (the RTX 5070's WSL): headless Chrome draws WebGL on the GPU through
# WSL's D3D12 (Mesa's d3d12 driver under ANGLE's GL), or with GPU=0 or no /dev/dxg on SwiftShader, on the CPU (about
# 20 s a 2048 px photo each); several parts draw at once, each its own boards folder
# (data/<name>-<part>/) and its own Chrome. Run from the part's copy on that box (this checkout's tracked files and
# training/data/scenery), with node and Chrome in user space:
#
#   tools/: node-v22.10.0-linux-x64/ (nodejs.org), chrome-headless-shell-linux64/ (Chrome for Testing) and the
#   libraries Ubuntu lacks there (apt-get download libnss3 libnspr4 libasound2t64; dpkg-deb -x into tools/root)
#
#   TOOLS=~/seetangent-gpu/tools PY=... keyboard-from-photo/training/synth/make-many-linux.sh <name> <first seed> <boards> [parts 4]
#
# PURPOSE=photo draws the reader's photos instead (describe.py --variety photo, 512 px, three views; SIZE and VIEWS
# override), as make-many.sh does on a Mac; the default is the second pass's key photos (2048 px, two views).
#
# Writes data/<name>-<i>/ (boards/, photos/, masks/, scenes.jsonl) and <name>.done (0, or the first failing part's code).
# A restart carries on, as make-many.sh does. A chunk's drawing still going after 20 minutes (a hung Chrome; 100
# boards take about 4) is stopped and tried again, then skipped.
cd "$(dirname "$0")/../../.."
name=$1; first=$2; total=$3; parts=${4:-4}
PURPOSE=${PURPOSE:-keys}
if [ "$PURPOSE" = keys ]; then SIZE=${SIZE:-2048}; VIEWS=${VIEWS:-2}; variety=keys; else SIZE=${SIZE:-512}; VIEWS=${VIEWS:-3}; variety=photo; fi
TOOLS=${TOOLS:-$HOME/seetangent-gpu/tools}
PY=${PY:-python3}
export PATH=$TOOLS/node-v22.10.0-linux-x64/bin:$PATH CHROME=$TOOLS/chrome.sh
if [ -e /dev/dxg ] && [ "${GPU:-1}" = 1 ]; then          # WSL with the GPU's D3D12: ANGLE's GL on Mesa's d3d12 driver
  cat > $TOOLS/chrome.sh <<EOF
#!/bin/bash
export LD_LIBRARY_PATH=/usr/lib/wsl/lib:$TOOLS/root/usr/lib/x86_64-linux-gnu GALLIUM_DRIVER=d3d12 MESA_D3D12_DEFAULT_ADAPTER_NAME=NVIDIA
exec $TOOLS/chrome-headless-shell-linux64/chrome-headless-shell "\$@" --no-sandbox --use-angle=gl-egl --use-gl=angle --ignore-gpu-blocklist
EOF
else
  cat > $TOOLS/chrome.sh <<EOF
#!/bin/bash
export LD_LIBRARY_PATH=$TOOLS/root/usr/lib/x86_64-linux-gnu
exec $TOOLS/chrome-headless-shell-linux64/chrome-headless-shell "\$@" --no-sandbox --use-angle=swiftshader --enable-unsafe-swiftshader
EOF
fi
chmod +x $TOOLS/chrome.sh
rm -f $name.done
each=$(( (total + parts - 1) / parts ))
for ((i = 0; i < parts; i++)); do
  (
    start=$(( first + i * each )); n=$(( first + total - start < each ? first + total - start : each ))
    out=keyboard-from-photo/training/data/$name-$i
    chunk() { echo $(( start + n - $1 < 100 ? start + n - $1 : 100 )); }
    describe() { $PY keyboard-from-photo/training/synth/describe.py --variety $variety --start $1 --count $(chunk $1) --jobs 2 --out $out | tail -1; }
    describe $start
    # chunks of 100 boards (the GLBs never pile up past two chunks), the next one built while this one is drawn:
    # make-synth.mjs lists the boards whose file is written (after its GLB) when it starts, the rest next time
    for ((at = start; at < start + n; at += 100)); do
      ahead=""
      if [ $(( at + 100 )) -lt $(( start + n )) ]; then describe $(( at + 100 )) & ahead=$!; fi
      for try in 1 2 3; do
        timeout 1200 node keyboard-from-photo/training/synth/make-synth.mjs --views $VIEWS --size $SIZE --purpose $PURPOSE --boards $out > /tmp/make-linux-$name-$i.log 2>&1 && break
        echo "part $i: drawing failed (try $try): $(tail -1 /tmp/make-linux-$name-$i.log)"; sleep $(( 20 + i * 7 ))
      done
      tail -1 /tmp/make-linux-$name-$i.log
      [ -n "$ahead" ] && wait $ahead
    done
    timeout 1200 node keyboard-from-photo/training/synth/make-synth.mjs --views $VIEWS --size $SIZE --purpose $PURPOSE --boards $out > /tmp/make-linux-$name-$i.log 2>&1
    tail -1 /tmp/make-linux-$name-$i.log                 # boards the last chunk's drawing started before they were written
  ) > $name-$i.log 2>&1 &
done
status=0
for p in $(jobs -p); do wait $p || status=$?; done
echo $status > $name.done
