"""What people put on their own keyboards, for pass 2's boards (docs/gameplan.md 7b): a share of boards
gets some of custom legends (short words, initials, numbers) in other typefaces, sizes and places;
icons on caps (a whole cap's picture, or a small one beside the set's legend); stickers with a picture
on caps and on the case's border; caps in colours of their own, or a group of caps (a row, the
modifiers, WASD, the arrows) from another set, in its own colours, typeface and sometimes profile; and
artisan caps (dome, block, cylinder, gem) with a picture or none. All of it is keyboard/1 (legend
glyphs and font, marks with icon/text/ink, case decals with icon and background, colour, profile,
artisan, capSwap), so the builder draws it and key_labels says it.

Its own random stream, so the rest of a seed's board is unchanged, and only from FIRST_SEED (after set
C's seeds): every board drawn before redraws as it was. A key key_traits changed is left alone (one
difference per key), as are keys found by legend (a product's) and turned keys.
"""

import colorsys
import random

FIRST_SEED = 220000
SHARE = 0.55                                                  # of pass 2's boards, from FIRST_SEED
FAMILIES = ["sans", "serif", "mono", "rounded", "condensed", "script", "pixel", "blackletter", "hand"]
WORDS = ["GG", "AFK", "OK", "NO", "YES", "WIN", "LOL", "BRB", "GO", "ZZZ", "HI", "HEJ", "FN", "HYPR", "MEH", "TAB", "MOD",
         "CODE", "PLAY", "STOP", "MUTE", "BOSS", "OOPS", "NOPE", "WOW", "CAT", "KAFFE", "HELLO", "LOVE", "GAME", "MACRO",
         "UNDO", "COPY", "PASTE", "SAVE", "QUIT", "RUN", "BUILD", "MAX", "ANNA", "ERIK", "LEO", "MIA", "OLA", "NOAH", "ELSA",
         "home", "esc", "nope", "yolo", "meow", "zen", "uwu", "ok", "lol", "kbd", "pew", "hax", "boop", "coffee", "beep"]
# Icons people put on caps (data/fonts/icons.json names): the whole picture on a cap, a small one beside
# a legend, a sticker's picture, an artisan's.
ICONS = ["heart", "star", "skull", "ghost", "cat", "dog", "paw", "dragon", "frog", "fish", "crow", "dove", "spider", "otter",
         "horse", "hippo", "kiwi-bird", "bug", "rocket", "user-astronaut", "robot", "gamepad", "dice", "chess-knight",
         "puzzle-piece", "trophy", "crown", "gem", "bolt", "fire", "moon", "sun", "cloud", "snowflake", "rainbow", "leaf",
         "tree", "seedling", "clover", "music", "headphones", "guitar", "play", "pause", "volume-high", "volume-xmark",
         "microphone", "house", "gear", "lock", "key", "power-off", "wifi", "globe", "fingerprint", "eye", "brain",
         "hand-peace", "thumbs-up", "face-smile", "face-grin", "face-grin-tongue", "face-surprise", "face-angry",
         "face-laugh-squint", "mug-hot", "pizza-slice", "burger", "ice-cream", "cookie", "carrot", "lemon", "apple-whole",
         "cake-candles", "beer-mug-empty", "gift", "bomb", "shield-halved", "peace", "yin-yang", "infinity", "atom", "flask",
         "magnet", "wand-magic-sparkles", "hat-wizard", "radiation", "biohazard", "recycle", "battery-full", "plug",
         "microchip", "floppy-disk", "terminal", "code", "keyboard", "computer-mouse", "camera", "envelope", "paper-plane",
         "anchor", "ship", "plane", "car", "bicycle", "palette", "paintbrush", "pen", "scissors", "lightbulb", "compass",
         "arrow-up", "arrow-down", "arrow-left", "arrow-right", "caret-up", "caret-down", "caret-left", "caret-right",
         "check", "xmark", "question", "at", "hashtag", "poo", "circle", "square", "diamond", "mountain", "water"]
