"""The network our models start from, as torchvision describes it, and how much of it we keep:
MobileNetV3-Small with ImageNet weights (a 1000-class photo classifier), against the cut-out
model built on its first stages (model.py). For the "Hur funkar det" page. -> backbone.json

    mug-from-photo/training/.venv/bin/python mug-from-photo/training/describe-backbone.py
"""

import json
from pathlib import Path

from torchvision.models import MobileNet_V3_Small_Weights, mobilenet_v3_small

from model import INPUT, CutoutNet

HERE = Path(__file__).resolve().parent
weights = MobileNet_V3_Small_Weights.IMAGENET1K_V1
meta = weights.meta
full = mobilenet_v3_small()
ours = CutoutNet(pretrained=False)
count = lambda m: sum(p.numel() for p in m.parameters())  # noqa: E731
encoder = sum(count(part) for part in (ours.s2, ours.s4, ours.s8, ours.s16))
out = {
    "name": "MobileNetV3-Small",
    "weights": "IMAGENET1K_V1",
    "recipe": meta["recipe"],
    "original": {
        "parameters": meta["num_params"], "fileMB": meta["_file_size"], "gflops": meta["_ops"], "classes": len(meta["categories"]),
        "input": 224, "imagenetTop1": meta["_metrics"]["ImageNet-1K"]["acc@1"], "stages": len(full.features),
    },
    "cutout": {
        "parameters": count(ours), "encoderParameters": encoder, "decoderParameters": count(ours) - encoder,
        "stagesKept": 9, "input": INPUT, "outputs": "one value per pixel: mug or not",
    },
}
(HERE / "backbone.json").write_text(json.dumps(out, indent=1) + "\n")
print(json.dumps(out, indent=1))
