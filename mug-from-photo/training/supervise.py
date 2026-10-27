"""Keep a long training run going: restart it from its last checkpoint when it crashes or stalls.

Runs the command with its output appended to --log. If the command fails, it is started again
with --resume added (the trainer carries on from runs/<name>/checkpoint.pt). If the log has
not grown for --stall minutes, the run is taken as stuck (on this Mac that has meant swapping
until nothing moves: see docs/handoff.md, cut-out v4), so it is stopped and started again the
same way, with its memory fresh. At most --tries restarts; each is noted in the log with the
reason and the swap in use.

    time-tracking/bin/timelog run --activity "mug-from-photo: training <name>" -- \\
      python3 mug-from-photo/training/supervise.py --log mug-from-photo/training/data/<name>.log -- \\
      mug-from-photo/training/.venv/bin/python mug-from-photo/training/train-cutout.py --name <name> ...
"""

import argparse
import os
import signal
import subprocess
import sys
import time
from datetime import datetime


def swap():
    try:
        return subprocess.run(["sysctl", "-n", "vm.swapusage"], capture_output=True, text=True).stdout.strip()
    except OSError:
        return "unknown"


def note(log, text):
    with open(log, "a") as f:
        f.write(f"[supervise {datetime.now():%Y-%m-%d %H:%M:%S}] {text}\n")


def run_once(command, log, stall):
    """Run until it ends or stalls; returns (exit code, why)."""
    with open(log, "a") as out:
        proc = subprocess.Popen(command, stdout=out, stderr=subprocess.STDOUT, start_new_session=True)
    size, moved = os.path.getsize(log), time.time()
    while proc.poll() is None:
        time.sleep(15)
        now = os.path.getsize(log)
        if now != size:
            size, moved = now, time.time()
        elif time.time() - moved > stall * 60:
            os.killpg(proc.pid, signal.SIGTERM)
            try:
                proc.wait(60)
            except subprocess.TimeoutExpired:
                os.killpg(proc.pid, signal.SIGKILL)
                proc.wait()
            return None, f"no output for {stall} minutes"
    return proc.returncode, f"exit code {proc.returncode}"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--log", required=True)
    ap.add_argument("--stall", type=float, default=20, help="minutes without output before the run counts as stuck")
    ap.add_argument("--tries", type=int, default=3, help="restarts at most")
    ap.add_argument("command", nargs=argparse.REMAINDER)
    args = ap.parse_args()
    command = args.command[1:] if args.command[:1] == ["--"] else args.command
    note(args.log, f"start: {' '.join(command)}")
    for attempt in range(args.tries + 1):
        code, why = run_once(command if attempt == 0 else command + ["--resume"], args.log, args.stall)
        if code == 0:
            note(args.log, "done")
            return 0
        if attempt < args.tries:
            note(args.log, f"{why}; swap {swap()}; restarting from the last checkpoint ({attempt + 1} of {args.tries})")
    note(args.log, f"{why}; giving up after {args.tries} restarts")
    return 1


if __name__ == "__main__":
    sys.exit(main())
