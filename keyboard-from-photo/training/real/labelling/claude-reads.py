"""The top rung of the legend ladder: the hard keys read by Claude. The owner's go (2026-11-02) came with one
condition: "we need to make sure they work perfectly. No errors on these ones". So:

1. Two independent readers, Sonnet and Opus (Claude Code subagents reading numbered sheets: there is no API key
   on these Macs), each see the key's crop and a wider crop of its row with the key outlined in red, so that
   I or /, 0 or O, v or the down arrow are settled by position. Neither sees the other's answer, the truth or
   what the layout expects.
2. A key is labelled only where both readers give the same legends, main and shift in the same places, and
   both are sure.
3. A changed key needs more proof: where the agreed reading differs from what the layout expects there (or the
   layout expects nothing), a third read, by Opus with the whole board in view, must give the same.
4. Everything else stays unlabelled: never filled in from the layout, never guessed.
5. Every printed legend is recorded (main, shift, AltGr and the rest: F9 and its media icon, Tab and its
   arrows), and readings are compared as sets of legends in one spelling (`legend_set`), so naming
   conventions never count as a disagreement, and a missing icon never slips through as a match.

The acceptance test: the 1,200 public reference keys of the first probe (sample.json) through the whole rule;
it must give no wrong labels (README "Results").

    # 1. the items: per key its crop, its row with the key outlined, the photo and the quad (for the board view),
    #    and what the layout expects there; the truth apart (truth.jsonl), where the readers never look
    python keyboard-from-photo/training/real/labelling/claude-reads.py items --references --sample <sample.json> --out <folder>
    python keyboard-from-photo/training/real/labelling/claude-reads.py items --judged <real photos>/pseudo-<label> --list <keys.jsonl> --out <folder>
    # 2. the sheets: 20 keys each (key and row), or 4 each with the board for the third read
    python keyboard-from-photo/training/real/labelling/claude-reads.py sheets --items <folder> [--view board]
    # 3. the readers: one subagent per batch of sheets, given `prompt --items <folder> --reader <name> --sheets <a-b>`,
    #    each writing <folder>/read-<name>.part-<a>.jsonl (claude-sonnet, claude-opus; claude-opus-board for the third read)
    # 4. the rule: labels.jsonl, and third.txt (the keys that wait for the board view)
    python keyboard-from-photo/training/real/labelling/claude-reads.py settle --items <folder>
    # 5. against the truth (the references)
    python keyboard-from-photo/training/real/labelling/claude-reads.py score --items <folder>
"""

import argparse
import json
import sys
import unicodedata
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFont

HERE = Path(__file__).resolve().parent
PART = HERE.parents[2]
sys.path[:0] = [str(HERE), str(PART / "eval" / "end-to-end")]
import matching  # noqa: E402

READERS = ("claude-sonnet", "claude-opus")
THIRD = "claude-opus-board"
CROP_H = 96                       # the key's crop and its row, px high on the sheet
ROW_SIDE = 2.0                    # the row view reaches this many key heights past each side of the key
ROW_TALL = 2.4                    # ... and is this many key heights tall
ROW_ASPECT = 6.0
PER_ROW_SHEET, PER_BOARD_SHEET = 20, 6
BOARD_SIDE = 640                  # the board view's long side, px
GLYPH_MAP = {"–": "-", "—": "-", "−": "-", "‐": "-", "‑": "-", "’": "'", "‘": "'", "´": "´", "“": '"', "”": '"',
                        "▲": "↑", "△": "↑", "▴": "↑", "⬆": "↑", "⏶": "↑", "▼": "↓", "▽": "↓", "▾": "↓", "⬇": "↓", "⏷": "↓",
                        "◀": "←", "◁": "←", "◂": "←", "⬅": "←", "⏴": "←", "⟵": "←", "▶": "→", "▷": "→", "▸": "→",
                        "➡": "→", "⏵": "→", "⏎": "↵", "↩": "↵", "⇦": "←", "⇨": "→", "⇧": "↑", "⇑": "↑", "⇢": "→",
                        "⇠": "←", "⇡": "↑", "⇣": "↓", "►": "→", "◄": "←", "∨": "↓", "∧": "↑", "˅": "↓", "˄": "↑"}
