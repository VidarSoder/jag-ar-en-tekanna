"""The cut-out model: a small encoder-decoder that marks the mug's pixels.

Encoder: torchvision's MobileNetV3-Small (ImageNet weights, BSD-3), cut after its stride-16
stage. Decoder: three upsampling steps that each add the encoder's matching features
(stride 8, 4, 2) through depthwise-separable convolutions, ending at half the input
resolution; the logits are upsampled to full size. About 0.2 M parameters: 0.8 MB as
float32, about 0.2 MB as int8.
"""

import torch
import torch.nn as nn
import torch.nn.functional as F
from torchvision.models import MobileNet_V3_Small_Weights, mobilenet_v3_small

INPUT = 256


def separable(cin, cout):
    return nn.Sequential(
        nn.Conv2d(cin, cin, 3, padding=1, groups=cin, bias=False), nn.BatchNorm2d(cin), nn.ReLU(inplace=True),
        nn.Conv2d(cin, cout, 1, bias=False), nn.BatchNorm2d(cout), nn.ReLU(inplace=True),
    )


class CutoutNet(nn.Module):
    def __init__(self, pretrained=True):
        super().__init__()
        features = mobilenet_v3_small(weights=MobileNet_V3_Small_Weights.IMAGENET1K_V1 if pretrained else None).features
        # MobileNetV3-Small feature stages and their strides: 0 → /2 (16 ch), 1 → /4 (16), 3 → /8 (24), 8 → /16 (48)
        self.s2, self.s4, self.s8, self.s16 = features[:1], features[1:2], features[2:4], features[4:9]
        self.up16 = separable(48, 64)
        self.up8 = separable(64 + 24, 48)
        self.up4 = separable(48 + 16, 32)
        self.up2 = separable(32 + 16, 24)
        self.head = nn.Conv2d(24, 1, 1)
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


if __name__ == "__main__":
    net = CutoutNet(pretrained=False)
    print(sum(p.numel() for p in net.parameters()) / 1e6, "M parameters")
    print(net(torch.zeros(1, 3, INPUT, INPUT)).shape)
