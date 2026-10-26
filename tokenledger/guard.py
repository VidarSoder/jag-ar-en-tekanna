"""Claude Code PreToolUse guard: blocks agent actions that would bypass or falsify the ledger.

These are hard rules for agents. The same outcomes are also caught after the
fact by `verify` and `verify-history`, which is what holds for humans too.
"""

import os
import re

LEDGER_NAME = "token-ledger.jsonl"
EDIT_TOOLS = {"Edit", "Write", "MultiEdit", "NotebookEdit"}
GIT = r"\bgit\b(?:\s+-[Cc]\s+\S+|\s+--?[\w.-]+(?:=\S+)?)*\s+"

BASH_RULES = [
    (GIT + r"(commit|merge|push|am|revert|cherry-pick)\b.*--no-verify",
     "skipping git hooks (--no-verify) bypasses the ledger sync, verification and commit trailers"),
    (GIT + r"commit\b.*\s-[a-zA-Z]*n[a-zA-Z]*\b",
     "git commit -n skips the ledger hooks; commit without -n"),
    (r"^(?!.*--get).*core\.hookspath",
     "git hooks path is managed by `bin/tokenledger install`; do not change it"),
    (GIT + r"push\b.*(\s--force\b|\s--force-with-lease\b|\s-[a-zA-Z]*f\b|\s\+\S)",
     "force-pushing rewrites history that earlier ledger states are anchored in"),
    (GIT + r"(rebase|cherry-pick|filter-branch|filter-repo|replace)\b|" + GIT + r"pull\b.*--rebase(?!=false)",
     "replaying or rewriting commits produces commits whose ledger trailers no longer match; integrate with `git merge`"),
    (GIT + r"update-index\b.*(--assume-unchanged|--skip-worktree)",
     "hiding changes from git could keep ledger changes out of commits"),
]

LEDGER_WRITE = re.compile(
    r"(?<![0-9])>(?!&)|\btee\b|\bsed\b[^|;]*\s-i|\bperl\b[^|;]*\s-[a-z]*i|\brm\b|\bmv\b|\bcp\b|\btruncate\b|\bdd\b"
    r"|\bpython|\bnode\b|\bgit\s+(checkout|restore|rm|reset|stash|update-index|mv)\b")


def check(payload):
    """Return the reason to block this tool call, or None to allow it."""
    tool = payload.get("tool_name")
    inp = payload.get("tool_input") or {}
    if tool in EDIT_TOOLS:
        path = inp.get("file_path") or inp.get("notebook_path") or ""
        if os.path.basename(path) == LEDGER_NAME:
            return "the token ledger is append-only and written only by bin/tokenledger"
    if tool == "Bash":
        cmd = inp.get("command") or ""
        for pattern, reason in BASH_RULES:
            if re.search(pattern, cmd, re.IGNORECASE | re.MULTILINE):
                return reason
        if LEDGER_NAME in cmd and LEDGER_WRITE.search(cmd):
            return ("this command could modify the token ledger; it is written only by bin/tokenledger "
                    "(read it with `bin/tokenledger report --format json` or a plain cat/jq without redirects)")
    return None
