# Training: the cut-out model

The reader fits a mug precisely when it gets a clean cut-out. On the gold set it reads
24 of 25 at 91% mean IoU from the gold masks, against 12 of 25 with its own colour and
edge cut-outs. So the first thing trained is a small model that cuts the mug out of the
photo. It runs in the browser in plain JavaScript (`app/src/reading/cutout-net.js`).

Training runs here, on the Mac (Apple M3, PyTorch on MPS). Every run goes through
`time-tracking/bin/timelog run`.

## Layout

```
training/
├── README.md
├── model.py               the network: MobileNetV3-Small encoder (ImageNet, BSD-3) + a small decoder, ~0.2 M parameters
├── collect-photos.py      openly licensed mug photos from Wikimedia Commons (never the gold ones) -> data/real/
├── real-manifest.json     every collected photo: source, licence, credit (in git; the photos are not)
├── label-teacher.py       the teacher (BiRefNet-lite via rembg, MIT) labels each photo -> data/real-masks/, real-labels.json
├── real-labels.json       the teacher's statistics per photo, and a flag for likely junk
├── real-review.json       photos excluded after review, with the reason
├── train-cutout.py        training on MPS, scored on the gold set (never trained on) -> runs/<name>/
├── predict-gold.py        a run's cut-outs of the gold photos, for eval/run-gold.mjs --cutout-dir
├── export-js.py           a run -> app/models/cutout/ (layers as JSON, weights as float32) + a test reference
├── data/                  photos and masks (not in git)
├── models/                the teacher's weights (not in git)
└── .venv/                 Python environment: rembg, onnxruntime, torch, torchvision (not in git)
```

## Running it

```bash
uv venv mug-from-photo/training/.venv --python 3.12
uv pip install --python mug-from-photo/training/.venv/bin/python "rembg[cpu]" torch torchvision onnx
python3 mug-from-photo/training/collect-photos.py --limit 600
mug-from-photo/training/.venv/bin/python mug-from-photo/training/label-teacher.py
time-tracking/bin/timelog run --activity "mug-from-photo: training <name>" -- \
  mug-from-photo/training/.venv/bin/python mug-from-photo/training/train-cutout.py --name <name>
mug-from-photo/training/.venv/bin/python mug-from-photo/training/predict-gold.py <name>
node mug-from-photo/eval/run-gold.mjs --cutout-dir mug-from-photo/eval/out/cutouts-<name>
mug-from-photo/training/.venv/bin/python mug-from-photo/training/export-js.py <name>   # only if adopted
```

A model is adopted (exported to the app) only if the end-to-end harness score with its
cut-outs is strictly better than the best so far (the adoption rule in `eval/run-gold.mjs`).
