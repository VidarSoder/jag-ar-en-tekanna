"""More kinds of caps for the key finder (training/keys/finder.py), on pass 2's boards from FIRST_SEED: the finder
must point out every key whatever is on it, and sets A-F carry personal caps on about 3 % of keys (2026-11-02,
keys/finder-variety.py). A share of boards here gets one cap theme over many of its keys:

- custom: most caps carry a word, initials, a number or an icon in some typeface, place and size;
- icons: every alpha cap one picture, no letter;
- blank: no legend on any cap;
- rainbow: every cap its own colour;
- artisans: several artisan caps; stickers: many caps under a picture sticker;
- worn: a used board, a third to two thirds of its legends rubbed off, shiny and dirty caps;

and, independently, odd cap shapes: a stepped Caps Lock (1.25u top on a 1.75u step), the space bar split in two
or three, and knobs in key places. Displays in caps are not drawn by the builder, so they are not here.

Its own random stream, as personalise.py's, so every other draw of a seed stays as it was, and only from
FIRST_SEED (beyond set E's seeds 300000-399999): every board drawn before redraws as it was. A key key_traits or
personalise changed is left alone, as are turned keys; a product's keys (no ISO position or id) are found by their
place (patch `at`).
"""

import random

from personalise import ARTISANS, CORNERS, FAMILIES, ICONS, LOGOS, PAPERS, PLACES, blank, colour, ink_on, word

FIRST_SEED = 600000
THEME_SHARE = 0.6                                             # of pass 2's boards from FIRST_SEED
THEMES = {"custom": 3, "icons": 2, "blank": 1, "rainbow": 2, "artisans": 1, "stickers": 1, "worn": 2}
SHAPE_SHARE = 0.4
# The space bar in two or three, as split-space boards come (u, left to right; the same span as the bar).
SPLITS = [[0.36, 0.64], [0.5, 0.5], [0.44, 0.56], [0.36, 0.16, 0.48], [0.4, 0.2, 0.4]]
SYMBOLS = list("!?#&@*+=%$<>/~^") + ["<3", ":)", "->", "<-", "OK", "ON", "x2", "Fn", "Hi"]


def glyph(rand, k):
    """One custom glyph for cap k: text in some typeface, or an icon."""
    if rand.random() < 0.45:
        return {"icon": rand.choice(LOGOS if rand.random() < 0.15 else ICONS), "size": rand.choice(["small", "normal", "large", "large"]),
                **({"pos": rand.choice(PLACES)} if rand.random() < 0.3 else {})}
    text = rand.choice(SYMBOLS) if rand.random() < 0.2 else word(rand, (k.get("w") or 1) >= 1.5)
    font = rand.choice(FAMILIES)
    return {"text": text.upper() if font == "condensed" else text, "pos": rand.choice(PLACES),
            "size": rand.choices(["small", "normal", "large"], [1, 3, 3])[0], "font": font}