GLYPHS = str.maketrans(GLYPH_MAP)
IN_WORDS = str.maketrans({k: v for k, v in GLYPH_MAP.items() if k not in "⇧⇑"})   # beside a word, ⇧ is Shift's sign, not an arrow
ARROWS = "←↑→↓"
PICTURES = {"ᛒ"}                 # letters of a script drawn as a picture (Bluetooth's rune)
DECOR_SIGNS = {"←", "↵", "⇥", "⇤", "↑", "⇪", "⌫", "⌦"}   # the signs beside Backspace, Enter, Tab, Shift, Caps Lock
DECORATED = {"backspace", "bksp", "enter", "return", "tab", "shift", "capslock", "caps", "del", "delete"}   # their arrows are decoration
SIGNS = {"→|": "⇥", "|←": "⇤", "->": "→", "<-": "←"}         # signs drawn with two characters
KEPT = set("⌘⌥⌃⇪⇥⇤↵⌫⌦⏏")        # the keys' own signs, compared as they are (other pictures are "[icon]")

READER_PROMPT = """You read keyboard keycaps off numbered sheets, for training labels that must have no errors.

Sheets (images), in the folder {folder} : {sheets}
Open them all at once (one message with a Read call for each, full paths), and look at nothing else: no
other file or folder, only these sheets.

On each sheet every entry has a red number. In the row-view sheets, the left picture is the key alone
(straightened) and the right picture is the same key in its row with a red outline round it; in the
board-view sheets, the left picture is the key and the right picture is the whole keyboard with the key
outlined in red. Read the key inside the red outline. Use the row or board to settle what one picture
cannot: I, l, / or | ; 0 or O ; v, V or a down arrow ; which row the key sits in and what its neighbours say.

For every entry write one JSON line:
{{"n": <number>, "main": "...", "shift": "...", "altgr": "...", "extra": ["..."], "sure": true|false}}

- main: the legend typed without Shift: the letter on a letter key, the lower legend of a stacked pair,
  the word or symbol on a modifier, function or navigation key (as printed, e.g. "Esc", "Caps Lock", "F5").
- shift: the upper legend of a stacked pair (number row, punctuation); "" if none.
- altgr: a third legend typed with AltGr (usually at the lower right or front, often in another colour); "" if none.
- extra: every other printed mark, each its own item: an F-key's media icon, an Fn function in another
  colour, a legend printed on the front or side, a second word. [] if none.
- Copy what is printed, not what the key does. Single letters as the letter. Symbols as their Unicode
  character (↑ ↓ ← → ⇧ ⇪ ⇥ ↵ ⌫ ⌦ ⌘ ⌥ ⌃ ⏏ ☼ ☀ € £ § ° ¨ ´); an icon with no exact character as a short name
  in square brackets: "[mute]", "[volume-up]", "[play-pause]", "[brightness-up]", "[windows-logo]".
- A word printed with a sign beside it is one legend, written with the sign: "⇧ Shift", "← Backspace", "Tab ⇥".
- A cap with nothing printed: main "", shift "", altgr "", extra [].
- sure: true only when you can read every legend on that key without doubt. false if anything is blurry,
  tiny, cut off, glared, worn, hidden, or the outline does not sit on one whole key. Never guess: an unsure
  answer costs nothing, a wrong sure answer spoils the training data.

Write all lines, in number order, to {out} with the Write tool (one JSON object per line, nothing else in
the file): {count} lines, one for every numbered entry on these sheets ({first} to {last}). Then reply only
with the number of lines written.
"""


BOARD_EXTRA = """
These keys may not be what the board normally has there. For each, also say what it is (add to the line):
"kind": "layout" (the board's own cap with its usual legend), "custom-text" (a legend the set does not
print there: a word, a name, a symbol), "icon" (a picture instead of a legend), "artisan" (a sculpted,
handmade cap), "blank" (nothing printed), "other-set" (a cap from another set: another colour, font or
shape), "other-language" (a legend of another language's layout), or "sticker" (a sticker on the cap);
"cap": the cap's colour and "legendColour": the legend's colour, each as "#rrggbb" (legendColour "" on a
blank). Write a picture, an icon or an artisan as a short description in angle brackets, e.g.
"<onigiri artisan>", "<cat icon>", in main (or in extra beside a printed legend).
"""
KINDS = ("layout", "custom-text", "icon", "artisan", "blank", "other-set", "other-language", "sticker")