LOGOS = ["windows-logo", "apple-logo", "linux-logo", "ubuntu-logo", "debian-logo", "fedora-logo", "redhat-logo", "github-logo",
         "steam-logo", "playstation-logo", "xbox-logo", "discord-logo", "android-logo", "raspberry-pi-logo", "python-logo",
         "rust-logo", "docker-logo", "firefox-logo", "chrome-logo", "spotify-logo", "twitch-logo", "reddit-logo"]
PLACES = ["center"] * 6 + ["top-left", "top-center", "top-right", "center-left", "center-right", "bottom-left", "bottom-center", "bottom-right"]
CORNERS = ["top-right", "bottom-right", "bottom-left", "top-left"]
ARTISANS = ["dome", "block", "cylinder", "gem"]
PAPERS = ["#f4f1e8", "#ffffff", "#f0c020", "#e83030", "#2070e0", "#20a050", "#f080b0", "#202020", "#9050d0", "#f08020"]


def hexof(rgb):
    return "#" + "".join(f"{max(0, min(255, round(c * 255))):02x}" for c in rgb)


def colour(rand, light=None):
    """A cap colour of someone's choosing: any hue, from pastel to deep; light True / False keeps it so."""
    l = rand.uniform(0.62, 0.9) if light else rand.uniform(0.12, 0.45) if light is False else rand.uniform(0.15, 0.88)
    return hexof(colorsys.hls_to_rgb(rand.random(), l, rand.uniform(0.25, 0.95)))


def luminance(hex_colour):
    r, g, b = (int(hex_colour[i:i + 2], 16) / 255 for i in (1, 3, 5))
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def ink_on(rand, cap):
    """A legend or ink colour that reads on `cap`: near white or near black, now and then a colour."""
    if rand.random() < 0.2:                                    # a colour, if it stands out from the cap
        ink = colour(rand, light=luminance(cap) < 0.5)
        if abs(luminance(ink) - luminance(cap)) > 0.4:
            return ink
    return hexof([rand.uniform(0.86, 0.98)] * 3) if luminance(cap) < 0.5 else hexof([rand.uniform(0.04, 0.2)] * 3)


def blank(legend):
    """The patch fields that clear the set's legend from a cap (a patch merges into the key's legend)."""
    out = {f: "" for f in ("main", "shift", "altgr", "altgrShift", "front") if f in (legend or {})}
    if (legend or {}).get("extra"):
        out["extra"] = []
    return {"main": "", **out}


def word(rand, wide):
    """A custom legend: a word, initials or a number; long ones only on wide keys."""
    roll = rand.random()
    if roll < 0.55:
        pool = [w for w in WORDS if len(w) <= (6 if wide else 3)]
        return rand.choice(pool)
    if roll < 0.8:
        return "".join(rand.choice("ABCDEFGHIJKLMNOPRSTUVWÅÄÖ") for _ in range(rand.choice([1, 2, 2, 3]))) + (rand.choice(["", "."]) if wide else "")
    return rand.choice(["1", "2", "3", "7", "13", "21", "42", "64", "69", "99", "101", "404", "007", "1337", str(rand.randint(0, 9999))])


def text_glyph(rand, text):
    """A custom legend's glyph; in the condensed face (capitals only) its text as it prints, in capitals."""
    font = rand.choice(FAMILIES)
    return {"text": text.upper() if font == "condensed" else text, "pos": rand.choice(PLACES),
            "size": rand.choices(["small", "normal", "large"], [1, 3, 3])[0], "font": font}


