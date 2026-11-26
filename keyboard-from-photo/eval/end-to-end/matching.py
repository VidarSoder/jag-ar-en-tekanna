"""Two sets of keys in photo pixels matched one to one, and what the match says: keys found, keys made up,
sizes, legends, colours. Used against a reference board's hand fit (score.py) and, without a reference,
by the pseudo-labels (training/real/pseudo-labels.py) through chain.agreement.

Distances are in key units of the reference key: each reference key carries its own axes (photo px per
u along and across, from its hand fit), so a match means the same thing on a near key and a far one.
"""

import numpy as np
from scipy.optimize import linear_sum_assignment

GATE = 0.5                                                    # a match lies within half a key of the reference key's centre
SIZE_OK = 0.125                                               # a size agrees within an eighth of a key


def local_u(ref_centres, ref_axes, points):
    """Each point's offset from each reference key's centre in that key's units: (n_ref, n_points, 2)."""
    d = np.asarray(points, float)[None] - np.asarray(ref_centres, float)[:, None]
    inv = np.linalg.inv(np.asarray(ref_axes, float))         # (n_ref, 2, 2): columns are px per u along x and y
    return np.einsum("rij,rpj->rpi", inv, d)


def match(ref_centres, ref_axes, centres, gate=GATE):
    """One-to-one pairs (reference index, chain index) whose centres lie within `gate` key units, chosen to
    keep the total distance least (Hungarian). Chain keys with no centre (None) never match."""
    have = [i for i, c in enumerate(centres) if c is not None]
    if not len(ref_centres) or not have:
        return []
    dist = np.linalg.norm(local_u(ref_centres, ref_axes, [centres[i] for i in have]), axis=-1)
    cost = np.where(dist <= gate, dist, 1e6)
    rows, cols = linear_sum_assignment(cost)
    return [(int(r), have[c]) for r, c in zip(rows, cols) if cost[r, c] < 1e6]


def homography(src, dst):
    rows = []
    for (x, y), (u, v) in zip(src, dst):
        rows += [[x, y, 1, 0, 0, 0, -u * x, -u * y, -u], [0, 0, 0, x, y, 1, -v * x, -v * y, -v]]
    h = np.linalg.svd(np.asarray(rows, float))[2][-1]
    return (h / h[-1]).reshape(3, 3)


def moved(h, points):
    p = np.c_[np.asarray(points, float), np.ones(len(points))] @ h.T
    return p[:, :2] / p[:, 2:]


def aligned(ref_centres, ref_axes, centres, rounds=4, first=(1.0, 1.5)):
    """The chain's key centres moved by the homography that lays them best on the reference keys (matched
    within `first` key units, then half a key, refitted each round; the first gate that ends with the most
    keys matched wins): what the layout alone gets right, whatever placed it. Returns the moved centres
    (None where there was none) or None when fewer than six keys ever matched."""
    have = [i for i, c in enumerate(centres) if c is not None]
    if len(have) < 6:
        return None
    pts = np.array([centres[i] for i in have], float)
    best, best_n = None, -1
    for gate in first:
        now, ok = pts.copy(), False
        for n in range(rounds):
            pairs = match(ref_centres, ref_axes, list(now), gate if n == 0 else GATE)
            if len(pairs) < 6:
                break
            h = homography(pts[[c for _, c in pairs]], np.asarray(ref_centres, float)[[r for r, _ in pairs]])
            now, ok = moved(h, pts), True
        if ok:
            got = len(match(ref_centres, ref_axes, list(now)))
            if got > best_n:
                best, best_n = now, got
    if best is None:
        return None
    out = [None] * len(centres)
    for i, p in zip(have, best):
        out[i] = p.tolist()
    return out


SAME_WORD = {"control": "ctrl", "delete": "del", "escape": "esc", "insert": "ins", "pageup": "pgup", "pagedown": "pgdn",
             "printscreen": "prtsc", "prtscn": "prtsc", "prtsc": "prtsc", "scrolllock": "scrlk", "capslock": "caps", "command": "cmd",
             "return": "enter", "backspace": "bksp", "numlock": "num", "spacebar": "space"}   # one key's name, spelled many ways


