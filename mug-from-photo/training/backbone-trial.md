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
  reads (main and band), held-out synthetic, and the handle outline.
- **Reported alongside:** size and speed, since the page runs the model on a phone.

The run, the same for each (`gpu-box/train.sh`):

```
--name bb-<backbone> --backbone <backbone> --handles 1.0 --handle-edge 1.0 --openings 0.5
--steps 40000 --lr 0.002 --labels labels-teachers-final.jsonl --recent-from 100000 --recent-share 0.5
--synth-share 0.5 --max-synth 8000 --occlude 0.35 --page-crop 0.3 --shade 0.2 --two-pass --amp
--resample-every 10000 --keep-every 10000 --seed 7
```

## Round 1 (2026-10-30)

Six backbones each trained on its own rented RTX 5060 Ti (vast.ai): MobileNetV3-Large (`mnv3l`) and
the timm backbones in `model.py` `TIMM_BACKBONES`. Those are MobileOne-S1, RepViT-M0.9,
EfficientNet-Lite0, GhostNetV3 and StarNet-S1.

Results: to come when the runs are home.

## Round 2

The winning family at larger sizes, still on equal terms; then the export to the page's runners.
