# Backbone trial: which encoder for the cut-out model

The shipped cut-out model (Koppsax) is MobileNetV3-Small with our own decoder. This trial asks
whether a newer phone backbone cuts cups out better, on equal terms, before any of them gets the
work of an export to the page's runners (`export-js.py`, `cutout-net.js`).

## Equal terms

Every backbone gets exactly the same run; only `--backbone` differs:

- **Start:** ImageNet weights only, the backbone maker's own. No backbone starts from one of our cup
  runs, so MobileNetV3 does not get its cup lineage and the newcomers do not start behind.
- **Data and labels:** the same labels (`labels-teachers-final.jsonl`) and synthetic scenes, with the
  same share of the recent scenes.
- **Training:** the same seed, steps, learning rate and augmentation (occluders, page crop, shade).
- **Scoring:** the same scores on sets the run never trains on. These are gold read as the page
  reads (main and band), held-out synthetic, and the handle outline, then `score-cutout-sets.py`
  on every gold set (main, wide, extra, YCB, band). The main set picks each run's best checkpoint,
  so wide, extra and YCB are the fair test, and `--last` scores the last weights, which no set chose.
  The page's JavaScript runs only the MobileNets so far, so the full reading (`eval/run-gold.mjs`)
  waits for the winner's export.
- **Baseline:** the shipped backbone (MobileNetV3-Small, `mnv3s`) trains the same way. The shipped
  model and v24p carry a long cup lineage, so they show what a long run reaches but not which
  backbone is better.
- **Reported alongside:** size and speed, since the page runs the model on a phone.

The run, the same for each (`gpu-box/train.sh`):

```
--name bb-<backbone> --backbone <backbone> --handles 1.0 --handle-edge 1.0 --openings 0.5
--steps 40000 --lr 0.002 --labels labels-teachers-final.jsonl --recent-from 100000 --recent-share 0.5
--synth-share 0.5 --max-synth 8000 --occlude 0.35 --page-crop 0.3 --shade 0.2 --two-pass --amp
--resample-every 10000 --keep-every 10000 --seed 7
```

## Round 1 (2026-10-30)

Seven backbones each trained on its own rented RTX 5060 Ti (vast.ai): the baseline MobileNetV3-Small
(`mnv3s`, added once the first six were running), MobileNetV3-Large (`mnv3l`) and
the timm backbones in `model.py` `TIMM_BACKBONES`. Those are MobileOne-S1, RepViT-M0.9,
EfficientNet-Lite0, GhostNetV3 and StarNet-S1.

Each run took 26-75 minutes; the round cost about $1.55 of rented time.

`score-cutout-sets.py`: mean mask IoU (%) as the page reads, photos under 80 % in brackets. Handle
outline is the training log's last check on the held-out synthetic scenes. Speed: one CPU thread,
256 px, the whole cut-out model, after folding the training-time branches (timm
`reparameterize_model`).

| backbone | main | wide | extra | YCB | band | handle outline | ms/photo | parameters |
|---|---|---|---|---|---|---|---|---|
| **RepViT-M0.9** | **97.3** | 91.0 (4) | **83.4** (5) | 98.7 | **96.2** | **97.1** | 27 | 2.65 M |
| MobileOne-S1 | 96.5 | **91.1** (3) | 80.3 (7) | **98.8** | 93.2 | 96.6 | 25 | 2.91 M |
| StarNet-S1 | 96.6 | 90.3 (3) | 79.6 (6) | 98.6 | 95.0 | 96.2 | 37 | 1.15 M |
| EfficientNet-Lite0 | 96.5 | 89.9 (3) | 80.3 (6) | 98.7 | 94.0 | 96.6 | 51 | 2.99 M |
| MobileNetV3-Large | 95.8 | 87.8 (4) | 80.1 (6) | 95.8 (2) | 92.3 | 95.3 | 20 | 0.82 M |
| MobileNetV3-Small (baseline) | 95.1 | 86.0 (4) | 78.8 (7) | 96.4 | 89.4 (1) | 93.7 | 13 | 0.20 M |
| GhostNetV3 | 95.0 | 86.6 (6) | 74.8 (9) | 90.4 (4) | 89.3 (2) | 94.0 | 36 | 0.10 M |

