"""Export a trained reader for the browser: its layers as JSON (batch norm folded into the
convolutions) and its weights as one float16 file, read by app/src/reading/reader-net.js, as the mug
part's export-js.py does for its cut-out (the same layer format). The vocab lists (vocab.py: the
names each head reads, in their order) and the colours' names go into the JSON, so the model ships
with the names it was trained on (vocab.json, with each layout's form for describe()). Also writes a reference input and PyTorch's outputs for it, so a
test can check the JavaScript gives the same answer, and the reading of some gold photos (what
read-photo.py reads and describes), for checking the page's reading against Python's.

    mug-from-photo/training/.venv/bin/python keyboard-from-photo/training/reader/export-js.py <run> [--float32] [--out <folder>]

Writes app/models/reader/model.json, model.bin, tests/fixtures/reader-reference.json and
tests/fixtures/reader-gold.json.
"""

import base64
import hashlib
import importlib.util
import json
import sys
from pathlib import Path

import numpy as np
import torch
import torch.nn as nn
from PIL import Image
from torchvision.ops.misc import Conv2dNormActivation, SqueezeExcitation

HERE = Path(__file__).resolve().parent
PART = HERE.parents[1]
sys.path.insert(0, str(HERE))
from model import load_run  # noqa: E402
from vocab import COLOURS, DATA, MECHANISM, VOCAB  # noqa: E402

OUT = PART / "app" / "models" / "reader"
REFERENCE = PART / "tests" / "fixtures" / "reader-reference.json"
GOLD = PART / "tests" / "fixtures" / "reader-gold.json"
if "--out" in sys.argv:                          # a preview beside the live model: app/models/<name>/, its checks inside it
    OUT = PART / "app" / "models" / sys.argv[sys.argv.index("--out") + 1]
    REFERENCE, GOLD = OUT / "reference.json", OUT / "gold.json"
# The gold photos read for the check: the site's examples and a few more of different makes.
GOLD_PHOTOS = ["swedish-office-grey", "apple-wireless-keyboard-swedish", "logitech-k835-norwegian", "raspberry-pi-keyboard-norwegian",
               "office-black-100", "cherry-g80-german", "hhkb-pro-2-angled", "keychron-k8-grey-wood"]
HALF = "--float32" not in sys.argv              # float16 weights: half the download


class Writer:
    def __init__(self):
        self.chunks, self.offset = [], 0

    def add(self, array):
        a = np.ascontiguousarray(np.asarray(array, dtype=np.float64), dtype=np.float32).ravel()
        self.chunks.append(a)
        start, self.offset = self.offset, self.offset + a.size
        return [start, a.size]


def act_name(module):
    return ("hardswish" if isinstance(module, nn.Hardswish) else "relu" if isinstance(module, nn.ReLU)
            else "gelu" if isinstance(module, nn.GELU) else None)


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


def timm_se(se, w):
    """timm's squeeze-and-excitation (RepViT): ReLU inside, a sigmoid gate (torchvision's has a hard sigmoid)."""
    return {"op": "se", "gate": "sigmoid", "c": se.fc1.in_channels, "sq": se.fc1.out_channels,
            "w1": w.add(se.fc1.weight.detach().numpy()), "b1": w.add(se.fc1.bias.detach().numpy()),
            "w2": w.add(se.fc2.weight.detach().numpy()), "b2": w.add(se.fc2.bias.detach().numpy())}


def repvit_mlp(m, w):
    return [conv_bn(m.conv1.fuse(), None, "gelu", w), conv_bn(m.conv2.fuse(), None, None, w)]


def repvit_block(b, w):
    """A RepViT block as two of the page's blocks: the token mixer (its three branches fused into one
    depthwise convolution) and squeeze-and-excitation, then the channel mixer with its residual."""
    first = [conv_bn(b.token_mixer.fuse(), None, None, w)]
    if not isinstance(b.se, nn.Identity):
        first.append(timm_se(b.se, w))
    return [{"residual": False, "layers": first}, {"residual": True, "layers": repvit_mlp(b.channel_mixer, w)}]


def repvit_stage(st, w):
    blocks = []
    if not isinstance(st.downsample, nn.Identity):
        d = st.downsample
        blocks += repvit_block(d.pre_block, w)
        blocks.append({"residual": False, "layers": [conv_bn(d.spatial_downsample.fuse(), None, None, w),
                                                     conv_bn(d.channel_downsample.fuse(), None, None, w)]})
        blocks.append({"residual": True, "layers": repvit_mlp(d.ffn, w)})
    for b in st.blocks:
        blocks += repvit_block(b, w)
    return blocks


