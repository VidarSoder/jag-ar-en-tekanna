"""Hard rules every commit must satisfy once the policy file is in the tree.

From the first commit that contains the policy file (token-accounting/policy.json,
or audit/policy.json before the move into token-accounting/), every descendant
commit must:

  C1  keep the policy file
  C2  contain the full monitoring setup (ledger, git hooks, Claude Code hooks, merge driver)
  C3  contain a ledger that passes `verify`
  C4  contain a ledger that only appends to its first parent's ledger, byte for byte,
      and keeps every request recorded on any other parent
  C5  carry commit trailers that state the ledger head, entry count, and the
      cumulative tokens per provider/model, exactly matching the ledger in that commit

`verify_history` checks all of these over the whole git history.
"""

import collections
import os
import subprocess

from .. import layout
from ..ledger import TOKEN_FIELDS, LedgerError, latest_by_key, parse, shard_spec, verify
from ..providers import renormalize

# Merges let through C4's append-only check by name, each with what happened. Each one must still
# hold the ledger of its second parent byte for byte and keep every request on every parent;
# `tokenledger merge-check` in the commit hooks keeps new ones from happening.
C4_EXCEPTIONS = {
    "8029fa4e58ca78747bc85bc9cbea56e86bc653fd":
        "2026-11-16 merge of the Air into the Pro: the Pro had not changed the ledger since the merge base, "
        "so git took the Air's ledger without calling the merge driver; every request is kept, in the Air's order",
}

# Commits let through C5's trailer check by name (the owner's go, 2026-11-17), each with the ledger head its
# trailers name and what happened. Each one's trailers must still be exactly those of a child's ledger cut at that
# head, where the child's ledger starts with the commit's own byte for byte: the trailers count only requests the
# next commit carries. pre-merge-commit (it stops a merge whose checks change the staged ledger) keeps new ones from
# happening.
C5_EXCEPTIONS = {
    "f0d047cfa971677a62a0c5fc249b0d4f798cbb62": (
        "73635de784debec01218a61be846cad7c27263bdbd2e80062a9bff5dcfe50992",
        "2026-11-16 merge of the Air into the Pro, committed by git merge itself: pre-merge-commit's sync staged 4 new "
        "requests after git had built the merge's tree, so its trailers count them while its ledger lacks them; its "
        "child ac06dbc895 carries them"),
}

# Commits let through C5's trailer check by name that carry no Token-* trailers at all because they were made in a
# checkout whose commit-msg hook did not run (the owner's go, 2026-11-25), each with what happened. Each one must
# still have no Token-* trailers, one parent, and that parent's ledger byte for byte: it recorded no usage, so there
# was nothing for trailers to count, and its children's trailers count everything since.
C5_UNTRAILERED = {
    "836ba55bff8bd60fa4b34def8dc2bd4ff4a738a0":
        "2026-11-25 time-log commit made by Claude in the Mac Studio's checkout (three time-log lines from its runs, "
        "to let a push through), where the commit-msg hook did not run; merged into the Air (7c97dfa7) and the Pro "
        "before verify-history caught it. Commits are no longer made in that checkout",
}

TRAILER_PREFIXES = ("Token-Ledger-", "Token-Usage:")
CLAUDE_HOOKS = ['"Stop"', '"SubagentStop"', '"SessionEnd"', '"SessionStart"', '"PreToolUse"',
                'tokenledger\\" hook', 'tokenledger\\" guard', 'tokenledger\\" doctor']
GIT_HOOKS = {".githooks/pre-commit": ["tokenledger sync", "tokenledger verify"],
             ".githooks/commit-msg": ["tokenledger commit-msg"]}

# Every layout the setup has had, newest first. A commit is held to the layout its
# policy file is found in, so commits from before a reorganization stay valid.
# `setup` maps file -> snippets it must contain for the setup to count as in place (C2).
LAYOUTS = [
    {
        "ledger": layout.LEDGER_PATH,
        "policy": layout.POLICY_PATH,
        "setup": {layout.LEDGER_PATH: [], layout.CLI_PATH: ["tokenledger.cli"],
                  ".gitattributes": [f"{layout.LEDGER_PATH} merge=tokenledger"],
                  ".claude/settings.json": CLAUDE_HOOKS, **GIT_HOOKS},
    },
    {   # before everything moved into token-accounting/
        "ledger": "audit/token-ledger.jsonl",
        "policy": "audit/policy.json",
        "setup": {"audit/token-ledger.jsonl": [], "bin/tokenledger": ["tokenledger.cli"],
                  ".gitattributes": ["audit/token-ledger.jsonl merge=tokenledger"],
                  ".claude/settings.json": CLAUDE_HOOKS, **GIT_HOOKS},
    },
]