# --style (2026-11-21): the keys whose spelling varies between boards (modifiers, F-keys, nav keys, arrows), read for how
# THIS board prints them. The end-to-end score compares a one-character legend exactly (matching.same_legend: ↑ is not
# ▲, ⇧ is not "⇧ Shift"; since 2026-11-25 ← and ⟵ count as one, since 2026-11-26 - − –, matching.SAME_SIGN) and an Apple-style media F-row's main legend is its icon; the layout library spells all of
# these one way, which is what the pseudo-labels taught (k9, 2026-11-21: leaving them out does not help either).
STYLE_EXTRA = """
These keys are read for HOW this board spells them, so copy each legend exactly, character for character
(where these rules differ from the ones above, these win):
- main is the LARGEST legend on the cap. On a media F-row (a large icon, the F-number small), main is the
  icon and the F-number goes in extra. Write these icons with exactly these characters: brightness down ☼,
  brightness up ☀, Mission Control / Exposé (overlapping windows) ⧉, Launchpad / Dashboard (a grid) ▦,
  keyboard light down ◡, keyboard light up ◠, previous track ⏪, play/pause ⏯, next track ⏩, mute 🔇,
  volume down 🔉, volume up 🔊 (a speaker with no waves 🔈). Any other picture: a short name in brackets.
- Tell the arrow styles apart and write the one printed: ← ↑ → ↓ (plain arrows), ⟵ (a long thin arrow, as
  on many Backspace keys), ◀ ▲ ▶ ▼ (filled triangles), ◁ △ ▷ ▽ (outlined triangles), ‹ ˄ › ˅ (thin carets),
  < ^ > v (typed characters), ⬅ ⬆ ➡ ⬇ (heavy arrows), ∧ ∨, ⇧ (Shift's hollow arrow), ⇪ (Caps Lock's),
  ↵ ⏎ ↩ ⌅ (the Enter signs), ⇥ ↹ (Tab's).
- A sign printed alone is the sign alone ("⇧", not "⇧ Shift"); a word printed alone is the word alone
  ("Shift", not "⇧ Shift"); a word and a sign together are written in the order printed ("⇧ Shift",
  "Shift ⇧", "← Backspace").
- A legend on two lines keeps its line break as \\n ("Page\\nUp", "Caps\\nLock"); keep the printed case
  (SHIFT, Shift, shift).
"""


def font(size):
    for name in ("/System/Library/Fonts/Supplemental/Arial Bold.ttf", "/Library/Fonts/Arial Bold.ttf",
                 "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"):
        if Path(name).exists():
            return ImageFont.truetype(name, size)
    return ImageFont.load_default()


# ---- comparing readings ----

def canon(text):
    """One legend (or one line of it) in one spelling: glyph variants folded (dashes, arrows, quotes); one
    letter in capitals; a word without case, spaces or the signs beside it (matching.word) but with its
    arrows (Bild ↑ is not Bild ↓; Backspace's and Enter's arrows are decoration); the keys' own signs (KEPT,
    arrows, punctuation, currency) as they are; any other picture (a media icon, a logo, named or drawn) as
    "[icon]": the readers name pictures, the references draw them."""
    raw = unicodedata.normalize("NFC", str(text or "")).strip()
    for two, one in SIGNS.items():
        raw = raw.replace(two, one)
    if not raw:
        return ""
    if (raw.startswith("[") and raw.endswith("]")) or (raw.startswith("<") and raw.endswith(">") and len(raw) > 2) or raw in PICTURES:
        return "[icon]"
    if any(ch.isalnum() for ch in raw) and len(raw) > 1:
        w = matching.word(raw)
        arrows = "".join(sorted(ch for ch in raw.translate(IN_WORDS) if ch in ARROWS))
        return w if w in DECORATED else w + arrows
    t = raw.translate(GLYPHS)
    if not any(ch.isalnum() for ch in t):
        signs = "".join(t.split())
        return signs if all(typed(ch) for ch in signs) else "[icon]"
    return t.upper()


def arrows_apart(c):
    """A word's arrows as legends of their own, line by line ("Bild ↓" against "Bild" and "↓")."""
    word = c.rstrip(ARROWS)
    return [word, *c[len(word):]] if word and word != c and any(ch.isalnum() for ch in word) else [c] if c else []


