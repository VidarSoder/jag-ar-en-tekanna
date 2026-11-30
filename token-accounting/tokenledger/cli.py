import argparse
import collections
import csv
import glob
import hashlib
import json
import os
import subprocess
import sys
import uuid

from . import layout, parts, providers
from .enforcement import agent_guard, commit_rules
from .sources import claude_code
from .ledger import Ledger, LedgerError, canonical, latest_by_key, parse, verify
from .providers import renormalize

REPO_ROOT = layout.REPO_ROOT
DEFAULT_LEDGER = layout.LEDGER_PATH
COLUMNS = ("requests", "input", "cache_creation_input", "cache_read_input", "output", "reasoning", "total")


def load_verified(ledger):
    entries = ledger.entries()
    problems = verify(entries, renormalize)
    if problems:
        raise LedgerError("ledger failed verification, refusing to append:\n  " + "\n  ".join(problems))
    return entries


def updates_for(found, latest):
    """Ledger records for usage not yet recorded, or recorded before its final count was known."""
    out = []
    for rec in sorted(found.values(), key=lambda r: (r.get("occurred_at") or "", r["key"])):
        cur = latest.get(rec["key"])
        if cur is None:
            out.append(rec)
        elif rec["tokens"] != cur["tokens"] and rec["tokens"]["output"] > cur["tokens"]["output"]:
            out.append({**rec, "kind": "amend", "amends": cur["seq"]})
    return out


def transcript_paths(repo_root, include):
    paths = claude_code.project_transcripts(repo_root)
    for p in include:
        if os.path.isdir(p):
            paths += glob.glob(os.path.join(glob.escape(p), "**", "*.jsonl"), recursive=True)
        elif os.path.isfile(p):
            paths.append(p)
    return sorted(set(paths))


def sync(ledger, repo_root, include=()):
    with ledger.locked():
        entries = load_verified(ledger)
        state = ledger.state(entries)
        found = claude_code.collect(transcript_paths(repo_root, include))
        new = updates_for(found, state["latest"])
        ledger.append(new, state)
    return new


def cmd_sync(args, ledger):
    new = sync(ledger, args.repo, args.include)
    if not args.quiet:
        amends = sum(1 for r in new if r["kind"] == "amend")
        print(f"recorded {len(new) - amends} new request(s), {amends} amendment(s)")


def cmd_hook(args, ledger):
    """Claude Code hook entry point (Stop, SubagentStop, SessionEnd)."""
    try:
        payload = json.load(sys.stdin)
    except ValueError:
        payload = {}
    include = [p for p in [payload.get("transcript_path")] if p]
    sync(ledger, args.repo, include)


def cmd_record(args, ledger):
    if args.usage_json is not None:
        raw = json.loads(args.usage_json)
        rule = args.normalizer or (args.provider if args.provider in providers.RULES else "generic")
    else:
        raw = {f: getattr(args, f) for f in ("input", "output", "cache_creation_input", "cache_read_input", "reasoning")}
        rule = "generic"
    key = args.key or (f"{args.provider}:{args.request_id}" if args.request_id else f"{args.provider}:manual:{uuid.uuid4()}")
    rec = {
        "kind": "usage",
        "key": key,
        "provider": args.provider,
        "model": args.model,
        "occurred_at": args.occurred_at,
        "request_id": args.request_id,
        "tokens": providers.normalize(rule, raw),
        "raw_usage": raw,
        "normalizer": rule,
        "source": {"tool": args.tool, "note": args.note, **({"part": args.part} if args.part else {})},
    }
    with ledger.locked():
        entries = load_verified(ledger)
        state = ledger.state(entries)
        if key in state["latest"]:
            if not args.amend:
                raise LedgerError(f"{key} is already recorded (pass --amend to supersede it)")
            rec.update(kind="amend", amends=state["latest"][key]["seq"])
        ledger.append([rec], state)
    print(f"recorded {key}: {canonical(rec['tokens'])}")