def word(text):
    """A word legend without case, spaces, or the signs boards print beside it (Enter ↵, ⇧ Shift), and in one
    spelling (SAME_WORD); a legend of signs alone is kept as it is."""
    t = "".join((text or "").lower().split())
    letters = "".join(ch for ch in t if ch.isalnum())
    t = letters or t
    return SAME_WORD.get(t, t)


def legend_group(text):
    return "blank" if not text else "characters" if len(text) == 1 else "words"


# One-character legends that are one sign spelled more than one way, counted as the same on every board (the owner):
# Backspace's lone arrow, ← on 34 boards and ⟵ on 11, caps alike (2026-11-25); the minus bar, - / − / – (keypad
# minus - 15, − 11, – 9), one plain bar on the caps (2026-11-26).
SAME_SIGN = {"⟵": "←", "−": "-", "–": "-"}


def same_legend(a, b):
    a, b = a or "", b or ""
    if len(b) <= 1:
        return SAME_SIGN.get(a, a) == SAME_SIGN.get(b, b)
    return word(a) == word(b)


def printed(key):
    """Every legend the cap shows: main, shift and the rest (extra, altgr, front)."""
    return [v for v in [key.get("main"), key.get("shift"), *(key.get("extra") or [])] if v]


def rgb(h):
    return np.array([int(h[i:i + 2], 16) / 255 for i in (1, 3, 5)])


def compare(ref, chain, pairs):
    """The match's numbers: ref and chain are lists of keys (dicts with w, h, main, shift, cap, label);
    pairs from match(). Legends are counted per reference key that shows one ("characters": one printed
    character, compared exactly; "words": compared without case or spaces), a missed key counting as
    wrong; a legend is invented where the chain prints one on a matched key whose cap shows no such
    legend anywhere (main, shift or extra)."""
    got = {r: c for r, c in pairs}
    made_up = [i for i in range(len(chain)) if i not in {c for _, c in pairs} and chain[i].get("centre") is not None]
    out = {"refKeys": len(ref), "chainKeys": sum(k.get("centre") is not None for k in chain), "matched": len(pairs)}
    out["recall"] = round(len(pairs) / max(1, len(ref)), 4)
    out["precision"] = round(len(pairs) / max(1, out["chainKeys"]), 4)
    out["f1"] = round(2 * len(pairs) / max(1, len(ref) + out["chainKeys"]), 4)
    out["madeUp"] = len(made_up)
    dw = [abs(ref[r]["w"] - chain[c]["w"]) for r, c in pairs]
    dh = [abs(ref[r]["h"] - chain[c]["h"]) for r, c in pairs]
    size_ok = [a <= SIZE_OK and b <= SIZE_OK for a, b in zip(dw, dh)]
    out["sizeRight"] = round(float(np.mean(size_ok)), 4) if size_ok else 0.0
    out["sizeRightOfRef"] = round(sum(size_ok) / max(1, len(ref)), 4)
    out["sizeErrU"] = [round(float(np.mean(dw)), 4), round(float(np.mean(dh)), 4)] if dw else None
    legends, invented, shown = {}, 0, 0
    for which in ("main", "shift"):
        for r, k in enumerate(ref):
            group = legend_group(k[which])
            if group == "blank":
                continue
            right = r in got and same_legend(chain[got[r]][which], k[which])
            tally = legends.setdefault(f"{which} {group}", [0, 0])
            tally[0] += right
            tally[1] += 1
        for r, c in pairs:
            if chain[c][which]:
                shown += 1
                invented += not any(same_legend(chain[c][which], v) for v in printed(ref[r]))
    out["legends"] = {k: [r, n] for k, (r, n) in legends.items()}
    total = sum(n for _, n in legends.values())
    out["legendRight"] = round(sum(r for r, _ in legends.values()) / max(1, total), 4) if total else None
    out["legendsInvented"] = invented
    out["legendsPrinted"] = shown
    out["inventedShare"] = round(invented / max(1, shown), 4)
    errs = [float(np.abs(rgb(chain[c]["cap"]) - rgb(ref[r]["cap"])).mean()) for r, c in pairs if chain[c].get("cap") and ref[r].get("cap")]
    out["capColourErr"] = round(float(np.mean(errs)), 4) if errs else None
    out["missedLabels"] = [ref[r]["label"] for r in range(len(ref)) if r not in got]
    out["madeUpLegends"] = [chain[i]["main"] or "(blank)" for i in made_up]
    return out, made_up