def signs_apart(text):
    """A legend of several signs ("%€", "[{") as its signs, each a legend; anything else as it is."""
    t = "".join(str(text).split())
    if len(t) > 1 and not any(ch.isalnum() for ch in t) and t not in SIGNS and not (t.startswith("[") and t.endswith("]")):
        return list(t)
    return [text]


def typed(ch):
    """A sign a key types or names (punctuation, Latin-1's signs, currency, arrows, the modifiers' own signs),
    as against a picture."""
    return ch in KEPT or ord(ch) < 0x100 or unicodedata.category(ch) == "Sc" or ch in "←↑→↓"


def printed(reading):
    """Every legend a reading lists, each once (a reference repeats its shift sign in extra to place it)."""
    out = []
    for v in [reading.get("main"), reading.get("shift"), reading.get("altgr"), *(reading.get("extra") or [])]:
        if v and str(v).strip() and str(v) not in out:
            out.append(str(v))
    return out


def legend_set(reading):
    """A reading's legends as two multisets: line by line (a reference's "M4\nDEL" against a reader's "M4" and
    "DEL") and legend by legend ("Page\nUp" against "Page Up"). Where on the cap a legend sits (main, shift,
    AltGr, extra) is a naming convention and is left out."""
    if reading is None:
        return None
    legends = printed(reading)
    lines = [a for v in legends for line in v.split("\n") for part in signs_apart(line) for a in arrows_apart(canon(part))]
    whole = [c for v in legends if (c := canon(v.replace("\n", " ")))]
    plain = lambda atoms: [c for c in atoms if c not in DECOR_SIGNS] if DECORATED & set(atoms) else atoms   # a sign printed apart, too
    return tuple(sorted(plain(lines))), tuple(sorted(plain(whole)))


def same_reading(a, b):
    if a is None or b is None:
        return False
    (la, wa), (lb, wb) = legend_set(a), legend_set(b)
    return la == lb or wa == wb


def as_expected(reading, expected):
    """The agreed reading shows what the layout expects here (main and shift, whatever else the cap carries:
    the layout knows no media icons). A blank is as expected only where the layout expects a blank."""
    if expected is None:
        return False
    want = sorted(c for v in (expected.get("main"), expected.get("shift")) if (c := canon(v)))
    lines, _ = legend_set(reading)
    if not want:
        return not lines
    left = list(lines)
    for c in want:
        if c not in left:
            return False
        left.remove(c)
    return True


def same_spelling(a, b):
    """--style: the same main and shift legends as the end-to-end score compares them (a single character exactly)."""
    return all(matching.same_legend(str(a.get(f) or "").strip(), str(b.get(f) or "").strip()) for f in ("main", "shift"))


def rule(reads, expected, third=None, style=False):
    """One key's label from the readers' readings: {"status", "value", "why"}; status is "confirmed",
    "uncertain" or "waiting" (for the third read). style: the readers must also spell main and shift alike."""
    a, b = (reads.get(r) for r in READERS)
    if a is None or b is None:
        return {"status": "waiting", "value": None, "why": "not read by both"}
    if not (a.get("sure") and b.get("sure")):
        return {"status": "uncertain", "value": None, "why": "a reader is unsure"}
    if not same_reading(a, b):
        return {"status": "uncertain", "value": None, "why": "the readers disagree"}
    if style and not same_spelling(a, b):
        return {"status": "uncertain", "value": None, "why": "the readers spell it differently"}
    value = {k: b.get(k) or ("" if k != "extra" else []) for k in ("main", "shift", "altgr", "extra")}
    if as_expected(b, expected):
        return {"status": "confirmed", "value": {**value, "kind": "layout"}, "why": "both readers, as the layout expects"}
    if third is None:
        return {"status": "waiting", "value": None, "why": "a changed key: waits for the board view"}
    if third.get("sure") and same_reading(third, b) and (not style or same_spelling(third, b)):
        seen = {k: third[k] for k in ("cap", "legendColour") if third.get(k)}
        kind = third.get("kind") if third.get("kind") in KINDS else "other"
        described = [v for v in printed(third) if v.startswith("<") and v.endswith(">")]   # the board view's words for a picture
        return {"status": "confirmed", "value": {**value, "kind": kind, **seen, **({"described": described} if described else {})},
                "why": "a changed key, confirmed with the board in view"}
    return {"status": "uncertain", "value": None, "why": "a changed key the board view does not confirm"}