def check_against_transcripts(entries, repo_root, include):
    """Cross-check the ledger with whatever transcripts are still on disk."""
    problems, unavailable, files = [], 0, {}
    latest = latest_by_key(entries)
    found = claude_code.collect(transcript_paths(repo_root, include))
    for key, rec in found.items():
        cur = latest.get(key)
        if cur is None:
            problems.append(f"{key}: in transcript {rec['evidence']['file']} but not in ledger (run sync)")
        elif cur["tokens"] != rec["tokens"]:
            problems.append(f"{key}: ledger says {cur['tokens']}, transcript says {rec['tokens']}")
    for e in entries:
        ev = e.get("evidence")
        if not ev:
            continue
        path = ev["file"] if os.path.isabs(ev["file"]) else os.path.join(claude_code.PROJECTS_DIR, ev["file"])
        if path not in files:
            try:
                with open(path, "rb") as f:
                    files[path] = f.read().split(b"\n")
            except OSError:
                files[path] = None
        lines = files[path]
        if lines is None:
            unavailable += 1
            continue
        line = lines[ev["line"] - 1] if 0 < ev["line"] <= len(lines) else b""
        if hashlib.sha256(line).hexdigest() != ev["sha256"]:
            problems.append(f"entry {e['seq']}: evidence line {ev['file']}:{ev['line']} no longer matches its hash")
    return problems, unavailable


def cmd_verify(args, ledger):
    entries = ledger.entries()
    problems = verify(entries, renormalize)
    unavailable = 0
    if args.transcripts:
        extra, unavailable = check_against_transcripts(entries, args.repo, args.include)
        problems += extra
    for p in problems:
        print("FAIL", p)
    if not args.quiet or problems:
        head = entries[-1]["hash"] if entries else "(empty)"
        print(f"{len(entries)} entries, head {head}")
        if args.transcripts:
            print(f"{unavailable} entries whose transcript is no longer on disk (not checked against evidence)")
        print("OK" if not problems else f"{len(problems)} problem(s)")
    return 1 if problems else 0


def group_key(entry, by, tags):
    if by == "part":
        return (parts.part_of(entry, tags), entry["provider"], entry["model"])
    if by == "model":
        return (entry["provider"], entry["model"])
    if by == "day":
        return ((entry.get("occurred_at") or entry["recorded_at"])[:10], entry["provider"], entry["model"])
    if by == "session":
        return ((entry.get("source") or {}).get("session_id") or "-", entry["provider"], entry["model"])
    return ((entry.get("source") or {}).get("tool") or "-", entry["provider"], entry["model"])


def cmd_report(args, ledger):
    entries = load_verified(ledger)
    tags = parts.load(args.repo)
    rows = collections.defaultdict(lambda: dict.fromkeys(COLUMNS, 0))
    for e in latest_by_key(entries).values():
        when = e.get("occurred_at") or e["recorded_at"]
        if (args.since and when < args.since) or (args.until and when >= args.until):
            continue
        if args.part and parts.part_of(e, tags) != args.part:
            continue
        row, t = rows[group_key(e, args.by, tags)], e["tokens"]
        row["requests"] += 1
        for f in COLUMNS[1:-1]:
            row[f] += t[f]
        row["total"] += t["input"] + t["cache_creation_input"] + t["cache_read_input"] + t["output"]
    labels = {"model": ["provider", "model"], "day": ["day", "provider", "model"],
              "session": ["session", "provider", "model"], "source": ["tool", "provider", "model"],
              "part": ["part", "provider", "model"]}[args.by]
    table = [dict(zip(labels, k), **v) for k, v in sorted(rows.items())]
    total = dict.fromkeys(labels, ""); total[labels[0]] = "TOTAL"
    for f in COLUMNS:
        total[f] = sum(r[f] for r in table)
    if args.format == "json":
        print(json.dumps({"rows": table, "total": total, "ledger_head": entries[-1]["hash"] if entries else None}, indent=2))
    elif args.format == "csv":
        w = csv.DictWriter(sys.stdout, fieldnames=labels + list(COLUMNS))
        w.writeheader(); w.writerows(table + [total])
    else:
        cols = labels + list(COLUMNS)
        cells = [[str(r[c]) if c in labels else f"{r[c]:,}" for c in cols] for r in table + [total]]
        widths = [max(len(c), *(len(row[i]) for row in cells)) for i, c in enumerate(cols)]
        fmt = lambda row: "  ".join(v.ljust(w) if i < len(labels) else v.rjust(w) for i, (v, w) in enumerate(zip(row, widths)))
        print(fmt(cols)); print(fmt(["-" * w for w in widths]))
        for row in cells[:-1]:
            print(fmt(row))
        print(fmt(["-" * w for w in widths])); print(fmt(cells[-1]))
        print("\ntotal = input + cache_creation_input + cache_read_input + output (reasoning is part of output)")


