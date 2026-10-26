"""Append-only, hash-chained token usage ledger.

Every line of the ledger file is one JSON entry. Each entry carries the hash of
the entry before it (`prev`) and its own hash (`hash`), computed over its
canonical JSON form without the `hash` field. Changing, removing or reordering
any line breaks the chain from that point on, which `verify()` detects.
"""

import contextlib
import datetime
import fcntl
import hashlib
import json
import os

SCHEMA_VERSION = 1
ZERO_HASH = "0" * 64
TOKEN_FIELDS = ("input", "output", "cache_creation_input", "cache_read_input", "reasoning")
KINDS = ("genesis", "usage", "amend")


def utcnow():
    return datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%fZ")


def canonical(obj):
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def entry_hash(entry):
    body = {k: v for k, v in entry.items() if k != "hash"}
    return hashlib.sha256(canonical(body).encode("utf-8")).hexdigest()


class LedgerError(Exception):
    pass


class Ledger:
    def __init__(self, path):
        self.path = path
        self.lock_path = os.path.join(os.path.dirname(path) or ".", ".token-ledger.lock")

    @contextlib.contextmanager
    def locked(self):
        """Exclusive lock so concurrent hooks (main agent, subagents, git) never interleave writes."""
        os.makedirs(os.path.dirname(self.path) or ".", exist_ok=True)
        with open(self.lock_path, "w") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            try:
                yield
            finally:
                fcntl.flock(lock, fcntl.LOCK_UN)

    def entries(self):
        if not os.path.exists(self.path):
            return []
        with open(self.path, "rb") as f:
            return parse(f.read(), self.path)

    def state(self, entries=None):
        """Latest entry per usage key, plus where the chain ends."""
        entries = self.entries() if entries is None else entries
        head = entries[-1] if entries else None
        return {
            "latest": latest_by_key(entries),
            "next_seq": head["seq"] + 1 if head else 0,
            "prev": head["hash"] if head else ZERO_HASH,
        }

    def append(self, records, state=None):
        """Chain and append records (dicts without seq/prev/hash). Caller must hold the lock."""
        state = state or self.state()
        lines = []
        seq, prev = state["next_seq"], state["prev"]
        if seq == 0 and records:
            records = [genesis_record()] + list(records)
        for rec in records:
            entry = {"v": SCHEMA_VERSION, "seq": seq, "prev": prev, "recorded_at": utcnow(), **rec}
            entry["hash"] = entry_hash(entry)
            lines.append(canonical(entry) + "\n")
            seq, prev = seq + 1, entry["hash"]
        if not lines:
            return 0
        with open(self.path, "a", encoding="utf-8") as f:
            f.write("".join(lines))
            f.flush()
            os.fsync(f.fileno())
        return len(lines)


def parse(data, name="ledger"):
    if data and not data.endswith(b"\n"):
        raise LedgerError(f"{name}: last line is incomplete (no trailing newline)")
    out = []
    for n, line in enumerate(data.split(b"\n")[:-1], 1):
        try:
            out.append(json.loads(line))
        except ValueError as e:
            raise LedgerError(f"{name}:{n}: not valid JSON: {e}")
    return out


def latest_by_key(entries):
    """The entry currently in force for each usage key (amendments supersede earlier entries)."""
    return {e["key"]: e for e in entries if e.get("kind") in ("usage", "amend")}


def genesis_record():
    return {
        "kind": "genesis",
        "note": (
            "Token usage ledger. One JSON entry per line, hash-chained with SHA-256 over "
            "canonical JSON (sorted keys, no whitespace, UTF-8) excluding the 'hash' field. "
            "See token-accounting/docs/ledger-format.md for field definitions and verification steps."
        ),
        "token_fields": list(TOKEN_FIELDS),
    }


def verify(entries, renormalize=None):
    """Return a list of problems; empty means the ledger is intact.

    `renormalize(entry)` may return the tokens re-derived from `raw_usage`, to
    check that the normalized numbers agree with what the provider reported.
    """
    problems = []
    prev = ZERO_HASH
    keys_seen = {}
    for i, e in enumerate(entries):
        where = f"entry {i}"
        if e.get("v") != SCHEMA_VERSION:
            problems.append(f"{where}: unknown schema version {e.get('v')!r}")
        if e.get("seq") != i:
            problems.append(f"{where}: seq is {e.get('seq')!r}, expected {i}")
        if e.get("prev") != prev:
            problems.append(f"{where}: prev hash does not match previous entry (chain broken)")
        if e.get("hash") != entry_hash(e):
            problems.append(f"{where}: hash mismatch (entry was modified)")
        prev = e.get("hash")

        kind = e.get("kind")
        if kind not in KINDS:
            problems.append(f"{where}: unknown kind {kind!r}")
            continue
        if (kind == "genesis") != (i == 0):
            problems.append(f"{where}: genesis must be exactly the first entry")
        if kind == "genesis":
            continue

        tokens = e.get("tokens") or {}
        for field in TOKEN_FIELDS:
            v = tokens.get(field)
            if not isinstance(v, int) or isinstance(v, bool) or v < 0:
                problems.append(f"{where}: tokens.{field} must be a non-negative integer, got {v!r}")
        if isinstance(tokens.get("reasoning"), int) and isinstance(tokens.get("output"), int) \
                and tokens["reasoning"] > tokens["output"]:
            problems.append(f"{where}: reasoning tokens exceed output tokens (reasoning is a subset of output)")
        for field in ("key", "provider", "model"):
            if not e.get(field):
                problems.append(f"{where}: missing {field}")

        key = e.get("key")
        if kind == "usage":
            if key in keys_seen:
                problems.append(f"{where}: duplicate usage key {key} (first at entry {keys_seen[key]})")
            keys_seen.setdefault(key, i)
        else:
            target = e.get("amends")
            if not isinstance(target, int) or not 0 < target < i or entries[target].get("key") != key:
                problems.append(f"{where}: amends {target!r}, which is not an earlier entry for {key}")

        if renormalize and e.get("raw_usage") is not None:
            expected = renormalize(e)
            if expected is not None and expected != tokens:
                problems.append(f"{where}: tokens {tokens} disagree with raw_usage (expected {expected})")
    return problems