def key_fields(value, keep=()):
    """A confirmed label as the key reader's fields (synth/describe.py key_labels): the legends, the cap and
    legend colours where the board view gave them, and what a changed cap is: custom (printed text or an
    icon on its top), stickers, artisan, capSwap. keep: pictures the key reader has as legends (--style: the
    media F-row's icons, ☀ ⧉ 🔊 ...), kept as legends."""
    pictures = [v for v in printed(value) if canon(v) == "[icon]" and v not in keep]
    text = [v for v in printed(value) if canon(v) != "[icon]" or v in keep]
    out = {"legend": {f: value[f] for f in ("main", "shift", "altgr") if value.get(f) and (canon(value[f]) != "[icon]" or value[f] in keep)}}
    out.update({k: value[k] for k in ("cap", "legendColour") if value.get(k)})
    kind = value.get("kind", "layout")
    names = value.get("described") or pictures
    if kind == "custom-text":
        out["custom"] = [{"text": t} for t in text]
    elif kind == "icon":
        out["custom"] = [{"icon": n.strip("<>[]")} for n in names]
    elif kind == "sticker":
        out["stickers"] = [{"icon": n.strip("<>[]")} for n in names] or [{"text": t} for t in text]
    elif kind == "artisan":
        out["artisan"] = (names[0] if names else "artisan").strip("<>[]")
    elif kind in ("blank", "other-set", "other-language"):
        out["capSwap"] = kind
    return out


def vocabulary(labels, known):
    """What the confirmed labels show that the key reader's vocabulary (training/keys/vocab.json) lacks: every
    legend not in its list, every icon and artisan, with the photo and key it came from."""
    known = {canon(k) for k in known}
    out = []
    for r in labels:
        if r["status"] != "confirmed":
            continue
        v = r["value"]
        for text in printed(v):
            what = "artisan" if v.get("kind") == "artisan" and canon(text) == "[icon]" else "icon" if canon(text) == "[icon]" else "legend"
            if what != "legend" or canon(text) not in known:
                out.append({"what": what, "text": text, "kind": v.get("kind"), "board": r["board"], "key": r["key"]})
    return out


# ---- the pictures ----

def row_view(photo, quad):
    """The key's row, straightened along the key's own top edge, with the key outlined in red."""
    q = np.asarray(quad, float)
    c = q.mean(0)
    along = ((q[1] - q[0]) + (q[2] - q[3])) / 2
    down = ((q[3] - q[0]) + (q[2] - q[1])) / 2
    kw, kh = np.linalg.norm(along), np.linalg.norm(down)
    u, v = along / kw, down / kh
    half_w, half_h = kw / 2 + ROW_SIDE * kh, ROW_TALL * kh / 2
    half_w = min(half_w, ROW_ASPECT * half_h)
    W = int(round(CROP_H * half_w / half_h))
    corners = [c - half_w * u - half_h * v, c + half_w * u - half_h * v, c + half_w * u + half_h * v, c - half_w * u + half_h * v]
    m = matching.homography([[0, 0], [W, 0], [W, CROP_H], [0, CROP_H]], corners)
    im = photo.transform((W, CROP_H), Image.PERSPECTIVE, tuple(m.ravel()[:8]), Image.BICUBIC, fillcolor=(128, 128, 128))
    back = np.linalg.inv(m)
    p = np.c_[q, np.ones(4)] @ back.T
    pts = p[:, :2] / p[:, 2:]
    pts = pts.mean(0) + (pts - pts.mean(0)) * 1.12
    ImageDraw.Draw(im).polygon([tuple(x) for x in pts], outline=(255, 0, 0), width=2)
    return im


def key_view(photo, quad):
    sys.path.insert(0, str(PART / "training" / "real"))
    import importlib.util
    spec = importlib.util.spec_from_file_location("pseudo_labels", PART / "training" / "real" / "pseudo-labels.py")
    if "pseudo_labels" not in sys.modules:
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        sys.modules["pseudo_labels"] = mod
    return sys.modules["pseudo_labels"].cut_key(photo, quad)