def cmd_tag(args, ledger):
    session = args.session or os.environ.get("CLAUDE_CODE_SESSION_ID")
    if not session:
        raise ValueError("no session id: pass --session, or run inside a Claude Code session")
    line = parts.tag(args.repo, session, args.part, args.note)
    print(f"session {line['session_id']} counts towards {line['part']}")


def merge_sealed(args):
    """The entries of HEAD's sealed shards, for a merge git runs ([] when both files are whole ledgers)."""
    repo = getattr(args, "repo", None)
    return parse(commit_rules.find_ledger(repo, "HEAD", sealed_only=True) or b"") if repo else []


def load_merge_side(sealed, side, name):
    """One side's whole ledger, verified: its file when that starts at entry 0, else behind the sealed shards."""
    entries = side.entries()
    if sealed and (not entries or entries[0].get("seq") != 0):
        if entries and (entries[0].get("seq"), entries[0].get("prev")) != (len(sealed), sealed[-1]["hash"]):
            raise LedgerError(f"{name} side's ledger does not continue the sealed shards in HEAD, so it cannot be merged")
        entries = sealed + entries
    problems = verify(entries, renormalize)
    if problems:
        raise LedgerError(f"{name} side's ledger failed verification, refusing to merge:\n  " + "\n  ".join(problems))
    return entries


def cmd_merge_driver(args, ledger):
    """git merge driver: keep our chain and re-chain any usage only the other branch recorded.

    git hands over each side's active file alone, so a side whose file starts after entry 0 is read behind the
    sealed shards in HEAD. A side that does not continue them (it sealed other shards) stops the merge.
    """
    ours = Ledger(args.ours, max_shard_bytes=0)  # git's temporary file: the next append to the real ledger rolls it
    theirs = Ledger(args.theirs, max_shard_bytes=0)
    sealed = merge_sealed(args)
    ours_entries = load_merge_side(sealed, ours, "our")
    theirs_entries = load_merge_side(sealed, theirs, "the other")
    if not ours_entries:
        with open(args.ours, "w", encoding="utf-8") as f:
            f.writelines(canonical(e) + "\n" for e in theirs_entries)
        return 0
    state = ours.state(ours_entries)
    new = []
    for e in theirs_entries:
        if e["kind"] == "genesis":
            continue
        cur = state["latest"].get(e["key"])
        if cur is not None and (e["tokens"] == cur["tokens"] or e["tokens"]["output"] <= cur["tokens"]["output"]):
            continue
        rec = {k: v for k, v in e.items() if k not in ("v", "seq", "prev", "hash", "amends")}
        rec["merged_from"] = {"seq": e["seq"], "hash": e["hash"]}
        rec["kind"] = "usage" if cur is None else "amend"
        if cur is not None:
            rec["amends"] = cur["seq"]
        new.append(rec)
        state["latest"][e["key"]] = {**rec, "seq": state["next_seq"] + len(new) - 1}
    ours.append(new, ours.state(ours_entries))
    return 0


def cmd_merge_check(args, ledger):
    """pre-commit / pre-merge-commit: make the ledger HEAD's ledger plus appended lines (C4).

    git calls the merge driver only when both sides changed the ledger since their merge base.
    When only the other side did, git takes its file as it is, in its own order, and the merge
    breaks C4. This rebuilds such a ledger the way the driver would: HEAD's chain, then every
    request only the other side recorded, re-chained.
    """
    head_bytes = commit_rules.find_ledger(args.repo, "HEAD")
    if head_bytes is None or not ledger.shard_paths():
        return 0  # first commit, or the ledger is not tracked in HEAD
    with ledger.locked():
        work = ledger.raw_bytes()
        if work.startswith(head_bytes):
            return 0
        tmp_ours = ledger.path + ".merge-check-ours"
        tmp_theirs = ledger.path + ".merge-check-theirs"
        with open(tmp_ours, "wb") as f:
            f.write(head_bytes)
        with open(tmp_theirs, "wb") as f:
            f.write(work)
        try:
            cmd_merge_driver(argparse.Namespace(ours=tmp_ours, theirs=tmp_theirs), None)
            rebuilt = Ledger(tmp_ours, max_shard_bytes=0)
            missing = set(latest_by_key(Ledger(tmp_theirs, max_shard_bytes=0).entries())) - set(latest_by_key(rebuilt.entries()))
            if missing:
                raise LedgerError(f"merge check would drop {len(missing)} request(s); leaving the ledger as it is")
            ledger.write_bytes(rebuilt.raw_bytes())
        finally:
            for tmp in (tmp_ours, tmp_theirs):
                if os.path.exists(tmp):
                    os.remove(tmp)
    rels = [os.path.relpath(os.path.abspath(p), os.path.abspath(args.repo)) for p in ledger.shard_paths()]
    subprocess.run(["git", "-C", args.repo, "add", *rels], check=True)
    if args.stop:
        # git (2.39) commits the tree it built before pre-merge-commit ran, so the merge stops here
        # and `git commit` finishes it with the rebuilt ledger staged.
        print("tokenledger: the merge took the other side's ledger as it was; it is rebuilt onto HEAD's chain "
              "and staged. Finish the merge with: git commit --no-edit", file=sys.stderr)
        return 1
    if not args.quiet:
        print("tokenledger: ledger rebuilt onto HEAD's chain (the merge had taken the other side's order)",
              file=sys.stderr)
    return 0


