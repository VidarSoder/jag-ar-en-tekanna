"""A real photo's legends settled key by key, on a ladder: the layout and language give the expected legend;
the key reader (k3) confirms it; where they disagree, or the key reader is unsure, an independent reader
(a general vision-language model, bench-readers.py chose which) reads the cap, and decides. A key that fails
the check is read, never filled in from the layout: a changed cap (another set, an artisan, a blank, a custom
legend, a cap moved to another place) comes out as what is on it, where the key reader and the independent
reader agree on it; otherwise it is left out ("uncertain").

Each legend comes out as {"value", "status", "sources"}: "confirmed", "disputed" (waiting for the
independent reader) or "uncertain".
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "eval" / "end-to-end"))
from matching import same_legend  # noqa: E402

AGREE = 0.5                     # the key reader at least this sure, reading the expected legend: confirmed
LANGUAGE_READ = 0.9             # a key reading this sure (and not blank) is a witness for the language
LANGUAGE_KEYS = 4               # the legends must pick one language on at least this many keys
LANGUAGE_SHARE = 0.75           # ... out of the keys that tell the candidates apart and were read
LANGUAGE_MARGIN = 3             # ... and beat the next language by this many keys
WHICH = ("main", "shift")


def same(a, b):
    return same_legend(a, b) and same_legend(b, a)


def language_evidence(keys, alternatives):
    """Which language the caps show: keys are the judged keys (each with "i", "onMark" and the key reader's
    "read"), alternatives {language: {key index: [main, shift]}} what each candidate language prints there.
    Returns {"pick", "strong", "scores", "telling"} or None when there is nothing to tell them apart."""
    if len(alternatives) < 2:
        return None
    scores, telling = {lang: 0 for lang in alternatives}, 0
    for k in keys:
        read = (k.get("read") or {}).get("main")
        if not k.get("onMark") or not read or not read[0] or read[1] < LANGUAGE_READ:
            continue
        mains = {lang: (alt.get(k["i"]) or ["", ""])[0] for lang, alt in alternatives.items()}
        if len(set(mains.values())) < 2:                     # every candidate prints the same here: no witness
            continue
        telling += 1
        for lang, main in mains.items():
            scores[lang] += same(read[0], main)
    if not telling:
        return None
    ranked = sorted(scores.items(), key=lambda kv: -kv[1])
    (pick, best), runner = ranked[0], (ranked[1][1] if len(ranked) > 1 else 0)
    strong = best >= LANGUAGE_KEYS and best >= LANGUAGE_SHARE * telling and best - runner >= LANGUAGE_MARGIN
    return {"pick": pick, "strong": strong, "scores": scores, "telling": telling}


def ladder(key, layout_ok=True, independent=None):
    """One key's legends: {"main": {...}, "shift": {...}}. key: a judged key (its expected "main" and "shift"
    from the layout, the key reader's "read"); layout_ok: the layout's legend may be expected here (the
    language is confirmed, or every candidate language prints the same on this key); independent: the
    independent reader's {"main", "shift"} for this key, once it has read it."""
    read = key.get("read") or {}
    out = {}
    for which in WHICH:
        expected = key.get(which) or ""
        got = read.get(which)
        k3, sure = (got[0], got[1]) if got else (None, 0.0)
        sources = {"layout": expected if layout_ok else None, "k3": [k3, sure] if got else None}
        if independent is not None:
            other = independent.get(which) or ""
            sources["independent"] = other
            if not other:                                    # nothing seen proves nothing: both readers miss small legends
                out[which] = {"value": None, "status": "uncertain", "sources": sources}
            elif layout_ok and same(other, expected):
                out[which] = {"value": expected, "status": "confirmed", "sources": sources}
            elif k3 is not None and same(other, k3):         # the cap is not what the layout says: what is on it
                out[which] = {"value": k3, "status": "confirmed", "sources": sources}
            else:
                out[which] = {"value": None, "status": "uncertain", "sources": sources}
        elif layout_ok and k3 is not None and sure >= AGREE and same(k3, expected):
            out[which] = {"value": expected, "status": "confirmed", "sources": sources}
        else:
            out[which] = {"value": None, "status": "disputed", "sources": sources}
    main, shift = out["main"], out["shift"]
    if (independent is not None and layout_ok and shift["status"] == "uncertain" and not shift["sources"]["independent"]
            and not (key.get("shift") or "") and main["status"] == "confirmed" and same(main["value"], key.get("main") or "")):
        shift.update(value="", status="confirmed")           # the layout's own cap, read so: its empty shift is right too
    if any(v["status"] == "disputed" for v in out.values()):  # a cap that fails the check is read whole: it may be another cap
        for v in out.values():
            v.update(value=None, status="disputed")
    return out
