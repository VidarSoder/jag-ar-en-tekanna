# One cut-out model through the whole app (run-gold.mjs --app --learned) on every gold set, each
# photo's line kept, plus the measured cups and the examples: the material for the ship rule
# (compare-ship.py). Run from the repository root.
#   bash mug-from-photo/eval/score-ship.sh <label> [exported model dir, training/export-js.py --out; none = the shipped one]
# -> mug-from-photo/eval/out/ship/<label>/{main,ycb,wide,extra,refuse,band,measured,examples}.txt
set -u
O=mug-from-photo/eval/out/ship/$1; mkdir -p $O
M=${2:+--cutout-model $2}
for set in main ycb wide extra refuse; do
  node mug-from-photo/eval/run-gold.mjs --app --learned --no-history --set $set $M > $O/$set.txt 2>&1
  echo "$(date +%H:%M) $1 $set: $(grep -E '^read |refused correctly' $O/$set.txt | tail -1)"
done
node mug-from-photo/eval/run-gold.mjs --app --learned --no-history --occlude $M > $O/band.txt 2>&1
node mug-from-photo/eval/measured/score.mjs --camera $M > $O/measured.txt 2>&1
node mug-from-photo/eval/run-photos.mjs $M > $O/examples.txt 2>&1
echo "$(date +%H:%M) $1 all scored"
