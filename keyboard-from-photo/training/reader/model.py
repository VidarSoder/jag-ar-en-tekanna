"""The reader: one small network that looks at a photo and says which keyboard it is, in the terms
of a keyboard/1 description (reader/vocab.py), and where it lies in the photo.

The encoder is torchvision's MobileNetV3 (BSD-3, ImageNet weights; Large up to r4), or a timm
backbone: RepViT-M0.9 (Apache-2.0), which won the mug part's equal-terms trial of seven phone
backbones by 2-7 points of mask IoU (mug-from-photo/training/backbone-trial.md), or the wider
RepViT-M1.1 (the owner's pick for the names, 2026-10-31: 81 % on ImageNet against 79 %, at 1.3x the
time and 16.9 MB in float16 against 10.5 at 512 px); TimmTaps below follows that part's model.py. Two kinds of output:

- per pixel, from a decoder that adds the encoder's stride 8, 4 and 2 features back in (as the mug
  cut-out does): the keyboard's mask and four heat maps, one per corner of the case's top
  (back-left, back-right, front-right, front-left); each corner is the heat map's soft-argmax;
- for the whole photo, from the encoder's last stage, pooled: one head per vocab list (the layout,
  the legends' language, standard, size, cap profile, build, keys framed or floating, split) and the
  colours (case, alpha cap and legend, modifier cap, accent cap; sRGB 0-1). With heads "keyboard"
  the pool is the whole photo's mean and the mean over the keyboard (weighted by the model's own
  mask), as the mug part's reading head does on the cup: a desk round the board weighs less;
- with keys (a timm backbone; the one model that knows it all, the owner's aim, 2026-11-02): every key's cap
  top, from a small feature pyramid over the encoder's strides 4-32 (KeyHead, the key finder's head,
  keys/finder.py): per cell at stride 4 a key centre's heat, its four corners, the cap's and legend's true
  colours and its sticker. Further per-key heads (a key's legends, as k3 reads them) join KeyHead's dict.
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


TIMM_BACKBONES = {"repvit_m0_9": "repvit_m0_9.dist_450e_in1k", "repvit_m1_1": "repvit_m1_1.dist_450e_in1k",
                  "mnv4m": "mobilenetv4_conv_medium.e250_r384_in12k_ft_in1k",   # ImageNet-12k; only convolutions and ReLU
                  "convnext_small": "convnext_small.fb_in22k_ft_in1k",   # the ConvNeXts: teachers, never shipped (too big for a page)
                  "convnext_base": "convnext_base.fb_in22k_ft_in1k", "convnext_large": "convnext_large.fb_in22k_ft_in1k",
                  "convnext_base_dinov3": "convnext_base.dinov3_lvd1689m",     # DINOv3 7B distilled (1.7 billion photos)
                  "convnext_large_dinov3": "convnext_large.dinov3_lvd1689m"}


class TimmTaps(nn.Module):
    """A timm backbone's features at strides 2, 4, 8, 16 and 32 (the deepest stage at each); a small
    stem stands in for stride 2 when the backbone starts at 4 (RepViT)."""

    def __init__(self, name, pretrained):
        super().__init__()
        import timm
        probe = timm.create_model(TIMM_BACKBONES[name], pretrained=False, features_only=True)
        reductions, channels = probe.feature_info.reduction(), probe.feature_info.channels()
        pick = {r: max(i for i, x in enumerate(reductions) if x == r) for r in (2, 4, 8, 16, 32) if r in reductions}
        order = sorted(pick.values())
        self.body = timm.create_model(TIMM_BACKBONES[name], pretrained=pretrained, features_only=True, out_indices=order)
        self.at = {r: order.index(i) for r, i in pick.items()}
        self.stem = None if 2 in pick else nn.Sequential(nn.Conv2d(3, 16, 3, 2, 1, bias=False), nn.BatchNorm2d(16), nn.ReLU(inplace=True))
        self.channels = (channels[pick[2]] if 2 in pick else 16, *(channels[pick[r]] for r in (4, 8, 16, 32)))
        cfg = self.body.pretrained_cfg
        self.mean, self.std = cfg.get("mean", (0.485, 0.456, 0.406)), cfg.get("std", (0.229, 0.224, 0.225))

    def forward(self, x):
        fs = self.body(x)
        f2 = fs[self.at[2]] if self.stem is None else self.stem(x)
        return (f2, *(fs[self.at[r]] for r in (4, 8, 16, 32)))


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


class KeyHead(nn.Module):
    """The key finder's pyramid and heads (keys/finder.py's FinderNet without its backbone, the same names, so a
    finder run's weights fit): from features at strides 4, 8, 16 and 32, at stride 4 heat (1), quad (8),
    colour (6) and sticker (8), and what each found thing is, anatomy (28: finder.py's KINDS, STATES and ROLES) and
    its place in the layout, grid (4: x, y, w, h in u). A head added later starts fresh on an older run (fit_vocab)."""

    OUTPUTS = {"heat": 1, "quad": 8, "colour": 6, "sticker": 8, "anatomy": 28, "grid": 4}

    def __init__(self, channels, width=128):
        super().__init__()
        self.lateral = nn.ModuleList(nn.Conv2d(c, width, 1) for c in channels)
        self.smooth = nn.Sequential(nn.Conv2d(width, width, 3, padding=1), nn.GroupNorm(16, width), nn.ReLU(inplace=True),
                                    nn.Conv2d(width, width, 3, padding=1), nn.GroupNorm(16, width), nn.ReLU(inplace=True))
        for name, out in self.OUTPUTS.items():
            self.add_module(name, nn.Sequential(nn.Conv2d(width, width, 3, padding=1), nn.ReLU(inplace=True), nn.Conv2d(width, out, 1)))
        nn.init.constant_(self.heat[-1].bias, -4.6)           # most cells are not a key's centre (CenterNet's prior)
        with torch.no_grad():
            self.sticker[-1].bias[0] = -3.0                   # most caps carry no sticker

    def forward(self, f4, f8, f16, f32):
        f4, f8, f16, f32 = (l(f) for l, f in zip(self.lateral, (f4, f8, f16, f32)))
        up = lambda a, b: b + F.interpolate(a, size=b.shape[-2:], mode="bilinear", align_corners=False)   # noqa: E731
        y = self.smooth(up(up(up(f32, f16), f8), f4))
        return {name: getattr(self, name)(y) for name in self.OUTPUTS}


class ReaderNet(nn.Module):
    def __init__(self, pretrained=True, backbone="mnv3l", input=INPUT, heads="mean", keys=False):
        super().__init__()
        self.input, self.heads = input, heads
        self.taps = None
        mean, std = (0.485, 0.456, 0.406), (0.229, 0.224, 0.225)
        if backbone in TIMM_BACKBONES:
            self.taps = TimmTaps(backbone, pretrained)
            (c2, c4, c8, c16, c32), (d16, d8, d4, d2) = self.taps.channels, (96, 64, 48, 32)
            mean, std = self.taps.mean, self.taps.std
        else:
            build, weights, (e2, e4, e8, e16), (c2, c4, c8, c16), c32, (d16, d8, d4, d2) = BACKBONES[backbone]
            features = build(weights=weights if pretrained else None).features
            self.s2, self.s4, self.s8, self.s16, self.s32 = features[:e2], features[e2:e4], features[e4:e8], features[e8:e16], features[e16:]
        self.up16 = separable(c16, d16)
        self.up8 = separable(d16 + c8, d8)
        self.up4 = separable(d8 + c4, d4)
        self.up2 = separable(d4 + c2, d2)
        self.pixels = nn.Conv2d(d2, 1 + CORNERS, 1)              # the mask, then the corners' heat maps
        self.trunk = nn.Sequential(nn.Linear(c32 * (2 if heads == "keyboard" else 1), 512), nn.Hardswish(), nn.Dropout(0.2))
        self.names = nn.ModuleDict({k: nn.Linear(512, len(v)) for k, v in VOCAB.items()})
        self.colours = nn.Linear(512, 3 * len(COLOURS))
        if keys:
            assert self.taps is not None, "the key head needs a timm backbone"
            self.keys = KeyHead((c4, c8, c16, c32))
        else:
            self.keys = None
        self.register_buffer("mean", torch.tensor(mean).view(1, 3, 1, 1))
        self.register_buffer("std", torch.tensor(std).view(1, 3, 1, 1))

    def forward(self, rgb):  # rgb: N x 3 x H x W in 0..1
        x = (rgb - self.mean) / self.std
        if self.taps is not None:
            f2, f4, f8, f16, f32 = self.taps(x)
        else:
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
        pooled = f32.mean((2, 3))
        if self.heads == "keyboard":                         # and over the keyboard, by the model's own mask
            weight = F.interpolate(torch.sigmoid(pix[:, :1]).detach(), size=f32.shape[-2:], mode="area")
            pooled = torch.cat([pooled, (f32 * weight).sum((2, 3)) / weight.sum((2, 3)).clamp(min=1e-3)], 1)
        g = self.trunk(pooled)
        return {"mask": F.interpolate(pix[:, :1], size=rgb.shape[-2:], mode="bilinear", align_corners=False),
                "corners": soft_argmax(pix[:, 1:]),
                "names": {k: head(g) for k, head in self.names.items()},
                "colours": torch.sigmoid(self.colours(g)).view(-1, len(COLOURS), 3),
                **({"keys": self.keys(f4, f8, f16, f32)} if self.keys is not None else {})}

    def checkpointing(self):
        """Recompute the backbone's activations in the backward pass (less memory; timm backbones)."""
        self.taps.body.set_grad_checkpointing(True)


def fit_vocab(net, state):
    """A trained state on today's vocab, which may be longer (vocab.py only ever appends): each
    head's known rows are kept, a name it never learned gets weight 0 and bias -10 (never picked
    until trained), and a head it never had starts fresh, as does the key head (or one of its heads) on a run
    trained without it. Returns the heads that were padded or new."""
    own = net.state_dict()
    grown = set()
    for key, value in own.items():
        if key.startswith("keys.") and key not in state:
            state[key] = value
            grown.add(".".join(key.split(".")[:2]))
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


class LayerNormBf16(nn.LayerNorm):
    """A LayerNorm that runs in bfloat16 under autocast, which otherwise runs layer_norm in float32: the input and the
    weights are cast to bf16 and autocast is off inside. Its output is bf16, as the Linear after it takes anyway.
    Outside autocast it is nn.LayerNorm. The same weights (weight, bias) as nn.LayerNorm, so runs load either way."""

    def forward(self, x):
        if not torch.is_autocast_enabled(x.device.type):    # outside autocast (scoring in float32): a plain LayerNorm
            return super().forward(x)
        with torch.autocast(device_type=x.device.type, enabled=False):
            return F.layer_norm(x.to(torch.bfloat16), self.normalized_shape, self.weight.to(torch.bfloat16),
                                self.bias.to(torch.bfloat16), self.eps)


def bf16_layernorms(net):
    """Each timm ConvNeXt block's LayerNorm (over the channels, after its permute) swapped for LayerNormBf16, weights
    kept: the blocks 8 % faster on the Mac Studio in bf16 autocast, the outputs the same (docs/studio-speed.md,
    training/speed/block-bench.py --ln-error). The stem's and downsamples' LayerNorm2d stay as they are. Call before
    freezing or making the optimizer (the swap makes new parameters). Returns how many were swapped."""
    from timm.layers import LayerNorm2d
    from timm.models.convnext import ConvNeXtBlock
    swapped = 0
    for m in net.modules():
        if isinstance(m, ConvNeXtBlock) and not m.use_conv_mlp and isinstance(m.norm, nn.LayerNorm) and not isinstance(m.norm, LayerNorm2d):
            old = m.norm
            new = LayerNormBf16(old.normalized_shape, eps=old.eps, elementwise_affine=True).to(old.weight.device, old.weight.dtype)
            new.load_state_dict(old.state_dict())
            new.weight.requires_grad_(old.weight.requires_grad)
            new.bias.requires_grad_(old.bias.requires_grad)
            m.norm = new
            swapped += 1
    return swapped


def load_run(run, map_location="cpu"):
    """A trained run's reader (runs/<name>/), with the backbone it was trained with, on today's vocab."""
    run = Path(run)
    args = json.loads((run / "metrics.json").read_text())["args"]
    net = ReaderNet(pretrained=False, backbone=args.get("backbone", "mnv3l"), input=args.get("input", INPUT), heads=args.get("heads", "mean"),
                    keys=bool(args.get("keys")))
    state, _ = fit_vocab(net, torch.load(run / "model.pt", map_location=map_location))
    net.load_state_dict(state)
    return net.eval()


if __name__ == "__main__":
    import sys
    net = ReaderNet(pretrained=False, backbone=sys.argv[1] if len(sys.argv) > 1 else "mnv3l", heads=sys.argv[2] if len(sys.argv) > 2 else "mean")
    print(round(sum(p.numel() for p in net.parameters()) / 1e6, 2), "M parameters")
    out = net(torch.zeros(2, 3, INPUT, INPUT))
    print(out["mask"].shape, out["corners"].shape, {k: v.shape[-1] for k, v in out["names"].items()}, out["colours"].shape)
