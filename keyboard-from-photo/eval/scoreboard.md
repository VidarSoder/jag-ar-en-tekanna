# Teacher scoreboard

Made by `eval/scoreboard.py` from the runs' own scores. r3 is the live browser model (its key rows: f1, the
live key finder); the t-runs are the big teacher (never shipped). Bold: the best in the row. ✓: target met.

**Not comparable yet:** scored on other gold photos than the newest 322: t1-large-dinov3 (311), t2 (311), t2-real (311), t2-real-last (311).
Score them again (`training/reader/score-gold.py <run>`) before reading the gold rows.

| measure | target | r3 | t1-large-dinov3 | t2 | t2-real | t2-real-last | t3 | t4 | t5 |
|---|---|---|---|---|---|---|---|---|---|
| Mask IoU (mean) | ≥ 0.92 | 0.842 | 0.921 ✓ | 0.931 ✓ | 0.928 ✓ | 0.929 ✓ | 0.934 ✓ | 0.935 ✓ | **0.936** ✓ |
| Mask: photos under 0.75 | 0 | 66 | 27 | 22 | 24 | 24 | 24 | 23 | **21** |
| Corner error | ≤ 0.03 | 0.056 | **0.032** | 0.033 | 0.035 | 0.036 | 0.035 | 0.035 | 0.035 |
| Layout (ref) | ≥ 0.95 | 0.705 | 0.780 | 0.705 | 0.867 | 0.879 | 0.863 | **0.880** | 0.874 |
| Size | ≥ 0.95 | 0.779 | 0.801 | 0.768 | 0.912 | **0.916** | 0.909 | 0.906 | 0.912 |
| Standard | ≥ 0.95 | 0.847 | 0.892 | 0.724 | 0.899 | 0.902 | **0.906** | 0.893 | **0.906** |
| Language |  | 0.598 | 0.624 | 0.700 | 0.781 | **0.800** | 0.744 | 0.744 | 0.744 |
| Build |  | 0.420 | 0.518 | 0.467 | **0.699** | 0.688 | 0.620 | 0.615 | 0.650 |
| Profile |  | 0.209 | 0.241 | 0.267 | 0.322 | 0.356 | **0.410** | 0.381 | 0.406 |
| Colour error |  | 0.130 | **0.097** | 0.098 | 0.100 | 0.098 | 0.098 | 0.098 | 0.100 |
| Laptops: mask IoU |  | 0.464 | **0.716** | 0.652 | 0.604 | 0.607 | 0.670 | 0.713 | 0.703 |
| Keys found, public refs |  | **0.842** |  | 0.835 | 0.828 | 0.832 | 0.836 | 0.841 | 0.835 |
| Keys found, private refs |  | **0.990** |  | 0.988 | 0.986 | 0.986 | 0.986 | 0.984 | 0.986 |
| Every key right, public refs |  | 0.169 |  | 0.139 | 0.123 | 0.108 | **0.215** | 0.185 | **0.215** |
| Built board (fit e2e, all refs) |  | 0.749 |  |  |  |  | 0.813 |  | **0.819** |
| Legends right (built board) | ≥ 0.99 | 0.665 |  |  |  |  | **0.708** |  | 0.697 |