def case_room(kb, keys, pitch):
    """The case's border round the keys where a sticker fits (mm from the case's left and front edges):
    [(x0, y0, x1, y1)] for the back, front, left and right borders that are at least 9 mm deep."""
    bezel = kb["case"]["bezelMm"]
    placed = [k for k in keys if "x" in k and "y" in k and not k.get("r")]
    if not placed:
        return []
    x0, y0 = min(k["x"] for k in placed), min(k["y"] for k in placed)
    x1, y1 = max(k["x"] + k.get("w", 1) for k in placed), max(k["y"] + k.get("h", 1) for k in placed)
    W = (x1 - x0) * pitch + bezel["left"] + bezel["right"]
    D = (y1 - y0) * pitch + bezel["top"] + bezel["bottom"]
    out = []
    for side, depth, box in [("top", bezel["top"], (0, D - bezel["top"], W, D)), ("bottom", bezel["bottom"], (0, 0, W, bezel["bottom"])),
                             ("left", bezel["left"], (0, 0, bezel["left"], D)), ("right", bezel["right"], (W - bezel["right"], 0, W, D))]:
        if depth >= 9:
            out.append(box)
    return out


def personalise(seed, kb, keys, taken, pitch=19.05):
    """The board's personal things: (patch entries for keys, case decals). keys: the expanded keys;
    taken: the ISO positions and ids key_traits already changed."""
    if seed < FIRST_SEED:
        return [], []
    rand = random.Random(f"personalise {seed}")
    if rand.random() >= SHARE:
        return [], []
    free = [k for k in keys if (k.get("iso") or k.get("id")) and (k.get("iso") or k.get("id")) not in taken and not k.get("r")
            and k.get("role") != "space" and (k.get("w") or 1) <= 2.75]
    rand.shuffle(free)
    entries, used = {}, set()

    def at(k):
        return {"iso": k["iso"]} if k.get("iso") else {"id": k["id"]}

    def take(n, want=lambda k: True):
        picked = [k for k in free if (k.get("iso") or k.get("id")) not in used and want(k)][:n]
        used.update(k.get("iso") or k.get("id") for k in picked)
        return picked

    def put(k, **fields):
        name = k.get("iso") or k.get("id")
        entry = entries.setdefault(name, at(k))
        for f, v in fields.items():
            entry[f] = {**entry[f], **v} if f == "legend" and f in entry else v

    one_u = lambda k: (k.get("w") or 1) == 1 and (k.get("h") or 1) == 1   # noqa: E731
    if rand.random() < 0.4:                                    # a group from another set: its colours, typeface, profile
        groups = {"modifiers": lambda k: k.get("role") == "modifier", "wasd": lambda k: k.get("iso") in ("D02", "C01", "C02", "C03"),
                  "arrows": lambda k: k.get("id") in ("up", "down", "left", "right"),
                  "fkeys": lambda k: k.get("role") == "function", "row": None}
        name = rand.choice(list(groups))
        if name == "row":
            ys = sorted({k["y"] for k in free if "y" in k})
            row = rand.choice(ys) if ys else None
            want = lambda k: k.get("y") == row                  # noqa: E731
        else:
            want = groups[name]
        cap = colour(rand)
        legend = ink_on(rand, cap)
        font = rand.choice([f for f in FAMILIES if f != "condensed"]) if rand.random() < 0.5 else None   # the set's own legends keep their case
        profile = rand.choice(["sa", "dsa", "xda", "cherry", "oem", "mt3", "kat"]) if rand.random() < 0.3 else None
        for k in take(16, want):
            put(k, colour={"cap": cap, "legend": legend}, capSwap={"kind": "other-set"},
                **({"legend": {"font": font}} if font and (k.get("legend") or {}).get("main") else {}), **({"profile": profile} if profile else {}))
    if rand.random() < 0.35:                                   # single caps in colours of their own
        for k in take(rand.randint(2, 12)):
            cap = colour(rand)
            put(k, colour={"cap": cap, "legend": ink_on(rand, cap)}, capSwap={"kind": "other-set"})
    if rand.random() < 0.45:                                   # custom legends: words, initials, numbers
        for k in take(rand.randint(1, 6)):
            cap = colour(rand) if rand.random() < 0.6 else None
            put(k, legend={**blank(k.get("legend")), "glyphs": [text_glyph(rand, word(rand, (k.get("w") or 1) >= 1.5))]},
                capSwap={"kind": "other-set"}, **({"colour": {"cap": cap, "legend": ink_on(rand, cap)}} if cap else {}))
    if rand.random() < 0.45:                                   # icons: a cap's whole picture, or one beside its legend
        for k in take(rand.randint(1, 5)):
            name = rand.choice(LOGOS) if k.get("id") in ("lgui", "rgui") or rand.random() < 0.15 else rand.choice(ICONS)
            g = {"icon": name, "size": rand.choice(["normal", "large", "large"])}
            if (k.get("legend") or {}).get("main") and rand.random() < 0.4:
                g = {"icon": name, "pos": rand.choice(CORNERS), "size": "small", **({"colour": colour(rand)} if rand.random() < 0.5 else {})}
                put(k, legend={"glyphs": [g]})
            else:
                cap = colour(rand) if rand.random() < 0.5 else None
                put(k, legend={**blank(k.get("legend")), "glyphs": [g]}, capSwap={"kind": "other-set"},
                    **({"colour": {"cap": cap, "legend": ink_on(rand, cap)}} if cap else {}))
    if rand.random() < 0.3:                                    # stickers on caps, with a picture, over the legend
        for n, k in enumerate(take(rand.randint(1, 4))):
            paper = rand.choice(PAPERS)
            pic = {"icon": rand.choice(ICONS + LOGOS)} if rand.random() < 0.7 else {"text": word(rand, False)}
            put(k, marks=[{"kind": "sticker", "at": [round(rand.uniform(0.45, 0.55), 2), round(rand.uniform(0.45, 0.55), 2)],
                           "size": round(rand.uniform(0.75, 1.05), 2), "colour": paper, "ink": ink_on(rand, paper),
                           "shape": rand.choice(["rect", "round"]), "seed": seed + 100 + n, **pic}])
    if rand.random() < 0.25:                                   # artisans: Esc most often
        for k in take(rand.choice([1, 1, 2]), lambda k: one_u(k) and (k.get("id") == "esc" or rand.random() < 0.15)) or take(1, one_u):
            shape = rand.choice(ARTISANS)
            pic = [{"icon": rand.choice(ICONS), "size": "large", **({"colour": colour(rand)} if rand.random() < 0.5 else {})}] \
                if rand.random() < (0.8 if shape == "dome" else 0.5) else []
            put(k, artisan={"shape": shape, **({"heightMm": round(rand.uniform(10, 16), 1)} if rand.random() < 0.3 else {})},
                colour={"cap": colour(rand)}, capSwap={"kind": "artisan"}, material="resin",
                legend={**blank(k.get("legend")), **({"glyphs": pic} if pic else {})})
    decals = []
    room = case_room(kb, keys, pitch)
    if room and rand.random() < 0.35:                          # stickers on the case's border
        for n in range(rand.randint(1, 3)):
            bx0, by0, bx1, by1 = rand.choice(room)
            side = min(bx1 - bx0, by1 - by0) * rand.uniform(0.55, 0.85)
            w = min(side * rand.choice([1.0, 1.0, 1.6, 2.4]), (bx1 - bx0) * 0.9)
            paper = rand.choice(PAPERS)
            pic = {"icon": rand.choice(ICONS + LOGOS)} if rand.random() < 0.6 else {"text": word(rand, True)}
            decals.append({"kind": "sticker", "atMm": [round(rand.uniform(bx0 + w / 2, bx1 - w / 2), 1), round(rand.uniform(by0 + side / 2, by1 - side / 2), 1)],
                           "sizeMm": [round(w, 1), round(side, 1)], "rotationDeg": round(rand.uniform(-20, 20), 1),
                           "background": paper, "colour": ink_on(rand, paper), **pic})
    return list(entries.values()), decals
