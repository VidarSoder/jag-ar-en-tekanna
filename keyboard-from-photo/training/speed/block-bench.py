"""Time the parts of one ConvNeXt-Large block, forward and backward, at the teacher's shapes, in torch (MPS) or MLX:
the 7x7 depthwise convolution, the LayerNorm (on the block's permuted tensor, as timm runs it, and on a
contiguous one), the MLP (two Linear layers and GELU), the whole block, and plain bf16
matrix products. Small batches, so it can run beside a training (a few GB at most; torch's GPU memory is capped).

    venv/bin/python keyboard-from-photo/training/speed/block-bench.py torch [--batch 4] [--input 512] [--out f.jsonl]
    PYTORCH_MPS_PREFER_METAL=1 venv/bin/python ... torch   # torch's own Metal matmul kernels instead of MPSGraph's
    venv-mlx/bin/python keyboard-from-photo/training/speed/block-bench.py mlx [--compile]

One JSON line per case: framework, case, stage, shape, ms (median of the repeats), TFLOP/s (from the fastest repeat) by the case's
multiply-add count (training: forward + backward, about 3x the forward), and best: the fastest repeat's ms
(beside another GPU job the fastest repeat is the least disturbed one). torch runs as the trainer does
(fp32 weights under bfloat16 autocast; --bf16-weights: bfloat16 weights, as MLX); MLX has no autocast, so its weights and inputs are bfloat16.
"""

import argparse
import json
import os
import statistics
import sys
import time

# ConvNeXt-Large: channels per stage and the stage's stride from the input
STAGES = [(192, 4), (384, 8), (768, 16), (1536, 32)]


def flops(case, b, c, h, w):
    """A case's forward multiply-adds x 2 (FLOP), times 3 for forward + backward."""
    n = b * h * w
    fwd = {"dwconv": n * c * 49 * 2, "layernorm": n * c * 8, "layernorm-contiguous": n * c * 8, "mlp": n * c * 4 * c * 2 * 2,
           "block": n * c * 49 * 2 + n * c * 4 * c * 2 * 2}[case]
    return 3 * fwd


def median_ms(run, sync, warm, repeats, n):
    for _ in range(warm):
        run()
    sync()
    times = []
    for _ in range(repeats):
        t = time.perf_counter()
        for _ in range(n):
            run()
        sync()
        times.append((time.perf_counter() - t) / n * 1000)
    return statistics.median(times), min(times)


def bf16_layernorm(torch, nn):
    """A LayerNorm that runs in bfloat16 under autocast (which otherwise runs layer_norm in float32): the input and
    the weights are cast to bf16 and autocast is off inside. Its output is bf16, as the Linear after it takes anyway."""
    F = torch.nn.functional

    class LayerNormBf16(nn.LayerNorm):
        def forward(self, x):
            with torch.autocast(device_type=x.device.type, enabled=False):
                return F.layer_norm(x.to(torch.bfloat16), self.normalized_shape, self.weight.to(torch.bfloat16),
                                    self.bias.to(torch.bfloat16), self.eps)
    return LayerNormBf16


def swap_layernorms(module, cls):
    """Every LayerNorm in module replaced by cls with the same shape, eps and weights."""
    import torch.nn as nn
    for name, child in module.named_children():
        if isinstance(child, nn.LayerNorm):
            new = cls(child.normalized_shape, eps=child.eps).to(child.weight.device, child.weight.dtype)
            new.load_state_dict(child.state_dict())
            setattr(module, name, new)
        else:
            swap_layernorms(child, cls)
    return module


