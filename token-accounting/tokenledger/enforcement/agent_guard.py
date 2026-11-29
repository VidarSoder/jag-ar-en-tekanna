"""Claude Code PreToolUse guard: blocks agent actions that would bypass or falsify the ledger.

These are hard rules for agents. The same outcomes are also caught after the
fact by `verify` and `verify-history`, which is what holds for humans too.
"""

import os
import re

from ..layout import CLI_PATH

LEDGER_NAME = "token-ledger.jsonl"
LEDGER_RE = re.compile(r"^token-ledger(?:-\d+)?\.jsonl$")
LEDGER_CMD_RE = re.compile(r"token-ledger(?:-\d+)?\.jsonl")
EDIT_TOOLS = {"Edit", "Write", "MultiEdit", "NotebookEdit"}
GIT = r"\bgit\b(?:\s+-[Cc]\s+\S+|\s+--?[\w.-]+(?:=\S+)?)*\s+"

BASH_RULES = [
    (GIT + r"(commit|merge|push|am|revert|cherry-pick)\b.*--no-verify",
     "skipping git hooks (--no-verify) bypasses the ledger sync, verification and commit trailers"),
    (GIT + r"commit\b.*\s-[a-zA-Z]*n[a-zA-Z]*\b",
     "git commit -n skips the ledger hooks; commit without -n"),
    (r"^(?!.*--get).*core\.hookspath",
     f"git hooks path is managed by `{CLI_PATH} install`; do not change it"),
    (GIT + r"push\b.*(\s--force\b|\s--force-with-lease\b|\s-[a-zA-Z]*f\b|\s\+\S)",
     "force-pushing rewrites history that earlier ledger states are anchored in"),
    (GIT + r"(rebase|cherry-pick|filter-branch|filter-repo|replace)\b|" + GIT + r"pull\b.*--rebase(?!=false)",
     "replaying or rewriting commits produces commits whose ledger trailers no longer match; integrate with `git merge`"),
    (GIT + r"update-index\b.*(--assume-unchanged|--skip-worktree)",
     "hiding changes from git could keep ledger changes out of commits"),
]

# `git mv` is allowed: it keeps the bytes, and verify-history checks the content across paths.
LEDGER_WRITE = re.compile(
    r"(?<![0-9])>(?!&)|\btee\b|\bsed\b[^|;]*\s-i|\bperl\b[^|;]*\s-[a-z]*i|\brm\b|(?<!git )\bmv\b|\bcp\b"
    r"|\btruncate\b|\bdd\b|\bpython|\bnode\b|\bgit\s+(checkout|restore|rm|reset|stash|update-index)\b")

QUOTED = re.compile(r"'[^']*'|\"(?:[^\"\\]|\\.)*\"")
HEREDOC_BODY = re.compile(r"(<<-?\s*(['\"]?)(\w+)\2[^\n]*\n).*?\n[ \t]*\3[ \t]*(?=\n|$)", re.DOTALL)
NESTED_SHELL = re.compile(r"\b(?:ba|z|k|da)?sh\b|\beval\b|\bsource\b|\bxargs\b")


def shell_code(cmd):
    """The command with quoted strings and here-document bodies blanked out, so text such as
    `<noreply@example.com>` in a commit message is not taken for a redirect. When the command
    starts another shell, quoted text may itself be code, so nothing is blanked out."""
    if NESTED_SHELL.search(cmd):
        return cmd
    return QUOTED.sub('""', HEREDOC_BODY.sub(r"\1", cmd))


def check(payload):
    """Return the reason to block this tool call, or None to allow it."""
    tool = payload.get("tool_name")
    inp = payload.get("tool_input") or {}
    if tool in EDIT_TOOLS:
        path = inp.get("file_path") or inp.get("notebook_path") or ""
        if LEDGER_RE.match(os.path.basename(path)):
            return f"the token ledger is append-only and written only by {CLI_PATH}"
    if tool == "Bash":
        cmd = inp.get("command") or ""
        for pattern, reason in BASH_RULES:
            if re.search(pattern, cmd, re.IGNORECASE | re.MULTILINE):
                return reason
        if LEDGER_CMD_RE.search(cmd) and LEDGER_WRITE.search(shell_code(cmd)):
            return (f"this command could modify the token ledger; it is written only by {CLI_PATH} "
                    f"(read it with `{CLI_PATH} report --format json` or a plain cat/jq without redirects; "
                    "for scripted edits of other files that mention the ledger, use the Edit tool)")
    return None
