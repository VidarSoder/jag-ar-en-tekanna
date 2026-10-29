"""The cut-out model: a small encoder-decoder that marks the mug's pixels.

Encoder (ImageNet weights), cut after its stride-16 stage: torchvision's MobileNetV3 (BSD-3),
Small (backbone "mnv3s", about 0.2 M parameters, 0.8 MB as float32) or Large ("mnv3l", wider
features for more of the scene's context, about 1 M), or timm's MobileNetV4-Conv-Small
("mnv4s", Apache-2.0: plain convolutions and ReLU, no squeeze-excite or hardswish). Decoder: three upsampling steps that
each add the encoder's matching features (stride 8, 4, 2) through depthwise-separable
convolutions, ending at half the input resolution; the logits are upsampled to full size.
Both are the same kinds of layers, so the page's runners (cutout-net.js, cutout-gpu.js) run
either. A run's backbone is in its metrics.json (load_run).

parts=2 adds a second output, the handle's pixels, and parts=3 a third, the opening's (what is
seen through the rim), both trained on the synthetic scenes, where they are known exactly: the
first stays the whole cup, so a runner that reads only the first plane reads such a model as before.
"""

import torch
import torch.nn as nn
import torch.nn.functional as F
import json
from pathlib import Path
from types import SimpleNamespace

from torchvision.models import MobileNet_V3_Large_Weights, MobileNet_V3_Small_Weights, mobilenet_v3_large, mobilenet_v3_small

INPUT = 256


def separable(cin, cout):
    return nn.Sequential(
        nn.Conv2d(cin, cin, 3, padding=1, groups=cin, bias=False), nn.BatchNorm2d(cin), nn.ReLU(inplace=True),
        nn.Conv2d(cin, cout, 1, bias=False), nn.BatchNorm2d(cout), nn.ReLU(inplace=True),
    )


def mobilenet_v4_conv_small(weights=None):
    """timm's MobileNetV4-Conv-Small as a flat run of blocks like torchvision's .features: the stem
    (convolution, batch norm with ReLU), then its first three stages (strides 4, 8, 16)."""
    import timm
    m = timm.create_model("mobilenetv4_conv_small.e2400_r224_in1k", pretrained=weights is not None)
    return SimpleNamespace(features=nn.Sequential(nn.Sequential(m.conv_stem, m.bn1), *m.blocks[0], *m.blocks[1], *m.blocks[2]))


# Per backbone: the network, its ImageNet weights, where its stages end for strides 2, 4, 8 and
# 16 (feature indices), their channels, and the decoder's widths.
BACKBONES = {
    "mnv3s": (mobilenet_v3_small, MobileNet_V3_Small_Weights.IMAGENET1K_V1, (1, 2, 4, 9), (16, 16, 24, 48), (64, 48, 32, 24)),
    "mnv3l": (mobilenet_v3_large, MobileNet_V3_Large_Weights.IMAGENET1K_V1, (2, 4, 7, 13), (16, 24, 40, 112), (96, 64, 48, 32)),
    "mnv4s": (mobilenet_v4_conv_small, "imagenet", (1, 3, 5, 11), (32, 32, 64, 96), (96, 64, 48, 32)),
}


class CutoutNet(nn.Module):
    def __init__(self, pretrained=True, backbone="mnv3s", parts=1):
        super().__init__()
        build, weights, (e2, e4, e8, e16), (c2, c4, c8, c16), (d16, d8, d4, d2) = BACKBONES[backbone]
        features = build(weights=weights if pretrained else None).features
        self.s2, self.s4, self.s8, self.s16 = features[:e2], features[e2:e4], features[e4:e8], features[e8:e16]
        self.up16 = separable(c16, d16)
        self.up8 = separable(d16 + c8, d8)
        self.up4 = separable(d8 + c4, d4)
        self.up2 = separable(d4 + c2, d2)
        self.head = nn.Conv2d(d2, parts, 1)
        self.register_buffer("mean", torch.tensor([0.485, 0.456, 0.406]).view(1, 3, 1, 1))
        self.register_buffer("std", torch.tensor([0.229, 0.224, 0.225]).view(1, 3, 1, 1))

    def forward(self, rgb):  # rgb: N×3×H×W in 0..1
        x = (rgb - self.mean) / self.std
        f2 = self.s2(x)
        f4 = self.s4(f2)
        f8 = self.s8(f4)
        f16 = self.s16(f8)
        y = self.up16(f16)
        y = self.up8(torch.cat([F.interpolate(y, size=f8.shape[-2:], mode="bilinear", align_corners=False), f8], 1))
        y = self.up4(torch.cat([F.interpolate(y, size=f4.shape[-2:], mode="bilinear", align_corners=False), f4], 1))
        y = self.up2(torch.cat([F.interpolate(y, size=f2.shape[-2:], mode="bilinear", align_corners=False), f2], 1))
        return F.interpolate(self.head(y), size=rgb.shape[-2:], mode="bilinear", align_corners=False)


def load_run(run, map_location="cpu"):
    """A trained run's model (runs/<name>/), with the backbone it was trained with."""
    run = Path(run)
    metrics = run / "metrics.json"
    args = json.loads(metrics.read_text())["args"] if metrics.exists() else {}
    net = CutoutNet(pretrained=False, backbone=args.get("backbone") or "mnv3s", parts=3 if args.get("openings") else 2 if args.get("handles") else 1)
    net.load_state_dict(torch.load(run / "model.pt", map_location=map_location))
    return net


if __name__ == "__main__":
    import sys
    net = CutoutNet(pretrained=False, backbone=sys.argv[1] if len(sys.argv) > 1 else "mnv3s")
    print(sum(p.numel() for p in net.parameters()) / 1e6, "M parameters")
    print(net(torch.zeros(1, 3, INPUT, INPUT)).shape)
