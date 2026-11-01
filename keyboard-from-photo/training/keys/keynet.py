"""The key reader (the second pass, docs/second-pass.md): one key's crop from the straightened board in,
what is on that key out. A timm backbone (RepViT-M0.9 by default, as pass 1's twin) pooled, with one
head per question:

- the legends: main, shift and AltGr, each a class in vocab.json's "legend" list ("" for none, "?" for a
  legend outside the list);
- the cap's state (complete, cap-missing, switch-missing, empty), pressed, its kind (key, encoder,
  button), a worn main legend, and its marks (stain, dirt, ... several at once);
- the cap's colour and the legend's colour (sRGB 0-1).

vocab.json's lists only ever grow at the end (make-vocab.py), so a trained head keeps its meaning.
"""

import json
from pathlib import Path

import torch
import torch.nn as nn

HERE = Path(__file__).resolve().parent
VOCAB = json.loads((HERE / "vocab.json").read_text())
CROP = 96                                                    # a key's crop, px
LEGENDS = ("main", "shift", "altgr")
CLASSES = {"state": VOCAB["state"], "kind": VOCAB["kind"], "pressed": [False, True], "worn": [False, True]}
TIMM = {"repvit_m0_9": "repvit_m0_9.dist_450e_in1k", "repvit_m1_1": "repvit_m1_1.dist_450e_in1k"}


class KeyNet(nn.Module):
    def __init__(self, backbone="repvit_m0_9", pretrained=True):
        super().__init__()
        import timm
        self.body = timm.create_model(TIMM[backbone], pretrained=pretrained, num_classes=0)
        cfg = self.body.pretrained_cfg
        self.register_buffer("mean", torch.tensor(cfg.get("mean", (0.485, 0.456, 0.406))).view(1, 3, 1, 1), persistent=False)
        self.register_buffer("std", torch.tensor(cfg.get("std", (0.229, 0.224, 0.225))).view(1, 3, 1, 1), persistent=False)
        width = self.body.num_features
        self.legends = nn.ModuleDict({k: nn.Linear(width, len(VOCAB["legend"])) for k in LEGENDS})
        self.classes = nn.ModuleDict({k: nn.Linear(width, len(v)) for k, v in CLASSES.items()})
        self.marks = nn.Linear(width, len(VOCAB["marks"]))
        self.colours = nn.Sequential(nn.Linear(width, 128), nn.ReLU(inplace=True), nn.Linear(128, 6))

    def forward(self, x):
        f = self.body((x - self.mean) / self.std)
        c = torch.sigmoid(self.colours(f))
        return {"legends": {k: h(f) for k, h in self.legends.items()}, "classes": {k: h(f) for k, h in self.classes.items()},
                "marks": self.marks(f), "cap": c[:, :3], "legendColour": c[:, 3:]}
