"""Export a trained cut-out model for the browser: the layers as JSON (batch norm folded
into the convolutions) and the weights as one float32 file, read by
app/src/reading/cutout-net.js. Also writes a reference input and output, so a test can
check that the JavaScript gives the same answer as PyTorch.

    mug-from-photo/training/.venv/bin/python mug-from-photo/training/export-js.py <run name> [--out <dir>] [--half]

--out writes the model somewhere else (a trial, scored with eval/run-gold.mjs --app
--cutout-model <dir>) and leaves the shipped model and the test's reference alone; the trial's
own reference goes beside it (<dir>/reference.json).

RepViT (backbones "repvit_m0_9" to "repvit_m1_5", model.py TIMM_BACKBONES) is exported with its training-time
branches folded (timm reparameterize_model): plain convolutions, GELU, a squeeze-excite with a
sigmoid gate, and residual adds; its stem reads the photo itself (encoder.s4From).
"""

import base64
import json
import sys
from pathlib import Path

import numpy as np
import torch
import torch.nn as nn
from torchvision.ops.misc import Conv2dNormActivation, SqueezeExcitation

from model import CutoutNet, load_run

HERE = Path(__file__).resolve().parent
APP_MODEL = HERE.parent / "app" / "models" / "cutout"
HALF = "--half" in sys.argv  # weights as float16: half the download, logits within about 0.05
REFERENCE = HERE.parent / "tests" / "fixtures" / "cutout-reference.json"


class Writer:
    def __init__(self):
        self.chunks, self.offset = [], 0

    def add(self, array):
        a = np.ascontiguousarray(array, dtype=np.float32).ravel()
        self.chunks.append(a)
        start, self.offset = self.offset, self.offset + a.size
        return [start, a.size]


def act_name(module):
    if isinstance(module, nn.Hardswish):
        return "hardswish"
    if isinstance(module, nn.ReLU):
        return "relu"
    return None


def conv_bn(conv, bn, act, w):
    """A convolution with its batch norm folded in."""
    weight = conv.weight.detach().double()
    bias = conv.bias.detach().double() if conv.bias is not None else torch.zeros(conv.out_channels, dtype=torch.float64)
    if bn is not None:
        scale = bn.weight.detach().double() / torch.sqrt(bn.running_var.double() + bn.eps)
        weight = weight * scale.view(-1, 1, 1, 1)
        bias = (bias - bn.running_mean.double()) * scale + bn.bias.detach().double()
    return {"op": "conv", "k": conv.kernel_size[0], "stride": conv.stride[0], "pad": conv.padding[0], "groups": conv.groups,
            "cin": conv.in_channels, "cout": conv.out_channels, "act": act, "w": w.add(weight.numpy()), "b": w.add(bias.numpy())}


def layer(module, w):
    if isinstance(module, Conv2dNormActivation):
        parts = list(module)
        return conv_bn(parts[0], parts[1] if len(parts) > 1 else None, act_name(parts[2]) if len(parts) > 2 else None, w)
    if isinstance(module, SqueezeExcitation):
        return {"op": "se", "c": module.fc1.in_channels, "sq": module.fc1.out_channels,
                "w1": w.add(module.fc1.weight.detach().numpy()), "b1": w.add(module.fc1.bias.detach().numpy()),
                "w2": w.add(module.fc2.weight.detach().numpy()), "b2": w.add(module.fc2.bias.detach().numpy())}
    raise TypeError(type(module))


def stage(seq, w):
    blocks = []
    for blk in seq:
        if hasattr(blk, "block"):
            blocks.append({"residual": bool(blk.use_res_connect), "layers": [layer(m, w) for m in blk.block]})
        else:
            blocks.append({"residual": False, "layers": [layer(blk, w)]})
    return blocks


def stage_timm(seq, w):
    """MobileNetV4 (timm) as the browser's blocks: each convolution with its batch norm and ReLU
    folded into one layer; a universal inverted residual's optional depthwise and pointwise
    parts in order, with its skip when it has one."""
    def conv(conv, bn):
        act = bn.act if hasattr(bn, "act") else None
        return conv_bn(conv, bn, "relu" if isinstance(act, torch.nn.ReLU) else None, w)
    blocks = []
    for blk in seq:
        if isinstance(blk, torch.nn.Sequential):  # the stem: convolution, batch norm with ReLU
            blocks.append({"residual": False, "layers": [conv(blk[0], blk[1])]})
        elif hasattr(blk, "pw_exp"):  # UniversalInvertedResidual
            assert isinstance(blk.layer_scale, torch.nn.Identity) and isinstance(blk.se, torch.nn.Identity)
            parts = [p for p in (blk.dw_start, blk.pw_exp, blk.dw_mid, blk.pw_proj, blk.dw_end) if not isinstance(p, torch.nn.Identity)]
            blocks.append({"residual": bool(blk.has_skip), "layers": [conv(p.conv, p.bn) for p in parts]})
        else:  # ConvBnAct
            blocks.append({"residual": bool(getattr(blk, "has_skip", False)), "layers": [conv(blk.conv, blk.bn1)]})
    return blocks


def repvit_conv(c, w, act=None):
    assert isinstance(c, nn.Conv2d), type(c)
    return conv_bn(c, None, act, w)


def repvit_mlp(m, w):
    """A channel mixer (1x1, GELU, 1x1) with its skip."""
    assert isinstance(m.act, nn.GELU) and m.act.approximate == "none"
    return {"residual": True, "layers": [repvit_conv(m.conv1, w, "gelu"), repvit_conv(m.conv2, w)]}