def board_view(photo, quad):
    s = BOARD_SIDE / max(photo.size)
    im = photo.resize((round(photo.width * s), round(photo.height * s)), Image.BILINEAR)
    q = np.asarray(quad, float) * s
    q = q.mean(0) + (q - q.mean(0)) * 1.25
    ImageDraw.Draw(im).polygon([tuple(x) for x in q], outline=(255, 0, 0), width=3)
    return im


# ---- the steps ----

def reference_expected(builder, board):
    """What the board's layout prints on each reference key (by index), where the builder builds it and a key
    of the build lies on the reference key; None for the rest (they count as changed)."""
    import importlib.util
    from builder import BuilderError
    spec = importlib.util.spec_from_file_location("fitted", PART / "eval" / "references" / "measuring" / "keys.py")
    fitted = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(fitted)
    folder = PART / "eval" / "references" / "boards" / board
    layout = json.loads((folder / "layout.json").read_text())
    fit = json.loads((folder / "keys.json").read_text())
    try:
        full, _ = builder.expand(layout["describe"])
    except BuilderError:
        return {}
    built = full["keys"]
    ids = list(range(len(fit["keys"])))
    ref = np.array([[x + w / 2, y + h / 2] for x, y, w, h in (fitted.rects(k)[0] for k in fit["keys"])])
    got = np.array([[k["x"] + k["w"] / 2, k["y"] + k["h"] / 2] for k in built])
    got = got - got.min(0) + ref.min(0)
    axes = np.repeat(np.eye(2)[None], len(ref), 0)
    moved = matching.aligned(ref, axes, list(got))
    pairs = dict(matching.match(ref, axes, moved)) if moved else {}
    return {ids[r]: {"main": (built[c].get("legend") or {}).get("main") or "", "shift": (built[c].get("legend") or {}).get("shift") or ""}
            for r, c in pairs.items()}


def items(a):
    out = Path(a.out)
    for sub in ("key", "row"):
        (out / sub).mkdir(parents=True, exist_ok=True)
    rows, truth = [], []
    if a.references:
        import importlib.util
        chain_dir = PART / "eval" / "end-to-end"
        sys.path.insert(0, str(chain_dir))
        import chain  # noqa: F401  (puts the builder on the path)
        from builder import Builder
        spec = importlib.util.spec_from_file_location("bench", HERE / "bench-readers.py")
        bench = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(bench)
        want = [(s["board"], s["key"]) for s in json.loads(Path(a.sample).read_text())]
        order = {k: i for i, k in enumerate(want)}
        found = {}
        with Builder() as builder:
            expected = {}
            for k in bench.reference_keys():
                if (k["board"], k["key"]) not in order:
                    continue
                if k["board"] not in expected:
                    expected[k["board"]] = reference_expected(builder, k["board"])
                found[(k["board"], k["key"])] = (k, expected[k["board"]].get(k["key"]))
        for n, id_ in enumerate(want, 1):
            k, exp = found[id_]
            name = f"{k['board']}--{k['key']}.png"
            key_view(k["photo"], k["quad"]).save(out / "key" / name)
            row_view(k["photo"], k["quad"]).save(out / "row" / name)
            rows.append({"n": n, "board": k["board"], "key": k["key"], "file": name, "photo": str(bench.GOLD / "photos" / f"{k['board']}.jpg"),
                         "quad": k["quad"], "expected": exp})
            legend = k["legend"]
            truth.append({"n": n, "board": k["board"], "key": k["key"], "label": k["label"], "main": legend.get("main") or "",
                          "shift": legend.get("shift") or "", "altgr": legend.get("altgr") or "", "extra": legend.get("extra") or []})
        (out / "truth.jsonl").write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in truth))
    else:
        judged = Path(a.judged)
        real = judged.parent
        keys = {}
        for line in (judged / "judged.jsonl").open():
            row = json.loads(line)
            keys[row["id"]] = row
        n = 0
        for line in Path(a.list).open():
            want = json.loads(line)
            row = keys[want["board"]]
            k = next(k for k in row["keys"] if k["i"] == want["key"])
            photo_path = real / "photos" / (row.get("file") or f"{want['board']}.jpg")   # judged.jsonl has no "file" since the move to ids
            photo = Image.open(photo_path).convert("RGB")
            quad = (np.asarray(k["top"], float) * photo.size).tolist()
            n += 1
            name = f"{want['board']}--{want['key']}.png"
            key_view(photo, quad).save(out / "key" / name)
            row_view(photo, quad).save(out / "row" / name)
            exp = {"main": k.get("main") or "", "shift": k.get("shift") or ""} if k.get("layoutOk") else None
            rows.append({"n": n, "board": want["board"], "key": want["key"], "file": name, "photo": str(photo_path), "quad": quad, "expected": exp})
    (out / "items.jsonl").write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows))
    print(f"{len(rows)} keys -> {out}")