def git(repo, *args, check=True, input=None):
    p = subprocess.run(["git", "-C", repo, *args], capture_output=True, input=input)
    if check and p.returncode != 0:
        raise LedgerError(f"git {' '.join(args)} failed: {p.stderr.decode(errors='replace').strip()}")
    return p.stdout if p.returncode == 0 else None


def find_layout(repo, rev):
    """The layout whose policy file is in `rev` ("" means the index), or None if no policy is in force."""
    for lay in LAYOUTS:
        if git(repo, "cat-file", "-e", f"{rev}:{lay['policy']}", check=False) is not None:
            return lay
    return None


def find_ledger(repo, rev, sealed_only=False):
    """The ledger's concatenated bytes in `rev` ("" means the index), across any sealed shards + active file
    (`sealed_only`: the sealed shards alone)."""
    for lay in LAYOUTS:
        ledger_rel = lay["ledger"]
        directory, _, _, pattern = shard_spec(ledger_rel)
        active_name = os.path.basename(ledger_rel)
        if rev == "":
            listing = git(repo, "ls-files", "-s", "--", directory, check=False)
            if not listing:
                continue
            entries = []
            for line in listing.decode().splitlines():
                meta, path = line.split("\t", 1)
                parts = meta.split()
                if len(parts) >= 3 and parts[2] == "0" and os.path.dirname(path) == directory:
                    entries.append((os.path.basename(path), parts[1]))
        else:
            listing = git(repo, "ls-tree", rev, "--", f"{directory}/", check=False)
            if not listing:
                continue
            entries = []
            for line in listing.decode().splitlines():
                meta, path = line.split("\t", 1)
                parts = meta.split()
                if len(parts) >= 3 and parts[1] == "blob" and os.path.dirname(path) == directory:
                    entries.append((os.path.basename(path), parts[2]))
        sealed = []
        active_sha = None
        for name, sha in entries:
            if name == active_name:
                active_sha = sha
            else:
                m = pattern.match(name)
                if m:
                    sealed.append((int(m.group(1)), sha))
        if not sealed and active_sha is None:
            continue
        shas = [sha for _, sha in sorted(sealed)] + ([active_sha] if active_sha is not None and not sealed_only else [])
        chunks = [git(repo, "cat-file", "blob", sha) for sha in shas]
        return b"".join(chunks)
    return None


def totals_by_model(entries):
    rows = {}
    for e in latest_by_key(entries).values():
        row = rows.setdefault(f"{e['provider']}/{e['model']}", dict.fromkeys(("requests",) + TOKEN_FIELDS, 0))
        row["requests"] += 1
        for f in TOKEN_FIELDS:
            row[f] += e["tokens"][f]
    return rows


def expected_trailers(entries):
    lines = [f"Token-Ledger-Head: {entries[-1]['hash'] if entries else 'none'}",
             f"Token-Ledger-Entries: {len(entries)}"]
    for model, row in sorted(totals_by_model(entries).items()):
        lines.append(f"Token-Usage: {model} " + " ".join(f"{k}={v}" for k, v in row.items()))
    return lines


def token_trailers(repo, message):
    """The Token-* trailer lines of a commit message."""
    out = git(repo, "interpret-trailers", "--parse", "--no-divider", input=message)
    return [l for l in out.decode().splitlines() if l.startswith(TRAILER_PREFIXES)]


def write_commit_msg(msg_path, repo):
    """commit-msg hook: replace any Token-* trailers with ones matching the staged ledger (C5)."""
    lay = find_layout(repo, "")
    if lay is None:
        return  # policy not in force for this commit
    data = find_ledger(repo, "")
    if data is None:
        raise LedgerError(f"{lay['ledger']} is not staged; the policy requires it in every commit")
    entries = parse(data, lay["ledger"])
    problems = verify(entries, renormalize)
    if problems:
        raise LedgerError("staged ledger fails verification:\n  " + "\n  ".join(problems))
    with open(msg_path, encoding="utf-8") as f:
        kept = [l for l in f.read().splitlines() if not l.startswith(TRAILER_PREFIXES)]
    message = "\n".join(kept).rstrip("\n") + "\n"
    args = ["interpret-trailers", "--if-exists", "add", "--where", "end"]
    for t in expected_trailers(entries):
        args += ["--trailer", t]
    with open(msg_path, "wb") as f:
        f.write(git(repo, *args, input=message.encode()))


