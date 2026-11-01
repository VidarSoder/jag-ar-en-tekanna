"""Which backbone and batch fit this GPU for training at a given input: each candidate trains a few steps
on random pictures (bfloat16, as train-reader.py --amp does) and reports its peak memory and seconds a step;
the first that fits under the limit is printed last as "choice <backbone> <batch>".

    python keyboard-from-photo/training/reader/fit-probe.py [--input 512] [--limit-gb 11] convnext_large:8 convnext_base:16 ...
"""

import argparse
import time

import torch

from model import ReaderNet


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("candidates", nargs="+", help="backbone:batch, biggest first")
    ap.add_argument("--input", type=int, default=512)
    ap.add_argument("--limit-gb", type=float, default=11.0)
    ap.add_argument("--steps", type=int, default=6)
    a = ap.parse_args()
    for candidate in a.candidates:
        backbone, batch = candidate.split(":")
        batch = int(batch)
        torch.cuda.empty_cache()
        torch.cuda.reset_peak_memory_stats()
        try:
            net = ReaderNet(pretrained=False, backbone=backbone, input=a.input, heads="keyboard").cuda().train()
            opt = torch.optim.AdamW(net.parameters(), lr=1e-4)
            x = torch.rand(batch, 3, a.input, a.input, device="cuda")
            for step in range(a.steps):
                if step == 2:
                    torch.cuda.synchronize()
                    started = time.time()
                with torch.autocast("cuda", dtype=torch.bfloat16):
                    out = net(x)
                loss = out["mask"].float().mean() + out["corners"].float().mean() + sum(v.float().mean() for v in out["names"].values())
                opt.zero_grad(set_to_none=True)
                loss.backward()
                opt.step()
            torch.cuda.synchronize()
            seconds = (time.time() - started) / (a.steps - 2)
            peak = torch.cuda.max_memory_allocated() / 2**30
            print(f"{backbone} batch {batch}: {peak:.1f} GB, {seconds:.2f} s a step", flush=True)
            del net, opt, x, out, loss
            if peak <= a.limit_gb:
                print(f"choice {backbone} {batch}", flush=True)
                return
        except torch.cuda.OutOfMemoryError:
            print(f"{backbone} batch {batch}: out of memory", flush=True)
    print("choice none", flush=True)


if __name__ == "__main__":
    main()
