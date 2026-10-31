"""The cut-out model: a small encoder-decoder that marks the mug's pixels.

Encoder (ImageNet weights), cut after its stride-16 stage: torchvision's MobileNetV3 (BSD-3),
Small (backbone "mnv3s", about 0.2 M parameters, 0.8 MB as float32) or Large ("mnv3l", wider
features for more of the scene's context, about 1 M), or timm's MobileNetV4-Conv-Small
("mnv4s", Apache-2.0: plain convolutions and ReLU, no squeeze-excite or hardswish). Decoder: three upsampling steps that
each add the encoder's matching features (stride 8, 4, 2) through depthwise-separable
convolutions, ending at half the input resolution; the logits are upsampled to full size.
Both are the same kinds of layers, so the page's runners (cutout-net.js, cutout-gpu.js) run
either. A run's backbone is in its metrics.json (load_run).

TIMM_BACKBONES: newer phone backbones from timm (MobileOne, RepViT, EfficientNet-Lite, GhostNetV3,
StarNet), taken whole as feature extractors at strides 4, 8 and 16 (and 2 where they have one; else
a small stride-2 stem of our own on the photo), for comparing backbones on equal terms
(training/backbone-trial.md). Not yet exported to the page's runners: a winner gets that work.

parts=2 adds a second output, the handle's pixels, and parts=3 a third, the opening's (what is
seen through the rim), both trained on the synthetic scenes, where they are known exactly: the
first stays the whole cup, so a runner that reads only the first plane reads such a model as before.

read=N adds the reading model's job to the same network (one model in place of Koppsax and Koppkik,
train-cutout.py --read): a head on the stride-16 features, which also sees the model's own cup
(detached: the reading cannot bend the cut-out) and where each feature lies, pooled over the whole
photo and over the cup, out to N numbers in train-reading.py's order (tilt, base and rim points,
profile, wall, handle, its side, the kind). forward() still gives only the masks.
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


TIMM_BACKBONES = {
    "mobileone_s1": "mobileone_s1.apple_in1k",
    "repvit_m0_9": "repvit_m0_9.dist_450e_in1k",
    "repvit_m1_0": "repvit_m1_0.dist_450e_in1k",
    "repvit_m1_1": "repvit_m1_1.dist_450e_in1k",
    "repvit_m1_5": "repvit_m1_5.dist_450e_in1k",
    "efficientnet_lite0": "efficientnet_lite0.ra_in1k",
    "ghostnetv3": "ghostnetv3_100.in1k",
    "starnet_s1": "starnet_s1.in1k",
}


class TimmTaps(nn.Module):
    """A timm backbone's features at strides 2, 4, 8 and 16 (the deepest stage at each)."""

    def __init__(self, name, pretrained):
        super().__init__()
        import timm
        probe = timm.create_model(TIMM_BACKBONES[name], pretrained=False, features_only=True)
        reductions, channels = probe.feature_info.reduction(), probe.feature_info.channels()
        pick = {r: max(i for i, x in enumerate(reductions) if x == r) for r in (2, 4, 8, 16) if r in reductions}
        missing = [r for r in (4, 8, 16) if r not in pick]
        if missing:
            raise ValueError(f"{name}: no features at stride {missing}")
        order = sorted(pick.values())
        self.body = timm.create_model(TIMM_BACKBONES[name], pretrained=pretrained, features_only=True, out_indices=order)
        self.at = {r: order.index(i) for r, i in pick.items()}
        self.stem = None if 2 in pick else nn.Sequential(nn.Conv2d(3, 16, 3, 2, 1, bias=False), nn.BatchNorm2d(16), nn.ReLU(inplace=True))
        self.channels = (channels[pick[2]] if 2 in pick else 16, channels[pick[4]], channels[pick[8]], channels[pick[16]])
        cfg = self.body.pretrained_cfg
        self.mean, self.std = cfg.get("mean", (0.485, 0.456, 0.406)), cfg.get("std", (0.229, 0.224, 0.225))

    def forward(self, x):
        fs = self.body(x)
        f2 = fs[self.at[2]] if self.stem is None else self.stem(x)
        return f2, fs[self.at[4]], fs[self.at[8]], fs[self.at[16]]


