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
TIMM = {"repvit_m0_9": "repvit_m0_9.dist_450e_in1k", "repvit_m1_1": "repvit_m1_1.dist_450e_in1k",
        "convnext_large_dinov3": "convnext_large.dinov3_lvd1689m"}
# Backbones built as the one model's (reader/model.py TimmTaps: timm's features_only, its deepest stage pooled here), so
# a reader run's backbone loads into the key reader as it is (load_backbone): the big teacher's ConvNeXt-Large DINOv3,
# trained on whole keyboard photos, under a key reader (k6, 2026-11-16: the key reader is where a run moves the product
# most, k4 -> k5 +0.009 end to end, while the teacher's runs moved it under 0.001).
TAPPED = {"convnext_large_dinov3"}


class KeyNet(nn.Module):
    def __init__(self, backbone="repvit_m0_9", pretrained=True):
        super().__init__()
        import timm
        self.tapped = backbone in TAPPED
        if self.tapped:
            self.body = timm.create_model(TIMM[backbone], pretrained=pretrained, features_only=True)
            width = self.body.feature_info.channels()[-1]
        else:
            self.body = timm.create_model(TIMM[backbone], pretrained=pretrained, num_classes=0)
            width = self.body.num_features
        cfg = self.body.pretrained_cfg
        self.register_buffer("mean", torch.tensor(cfg.get("mean", (0.485, 0.456, 0.406))).view(1, 3, 1, 1), persistent=False)
        self.register_buffer("std", torch.tensor(cfg.get("std", (0.229, 0.224, 0.225))).view(1, 3, 1, 1), persistent=False)
        self.legends = nn.ModuleDict({k: nn.Linear(width, len(VOCAB["legend"])) for k in LEGENDS})
        self.classes = nn.ModuleDict({k: nn.Linear(width, len(v)) for k, v in CLASSES.items()})
        self.marks = nn.Linear(width, len(VOCAB["marks"]))
        self.colours = nn.Sequential(nn.Linear(width, 128), nn.ReLU(inplace=True), nn.Linear(128, 6))

    def load(self, state, new="never"):
        """A run's weights. vocab.json's lists only grow at the end, so a run made before they grew has shorter legend and
        marks heads: their rows fill the first rows here. The rows it never had are, with new="never", never chosen (k3
        read through today's vocab says what it always said) or, with new="fresh", left as made (a run started from it
        learns them)."""
        own = self.state_dict()
        for name, value in state.items():
            if name in own and value.shape != own[name].shape:
                assert value.shape[1:] == own[name].shape[1:] and value.shape[0] < own[name].shape[0], f"{name}: {tuple(value.shape)} -> {tuple(own[name].shape)}"
                grown = own[name].clone()
                if new == "never":
                    grown.zero_()
                    if name.endswith(".bias"):
                        grown.fill_(-1e4)
                grown[:value.shape[0]] = value
                state = {**state, name: grown}
        self.load_state_dict(state)
        return self

    def load_backbone(self, state):
        """A reader run's backbone (its model.pt's taps.body.*) into this one, for a TAPPED backbone: the same modules."""
        assert self.tapped, "only a backbone built as the one model's takes a reader run's weights"
        body = {k[len("taps.body."):]: v for k, v in state.items() if k.startswith("taps.body.")}
        self.body.load_state_dict(body)
        return len(body)

    def forward(self, x):
        f = self.body((x - self.mean) / self.std)
        if self.tapped:                                          # the deepest stage, pooled
            f = f[-1].mean((2, 3))
        c = torch.sigmoid(self.colours(f))
        return {"legends": {k: h(f) for k, h in self.legends.items()}, "classes": {k: h(f) for k, h in self.classes.items()},
                "marks": self.marks(f), "cap": c[:, :3], "legendColour": c[:, 3:]}
