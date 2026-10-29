"""Which part of the project a session's usage belongs to (e.g. "keyboard"), for reports.

The ledger's entries cannot change, so parts are kept beside it: `records/session-parts.jsonl`,
one line per tag, appended only. A session's newest line is the one in force. Every entry that
carries the session's id belongs to the part, its subagents' too, including usage recorded before
the tag was written. Entries made by project code carry their part directly (`source.part`).
Everything else counts as untagged. Tags only group the one shared ledger; they never move or
split it.
"""

import datetime
import fcntl
import json
import os

from . import layout

UNTAGGED = "-"


def tags_path(repo_root):
    return os.path.join(repo_root, layout.SESSION_PARTS_PATH)


def load(repo_root):
    parts = {}
    try:
        with open(tags_path(repo_root), encoding="utf-8") as f:
            for line in f:
                if line.strip():
                    t = json.loads(line)
                    parts[t["session_id"]] = t["part"]
    except OSError:
        pass
    return parts


def tag(repo_root, session_id, part, note=None):
    if not session_id or not part:
        raise ValueError("a tag needs a session id and a part")
    line = {"session_id": session_id, "part": part,
            "tagged_at": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")}
    if note:
        line["note"] = note
    path = tags_path(repo_root)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "a", encoding="utf-8") as f:
        fcntl.flock(f, fcntl.LOCK_EX)
        f.write(json.dumps(line, sort_keys=True, ensure_ascii=False) + "\n")
        f.flush()
        os.fsync(f.fileno())
    return line


def part_of(entry, parts):
    source = entry.get("source") or {}
    return source.get("part") or parts.get(source.get("session_id")) or UNTAGGED
