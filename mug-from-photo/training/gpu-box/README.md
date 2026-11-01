# gpu-box

Training the cut-out on an NVIDIA machine (reached over Tailscale with ssh) instead of the Macs.
`train-cutout.py` and `average-steps.py` pick CUDA first, then MPS, then the CPU; nothing else
changes, so a run there is the same run as on the MacBook Pro.

| file | what it does |
|---|---|
| `setup.sh <host>` | checks the GPU, makes `~/seemugg-gpu/venv` with the Pro's torch and timm versions |
| `send.sh <host> [labels] [init run]` | sends exactly what training reads: code, labels and their accepted photos and masks, every synthetic scene, the gold set, the examples' manifest, the starting run. Run it on the MacBook Pro, where the data is whole (the reviewed masks are only there) |
| `windows-guide.md` | for the owner of a Windows machine (or their Claude): ssh via Tailscale only, our keys, WSL2 Ubuntu, what to report back, how to undo it |
| `send-reading.sh <host> <masks dir> [sampling options]` | for the reading model: code, the kinds, the scenes' targets and the photos and masks of the scenes the run samples, the accepted real photos, the not-a-cup photos and the cut-out's masks of them |
| `train.sh <host> --name <name> ...` | starts `train-cutout.py` (or with `TRAINER=train-reading.py` the reading model) under `supervise.py` detached, waits, then fetches `runs/<name>/` and the log |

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

## A Windows machine

Training runs in WSL2 (Ubuntu), which uses the Windows NVIDIA driver; nothing NVIDIA is installed
inside Ubuntu. Tailscale runs inside Ubuntu as its own machine, shared with our account, so both
Macs reach it without leaving their own tailnet. On the Windows machine:

1. NVIDIA driver up to date (an RTX 50 card needs 570 or later).
2. PowerShell as administrator: `wsl --install -d Ubuntu-24.04`, restart, make a Linux user.
3. `C:\Users\<user>\.wslconfig` with `[wsl2]` and `vmIdleTimeout=-1` (WSL otherwise stops when no
   window is open), then `wsl --shutdown` and open Ubuntu again. Windows must not sleep while a
   run goes on.
4. In Ubuntu:

       sudo apt update && sudo apt install -y openssh-server python3-venv rsync
       sudo systemctl enable --now ssh
       curl -fsSL https://tailscale.com/install.sh | sh && sudo tailscale up
       nvidia-smi        # should show the card

5. Add both Macs' public keys to `~/.ssh/authorized_keys` (mode 600, `~/.ssh` 700).
6. In the Tailscale admin console, share the Ubuntu machine with our account.

Then `<host>` above is `<linux user>@<its tailscale name>`. On a 12 GB card pass `--data-on-host`
(the photos stay in main memory, about 0.2 GB on the card besides the model) and `--amp`.