def repvit_block(b, w):
    """A RepViT block is two of ours: the depthwise token mixer with its squeeze-excite, then the
    channel mixer with its skip."""
    layers = [repvit_conv(b.token_mixer, w)]
    if not isinstance(b.se, nn.Identity):
        se = b.se
        assert not se.add_maxpool and isinstance(se.bn, nn.Identity) and isinstance(se.act, nn.ReLU) and type(se.gate).__name__ == "Sigmoid"  # torch's or timm's
        layers.append({"op": "se", "gate": "sigmoid", "c": se.fc1.in_channels, "sq": se.fc1.out_channels,
                       "w1": w.add(se.fc1.weight.detach().numpy()), "b1": w.add(se.fc1.bias.detach().numpy()),
                       "w2": w.add(se.fc2.weight.detach().numpy()), "b2": w.add(se.fc2.bias.detach().numpy())})
    return [{"residual": False, "layers": layers}, repvit_mlp(b.channel_mixer, w)]


def repvit_stage(st, w):
    """A RepViT stage as the browser's blocks; a downsample is a block, the strided depthwise and
    1x1 convolutions, and its feed-forward with a skip. After reparameterize_model."""
    blocks, d = [], st.downsample
    if not isinstance(d, nn.Identity):
        blocks += repvit_block(d.pre_block, w)
        blocks.append({"residual": False, "layers": [repvit_conv(d.spatial_downsample, w), repvit_conv(d.channel_downsample, w)]})
        blocks.append(repvit_mlp(d.ffn, w))
    for b in st.blocks:
        blocks += repvit_block(b, w)
    return blocks


def repvit_stem(stem, w):
    """RepViT's stem: a strided 3x3 with GELU, then another."""
    assert isinstance(stem.act1, nn.GELU)
    return [{"residual": False, "layers": [repvit_conv(stem.conv1, w, "gelu"), repvit_conv(stem.conv2, w)]}]


def stage_repvit(net, w):
    """RepViT as the browser's blocks, after reparameterize_model: our stride-2 stem on the photo
    (s2), then RepViT's stem and first stage, also on the photo (s4), and its next two stages
    (s8, s16)."""
    body = net.taps.body
    assert net.taps.at == {4: 0, 8: 1, 16: 2}
    stem = net.taps.stem
    return {"s2": [{"residual": False, "layers": [conv_bn(stem[0], stem[1], "relu", w)]}],
            "s4From": "input",
            "s4": repvit_stem(body.stem, w) + repvit_stage(body.stages_0, w),
            "s8": repvit_stage(body.stages_1, w), "s16": repvit_stage(body.stages_2, w)}


def separable(seq, w):
    return [conv_bn(seq[0], seq[1], "relu", w), conv_bn(seq[3], seq[4], "relu", w)]


def main():
    name = sys.argv[1]
    out = Path(sys.argv[sys.argv.index("--out") + 1]) if "--out" in sys.argv else APP_MODEL
    net = load_run(HERE / "runs" / name)
    net.eval()
    w = Writer()
    args = json.loads((HERE / "runs" / name / "metrics.json").read_text())["args"] if (HERE / "runs" / name / "metrics.json").exists() else {}
    if (args.get("backbone") or "").startswith("repvit_"):  # the larger ones are the same blocks, wider and deeper
        from timm.utils.model import reparameterize_model
        net = reparameterize_model(net)
        encoder = stage_repvit(net, w)
    elif args.get("backbone") in (None, "mnv3s", "mnv3l", "mnv4s"):
        enc = stage_timm if args.get("backbone") == "mnv4s" else stage
        encoder = {"s2": enc(net.s2, w), "s4": enc(net.s4, w), "s8": enc(net.s8, w), "s16": enc(net.s16, w)}
    else:
        raise SystemExit(f"{args['backbone']}: the page's runners cannot run this backbone yet")
    graph = {
        "format": "cutout-net/1", "run": name, "input": args.get("input") or 256, "dtype": "float16" if HALF else "float32",
        "mean": net.mean.view(-1).tolist(), "std": net.std.view(-1).tolist(),
        "encoder": encoder,
        "decoder": {"up16": separable(net.up16, w), "up8": separable(net.up8, w), "up4": separable(net.up4, w), "up2": separable(net.up2, w)},
        "head": conv_bn(net.head, None, None, w),
    }
    out.mkdir(parents=True, exist_ok=True)
    (out / "model.json").write_text(json.dumps(graph))
    np.concatenate(w.chunks).astype("<f2" if HALF else "<f4").tofile(out / "model.bin")
    # A reference: a small fixed input and PyTorch's output, for the JavaScript test.
    g = torch.Generator().manual_seed(1)
    x = torch.rand(1, 3, 64, 64, generator=g)
    with torch.no_grad():
        y = net(x)
    reference = REFERENCE if out == APP_MODEL else out / "reference.json"
    reference.parent.mkdir(parents=True, exist_ok=True)
    reference.write_text(json.dumps({
        "run": name, "shape": [3, 64, 64],
        "input": base64.b64encode(x.numpy().astype("<f4").tobytes()).decode(),
        "logits": base64.b64encode(y.numpy().astype("<f4").tobytes()).decode(),
    }))
    trial = "" if out == APP_MODEL else " (a trial: the shipped model is unchanged)"
    print(f"{out / 'model.bin'}: {(out / 'model.bin').stat().st_size / 1e6:.2f} MB{trial}")


if __name__ == "__main__":
    main()
