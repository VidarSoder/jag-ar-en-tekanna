"""Map each provider's usage object onto the ledger's common token fields.

Common fields (all non-negative integers):
  input                 uncached input tokens billed at the normal input rate
  output                output tokens, including any reasoning/thinking tokens
  cache_creation_input  input tokens written to a prompt cache
  cache_read_input      input tokens served from a prompt cache
  reasoning             reasoning/thinking tokens; a subset of `output`, never added on top

The provider's original usage object is always stored verbatim next to these
numbers (`raw_usage`), so a reviewer can re-derive them with a different rule.
"""


def _int(v):
    return v if isinstance(v, int) and not isinstance(v, bool) and v >= 0 else 0


def anthropic(usage):
    details = usage.get("output_tokens_details") or {}
    return {
        "input": _int(usage.get("input_tokens")),
        "output": _int(usage.get("output_tokens")),
        "cache_creation_input": _int(usage.get("cache_creation_input_tokens")),
        "cache_read_input": _int(usage.get("cache_read_input_tokens")),
        "reasoning": _int(details.get("thinking_tokens")),
    }


def openai(usage):
    # Chat Completions uses prompt/completion_tokens, the Responses API input/output_tokens.
    # Either way cached tokens are reported as part of the input total, so subtract them.
    total_in = _int(usage.get("prompt_tokens", usage.get("input_tokens")))
    in_details = usage.get("prompt_tokens_details") or usage.get("input_tokens_details") or {}
    out_details = usage.get("completion_tokens_details") or usage.get("output_tokens_details") or {}
    cached = min(_int(in_details.get("cached_tokens")), total_in)
    return {
        "input": total_in - cached,
        "output": _int(usage.get("completion_tokens", usage.get("output_tokens"))),
        "cache_creation_input": 0,
        "cache_read_input": cached,
        "reasoning": _int(out_details.get("reasoning_tokens")),
    }


def opencode(usage):
    """opencode's per-step `tokens` (a step-finish part, or the assistant message it is
    stored on). Its `input` already excludes the cache, and its `output` excludes the
    reasoning, which is billed on top: the recorded cost equals input, output + reasoning,
    and cache read/write at their rates, e.g. deepseek-v4.1-flash on 2026-10-26."""
    cache = usage.get("cache") or {}
    reasoning = _int(usage.get("reasoning"))
    return {
        "input": _int(usage.get("input")),
        "output": _int(usage.get("output")) + reasoning,
        "cache_creation_input": _int(cache.get("write")),
        "cache_read_input": _int(cache.get("read")),
        "reasoning": reasoning,
    }


def codex(usage):
    """Codex CLI's per-response usage (its session file's `token_usage_record`, e.g. through a ChatGPT
    plan on 2026-11-15): `input_tokens` is the whole prompt, the cached and cache-written tokens part of
    it, as in the Responses API; `output_tokens` includes `reasoning_output_tokens` (its `total_tokens`
    is input plus output)."""
    total_in = _int(usage.get("input_tokens"))
    cached = min(_int(usage.get("cached_input_tokens")), total_in)
    written = min(_int(usage.get("cache_write_input_tokens")), total_in - cached)
    return {
        "input": total_in - cached - written,
        "output": _int(usage.get("output_tokens")),
        "cache_creation_input": written,
        "cache_read_input": cached,
        "reasoning": _int(usage.get("reasoning_output_tokens")),
    }


def generic(usage):
    """For providers without a dedicated rule: usage already uses the common field names."""
    return {
        "input": _int(usage.get("input")),
        "output": _int(usage.get("output")),
        "cache_creation_input": _int(usage.get("cache_creation_input")),
        "cache_read_input": _int(usage.get("cache_read_input")),
        "reasoning": _int(usage.get("reasoning")),
    }


RULES = {"anthropic": anthropic, "openai": openai, "opencode": opencode, "codex": codex, "generic": generic}


def normalize(rule, usage):
    return RULES[rule](usage or {})


def renormalize(entry):
    """Re-derive an entry's tokens from its raw_usage, or None if its rule is unknown."""
    rule = entry.get("normalizer")
    return normalize(rule, entry["raw_usage"]) if rule in RULES else None
