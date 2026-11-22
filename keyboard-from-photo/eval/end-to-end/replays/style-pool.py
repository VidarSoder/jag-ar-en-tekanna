"""Board-level spelling styles from the key reader's pooled probabilities (keyRows' styleP column, 2026-11-21).

Per board and per family (arrows, shift, enter, backspace, tab, caps, dash, the media F-row, a Mac's modifiers on a PC
layout), every key of that family adds the reader's probability for each style's spelling of that key; a style
replaces the layout's spelling on every key of the family when its pooled mass beats the layout's own by RATIO and
reaches MIN. Only keys whose drawn legend is still the layout's (the reader did not overrule it) are respelt. Judged
by legends fixed / broken and the e2e change (legendRight is right / printed over main words, main characters and
shift characters; e2e is the mean of four parts), on all boards and on the two id-hash halves: a threshold is chosen
on one half and scored on the other (the "out of sample" line).

    python3 replays/style-pool.py results/<file with styleP>.json

On the shipped chain (k7, 2026-11-22): at most +0.07 e2e points; at min 0.6, 26 keys fixed and none broken.
"""
import collections
import hashlib
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from matching import same_legend  # noqa: E402

COLS = ["label", "refMain", "refShift", "main", "shift", "layoutMain", "layoutShift", "readMain", "pMain", "readShift", "pShift", "styleP"]
DIRS = {"←": 0, "↑": 1, "→": 2, "↓": 3}
ARROWS = {"plain": "←↑→↓", "triangle": "◀▲▶▼", "outline": "◁△▷▽", "caret": "‹˄›˅", "typed": "<^>v", "heavy": "⬅⬆➡⬇"}
MEDIA = {"media": ("☼", "☀", "⧉", "▦", "◡", "◠", "⏪", "⏯", "⏩", "🔇", "🔉", "🔊"),
         "media2": ("☼", "☀", "▦", "⧉", "◡", "◠", "⏪", "⏯", "⏩", "🔇", "🔉", "🔊"),
         "media3": ("☼", "☀", "⧉", "▦", "◡", "◠", "⏪", "⏯", "⏩", "🔈", "🔉", "🔊")}
WORDISH = {"shift": ("⇧", ["Shift", "⇧ Shift"]), "enter": ("↵", ["Enter", "Enter ↵", "Return"]),
           "tab": ("⇥", ["Tab", "Tab ↹"]), "caps": ("⇪", ["Caps Lock", "Caps"])}
LAYOUT_KIND = {"⇧ shift": "shift", "shift": "shift", "enter ↵": "enter", "enter": "enter", "return": "enter",
               "tab ↹": "tab", "tab": "tab", "caps lock": "caps", "caps": "caps", "⟵": "bksp", "backspace": "bksp",
               "-": "dash"}
RATIOS, MINS = (1.0, 1.5, 2.0, 3.0), (0.1, 0.3, 0.6, 1.0)


def norm(t):
    return (t or "").replace("\n", " ").strip()


def family(k):
    lm = norm(k["layoutMain"])
    if lm in DIRS:
        return "arrows"
    if re.fullmatch(r"F([1-9]|1[0-2])", lm):
        return "frow"
    if lm in ("⊞", "Alt", "Alt Gr"):
        return "macmods"          # a Mac board on a PC layout: the PC Win place holds option, the Alt places command
    return LAYOUT_KIND.get(lm.lower())


def options(fam, k):
    """{style: spelling of this key in that style}; the first is the layout's own."""
    lm = norm(k["layoutMain"])
    if fam == "arrows":
        return {s: g[DIRS[lm]] for s, g in ARROWS.items()}
    if fam == "frow":
        i = int(lm[1:]) - 1
        return {"layout": lm, **{s: row[i] for s, row in MEDIA.items()}}
    if fam in WORDISH:
        return {"layout": lm, "sign": WORDISH[fam][0]}
    if fam == "bksp":
        return {"layout": "⟵", "arrow": "←"} if lm == "⟵" else {"layout": lm, "long": "⟵", "arrow": "←"}
    if fam == "macmods":
        gui = lm == "⊞"
        return {"layout": lm, "sign": "⌥" if gui else "⌘", "word": "Option" if gui else "Command", "mixed": "Option" if gui else "⌘"}
    if fam == "dash":
        return {"layout": "-", "en": "–", "minus": "−"}
    return {}