class ReadHead(nn.Module):
    """The reading from the encoder's stride-16 features, the cup there, and x, y coordinates."""

    def __init__(self, channels, outputs, width=256):
        super().__init__()
        self.conv = nn.Sequential(nn.Conv2d(channels + 3, width, 3, 2, 1, bias=False), nn.BatchNorm2d(width), nn.Hardswish(),
                                  nn.Conv2d(width, width, 3, 1, 1, bias=False), nn.BatchNorm2d(width), nn.Hardswish())
        self.fc = nn.Sequential(nn.Linear(2 * width, width), nn.Hardswish(), nn.Dropout(0.1), nn.Linear(width, outputs))

    def forward(self, f16, cup):
        n, _, h, w = f16.shape
        ys, xs = torch.meshgrid(torch.linspace(0, 1, h, device=f16.device), torch.linspace(0, 1, w, device=f16.device), indexing="ij")
        z = self.conv(torch.cat([f16, cup, xs.expand(n, 1, h, w).to(f16.dtype), ys.expand(n, 1, h, w).to(f16.dtype)], 1))
        weight = F.interpolate(cup, size=z.shape[-2:], mode="area")
        on_cup = (z * weight).sum((2, 3)) / weight.sum((2, 3)).clamp(min=1e-3)
        return self.fc(torch.cat([z.mean((2, 3)), on_cup], 1))


class CutoutNet(nn.Module):
    def __init__(self, pretrained=True, backbone="mnv3s", parts=1, read=0):
        super().__init__()
        self.taps = None
        if backbone in TIMM_BACKBONES:
            self.taps = TimmTaps(backbone, pretrained)
            (c2, c4, c8, c16), (d16, d8, d4, d2) = self.taps.channels, (96, 64, 48, 32)
            mean, std = self.taps.mean, self.taps.std
        else:
            build, weights, (e2, e4, e8, e16), (c2, c4, c8, c16), (d16, d8, d4, d2) = BACKBONES[backbone]
            features = build(weights=weights if pretrained else None).features
            self.s2, self.s4, self.s8, self.s16 = features[:e2], features[e2:e4], features[e4:e8], features[e8:e16]
            mean, std = (0.485, 0.456, 0.406), (0.229, 0.224, 0.225)
        self.up16 = separable(c16, d16)
        self.up8 = separable(d16 + c8, d8)
        self.up4 = separable(d8 + c4, d4)
        self.up2 = separable(d4 + c2, d2)
        self.head = nn.Conv2d(d2, parts, 1)
        self.read_head = ReadHead(c16, read) if read else None
        self.register_buffer("mean", torch.tensor(list(mean)).view(1, 3, 1, 1))
        self.register_buffer("std", torch.tensor(list(std)).view(1, 3, 1, 1))

    def forward(self, rgb):  # rgb: N×3×H×W in 0..1
        return self.both(rgb)[0]

    def read(self, rgb):
        """The reading alone (a read=N model): N numbers per photo."""
        return self.both(rgb, reading=True)[1]

    def both(self, rgb, reading=False):
        """The masks' logits at the photo's size, and with reading=True the reading too."""
        x = (rgb - self.mean) / self.std
        if self.taps is not None:
            f2, f4, f8, f16 = self.taps(x)
        else:
            f2 = self.s2(x)
            f4 = self.s4(f2)
            f8 = self.s8(f4)
            f16 = self.s16(f8)
        y = self.up16(f16)
        y = self.up8(torch.cat([F.interpolate(y, size=f8.shape[-2:], mode="bilinear", align_corners=False), f8], 1))
        y = self.up4(torch.cat([F.interpolate(y, size=f4.shape[-2:], mode="bilinear", align_corners=False), f4], 1))
        y = self.up2(torch.cat([F.interpolate(y, size=f2.shape[-2:], mode="bilinear", align_corners=False), f2], 1))
        logits = self.head(y)
        out = None
        if reading:
            cup = F.interpolate(torch.sigmoid(logits[:, :1]).detach(), size=f16.shape[-2:], mode="area")
            out = self.read_head(f16, cup)
        return F.interpolate(logits, size=rgb.shape[-2:], mode="bilinear", align_corners=False), out


def load_run(run, map_location="cpu"):
    """A trained run's model (runs/<name>/), with the backbone it was trained with."""
    run = Path(run)
    metrics = run / "metrics.json"
    args = json.loads(metrics.read_text())["args"] if metrics.exists() else {}
    net = CutoutNet(pretrained=False, backbone=args.get("backbone") or "mnv3s", parts=3 if args.get("openings") else 2 if args.get("handles") else 1,
                    read=args.get("read_outputs") or 0)
    net.load_state_dict(torch.load(run / "model.pt", map_location=map_location))
    return net


if __name__ == "__main__":
    import sys
    net = CutoutNet(pretrained=False, backbone=sys.argv[1] if len(sys.argv) > 1 else "mnv3s")
    print(sum(p.numel() for p in net.parameters()) / 1e6, "M parameters")
    print(net(torch.zeros(1, 3, INPUT, INPUT)).shape)
