"""The reader: one small network that looks at a photo and says which keyboard it is, in the terms
of a keyboard/1 description (reader/vocab.py), and where it lies in the photo.

The encoder is torchvision's MobileNetV3 (BSD-3, ImageNet weights), Large by default, as the
mug part's cut-out and reading models are (mug-from-photo/training/model.py; the recipe in
docs/approach.md). Two kinds of output:

- per pixel, from a decoder that adds the encoder's stride 8, 4 and 2 features back in (as the mug
  cut-out does): the keyboard's mask and four heat maps, one per corner of the case's top
  (back-left, back-right, front-right, front-left); each corner is the heat map's soft-argmax;
- for the whole photo, from the encoder's last stage, pooled: one head per vocab list (the layout,
  the legends' language, standard, size, cap profile, build, keys framed or floating, split) and the
  colours (case, alpha cap and legend, modifier cap, accent cap; sRGB 0-1).
"""

import json
from pathlib import Path

import torch
import torch.nn as nn
import torch.nn.functional as F
from torchvision.models import MobileNet_V3_Large_Weights, MobileNet_V3_Small_Weights, mobilenet_v3_large, mobilenet_v3_small

from vocab import COLOURS, VOCAB

INPUT = 320                                                  # the default; a run says its own (metrics args "input")
CORNERS = 4

# Per backbone: the network, its weights, where its stages end for strides 2, 4, 8, 16 (feature
# indices), their channels, the last stage's channels, and the decoder's widths.
BACKBONES = {
    "mnv3s": (mobilenet_v3_small, MobileNet_V3_Small_Weights.IMAGENET1K_V1, (1, 2, 4, 9), (16, 16, 24, 48), 576, (64, 48, 32, 24)),
    "mnv3l": (mobilenet_v3_large, MobileNet_V3_Large_Weights.IMAGENET1K_V1, (2, 4, 7, 13), (16, 24, 40, 112), 960, (96, 64, 48, 32)),
}


def separable(cin, cout):
    return nn.Sequential(
        nn.Conv2d(cin, cin, 3, padding=1, groups=cin, bias=False), nn.BatchNorm2d(cin), nn.ReLU(inplace=True),
        nn.Conv2d(cin, cout, 1, bias=False), nn.BatchNorm2d(cout), nn.ReLU(inplace=True),
    )


def soft_argmax(maps):
    """N x K x H x W logits -> N x K x 2 points (x, y as shares of width and height)."""
    n, k, h, w = maps.shape
    p = F.softmax(maps.flatten(2), -1).view(n, k, h, w)
    xs = (torch.arange(w, device=maps.device, dtype=maps.dtype) + 0.5) / w
    ys = (torch.arange(h, device=maps.device, dtype=maps.dtype) + 0.5) / h
    return torch.stack([(p.sum(2) * xs).sum(-1), (p.sum(3) * ys).sum(-1)], -1)


class ReaderNet(nn.Module):
    def __init__(self, pretrained=True, backbone="mnv3l", input=INPUT):
        super().__init__()
        self.input = input
        build, weights, (e2, e4, e8, e16), (c2, c4, c8, c16), c32, (d16, d8, d4, d2) = BACKBONES[backbone]
        features = build(weights=weights if pretrained else None).features
        self.s2, self.s4, self.s8, self.s16, self.s32 = features[:e2], features[e2:e4], features[e4:e8], features[e8:e16], features[e16:]
        self.up16 = separable(c16, d16)
        self.up8 = separable(d16 + c8, d8)
        self.up4 = separable(d8 + c4, d4)
        self.up2 = separable(d4 + c2, d2)
        self.pixels = nn.Conv2d(d2, 1 + CORNERS, 1)              # the mask, then the corners' heat maps
        self.trunk = nn.Sequential(nn.Linear(c32, 512), nn.Hardswish(), nn.Dropout(0.2))
        self.names = nn.ModuleDict({k: nn.Linear(512, len(v)) for k, v in VOCAB.items()})
        self.colours = nn.Linear(512, 3 * len(COLOURS))
        self.register_buffer("mean", torch.tensor([0.485, 0.456, 0.406]).view(1, 3, 1, 1))
        self.register_buffer("std", torch.tensor([0.229, 0.224, 0.225]).view(1, 3, 1, 1))

    def forward(self, rgb):  # rgb: N x 3 x H x W in 0..1
        x = (rgb - self.mean) / self.std
        f2 = self.s2(x)
        f4 = self.s4(f2)
        f8 = self.s8(f4)
        f16 = self.s16(f8)
        f32 = self.s32(f16)
        y = self.up16(f16)
        y = self.up8(torch.cat([F.interpolate(y, size=f8.shape[-2:], mode="bilinear", align_corners=False), f8], 1))
        y = self.up4(torch.cat([F.interpolate(y, size=f4.shape[-2:], mode="bilinear", align_corners=False), f4], 1))
        y = self.up2(torch.cat([F.interpolate(y, size=f2.shape[-2:], mode="bilinear", align_corners=False), f2], 1))
        pix = self.pixels(y)
        g = self.trunk(f32.mean((2, 3)))
        return {"mask": F.interpolate(pix[:, :1], size=rgb.shape[-2:], mode="bilinear", align_corners=False),
                "corners": soft_argmax(pix[:, 1:]),
                "names": {k: head(g) for k, head in self.names.items()},
                "colours": torch.sigmoid(self.colours(g)).view(-1, len(COLOURS), 3)}


def fit_vocab(net, state):
    """A trained state on today's vocab, which may be longer (vocab.py only ever appends): each
    head's known rows are kept, a name it never learned gets weight 0 and bias -10 (never picked
    until trained), and a head it never had starts fresh. Returns the heads that were padded or new."""
    own = net.state_dict()
    grown = set()
    for key, value in own.items():
        if not key.startswith("names."):
            continue
        if key not in state:
            state[key] = value
            grown.add(key.split(".")[1])
        elif state[key].shape[0] < value.shape[0]:
            padded = torch.zeros_like(value) if key.endswith("weight") else torch.full_like(value, -10.0)
            padded[:state[key].shape[0]] = state[key]
            state[key] = padded
            grown.add(key.split(".")[1])
    return state, sorted(grown)


def load_run(run, map_location="cpu"):
    """A trained run's reader (runs/<name>/), with the backbone it was trained with, on today's vocab."""
    run = Path(run)
    args = json.loads((run / "metrics.json").read_text())["args"]
    net = ReaderNet(pretrained=False, backbone=args.get("backbone", "mnv3l"), input=args.get("input", INPUT))
    state, _ = fit_vocab(net, torch.load(run / "model.pt", map_location=map_location))
    net.load_state_dict(state)
    return net.eval()


if __name__ == "__main__":
    import sys
    net = ReaderNet(pretrained=False, backbone=sys.argv[1] if len(sys.argv) > 1 else "mnv3l")
    print(round(sum(p.numel() for p in net.parameters()) / 1e6, 2), "M parameters")
    out = net(torch.zeros(2, 3, INPUT, INPUT))
    print(out["mask"].shape, out["corners"].shape, {k: v.shape[-1] for k, v in out["names"].items()}, out["colours"].shape)
