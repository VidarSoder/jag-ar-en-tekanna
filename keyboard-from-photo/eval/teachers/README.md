# Mask teachers

Which offline model to label the real training photos' masks with
(`training/real/mask-real.py`), tried on the gold photos before relabelling anything. A teacher
never ships, so its size does not matter; only how close its masks come to what a person checked.

The candidates (all MIT, ungated on Hugging Face):

| name | model | sees the photo at |
|---|---|---|
| `lite` | BiRefNet-lite (`ZhengPeng7/BiRefNet_lite`), the teacher so far | 1024 px |
| `hr` | BiRefNet_HR (`ZhengPeng7/BiRefNet_HR`) | 2048 px |
| `ben2` | BEN2 base (`PramaLLC/BEN2`); its model code `BEN2.py` comes from the model's repository | 1024 px |

RMBG-2.0 (BRIA, CC BY-NC) is gated behind BRIA's terms, which only the owner can accept.

## How they are compared

The gold masks are lite's masks after the default clean-up and, for 112 of the 302 photos, the
fixes recorded in `eval/gold/gold.json`, all checked by eye. So:

- on the **fixed** photos, each teacher's mask after the default clean-up only (what a real photo
  gets) is scored against gold (IoU): a better teacher needs fewer fixes;
- on the **unfixed** photos gold is lite itself, so a difference there is no error by itself: the
  sheets show where the teachers differ, side by side, to judge by eye.

## Layout

```
eval/teachers/
├── README.md
├── compare-teachers.py   run <teacher> (alphas for every gold photo), score (results.json), sheet (review sheets)
└── results.json          per photo and teacher: IoU with gold, and each pair of teachers; the summary
```

The alphas and sheets go to `training/data/teachers/` (git-ignored).