def finder_variety(seed, kb, keys, taken):
    """The board's cap theme and odd shapes: patch entries for keys (applied after every other patch).
    keys: the expanded keys; taken: the ISO positions and ids other patches already changed."""
    if seed < FIRST_SEED:
        return []
    rand = random.Random(f"finder {seed}")
    entries = {}

    def name(k):                                              # a product's keys have no ISO position or id: their place
        return k.get("iso") or k.get("id") or ("x" in k and "y" in k and f"{k['x']},{k['y']}")

    def at(k):
        if k.get("iso") or k.get("id"):
            return {"iso": k["iso"]} if k.get("iso") else {"id": k["id"]}
        return {"at": [k["x"] + (k.get("w") or 1) / 2, k["y"] + (k.get("h") or 1) / 2]}

    def put(k, **fields):
        entry = entries.setdefault(name(k), at(k))
        for f, v in fields.items():
            entry[f] = {**entry[f], **v} if f == "legend" and f in entry else v

    free = [k for k in keys if name(k) and name(k) not in taken and not k.get("r") and k.get("kind", "key") == "key"
            and k.get("state", "complete") == "complete"]
    one_u = lambda k: (k.get("w") or 1) == 1 and (k.get("h") or 1) == 1   # noqa: E731
    if rand.random() < SHAPE_SHARE:
        shapes = rand.sample(["stepped", "split-space", "knobs"], rand.choice([1, 1, 2, 3]))
        caps = next((k for k in free if k.get("id") == "caps" and (k.get("w") or 1) == 1.75), None)
        if "stepped" in shapes and caps:                      # KLE's stepped Caps Lock: the top 1.25u, the step 1.75u
            put(caps, w=1.25, x2=0, y2=0, w2=1.75, h2=1, stepped=True)
            free.remove(caps)
        space = next((k for k in free if k.get("role") == "space" and (k.get("w") or 1) >= 5 and not k.get("x2")), None)
        if "split-space" in shapes and space and "x" in space and "y" in space:
            parts = rand.choice(SPLITS)
            put(space, remove=True)
            x = space["x"]
            for n, share in enumerate(parts):
                w = round(share * space["w"] * 4) / 4         # quarter keys, the last one takes what is left
                w = space["x"] + space["w"] - x if n == len(parts) - 1 else w
                entries[f"space-{n}"] = {"id": f"space-{n}", "x": x, "y": space["y"], "w": w, "h": space.get("h") or 1,
                                         "role": "space", "legend": {"main": ""}}
                x += w
            free.remove(space)
        if "knobs" in shapes:                                 # knobs in the top row's right end, or anywhere
            row0 = min((k["y"] for k in free if "y" in k), default=None)
            right = sorted((k for k in free if one_u(k) and k.get("y") == row0), key=lambda k: -k.get("x", 0))
            pool = right[:3] if right and rand.random() < 0.6 else [k for k in free if one_u(k)]
            for k in rand.sample(pool, min(len(pool), rand.choice([1, 1, 2, 3]))):
                put(k, kind="encoder")
                free.remove(k)
    if rand.random() >= THEME_SHARE:
        return list(entries.values())
    theme = rand.choices(list(THEMES), list(THEMES.values()))[0]
    rand.shuffle(free)
    if theme == "custom":                                     # most caps their owner's own print, in one or a few cap colours
        caps = [colour(rand) for _ in range(rand.choice([1, 2, 3]))] if rand.random() < 0.6 else None
        for k in free[:int(len(free) * rand.uniform(0.4, 0.95))]:
            cap = rand.choice(caps) if caps else None
            put(k, legend={**blank(k.get("legend")), "glyphs": [glyph(rand, k)] + ([glyph(rand, k)] if rand.random() < 0.15 else [])},
                capSwap={"kind": "other-set"}, **({"colour": {"cap": cap, "legend": ink_on(rand, cap)}} if cap else {}))
    elif theme == "icons":                                    # a picture on every alpha cap, none on the modifiers
        for k in free:
            if (k.get("role") or "alpha") == "alpha":
                put(k, legend={**blank(k.get("legend")), "glyphs": [{"icon": rand.choice(ICONS), "size": rand.choice(["normal", "large"])}]},
                    capSwap={"kind": "other-set"})
    elif theme == "blank":                                    # a blank set: no legend anywhere
        for k in free:
            if (k.get("legend") or {}).get("main"):
                put(k, legend=blank(k.get("legend")), capSwap={"kind": "blank"})
    elif theme == "rainbow":                                  # every cap its own colour (a gradient set, or random)
        hue, step = rand.random(), rand.uniform(0.005, 0.03)
        for n, k in enumerate(sorted(free, key=lambda k: (k.get("y", 0), k.get("x", 0)))):
            cap = colour(rand) if rand.random() < 0.5 else colour(random.Random(f"{hue + n * step:.4f}"))
            put(k, colour={"cap": cap, "legend": ink_on(rand, cap)}, capSwap={"kind": "other-set"})
    elif theme == "artisans":
        for k in [k for k in free if one_u(k)][:rand.randint(3, 10)]:
            shape = rand.choice(ARTISANS)
            pic = [{"icon": rand.choice(ICONS), "size": "large"}] if rand.random() < 0.6 else []
            put(k, artisan={"shape": shape, **({"heightMm": round(rand.uniform(10, 18), 1)} if rand.random() < 0.4 else {})},
                colour={"cap": colour(rand)}, capSwap={"kind": "artisan"}, material="resin",
                legend={**blank(k.get("legend")), **({"glyphs": pic} if pic else {})})
    elif theme == "stickers":
        for n, k in enumerate(free[:rand.randint(5, 25)]):
            paper = rand.choice(PAPERS)
            pic = {"icon": rand.choice(ICONS + LOGOS)} if rand.random() < 0.7 else {"text": word(rand, False)}
            put(k, marks=[{"kind": "sticker", "at": [round(rand.uniform(0.4, 0.6), 2), round(rand.uniform(0.4, 0.6), 2)],
                           "size": round(rand.uniform(0.6, 1.05), 2), "colour": paper, "ink": ink_on(rand, paper),
                           "shape": rand.choice(["rect", "round"]), "seed": seed + 300 + n, **pic}])
    else:                                                     # worn: legends rubbed off, caps shiny and dirty where hands go
        for n, k in enumerate(free[:int(len(free) * rand.uniform(0.3, 0.7))]):
            marks = [{"kind": m, "at": [round(rand.uniform(0.3, 0.7), 2), round(rand.uniform(0.3, 0.7), 2)], "size": round(rand.uniform(0.4, 0.9), 2),
                      "opacity": round(rand.uniform(0.4, 1), 2), "seed": seed + 600 + n} for m in rand.sample(["shine", "dirt", "discoloration"], rand.choice([0, 1, 1, 2]))]
            put(k, **({"legend": {"worn": rand.choice(["all", "main", "all"])}} if (k.get("legend") or {}).get("main") else {}),
                **({"marks": marks} if marks else {}))
    if theme in ("custom", "blank", "rainbow") and rand.random() < 0.3:   # and a corner icon on a few, as people add
        for k in [k for k in free if name(k) not in entries][:rand.randint(1, 4)]:
            put(k, legend={"glyphs": [{"icon": rand.choice(ICONS), "pos": rand.choice(CORNERS), "size": "small"}]})
    return list(entries.values())
