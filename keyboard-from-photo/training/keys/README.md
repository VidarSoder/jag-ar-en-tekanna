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

Needs `synth/straighten.py`, which comes with the look-v2 branch (`claude/wizardly-knuth-fdf4a3`).

    python3 keyboard-from-photo/training/keys/make-vocab.py <set folder>      # vocab.json, append only
    keyboard-from-photo/training/keys/train-on-gpu.sh train-keys.py k1 --keys keyboard-from-photo/training/data/keys-a --amp
    keyboard-from-photo/training/keys/train-on-gpu.sh train-aligner.py a1 --keys keyboard-from-photo/training/data/keys-a --amp

| file | what |
|---|---|
| `vocab.json` | the legends seen at least 20 times, the states, kinds and marks; lists only grow at the end |
| `make-vocab.py` | vocab.json from a set's boards |
| `keycrops.py` | a photo's keys cut out through the straightening (true or misplaced corners), with a key's legend |
| `aligner.py` | the cap-top centre finder (network, heat map, peaks) and the layout's fit to its marks |
| `train-aligner.py` | its training, scored end to end on held-out boards (fitted key centres against the cap tops) |
| `keynet.py` | the network: a timm backbone (RepViT-M0.9 by default), one head per question |
| `train-keys.py` | training, scored on held-out boards; runs go to `training/runs/<name>/` |
| `train-on-gpu.sh` | either trainer on the RTX 5070 |