GIT_CONFIG = {
    "core.hooksPath": ".githooks",
    "merge.tokenledger.name": "token ledger union with re-chaining",
    "merge.tokenledger.driver": f"python3 {layout.CLI_PATH} merge-driver %O %A %B",
}


def cmd_install(args, ledger):
    for key, value in GIT_CONFIG.items():
        subprocess.run(["git", "-C", args.repo, "config", "--local", key, value], check=True)
    if not args.quiet:
        print("git hooks and merge driver installed")


def cmd_commit_msg(args, ledger):
    commit_rules.write_commit_msg(args.file, args.repo)


def cmd_verify_history(args, ledger):
    problems, checked = commit_rules.verify_history(args.repo, args.rev)
    for p in problems:
        print("FAIL", p)
    print(f"{checked} commit(s) checked under the commit rules")
    print("OK" if not problems else f"{len(problems)} problem(s)")
    return 1 if problems else 0


def doctor_problems(repo):
    problems = []
    for key, value in GIT_CONFIG.items():
        p = subprocess.run(["git", "-C", repo, "config", "--get", key], capture_output=True, text=True)
        if p.stdout.strip() != value:
            problems.append(f"git config {key} is {p.stdout.strip() or 'unset'!r}, expected {value!r}")
    for hook in ("pre-commit", "commit-msg"):
        if not os.access(os.path.join(repo, ".githooks", hook), os.X_OK):
            problems.append(f".githooks/{hook} is missing or not executable")
    if not os.path.exists(os.path.join(repo, layout.POLICY_PATH)):
        problems.append(f"{layout.POLICY_PATH} is missing")
    return problems


def cmd_doctor(args, ledger):
    """Check this clone is set up to record and attest usage; --fix repairs what it can."""
    problems = doctor_problems(args.repo)
    if problems and args.fix:
        args.quiet = True
        cmd_install(args, ledger)
        for hook in ("pre-commit", "commit-msg"):
            path = os.path.join(args.repo, ".githooks", hook)
            if os.path.exists(path):
                os.chmod(path, 0o755)
        fixed = len(problems)
        problems = doctor_problems(args.repo)
        print(f"token ledger: repaired setup ({fixed - len(problems)} issue(s) fixed)")
    try:
        problems += [f"ledger: {p}" for p in verify(ledger.entries(), renormalize)]
    except LedgerError as e:
        problems.append(f"ledger: {e}")
    for p in problems:
        print(f"token ledger: {p}")
    return 1 if problems else 0


def cmd_guard(args, ledger):
    """Claude Code PreToolUse hook: exit 2 blocks the tool call and shows the reason to the agent."""
    try:
        payload = json.load(sys.stdin)
    except ValueError:
        return 0
    reason = agent_guard.check(payload)
    if reason:
        print(f"Blocked by this project's token ledger rules (see CLAUDE.md): {reason}", file=sys.stderr)
        return 2
    return 0