def torch_ln_error(a):
    """How far the bf16 LayerNorm moves a block's output and gradients from the trainer's way (autocast, LayerNorm in
    fp32), both measured against the block in plain fp32: the relative error (norm of the difference / norm of the
    fp32 value) of the output, the input's gradient and the weights' gradients, one line per stage."""
    os.environ.setdefault("PYTORCH_MPS_HIGH_WATERMARK_RATIO", "0.05")
    os.environ.setdefault("PYTORCH_MPS_LOW_WATERMARK_RATIO", "0.04")
    import copy
    import torch
    import torch.nn as nn
    from timm.models.convnext import ConvNeXtBlock
    dev = torch.device("mps")
    torch.manual_seed(0)
    for c, stride in STAGES:
        s = a.input // stride
        ref = ConvNeXtBlock(c, ls_init_value=1.0).to(dev)        # layer scale 1: the block's branch counts in the output
        x0 = torch.randn(a.batch, c, s, s, device=dev)
        g0 = torch.randn(a.batch, c, s, s, device=dev)

        def run(block, amp):
            x = x0.clone().requires_grad_(True)
            block.zero_grad(set_to_none=True)
            with torch.autocast(device_type="mps", dtype=torch.bfloat16, enabled=amp):
                out = block(x)
            (out.float() * g0).sum().backward()
            return out.float().detach(), x.grad.detach(), torch.cat([p.grad.flatten() for p in block.parameters()])

        want = run(ref, False)
        row = {"framework": f"torch {torch.__version__}", "case": "ln-error", "stage": c, "shape": [a.batch, c, s, s]}
        for tag, block in (("autocast", copy.deepcopy(ref)), ("ln-bf16", swap_layernorms(copy.deepcopy(ref), bf16_layernorm(torch, nn)))):
            got = run(block, True)
            for what, w, g in zip(("out", "dx", "dw"), want, got):
                row[f"{tag} {what}"] = float((g - w).norm() / w.norm())
        yield row
        torch.mps.empty_cache()