def repvit_encoder(taps, w):
    """RepViT's features as the page's five stages. The stride-2 stage is the reader's own small stem on
    the photo; the stride-4 one starts from the photo too (RepViT's stem, then its first stage)."""
    body = taps.body
    stem = body.stem
    s4 = [{"residual": False, "layers": [conv_bn(stem.conv1.fuse(), None, "gelu", w), conv_bn(stem.conv2.fuse(), None, None, w)]}]
    stages = [m for name, m in body.named_children() if name.startswith("stages")]
    assert len(stages) == 4, [name for name, _ in body.named_children()]
    s2 = [{"residual": False, "layers": [conv_bn(taps.stem[0], taps.stem[1], act_name(taps.stem[2]), w)]}]
    return {"s2": {"from": "input", "blocks": s2}, "s4": {"from": "input", "blocks": s4 + repvit_stage(stages[0], w)},
            "s8": repvit_stage(stages[1], w), "s16": repvit_stage(stages[2], w), "s32": repvit_stage(stages[3], w)}


def separable(seq, w):
    return [conv_bn(seq[0], seq[1], "relu", w), conv_bn(seq[3], seq[4], "relu", w)]


def linear(module, w):
    return {"cin": module.in_features, "cout": module.out_features, "w": w.add(module.weight.detach().numpy()), "b": w.add(module.bias.detach().numpy())}


def main():
    run = sys.argv[1]
    net = load_run(HERE.parent / "runs" / run)
    w = Writer()
    graph = {
        "format": "reader-net/1", "run": run, "input": net.input, "dtype": "float16" if HALF else "float32",
        "mean": net.mean.view(-1).tolist(), "std": net.std.view(-1).tolist(),
        "heads": net.heads,
        "encoder": repvit_encoder(net.taps, w) if net.taps is not None else {k: stage(getattr(net, k), w) for k in ("s2", "s4", "s8", "s16", "s32")},
        "decoder": {k: separable(getattr(net, k), w) for k in ("up16", "up8", "up4", "up2")},
        "pixels": conv_bn(net.pixels, None, None, w),
        "trunk": linear(net.trunk[0], w),
        "names": {k: linear(head, w) for k, head in net.names.items()},
        "colours": linear(net.colours, w),
        "vocab": VOCAB, "colourNames": COLOURS, "mechanism": MECHANISM, "refForm": DATA["refForm"],
    }
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "model.json").write_text(json.dumps(graph, ensure_ascii=False, separators=(",", ":")))
    np.concatenate(w.chunks).astype("<f2" if HALF else "<f4").tofile(OUT / "model.bin")

    # A reference: a small fixed input and PyTorch's outputs, for the JavaScript test.
    x = torch.rand(1, 3, 96, 96, generator=torch.Generator().manual_seed(1))
    with torch.no_grad():
        y = net(x)
    REFERENCE.parent.mkdir(parents=True, exist_ok=True)
    b64 = lambda t: base64.b64encode(t.numpy().astype("<f4").tobytes()).decode()
    # And Pillow's bilinear resize (read-photo.py's letterbox) of a made-up picture, for the page's own.
    yy, xx = np.mgrid[0:611, 0:997]
    picture = np.stack([(xx * 7 + yy * 13 + c * 50 + (xx * yy) % 31) % 256 for c in range(3)], -1).astype(np.uint8)
    small = np.asarray(Image.fromarray(picture, "RGB").resize((384, 235), Image.BILINEAR))
    REFERENCE.write_text(json.dumps({
        "run": run, "shape": [3, 96, 96], "input": b64(x),
        "names": {k: b64(v[0]) for k, v in y["names"].items()}, "colours": b64(y["colours"][0]), "corners": b64(y["corners"][0]),
        "resize": {"from": [997, 611], "to": [384, 235], "picture": "(x 7 + y 13 + c 50 + (x y) % 31) % 256",
                   "sha256": hashlib.sha256(small.tobytes()).hexdigest()},
    }))
    # Python's reading of some gold photos: names, how sure, colours, corners and the description.
    spec = importlib.util.spec_from_file_location("read_photo", HERE / "read-photo.py")
    read_photo = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(read_photo)
    readings = []
    with read_photo.Builder() as builder:
        for name in GOLD_PHOTOS:
            picked, sure, colours, corners = read_photo.read(net, Image.open(PART / "eval" / "gold" / "photos" / f"{name}.jpg").convert("RGB"))
            readings.append({"photo": f"eval/gold/photos/{name}.jpg", "picked": picked, "sure": sure, "colours": colours, "corners": corners,
                             "description": read_photo.describe(builder, picked, colours, run)})
    GOLD.write_text(json.dumps({"run": run, "readings": readings}, indent=1, ensure_ascii=False) + "\n")
    print(f"{OUT / 'model.bin'}: {(OUT / 'model.bin').stat().st_size / 1e6:.2f} MB, {sum(len(v) for v in VOCAB.values())} names")


if __name__ == "__main__":
    main()
