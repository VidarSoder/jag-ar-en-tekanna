"""Auditable token usage ledger.

For code in this project that calls a model directly, record every response:

    from tokenledger import record_usage
    resp = client.messages.create(...)
    record_usage("anthropic", resp.model, resp.usage.model_dump(), request_id=resp.id)
"""

import os
import uuid

from . import providers
from .ledger import Ledger, LedgerError

__all__ = ["record_usage", "Ledger", "LedgerError"]


def record_usage(provider, model, usage, request_id=None, normalizer=None, occurred_at=None,
                 tool="app", ledger_path=None, part=None):
    """Append one model response's usage to the ledger and return its normalized tokens.
    `part` tags it with the project part that made the call (e.g. "keyboard"), for reports."""
    from .cli import DEFAULT_LEDGER, REPO_ROOT, load_verified

    rule = normalizer or (provider if provider in providers.RULES else "generic")
    rec = {
        "kind": "usage",
        "key": f"{provider}:{request_id}" if request_id else f"{provider}:app:{uuid.uuid4()}",
        "provider": provider,
        "model": model,
        "occurred_at": occurred_at,
        "request_id": request_id,
        "tokens": providers.normalize(rule, usage),
        "raw_usage": usage,
        "normalizer": rule,
        "source": {"tool": tool, **({"part": part} if part else {})},
    }
    ledger = Ledger(ledger_path or os.path.join(REPO_ROOT, DEFAULT_LEDGER))
    with ledger.locked():
        entries = load_verified(ledger)
        state = ledger.state(entries)
        if rec["key"] in state["latest"]:
            raise LedgerError(f"{rec['key']} is already recorded")
        ledger.append([rec], state)
    return rec["tokens"]