def torch_cases(a):
    if a.ln_error:
        yield from torch_ln_error(a)
        return
    os.environ.setdefault("PYTORCH_MPS_HIGH_WATERMARK_RATIO", "0.05")   # about 12 GB of the Studio's 240: never more
    os.environ.setdefault("PYTORCH_MPS_LOW_WATERMARK_RATIO", "0.04")
    import torch
    import torch.nn as nn
    from timm.models.convnext import ConvNeXtBlock
    dev = torch.device("mps")
    sync = torch.mps.synchronize
    metal = "metal-mm" if os.environ.get("PYTORCH_MPS_PREFER_METAL") else "mpsgraph-mm"
    metal += " bf16-weights" if a.bf16_weights else ""
    metal += " ln-bf16" if a.ln_bf16 else ""
    amp = dict(device_type="mps", dtype=torch.bfloat16, enabled=not a.bf16_weights)
    dt = torch.bfloat16 if a.bf16_weights else torch.float32
    LN = bf16_layernorm(torch, nn) if a.ln_bf16 else nn.LayerNorm
    for c, stride in STAGES:
        s = a.input // stride
        x = torch.randn(a.batch, c, s, s, device=dev, dtype=dt, requires_grad=True)
        dw = nn.Conv2d(c, c, 7, padding=3, groups=c).to(dev, dt)
        ln = LN(c).to(dev, dt)
        mlp = nn.Sequential(nn.Linear(c, 4 * c), nn.GELU(), nn.Linear(4 * c, c)).to(dev, dt)
        block = ConvNeXtBlock(c, ls_init_value=1e-6).to(dev, dt)
        if a.ln_bf16:
            swap_layernorms(block, LN)
        xl = torch.randn(a.batch, s, s, c, device=dev, dtype=dt, requires_grad=True)
        parts = {"dwconv": lambda: dw(x), "layernorm": lambda: ln(x.permute(0, 2, 3, 1)), "layernorm-contiguous": lambda: ln(xl),
                 "mlp": lambda: mlp(xl), "block": lambda: block(x)}
        for case, fwd in parts.items():
            def run(fwd=fwd):
                with torch.autocast(**amp):
                    out = fwd()
                out.float().sum().backward()
            ms = median_ms(run, sync, 3, a.repeats, a.n)
            yield {"framework": f"torch {torch.__version__} {metal}", "case": case, "stage": c, "shape": [a.batch, c, s, s],
                   "ms": round(ms[0], 3), "best": round(ms[1], 3), "tflops": round(flops(case, a.batch, c, s, s) / ms[1] / 1e9, 2)}
        del x, xl, dw, ln, mlp, block
        torch.mps.empty_cache()
    for m, k, n in ((4096, 4096, 4096), (a.batch * (a.input // 4) ** 2, 192, 768), (a.batch * (a.input // 16) ** 2, 768, 3072)):
        p, q = torch.randn(m, k, device=dev, dtype=torch.bfloat16), torch.randn(k, n, device=dev, dtype=torch.bfloat16)
        ms = median_ms(lambda: p @ q, sync, 3, a.repeats, a.n)
        yield {"framework": f"torch {torch.__version__} {metal}", "case": "matmul-bf16", "shape": [m, k, n],
               "ms": round(ms[0], 3), "best": round(ms[1], 3), "tflops": round(2 * m * k * n / ms[1] / 1e9, 2)}
        del p, q
        torch.mps.empty_cache()


def mlx_cases(a):
    import mlx.core as mx
    import mlx.nn as nn
    mx.set_memory_limit(12 * 2 ** 30)
    sync = lambda: mx.synchronize()   # noqa: E731
    bf = mx.bfloat16

    # the same parts as pure functions of (weights, x), so one value_and_grad gives the weights' and the input's
    # gradients (as in a network: the layer below needs the input's) and mx.compile sees no module state
    def dwconv(p, x):
        return mx.conv2d(x, p["dw"], padding=3, groups=x.shape[-1]) + p["dwb"]

    def layernorm(p, x):
        return mx.fast.layer_norm(x, p["lnw"], p["lnb"], 1e-6)

    def mlp(p, x):
        return nn.gelu(x @ p["w1"] + p["b1"]) @ p["w2"] + p["b2"]

    def block(p, x):                         # timm's ConvNeXtBlock (conv_mlp False), layer scale and residual
        return x + p["gamma"] * mlp(p, layernorm(p, dwconv(p, x)))

    tag = f"mlx {mx.__version__}" + (" compiled" if a.compile else "")
    for c, stride in STAGES:
        s = a.input // stride
        x = mx.random.normal((a.batch, s, s, c)).astype(bf)                         # MLX is channels-last
        p = {"dw": mx.random.normal((c, 7, 7, 1)) * 0.02, "dwb": mx.zeros((c,)), "lnw": mx.ones((c,)), "lnb": mx.zeros((c,)),
             "w1": mx.random.normal((c, 4 * c)) * 0.02, "b1": mx.zeros((4 * c,)), "w2": mx.random.normal((4 * c, c)) * 0.02,
             "b2": mx.zeros((c,)), "gamma": mx.full((c,), 1e-6)}
        p = {k: v.astype(bf) for k, v in p.items()}
        mx.eval(x, p)
        for case, fn in (("dwconv", dwconv), ("layernorm", layernorm), ("mlp", mlp), ("block", block)):
            step = mx.value_and_grad(lambda p, x, fn=fn: fn(p, x).astype(mx.float32).sum(), argnums=(0, 1))
            if a.compile:
                step = mx.compile(step)
            ms = median_ms(lambda step=step: mx.eval(step(p, x)), sync, 3, a.repeats, a.n)
            yield {"framework": tag, "case": case, "stage": c, "shape": [a.batch, c, s, s],
                   "ms": round(ms[0], 3), "best": round(ms[1], 3), "tflops": round(flops(case, a.batch, c, s, s) / ms[1] / 1e9, 2)}
        del x, p
        mx.clear_cache()
    for m, k, n in ((4096, 4096, 4096), (a.batch * (a.input // 4) ** 2, 192, 768), (a.batch * (a.input // 16) ** 2, 768, 3072)):
        p, q = mx.random.normal((m, k)).astype(bf), mx.random.normal((k, n)).astype(bf)
        mx.eval(p, q)
        ms = median_ms(lambda: mx.eval(p @ q), sync, 3, a.repeats, a.n)
        yield {"framework": tag, "case": "matmul-bf16", "shape": [m, k, n], "ms": round(ms[0], 3), "best": round(ms[1], 3), "tflops": round(2 * m * k * n / ms[1] / 1e9, 2)}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("framework", choices=("torch", "mlx"))
    ap.add_argument("--batch", type=int, default=4)
    ap.add_argument("--input", type=int, default=512)
    ap.add_argument("--n", type=int, default=5, help="steps per timed repeat")
    ap.add_argument("--repeats", type=int, default=5, help="timed repeats (the median and the fastest are kept)")
    ap.add_argument("--bf16-weights", action="store_true", help="torch: weights and inputs in bfloat16, no autocast (as MLX runs)")
    ap.add_argument("--ln-bf16", action="store_true", help="torch: the LayerNorms in bfloat16 under autocast (fp32 weights)")
    ap.add_argument("--ln-error", action="store_true",
                    help="torch: no timing; the bf16 LayerNorm's error against fp32, beside autocast's own")
    ap.add_argument("--compile", action="store_true", help="MLX: mx.compile the step (fuses the elementwise work)")
    ap.add_argument("--out", help="append the lines to this file too")
    a = ap.parse_args()
    for row in (torch_cases if a.framework == "torch" else mlx_cases)(a):
        row.update(batch=a.batch, input=a.input)
        line = json.dumps(row)
        print(line, flush=True)
        if a.out:
            with open(a.out, "a") as f:
                f.write(line + "\n")


if __name__ == "__main__":
    sys.exit(main())
