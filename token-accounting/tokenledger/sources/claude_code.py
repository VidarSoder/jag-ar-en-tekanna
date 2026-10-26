"""Extract per-request token usage from Claude Code transcripts.

Claude Code writes one JSONL transcript per session under
~/.claude/projects/<encoded project path>/, and one per subagent under
<session id>/subagents/. Two quirks matter for counting:

- A single API response is written as several `assistant` lines (one per
  content block) sharing one message id. Only the last of them carries the
  final output token count; earlier ones are partial.
- Resumed and forked sessions copy earlier messages into a new transcript, so
  the same message id can appear in several files. It is one API request and
  is counted once.
"""

import glob
import hashlib
import json
import os
import re

from .. import providers

PROJECTS_DIR = os.path.expanduser("~/.claude/projects")
# Records Claude Code makes up locally (e.g. interruption notices) without calling a model.
NON_API_MODELS = {"<synthetic>"}


def encode_project_path(path):
    return re.sub(r"[^A-Za-z0-9]", "-", os.path.abspath(path))


def project_transcripts(repo_root, projects_dir=None):
    """Transcripts of sessions run in this repo or in worktrees inside it."""
    projects_dir = projects_dir or PROJECTS_DIR
    base = encode_project_path(repo_root)
    dirs = [d for d in glob.glob(os.path.join(glob.escape(projects_dir), glob.escape(base) + "*"))
            if os.path.basename(d) == base or os.path.basename(d).startswith(base + "-")]
    files = []
    for d in dirs:
        files += glob.glob(os.path.join(glob.escape(d), "*.jsonl"))
        files += glob.glob(os.path.join(glob.escape(d), "*", "subagents", "*.jsonl"))
    return sorted(files)


def evidence_path(path, projects_dir=None):
    projects_dir = projects_dir or PROJECTS_DIR
    rel = os.path.relpath(path, projects_dir)
    return path if rel.startswith("..") else rel


def read_file(path, projects_dir=None):
    """Final usage per message within one transcript, as ledger records keyed like the ledger."""
    found = {}
    with open(path, "rb") as f:
        for lineno, raw in enumerate(f, 1):
            try:
                r = json.loads(raw)
            except ValueError:
                continue  # a line still being written
            if not isinstance(r, dict) or r.get("type") != "assistant":
                continue
            msg = r.get("message") or {}
            usage, model, msg_id = msg.get("usage"), msg.get("model"), msg.get("id")
            if not usage or not model or not msg_id or model in NON_API_MODELS:
                continue
            key = f"anthropic:{msg_id}"
            found[key] = {
                "kind": "usage",
                "key": key,
                "provider": "anthropic",
                "model": model,
                "occurred_at": r.get("timestamp"),
                "request_id": r.get("requestId"),
                "message_id": msg_id,
                "tokens": providers.anthropic(usage),
                "raw_usage": usage,
                "normalizer": "anthropic",
                "source": {
                    "tool": "claude-code",
                    "version": r.get("version"),
                    "entrypoint": r.get("entrypoint"),
                    "session_id": r.get("sessionId"),
                    "agent_id": r.get("agentId"),
                    "is_sidechain": bool(r.get("isSidechain")),
                },
                "evidence": {
                    "file": evidence_path(path, projects_dir),
                    "line": lineno,
                    "sha256": hashlib.sha256(raw[:-1] if raw.endswith(b"\n") else raw).hexdigest(),
                },
            }
    return found


def collect(paths, projects_dir=None):
    """Final usage per message across files; copies in later files never override a fuller count."""
    best = {}
    for path in paths:
        try:
            records = read_file(path, projects_dir)
        except OSError:
            continue
        for key, rec in records.items():
            if key not in best or rec["tokens"]["output"] > best[key]["tokens"]["output"]:
                best[key] = rec
    return best
