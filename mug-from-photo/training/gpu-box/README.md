# gpu-box

Training the cut-out on an NVIDIA machine (reached over Tailscale with ssh) instead of the Macs.
`train-cutout.py` and `average-steps.py` pick CUDA first, then MPS, then the CPU; nothing else
changes, so a run there is the same run as on the MacBook Pro.

| file | what it does |
|---|---|
| `setup.sh <host>` | checks the GPU, makes `~/seemugg-gpu/venv` with the Pro's torch and timm versions |
| `send.sh <host> [labels] [init run]` | sends exactly what training reads: code, labels and their accepted photos and masks, every synthetic scene, the gold set, the examples' manifest, the starting run. Run it on the MacBook Pro, where the data is whole (the reviewed masks are only there) |
| `train.sh <host> --name <name> ...` | starts `train-cutout.py` under `supervise.py` detached, waits, then fetches `runs/<name>/` and the log |

In order: first on the MacBook Pro (copy `gpu-box/` to `~/seemugg/mug-from-photo/training/` and
run it there; it needs ssh to the host too):

    bash gpu-box/setup.sh <host>
    bash gpu-box/send.sh <host>        # about 3 GB the first time; rsync sends only changes after

then from the repository root on the M3, where the time log is (the run comes back there):

    time-tracking/bin/timelog run --activity "mug-from-photo: training <name> on the GPU box" -- \
      bash mug-from-photo/training/gpu-box/train.sh <host> --name <name> --backbone mnv3l ...
 Leave out
`--contiguous` (only for MPS on macOS 14). Score the run on the M3 like any other
(`export-js.py <name> --out <dir>`, then `eval/run-gold.mjs --app --learned --cutout-model <dir>`).
No model API is called, so the token ledger is not involved.