def main(argv=None):
    p = argparse.ArgumentParser(prog="tokenledger", description="Auditable token usage ledger")
    p.add_argument("--repo", default=REPO_ROOT, help="project root (default: this checkout)")
    p.add_argument("--ledger", help=f"ledger file (default: <repo>/{DEFAULT_LEDGER})")
    sub = p.add_subparsers(dest="cmd", required=True)

    s = sub.add_parser("sync", help="record usage from this project's Claude Code transcripts")
    s.add_argument("--include", action="append", default=[], help="extra transcript file or directory")
    s.add_argument("--quiet", action="store_true")
    s.set_defaults(fn=cmd_sync)

    s = sub.add_parser("hook", help="Claude Code hook entry point (reads hook JSON on stdin)")
    s.set_defaults(fn=cmd_hook)

    s = sub.add_parser("record", help="record usage from any other provider or tool")
    s.add_argument("--provider", required=True, help="e.g. anthropic, openai, google, mistral")
    s.add_argument("--model", required=True, help="exact model id as returned by the provider")
    s.add_argument("--usage-json", help="the provider's usage object, verbatim")
    s.add_argument("--normalizer", choices=sorted(providers.RULES), help="rule for --usage-json (default: by provider)")
    for f in ("input", "output", "cache-creation-input", "cache-read-input", "reasoning"):
        s.add_argument(f"--{f}", type=int, default=0)
    s.add_argument("--request-id", help="provider request id; used as the dedupe key")
    s.add_argument("--key", help="explicit dedupe key")
    s.add_argument("--occurred-at", help="ISO 8601 UTC time of the request")
    s.add_argument("--tool", default="manual", help="what made the request")
    s.add_argument("--note")
    s.add_argument("--part", help="the project part that made the request (e.g. keyboard), for reports")
    s.add_argument("--amend", action="store_true", help="supersede an existing entry with the same key")
    s.set_defaults(fn=cmd_record)

    s = sub.add_parser("verify", help="check the hash chain and every entry")
    s.add_argument("--transcripts", action="store_true", help="also cross-check transcripts still on disk")
    s.add_argument("--include", action="append", default=[])
    s.add_argument("--quiet", action="store_true")
    s.set_defaults(fn=cmd_verify)

    s = sub.add_parser("report", help="token totals per model")
    s.add_argument("--by", choices=["model", "day", "session", "source", "part"], default="model")
    s.add_argument("--part", help="only usage tagged with this part (- for untagged)")
    s.add_argument("--since", help="ISO date/time, inclusive")
    s.add_argument("--until", help="ISO date/time, exclusive")
    s.add_argument("--format", choices=["table", "json", "csv"], default="table")
    s.set_defaults(fn=cmd_report)

    s = sub.add_parser("tag", help="count a session's usage (and its subagents') towards a part, e.g. keyboard")
    s.add_argument("part")
    s.add_argument("--session", help="Claude Code session id (default: the session this runs in)")
    s.add_argument("--note")
    s.set_defaults(fn=cmd_tag)

    s = sub.add_parser("merge-driver", help=argparse.SUPPRESS)
    s.add_argument("base"); s.add_argument("ours"); s.add_argument("theirs")
    s.set_defaults(fn=cmd_merge_driver)

    s = sub.add_parser("merge-check", help="rebuild a ledger a merge took in the other side's order (C4)")
    s.add_argument("--quiet", action="store_true")
    s.add_argument("--stop", action="store_true", help="exit 1 after a rebuild (pre-merge-commit)")
    s.set_defaults(fn=cmd_merge_check)

    s = sub.add_parser("install", help="enable the git hooks and ledger merge driver for this clone")
    s.add_argument("--quiet", action="store_true")
    s.set_defaults(fn=cmd_install)

    s = sub.add_parser("verify-history", help="check every commit against the hard rules (docs/rules.md)")
    s.add_argument("--rev", default="HEAD")
    s.set_defaults(fn=cmd_verify_history)

    s = sub.add_parser("doctor", help="check this clone's setup")
    s.add_argument("--fix", action="store_true")
    s.set_defaults(fn=cmd_doctor)

    s = sub.add_parser("commit-msg", help=argparse.SUPPRESS)
    s.add_argument("file")
    s.set_defaults(fn=cmd_commit_msg)

    s = sub.add_parser("guard", help=argparse.SUPPRESS)
    s.set_defaults(fn=cmd_guard)

    args = p.parse_args(argv)
    ledger = Ledger(args.ledger or os.path.join(args.repo, DEFAULT_LEDGER))
    try:
        return args.fn(args, ledger) or 0
    except (LedgerError, ValueError) as e:
        print(f"tokenledger: {e}", file=sys.stderr)
        return 1
