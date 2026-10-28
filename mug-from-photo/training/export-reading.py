"""Export a trained reading model (train-reading.py) for the browser, like export-js.py does for
the cut-out model: the layers as JSON (batch norm folded in) and the weights as one file at
half precision (float16, half the size; the page widens them to float32 on load), read by
app/src/reading/reading-net.js and reading-gpu.js. The network is MobileNetV3-Small with a fourth
input channel (the cut-out mask), a global average, and two fully connected layers; the
JSON names where each output sits (tilt, base and rim points, profile, handle). Also writes a
reference input and output for the test.

    mug-from-photo/training/.venv/bin/python mug-from-photo/training/export-reading.py <run name> [--out <dir>]

--out writes the model somewhere else (a trial, scored with eval/run-gold.mjs --app --learned
--reading-model <dir>) and leaves the shipped model and the test's reference alone.
"""

import base64
import importlib.util
import json
import sys
from pathlib import Path

import numpy as np
import torch

HERE = Path(__file__).resolve().parent
APP_MODEL = HERE.parent / "app" / "models" / "reading"
REFERENCE = HERE.parent / "tests" / "fixtures" / "reading-reference.json"


def load(name, file):
    spec = importlib.util.spec_from_file_location(name, HERE / file)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


ex = load("export_js", "export-js.py")
tr = load("train_reading", "train-reading.py")


def linear(module, act, w):
    return {"op": "linear", "cin": module.in_features, "cout": module.out_features, "act": act,
            "w": w.add(module.weight.detach().numpy()), "b": w.add(module.bias.detach().numpy())}


def stage_timm(seq, w):
    """MobileNetV4 (timm) as the browser's blocks: each convolution with its batch norm and ReLU
    folded into one layer; a universal inverted residual's optional depthwise and pointwise
    parts in order, with its skip when it has one."""
    def conv(conv, bn):
        act = bn.act if hasattr(bn, "act") else None
        return ex.conv_bn(conv, bn, "relu" if isinstance(act, torch.nn.ReLU) else None, w)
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


def main():
    name = sys.argv[1]
    out = Path(sys.argv[sys.argv.index("--out") + 1]) if "--out" in sys.argv else APP_MODEL
    run = HERE / "runs" / name
    metrics = run / "metrics.json"
    run_args = json.loads(metrics.read_text())["args"] if metrics.exists() else {}
    size, backbone = run_args.get("input", 224), run_args.get("backbone", "mnv3s")
    state = torch.load(run / "model.pt", map_location="cpu")
    tr.N_OUT = state["head.3.weight"].shape[0]
    net = tr.ReadingNet(pretrained=False, backbone=backbone)
    net.load_state_dict(state)
    net.eval()
    w = ex.Writer()
    slices = {k: [s.start, min(s.stop, tr.N_OUT)] for k, s in tr.SLICES.items() if s.start < tr.N_OUT}
    graph = {
        "format": "reading-net/1", "run": name, "input": size, "dtype": "float16",
        "mean": net.mean.view(-1).tolist(), "std": net.std.view(-1).tolist(),
        "features": stage_timm(net.features, w) if backbone == "mnv4s" else ex.stage(net.features, w),
        "head": [linear(net.head[0], "hardswish", w), linear(net.head[3], None, w)],
        "outputs": slices,
    }
    out.mkdir(parents=True, exist_ok=True)
    (out / "model.json").write_text(json.dumps(graph))
    np.concatenate(w.chunks).astype("<f2").tofile(out / "model.bin")
    if out != APP_MODEL:
        print(f"{out / 'model.bin'}: {(out / 'model.bin').stat().st_size / 1e6:.2f} MB, {tr.N_OUT} outputs (a trial: the shipped model is unchanged)")
        return

    g = torch.Generator().manual_seed(1)
    x = torch.rand(1, 4, 96, 96, generator=g)
    with torch.no_grad():
        y = net(x)
    REFERENCE.parent.mkdir(parents=True, exist_ok=True)
    REFERENCE.write_text(json.dumps({
        "run": name, "shape": [4, 96, 96],
        "input": base64.b64encode(x.numpy().astype("<f4").tobytes()).decode(),
        "outputs": base64.b64encode(y.numpy().astype("<f4").tobytes()).decode(),
    }))
    print(f"{APP_MODEL / 'model.bin'}: {(APP_MODEL / 'model.bin').stat().st_size / 1e6:.2f} MB, {tr.N_OUT} outputs, input {size}")


if __name__ == "__main__":
    main()