def load_items(folder):
    return [json.loads(line) for line in (Path(folder) / "items.jsonl").open()]


def sheets(a):
    folder = Path(a.items)
    rows = load_items(folder)
    if a.only:
        keep = {int(x) for x in Path(a.only).read_text().split()}
        rows = [r for r in rows if r["n"] in keep]
    (folder / "sheets").mkdir(exist_ok=True)
    per = PER_BOARD_SHEET if a.view == "board" else PER_ROW_SHEET
    big, gap, label_h = font(22), 10, 26
    index = {}
    for s in range(0, len(rows), per):
        batch = rows[s:s + per]
        cells = []
        for r in batch:
            key = Image.open(folder / "key" / r["file"]).convert("RGB")
            if a.view == "board":
                key = key.resize((round(key.width * 128 / key.height), 128), Image.BICUBIC)
                other = board_view(Image.open(r["photo"]).convert("RGB"), r["quad"])
            else:
                key = key.resize((round(key.width * CROP_H / key.height), CROP_H), Image.BICUBIC)
                other = Image.open(folder / "row" / r["file"]).convert("RGB")
            cell = Image.new("RGB", (key.width + gap + other.width, label_h + max(key.height, other.height)), "white")
            cell.paste(key, (0, label_h))
            cell.paste(other, (key.width + gap, label_h))
            ImageDraw.Draw(cell).text((2, 0), str(r["n"]), fill=(200, 0, 0), font=big)
            cells.append(cell)
        cols = 2
        col_w = [max((c.width for c in cells[i::cols]), default=0) for i in range(cols)]
        lines = [cells[i:i + cols] for i in range(0, len(cells), cols)]
        H = sum(max(c.height for c in line) + gap for line in lines)
        sheet = Image.new("RGB", (sum(col_w) + gap * (cols + 1), H + gap), "white")
        y = gap
        for line in lines:
            x = gap
            for i, c in enumerate(line):
                sheet.paste(c, (x, y))
                x += col_w[i] + gap
            y += max(c.height for c in line) + gap
        name = f"{a.view}-{s // per + 1:03d}.png"
        sheet.save(folder / "sheets" / name)
        index[name] = [r["n"] for r in batch]
    (folder / "sheets" / f"{a.view}.json").write_text(json.dumps(index) + "\n")
    print(f"{len(index)} {a.view} sheets for {len(rows)} keys")


def prompt(a):
    folder = Path(a.items).resolve()
    index = json.loads((folder / "sheets" / f"{a.view}.json").read_text())
    names = sorted(index)
    first, last = (int(x) for x in a.sheets.split("-"))
    chosen = names[first - 1:last]
    ns = [n for name in chosen for n in index[name]]
    out = folder / f"read-{a.reader}.part-{first:03d}.jsonl"
    text = READER_PROMPT.format(folder=folder / "sheets", sheets=", ".join(chosen), out=out, first=ns[0], last=ns[-1], count=len(ns))
    head, tail = text.split("\nWrite all lines")
    text = head + (BOARD_EXTRA if a.view == "board" else "") + (STYLE_EXTRA if a.style else "") + "\nWrite all lines" + tail
    print(text)


def readings(folder, reader):
    out = {}
    for path in sorted(Path(folder).glob(f"read-{reader}.part-*.jsonl")):
        for line in path.read_text().splitlines():
            if line.strip():
                r = json.loads(line)
                out[int(r["n"])] = r
    return out


