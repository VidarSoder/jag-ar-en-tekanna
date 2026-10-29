import argparse
import collections
import contextlib
import datetime
import fcntl
import json
import os
import signal
import subprocess
import sys
import time

HOME = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))  # absolute path of time-tracking/
REPO_ROOT = os.path.dirname(HOME)
LOG_PATH = os.path.join(HOME, "records", "time-log.jsonl")
STATE_DIR = os.path.join(HOME, "records", ".state")  # local only (gitignored): open turns, current activity
ACTIVITY_PATH = os.path.join(STATE_DIR, "current-activity")
DEFAULT_ACTIVITY = "unlabelled"
STALE_SECONDS = 6 * 3600


def utc(ts):
    return datetime.datetime.fromtimestamp(ts, datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%fZ")


def parse_utc(s):
    return datetime.datetime.strptime(s, "%Y-%m-%dT%H:%M:%S.%fZ").replace(tzinfo=datetime.timezone.utc).timestamp()


@contextlib.contextmanager
def locked():
    os.makedirs(STATE_DIR, exist_ok=True)
    with open(os.path.join(STATE_DIR, "lock"), "w") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        try:
            yield
        finally:
            fcntl.flock(lock, fcntl.LOCK_UN)


def session_activity_path(session):
    return os.path.join(STATE_DIR, f"activity-{session}")


def current_activity(session=None):
    """The session's own activity if it set one (sessions work in parallel on different parts),
    else the shared one."""
    for path in ([session_activity_path(session)] if session else []) + [ACTIVITY_PATH]:
        try:
            with open(path) as f:
                name = f.read().strip()
        except OSError:
            continue
        if name:
            return name
    return DEFAULT_ACTIVITY


def append(entry):
    os.makedirs(os.path.dirname(LOG_PATH), exist_ok=True)
    line = json.dumps(entry, sort_keys=True, ensure_ascii=False) + "\n"
    with locked(), open(LOG_PATH, "a", encoding="utf-8") as f:
        f.write(line)
        f.flush()
        os.fsync(f.fileno())


def record(kind, activity, started, ended, **details):
    entry = {"kind": kind, "activity": activity, "started_at": utc(started), "ended_at": utc(ended),
             "seconds": round(ended - started, 3), **details}
    append(entry)
    return entry


def entries():
    try:
        with open(LOG_PATH, encoding="utf-8") as f:
            return [json.loads(l) for l in f if l.strip()]
    except OSError:
        return []


def cmd_activity(args):
    """Inside a Claude Code session (CLAUDE_CODE_SESSION_ID), the activity is that session's own."""
    session = os.environ.get("CLAUDE_CODE_SESSION_ID")
    if args.name:
        os.makedirs(STATE_DIR, exist_ok=True)
        with open(session_activity_path(session) if session else ACTIVITY_PATH, "w") as f:
            f.write(" ".join(args.name) + "\n")
    print(current_activity(session))


def cmd_run(args):
    """Run a command and log its wall time, exit code and activity, even if it fails or is interrupted."""
    command = args.command[1:] if args.command[:1] == ["--"] else args.command
    if not command:
        sys.exit("timelog run: give a command after --")
    activity = args.activity or current_activity(os.environ.get("CLAUDE_CODE_SESSION_ID"))
    started = time.time()
    proc = subprocess.Popen(command)
    try:
        code = proc.wait()
    except KeyboardInterrupt:
        proc.send_signal(signal.SIGINT)
        code = proc.wait()
    ended = time.time()
    record("run", activity, started, ended, command=command, exit_code=code, note=args.note)
    print(f"timelog: {activity}: {ended - started:.1f} s (exit {code})", file=sys.stderr)
    return code


def cmd_add(args):
    ended = parse_utc(args.ended_at) if args.ended_at else time.time()
    record("manual", args.activity, ended - args.minutes * 60, ended, note=args.note)


def turn_path(session_id):
    return os.path.join(STATE_DIR, f"turn-{session_id or 'unknown'}")


def cmd_hook(args):
    """Claude Code hooks: UserPromptSubmit opens a turn, Stop closes it and logs its wall time."""
    try:
        payload = json.load(sys.stdin)
    except ValueError:
        payload = {}
    session = payload.get("session_id")
    os.makedirs(STATE_DIR, exist_ok=True)
    if args.event == "turn-start":
        # Messages typed while a turn is running must not restart its clock; a start left
        # behind by a turn that never stopped (crash, kill) is discarded after STALE_SECONDS.
        try:
            with open(turn_path(session)) as f:
                if time.time() - float(f.read()) < STALE_SECONDS:
                    return 0
        except (OSError, ValueError):
            pass
        with open(turn_path(session), "w") as f:
            f.write(repr(time.time()))
        return 0
    try:
        with open(turn_path(session)) as f:
            started = float(f.read())
        os.remove(turn_path(session))
    except (OSError, ValueError):
        # A turn we didn't see start (e.g. the hook was installed mid-turn): start at its prompt.
        try:
            turns, last = transcript_turns(payload.get("transcript_path") or "")
        except OSError:
            return 0
        if not last:
            return 0
        started = last[1]
    ended = time.time()
    if not overlaps(session, started, ended):
        record("agent-turn", current_activity(session), started, ended, tool="claude-code", session_id=session)
    return 0


def overlaps(session, start, end):
    """Whether an agent turn of this session already covers part of [start, end]."""
    return any(e["kind"] == "agent-turn" and e.get("session_id") == session
               and parse_utc(e["started_at"]) < end and start < parse_utc(e["ended_at"]) for e in entries())


def is_prompt(r):
    """A transcript record that starts a turn: something the user typed, not a tool result or meta record."""
    if r.get("type") != "user" or r.get("isMeta") or r.get("isSidechain"):
        return False
    content = (r.get("message") or {}).get("content")
    if isinstance(content, str):
        return True
    return isinstance(content, list) and not any(isinstance(c, dict) and c.get("type") == "tool_result" for c in content)


def transcript_turns(path):
    """(prompt uuid, start, end) for each completed turn: a prompt until the last record before the next one."""
    records = []
    with open(path, "rb") as f:
        for raw in f:
            try:
                r = json.loads(raw)
            except ValueError:
                continue
            if isinstance(r, dict) and r.get("timestamp"):
                records.append(r)
    turns, open_turn = [], None
    for r in records:
        ts = datetime.datetime.strptime(r["timestamp"].replace("Z", "+0000"), "%Y-%m-%dT%H:%M:%S.%f%z").timestamp()
        if is_prompt(r):
            if open_turn:
                turns.append(open_turn)
            open_turn = [r.get("uuid"), ts, ts]
        elif open_turn:
            open_turn[2] = ts
    return turns, open_turn


def cmd_backfill(args):
    """Log past Claude Code turns in this repo from their transcripts (each once; the turn still running is left out)."""
    base = "".join(c if c.isalnum() else "-" for c in REPO_ROOT)
    projects = os.path.expanduser("~/.claude/projects")
    seen = {e.get("key") for e in entries()}
    added = 0
    for d in sorted(os.listdir(projects)):
        if d != base and not d.startswith(base + "-"):
            continue
        for name in sorted(os.listdir(os.path.join(projects, d))):
            if not name.endswith(".jsonl"):
                continue
            session = name[:-6]
            turns, last = transcript_turns(os.path.join(projects, d, name))
            if last and session != args.current_session:
                turns.append(last)
            for uuid, start, end in turns:
                key = f"claude-code:{session}:{uuid}"
                if key in seen or end <= start or overlaps(session, start, end):
                    continue
                record("agent-turn", args.activity, start, end, tool="claude-code", session_id=session,
                       source="backfill from transcript", key=key)
                added += 1
    print(f"backfilled {added} turn(s)")


def fmt(seconds):
    m, s = divmod(int(round(seconds)), 60)
    h, m = divmod(m, 60)
    return f"{h}h {m:02d}m {s:02d}s" if h else f"{m}m {s:02d}s"


def cmd_report(args):
    rows = collections.defaultdict(lambda: [0, 0.0])
    for e in entries():
        if args.since and e["started_at"] < args.since:
            continue
        key = {"activity": (e["activity"],), "kind": (e["kind"],), "day": (e["started_at"][:10],),
               "activity-kind": (e["activity"], e["kind"])}[args.by]
        rows[key][0] += 1
        rows[key][1] += e["seconds"]
    if args.format == "json":
        print(json.dumps([{"group": list(k), "entries": n, "seconds": round(s, 3)} for k, (n, s) in sorted(rows.items())], indent=2))
        return
    total = sum(s for _, s in rows.values())
    width = max([len(" / ".join(k)) for k in rows] + [5])
    for key, (n, s) in sorted(rows.items(), key=lambda kv: -kv[1][1]):
        share = 100 * s / total if total else 0
        print(f"{' / '.join(key):<{width}}  {n:>5}  {fmt(s):>12}  {share:5.1f}%")
    print(f"{'TOTAL':<{width}}  {sum(n for n, _ in rows.values()):>5}  {fmt(total):>12}")


def main(argv=None):
    p = argparse.ArgumentParser(prog="timelog", description="Track where the time goes")
    sub = p.add_subparsers(dest="cmd", required=True)

    s = sub.add_parser("activity", help="show, or set, the current activity that labels turns and runs")
    s.add_argument("name", nargs="*")
    s.set_defaults(fn=cmd_activity)

    s = sub.add_parser("run", help="run a command and log how long it took: timelog run --activity X -- cmd ...")
    s.add_argument("--activity")
    s.add_argument("--note")
    s.add_argument("command", nargs=argparse.REMAINDER)
    s.set_defaults(fn=cmd_run)

    s = sub.add_parser("add", help="log time spent outside the tools")
    s.add_argument("--activity", required=True)
    s.add_argument("--minutes", type=float, required=True)
    s.add_argument("--ended-at", help="ISO UTC end time (default: now)")
    s.add_argument("--note")
    s.set_defaults(fn=cmd_add)

    s = sub.add_parser("backfill", help="log past Claude Code turns in this repo from their transcripts")
    s.add_argument("--activity", required=True)
    s.add_argument("--current-session", help="session id whose last (still running) turn to leave out")
    s.set_defaults(fn=cmd_backfill)

    s = sub.add_parser("hook", help=argparse.SUPPRESS)
    s.add_argument("event", choices=["turn-start", "turn-end"])
    s.set_defaults(fn=cmd_hook)

    s = sub.add_parser("report", help="time per activity, kind or day")
    s.add_argument("--by", choices=["activity", "kind", "day", "activity-kind"], default="activity")
    s.add_argument("--since", help="ISO date/time")
    s.add_argument("--format", choices=["table", "json"], default="table")
    s.set_defaults(fn=cmd_report)

    args = p.parse_args(argv)
    return args.fn(args) or 0
