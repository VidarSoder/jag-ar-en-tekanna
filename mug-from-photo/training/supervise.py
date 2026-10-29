"""Keep a long run going (training, rendering, labelling): restart it when it crashes or stalls.

Runs the command with its output appended to --log. If the command fails, it is started again
with --resume-flag added (by default --resume: the trainer carries on from
runs/<name>/checkpoint.pt; "" restarts the command as it is, for one that skips work already
done). If the log has not grown for --stall minutes, the run is taken as stuck (on this Mac
that has meant swapping until nothing moves: see docs/handoff.md, cut-out v4), so it is
stopped and started again the same way, with its memory fresh. With --progress, growing is not
enough: the regular expression's last match in the log (its first group, if it has one) must
change within --stall minutes, so a run that loops while printing (the same error, the same
step) counts as stuck too. With --min-rate, a number in --progress (a step) must also grow by at
least that much a minute, measured over each --stall window: a run that crawls (swapping on a
shared GPU, the MacBook Pro's v14L at 9 s a step instead of 0.6) gets its memory fresh the
same way, once: if it is still slow after that, the cause is not its own memory (another job
on the GPU) and it is left to run slowly rather than thrown away. At most --tries restarts; each is noted in the log with the reason
and the swap in use, and the last line says "done" or "giving up", for whoever watches it.

    time-tracking/bin/timelog run --activity "mug-from-photo: training <name>" -- \\
      python3 mug-from-photo/training/supervise.py --log mug-from-photo/training/data/<name>.log -- \\
      mug-from-photo/training/.venv/bin/python mug-from-photo/training/train-cutout.py --name <name> ...
"""

import argparse
import os
import re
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


def last_progress(log, start, pattern):
    """The pattern's last match in what the log gained since byte `start` (None if none)."""
    with open(log, "rb") as f:
        f.seek(start)
        found = list(pattern.finditer(f.read().decode("utf-8", "replace")))
    return (found[-1].group(1) if pattern.groups else found[-1].group(0)) if found else None


def stop(proc):
    os.killpg(proc.pid, signal.SIGTERM)
    try:
        proc.wait(60)
    except subprocess.TimeoutExpired:
        os.killpg(proc.pid, signal.SIGKILL)
        proc.wait()


def run_once(command, log, stall, progress=None, min_rate=None):
    """Run until it ends, stalls or crawls; returns (exit code, why)."""
    with open(log, "a") as out:
        proc = subprocess.Popen(command, stdout=out, stderr=subprocess.STDOUT, start_new_session=True)
    size, moved, seen = os.path.getsize(log), time.time(), None
    window = None  # (time, step) where the current speed window began
    while proc.poll() is None:
        time.sleep(15)
        now = os.path.getsize(log)
        if progress is not None:
            # moved only when the progress mark changed (read from where the last look stopped)
            mark = last_progress(log, size, progress) if now != size else None
            if mark is not None and mark != seen:
                seen, moved = mark, time.time()
            size = now
            if min_rate and seen is not None and seen.isdigit():
                if window is None:
                    window = (time.time(), int(seen))
                elif time.time() - window[0] > stall * 60:
                    rate = (int(seen) - window[1]) / ((time.time() - window[0]) / 60)
                    if rate < min_rate:
                        stop(proc)
                        return None, f"too slow: {rate:.1f} a minute, under {min_rate:g}"
                    window = (time.time(), int(seen))
        elif now != size:
            size, moved = now, time.time()
        if time.time() - moved > stall * 60:
            stop(proc)
            return None, f"no {'progress' if progress else 'output'} for {stall} minutes"
    return proc.returncode, f"exit code {proc.returncode}"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--log", required=True)
    ap.add_argument("--stall", type=float, default=20, help="minutes without output before the run counts as stuck")
    ap.add_argument("--tries", type=int, default=3, help="restarts at most")
    ap.add_argument("--resume-flag", default="--resume", help='added to the command on a restart; "" restarts it as it is')
    ap.add_argument("--progress", default=None, help="a regular expression for the run's progress (e.g. 'step +(\\d+)'): "
                    "its last match must change within --stall minutes")
    ap.add_argument("--min-rate", type=float, default=None, help="with --progress: the least its number must grow a minute")
    ap.add_argument("command", nargs=argparse.REMAINDER)
    args = ap.parse_args()
    command = args.command[1:] if args.command[:1] == ["--"] else args.command
    slow_restarts = 0
    note(args.log, f"start: {' '.join(command)}")
    for attempt in range(args.tries + 1):
        again = command + ([args.resume_flag] if args.resume_flag else [])
        code, why = run_once(command if attempt == 0 else again, args.log, args.stall, re.compile(args.progress) if args.progress else None,
                             args.min_rate if slow_restarts == 0 else None)
        slow_restarts += why.startswith("too slow")
        if code == 0:
            note(args.log, "done")
            return 0
        if attempt < args.tries:
            note(args.log, f"{why}; swap {swap()}; restarting from the last checkpoint ({attempt + 1} of {args.tries})")
    note(args.log, f"{why}; giving up after {args.tries} restarts")
    return 1


if __name__ == "__main__":
    sys.exit(main())