def setup_problems(repo, commit, lay):
    problems = []
    for path, snippets in lay["setup"].items():
        blob = git(repo, "show", f"{commit}:{path}", check=False)
        if blob is None:
            problems.append(f"missing {path}")
            continue
        text = blob.decode(errors="replace")
        problems += [f"{path} does not contain {s}" for s in snippets if s not in text]
    return problems


def verify_history(repo, rev="HEAD"):
    """Check C1-C5 for every commit reachable from rev. Returns (problems, commits checked under policy)."""
    graph = git(repo, "rev-list", "--reverse", "--topo-order", "--parents", rev).decode().splitlines()
    ledgers, enforced, problems, checked = {}, {}, [], 0
    # A ledger is kept only until its last child is checked: the ledger is ~100 MB, and one copy per commit (860 on
    # 2026-11-17) no longer fits in memory (the check was killed, exit 137, on a 16 GB Mac).
    children = collections.Counter(p for row in graph for p in row.split()[1:])
    kids = collections.defaultdict(list)                  # for C5_EXCEPTIONS only
    for row in graph:
        for p in row.split()[1:]:
            if p in C5_EXCEPTIONS:
                kids[p].append(row.split()[0])
    checked_parents = []
    for row in graph:
        for p in checked_parents:                 # the previous commit is done: free what no other child reads
            children[p] -= 1
            if not children[p]:
                del ledgers[p]
        commit, *parents = row.split()
        checked_parents = parents
        short = commit[:10]
        data = ledgers[commit] = find_ledger(repo, commit)
        lay = find_layout(repo, commit)
        enforced[commit] = lay is not None
        if any(enforced[p] for p in parents) and not enforced[commit]:
            problems.append(f"{short}: removes the policy file (C1)")
        if data is None:
            if any(ledgers[p] is not None for p in parents):
                problems.append(f"{short}: removes the ledger")
            continue

        try:
            entries = parse(data, f"{short}:ledger")
        except LedgerError as e:
            problems.append(f"{short}: {e} (C3)")
            continue
        problems += [f"{short}: {p} (C3)" for p in verify(entries, renormalize)]
        excepted = commit in C4_EXCEPTIONS and len(parents) == 2 and data == ledgers[parents[1]]
        if parents and ledgers[parents[0]] is not None and not data.startswith(ledgers[parents[0]]) and not excepted:
            problems.append(f"{short}: ledger is not an append-only extension of its parent's (C4)")
        keys = set(latest_by_key(entries))
        for p in (parents if excepted else parents[1:]):
            if ledgers[p] is not None:
                missing = set(latest_by_key(parse(ledgers[p]))) - keys
                if missing:
                    problems.append(f"{short}: drops {len(missing)} request(s) recorded on merged parent {p[:10]} (C4)")

        if not enforced[commit]:
            continue
        checked += 1
        problems += [f"{short}: {p} (C2)" for p in setup_problems(repo, commit, lay)]
        message = git(repo, "show", "-s", "--format=%B", commit)
        found = token_trailers(repo, message)
        untrailered = (commit in C5_UNTRAILERED and not found and len(parents) == 1
                       and ledgers[parents[0]] is not None and data == ledgers[parents[0]])
        if found != expected_trailers(entries) and not untrailered \
                and not c5_excepted(repo, commit, data, found, kids.get(commit, ())):
            problems.append(f"{short}: Token-* trailers missing or do not match the ledger in this commit (C5)")
    return problems, checked


def c5_excepted(repo, commit, data, found, children):
    """A C5_EXCEPTIONS commit whose trailers are exactly a child's ledger cut at the named head, where that child's
    ledger starts with this commit's own."""
    if commit not in C5_EXCEPTIONS:
        return False
    head = C5_EXCEPTIONS[commit][0]
    for child in children:
        later = find_ledger(repo, child)
        if later is None or not later.startswith(data):
            continue
        ext = parse(later)
        n = next((i + 1 for i, e in enumerate(ext) if e["hash"] == head), None)
        if n and found == expected_trailers(ext[:n]):
            return True
    return False
