# The key reader (pass 2)

The second pass of [docs/second-pass.md](../../docs/second-pass.md): the board straightened through its
case top's four corners, every key cut out at 96 px, and one small network reading what is on each key:
its legends (main, shift, AltGr), state (complete, cap-missing, switch-missing, empty), pressed, kind
(key, encoder, button), a worn legend, marks, and the cap's and legend's colours. It learns from the
pass-2 renders ([docs/pass-two-renders.md](../../docs/pass-two-renders.md): 2048 px photos, every key's
cap top projected, made by `synth/describe.py --variety keys` and `make-many.sh` with `PURPOSE=keys`).

Before a key is read it is found: the first pass's corners can be half a key off, and then a crop sits on
its neighbour. The aligner (`aligner.py`) marks every cap top's centre on the straightened board and fits
the layout's keys to the marks (a placing by FFT correlation over scale along and across, a homography
grown out from the middle, each key snapped to its own mark). On set A's held-out boards, with the true
centres as marks (jittered, 5 % missed, a few false), 99.6 % of keys land within half a key and k1 reads
96.6 % of main legends (97.0 % through true corners, 72.9 % through misplaced ones without the aligner).

Straightening is done when crops are cut, not when photos are drawn: a share of photos goes through
corners moved the way the first pass misplaces them (`synth/straighten.py`), so a crop can sit off its
cap as it will on a real photo. Every 20th board (by seed) is held out and scored.

A key's legend label is what its cap shows (`keycrops.legend_of`): a layout that prints the main legend
alone (the builder's default, centre) shows no shifted sign, and a worn legend shows nothing. Sets A and B
were drawn with every legend centred; from set C's seed 212750 each board prints its legends in one of the
families real boards come in (`synth/legend_layouts.py`). From seed 220000 a share of boards carries
what people put on their own (`synth/personalise.py`): a cap with its own print where the set's legend
would be has main legend `<custom>` (`keycrops.CUSTOM`), and `keycrops.custom_of` gives what it says
(texts in reading order, icons as `:name:`) for a text reader; a picture sticker laid over the legend hides
it (`<custom>`, the sticker's picture); a set's legend with a small icon beside it stays that legend. The board's key entries carry `custom`, `font`, `stickers`, `artisan` and `profile`.

**On real photos** (`score-references.py`: the 15 reference boards, every key read by eye and fitted to its
photo by hand, cut where the fit puts it): k1 reads 42 % of main legends that are one character (letters
with one legend 55 %, keys with two legends 16 %), against 97 % on renders. The crops sit on their caps; the
renders' legends were the gap (one large centred legend in one font on every key).

**Real photos as training sets** (`training/real/pseudo-labels.py`, eval/end-to-end/README.md): where the
aligner's marks and the layout step 1 named agree on a real photo, its confirmed keys become a pass-2 set in
the same format (`keys/`), each key labelled only with what the layout and the key reader both say; a key's
`shows` (the legends its cap shows) and `unsure` (heads left unlabelled: a legend they disagree on, pressed,
worn, marks, colours) say so, and `train-keys.py` leaves the unsure heads out. Where they agree closely, every
fitted key's centre marks the photo for the aligner (`aligner/`). Both trainers take several sets and
`--share FOLDER=FRACTION` (as train-reader.py): a shared set is drawn that fraction of the time whatever its
size, and is trained on only, never held out, so the held-out score keeps its meaning.

    ... train-keys.py k4 --keys <keys-a> <keys-b> ... <real>/pseudo-r6-m11+a1+k3/keys --share <real>/pseudo-r6-m11+a1+k3/keys=0.1 --amp
    ... train-aligner.py a2 --keys <keys-a> <real>/pseudo-r6-m11+a1+k3/aligner --share <real>/pseudo-r6-m11+a1+k3/aligner=0.1 --amp

Needs `synth/straighten.py`, which comes with the look-v2 branch (`claude/wizardly-knuth-fdf4a3`).

    python3 keyboard-from-photo/training/keys/make-vocab.py <set folder>      # vocab.json, append only
    keyboard-from-photo/training/keys/train-on-gpu.sh train-keys.py k1 --keys keyboard-from-photo/training/data/keys-a [more sets] --amp
    keyboard-from-photo/training/keys/train-on-gpu.sh train-aligner.py a1 --keys keyboard-from-photo/training/data/keys-a [more sets] --amp
    python keyboard-from-photo/training/keys/score-keys.py --keys <set folder> --reader k1 --find true corners ideal a1
    python keyboard-from-photo/training/keys/score-references.py --reader k1 [--sheet <out.jpg>]

| file | what |
|---|---|
| `vocab.json` | the legends seen at least 20 times, the states, kinds and marks; lists only grow at the end |
| `make-vocab.py` | vocab.json from a set's boards |
| `keycrops.py` | a photo's keys cut out through the straightening (true or misplaced corners), with a key's legend |
| `aligner.py` | the cap-top centre finder (network, heat map, peaks) and the layout's fit to its marks |
| `train-aligner.py` | its training, scored end to end on held-out boards (fitted key centres against the cap tops) |
| `keynet.py` | the network: a timm backbone (RepViT-M0.9 by default), one head per question |
| `train-keys.py` | training, scored on held-out boards; runs go to `training/runs/<name>/` |
| `train-on-gpu.sh` | either trainer on the RTX 5070; when the run ends well it is checked end to end on the reference boards (`eval/end-to-end/check-run.sh`, `E2E=0` skips it) |
| `score-keys.py` | pass 2 end to end on a set's held-out photos, by how keys are found (true corners, misplaced ones, the fit on ideal marks, an aligner run) |
| `score-references.py` | the key reader on the reference boards' real photos, keys where their hand fit puts them |