For reference, not on equal terms: the shipped model (v5-occlude, MobileNetV3-Small with its cup
lineage) scores 96.4 / 84.5 (7) / 66.1 (14) / 96.5 / 90.7, and v24p-avg 97.3 / 91.1 (5) / 83.8 (5)
/ 96.3 (2) / 96.3.

**RepViT-M0.9 wins:** first or level first on every set, and ahead of the baseline by 2.2 (main),
5.0 (wide), 4.6 (extra), 2.3 (YCB) and 6.8 (band) points. Its last weights score the same as its
chosen ones (`--last`: 97.3 / 91.3 / 83.1 / 98.9 / 96.1), so the result is not a lucky checkpoint.
In 40,000 steps from ImageNet it matches v24p-avg, which carries days of cup training, and it is
the first model to read YCB's glass turntable right (98.7 against 96.3). Its cost: about twice the
baseline's time per photo, and about 5 MB as float16 on the page against about 1 MB. MobileOne-S1
is a close second and slightly faster; GhostNetV3 is below the baseline.

Caveat: one seed per backbone and the same learning rate for all. Gaps under about a point (RepViT
against MobileOne on wide and YCB) may be noise; the gaps to the baseline are not.

## One model for both jobs (2026-10-30)

RepViT-M0.9 trained with `train-cutout.py --read 1.0 --read-scenes 6000`, the round-1 recipe plus
the reading (run `shared-repvit_m0_9`, 124 minutes on an RTX 5060 Ti). Its real photos for the kind
and handle side were the 1,266 of `labels.jsonl` on the M3; the LVIS ones are only on the Pro.

| cut-out | main | wide | extra | YCB | band | handle outline |
|---|---|---|---|---|---|---|
| RepViT, cut-out only | 97.3 | 91.0 (4) | 83.4 (5) | 98.7 | 96.2 | 97.1 |
| RepViT, both jobs | 97.3 | 90.4 (3) | 82.9 (6) | 96.4 (1) | 95.8 | 97.0 |

| reading | YCB tilt | YCB profile | held-out synthetic tilt | profile |
|---|---|---|---|---|
| reading-r1 (shipped) | ±3.1° | 9.6 % | | |
| reading-r5 | ±2.8° | 7.0 % | ±2.8° | 7.0 % |
| RepViT, both jobs | ±7.1° | 10.4 % | ±2.6° | 6.0 % |

The YCB rows give r1 and r5 the mask RepViT cuts out, as the app gives them one (with the gold mask
they score ±3.1° / 9.5 % and ±2.7° / 7.1 %); the shared model reads the photo alone.