def mass(fam, k, spelling):
    sp = k.get("styleP") or {}
    if fam == "macmods" and spelling == norm(k["layoutMain"]):
        return sum(sp.get(w, 0) for w in (("⊞", "Win", "❖") if spelling == "⊞" else ("Alt", "Alt Gr")))
    if fam in WORDISH and spelling == norm(k["layoutMain"]):
        return sum(sp.get(w, 0) for w in WORDISH[fam][1])        # every word spelling scores the same
    return sp.get(spelling, 0)


def decide(rows, ratio, minimum):
    """{family: style} for one board."""
    pooled = collections.defaultdict(lambda: collections.defaultdict(float))
    first = {}
    for k in rows:
        fam = family(k)
        if fam is None or k["main"] is None or not k.get("styleP"):
            continue
        first.setdefault(fam, k)
        for s, spelling in options(fam, k).items():
            pooled[fam][s] += mass(fam, k, spelling)
    out = {}
    for fam, m in pooled.items():
        base = next(iter(options(fam, first[fam])))
        best = max((s for s in m if s != base), key=lambda s: m[s], default=None)
        if best and m[best] >= minimum and m[best] > ratio * m[base]:
            out[fam] = best
    return out


def replay(boards, ratio, minimum):
    fixed = broken = 0
    delta, kinds = {}, collections.Counter()
    for b in boards:
        rows = [dict(zip(COLS, r + [None] * (len(COLS) - len(r)))) for r in b.get("keyRows", [])]
        style = decide(rows, ratio, minimum)
        d = 0
        for k in rows:
            fam = family(k)
            if fam not in style or k["main"] is None or not same_legend(norm(k["main"]), norm(k["layoutMain"])):
                continue
            new, ref = options(fam, k)[style[fam]], norm(k["refMain"])
            if not ref:
                continue
            before, after = same_legend(norm(k["main"]), ref), same_legend(new, ref)
            fixed += after and not before
            broken += before and not after
            kinds[(fam, "fixed")] += after and not before
            kinds[(fam, "broken")] += before and not after
            d += int(after) - int(before)
        printed = sum(v[1] for v in b["placings"]["auto"]["legends"].values()) or 1
        delta[b["id"]] = d / printed / 4
    return fixed, broken, delta, kinds


def main():
    boards = json.load(open(sys.argv[1]))["boards"]
    have = sum(1 for b in boards for row in b.get("keyRows", []) if len(row) >= 12 and row[11])
    print(f"{len(boards)} boards, {have} keys with styleP")
    half = {b["id"]: int(hashlib.sha1(b["id"].encode()).hexdigest(), 16) % 2 for b in boards}
    e2e = {b["id"]: b["placings"]["auto"]["e2e"] for b in boards}
    mean = lambda delta, h: sum(v for i, v in delta.items() if half[i] == h) / max(1, sum(1 for i in delta if half[i] == h)) * 100  # noqa: E731
    grid = {}
    for ratio in RATIOS:
        for minimum in MINS:
            fixed, broken, delta, kinds = replay(boards, ratio, minimum)
            grid[(ratio, minimum)] = delta
            below = [i for i, v in delta.items() if e2e[i] >= 0.8 > e2e[i] + v]
            print(f"ratio {ratio} min {minimum}: fixed {fixed} broken {broken}  e2e {sum(delta.values()) / len(boards) * 100:+.3f}"
                  f" (halves {mean(delta, 0):+.3f} {mean(delta, 1):+.3f})  worst board {min(delta.values()) * 100:+.2f}  below 0.80: {len(below)}")
    for h in (0, 1):                                          # chosen on one half, scored on the other
        pick = max(grid, key=lambda g: mean(grid[g], h))
        print(f"chosen on half {h}: ratio {pick[0]} min {pick[1]} -> the other half {mean(grid[pick], 1 - h):+.3f}")
    fixed, broken, delta, kinds = replay(boards, 1.5, 0.6)
    print("per family at ratio 1.5 min 0.6:", dict(sorted(kinds.items())))


if __name__ == "__main__":
    main()