def settle(a):
    folder = Path(a.items)
    rows = load_items(folder)
    reads = {r: readings(folder, r) for r in (*READERS, THIRD)}
    labels, waiting, tally = [], [], {}
    known = set(json.loads((PART / "training" / "keys" / "vocab.json").read_text())["legend"])
    keep = {v for v in known if v and canon(v) == "[icon]" and not v.startswith("<")} if a.style else set()
    for item in rows:
        n = item["n"]
        got = rule({r: reads[r].get(n) for r in READERS}, item["expected"], reads[THIRD].get(n), style=a.style)
        if got["status"] == "waiting" and got["why"].startswith("a changed key"):
            waiting.append(n)
        tally[got["status"]] = tally.get(got["status"], 0) + 1
        sources = {r: reads[r].get(n) for r in (*READERS, THIRD) if n in reads[r]}
        fields_ = {"keyLabel": key_fields(got["value"], keep)} if got["status"] == "confirmed" else {}
        labels.append({"n": n, "board": item["board"], "key": item["key"], **got, **fields_, "sources": {**sources, "layout": item["expected"]}})
    (folder / "labels.jsonl").write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in labels))
    new = vocabulary(labels, known)
    (folder / "new-legends.jsonl").write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in new))
    (folder / "third.txt").write_text("".join(f"{n}\n" for n in waiting))
    print(json.dumps({"keys": len(rows), **tally, "waitingForBoardView": len(waiting), "newLegends": len(new)}))


def score(a):
    folder = Path(a.items)
    truth = {r["n"]: r for r in map(json.loads, (folder / "truth.jsonl").open())}
    labels = [json.loads(line) for line in (folder / "labels.jsonl").open()]
    confirmed = [r for r in labels if r["status"] == "confirmed"]
    wrong = [{"n": r["n"], "board": r["board"], "key": r["key"], "label": r["value"], "truth": truth[r["n"]]}
             for r in confirmed if not same_reading(r["value"], truth[r["n"]])
             or (a.style and not same_spelling(r["value"], truth[r["n"]]))]
    for reader in (*READERS, THIRD):                         # each reader alone, sure or not, for the record
        reads = readings(folder, reader)
        if reads:
            right = sum(same_reading(reads[n], truth[n]) for n in reads if n in truth)
            print(f"{reader}: {len(reads)} read, {right / len(reads):.3f} right as sets")
    out = {"keys": len(labels), "confirmed": len(confirmed), "coverage": round(len(confirmed) / max(1, len(labels)), 4),
           "wrong": len(wrong), "byStatus": {s: sum(r["status"] == s for r in labels) for s in ("confirmed", "uncertain", "waiting")}}
    print(json.dumps(out))
    (folder / "score.json").write_text(json.dumps({**out, "wrongLabels": wrong}, indent=1, ensure_ascii=False) + "\n")
    for w in wrong:
        print("WRONG", w["n"], w["board"], w["key"], legend_set(w["label"])[1], "truth", legend_set(w["truth"])[1])


def main():
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="step", required=True)
    i = sub.add_parser("items")
    i.add_argument("--references", action="store_true", help="the public reference keys named in --sample (board, key)")
    i.add_argument("--sample")
    i.add_argument("--judged", help="a pseudo-labels folder (judged.jsonl); --list names the keys (board, key)")
    i.add_argument("--list")
    i.add_argument("--out", required=True)
    s = sub.add_parser("sheets")
    s.add_argument("--items", required=True)
    s.add_argument("--view", choices=("row", "board"), default="row")
    s.add_argument("--only", help="a file of key numbers (third.txt for the board view)")
    p = sub.add_parser("prompt")
    p.add_argument("--items", required=True)
    p.add_argument("--reader", required=True)
    p.add_argument("--view", choices=("row", "board"), default="row")
    p.add_argument("--sheets", required=True, help="first-last sheet, 1-based")
    p.add_argument("--style", action="store_true", help="read how the board spells the key (STYLE_EXTRA)")
    t = sub.add_parser("settle")
    t.add_argument("--items", required=True)
    t.add_argument("--style", action="store_true", help="the readers must spell main and shift alike (same_spelling)")
    c = sub.add_parser("score")
    c.add_argument("--items", required=True)
    c.add_argument("--style", action="store_true", help="a label is also wrong when it spells main or shift otherwise")
    a = ap.parse_args()
    {"items": items, "sheets": sheets, "prompt": prompt, "settle": settle, "score": score}[a.step](a)


if __name__ == "__main__":
    main()