**Not yet:** the cut-out nearly holds (YCB drops 2.3 points), and on rendered scenes the reading
equals the best separate model, but on real photos its tilt error is more than twice as large: the
head learnt the renders' look. The separate reading model gets the mask as an input channel, which
looks the same in renders and photos. Two models stay. To try again: feed the head the mask more
strongly (the masked photo, or the mask as an input channel to a small reading branch), or teach
the tilt on real photos too (the fit's tilt on photos it reads well, as a label).

## Next

- **The export is done** (2026-10-30): `export-js.py` folds RepViT and the page's runners run it
  (GELU, sigmoid squeeze-excite, the stem on the photo), JavaScript and WebGPU giving PyTorch's
  answer. The long run (`repvit-night`, 300,000 steps) beats the live model through the whole app
  but does not yet pass the ship rule: `docs/handoff.md` "Start here" has the numbers and the plan.
- **Round 2** is done (below): no larger RepViT beats M0.9 by more than two runs of M0.9 differ.

## Round 2 (2026-10-31)

RepViT-M1.0, M1.1 and M1.5 with the round-1 recipe (seed 7), plus M0.9 again with `--seed 8`, so
the gap between two runs of the same backbone is known. Each on its own rented RTX 5060 Ti; two
first machines were turned away for uploads under 8 MB/s and replaced. The runs took 55-75 minutes.

Each is our whole cut-out model as `CutoutNet` builds it (taps up to stride 16, so the backbone's
last stage is not in it), measured on the M3 (one CPU thread, 256 px, folded; the Mac was busy, so
only the ratios count). FastViT and M2.3 were left out: FastViT is slower than RepViT here for its
size and needs export work, and M2.3 (33 MB) is too large for a phone page.

| backbone | parameters | float16 | CPU time vs M0.9 |
|---|---|---|---|
| RepViT-M0.9 | 2.65 M | 5.3 MB | 1x |
| RepViT-M1.0 | 3.58 M | 7.2 MB | ~1.4x |
| RepViT-M1.1 | 4.09 M | 8.2 MB | ~1.5x |
| RepViT-M1.5 | 7.66 M | 15.3 MB | ~1.8x |
| RepViT-M2.3 | 16.6 M | 33 MB | ~4x |
| MobileOne-S2 | 4.55 M | 9.1 MB | ~1.2x |
| FastViT-T8 | 1.20 M | 2.4 MB | ~2.3x |
| FastViT-T12 | 2.90 M | 5.8 MB | ~3.5x |
| EfficientViT-B1 | 0.89 M | 1.8 MB | ~1.1x |
| MobileNetV4-Conv-Medium | 7.24 M | 14.5 MB | ~2.2x |

`score-cutout-sets.py`, as round 1 (mean mask IoU %, photos under 80 % in brackets; `--last` in the
second row of each):

| backbone | main | wide | extra | YCB | band | handle outline |
|---|---|---|---|---|---|---|
| RepViT-M0.9, seed 7 (round 1) | 97.3 | 91.0 (4) | 83.4 (5) | 98.7 | 96.2 | 97.1 |
|   last | 97.3 | 91.3 (4) | 83.1 (5) | 98.9 | 96.1 | |
| RepViT-M0.9, seed 8 | 97.1 | 89.7 (3) | 87.1 (4) | 98.5 | 96.0 | 96.6 |
|   last | 97.1 | 90.2 (3) | 87.3 (4) | 98.0 (1) | 95.8 | |
| RepViT-M1.0 | 97.1 | 89.9 (4) | 81.2 (5) | 96.7 (1) | 95.9 | 96.8 |
|   last | 96.9 | 90.8 (3) | 81.6 (5) | 97.4 (1) | 95.0 | |
| RepViT-M1.1 | 97.1 | 90.6 (3) | 86.6 (4) | 98.7 | 96.2 | 97.3 |
|   last | 97.0 | 90.8 (3) | 86.6 (4) | 98.8 | 95.9 | |
| RepViT-M1.5 | 96.9 | 92.1 (3) | 83.0 (5) | 98.6 | 95.4 | 97.4 |
|   last | 96.9 | 92.2 (3) | 83.0 (5) | 98.6 | 95.1 | |

**M0.9 stays.** Two runs of M0.9 that differ only in the seed are 1.3 points apart on wide and
3.7 on extra, so the noise on those sets is several points. No larger RepViT is ahead of both
M0.9 runs on more than one set. M1.5 leads wide by 1.1 points but is last on main and band. M1.0
is behind on extra and YCB. M1.1 lies between the two M0.9 runs everywhere. Each larger one costs
1.4-1.8x the time and 1.4-2.9x the download. Bigger models are not where the next points are: the
data and the reading are.

The exporter now takes every RepViT size (`export-js.py`, the same blocks wider and deeper):
M1.1 at float16 is 8.2 MB and gives PyTorch's answer in JavaScript (largest logit difference
0.022, no pixel changes side).
