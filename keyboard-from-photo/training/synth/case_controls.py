"""Knobs, dials, rollers, scroll wheels and buttons on the case, off the key grid (keyboard/1 features.controls),
on pass 2's boards from FIRST_SEED: the one model must tell a key from what is not one (the owner, 2026-11-04: "have
knobs and other weird things be recognizable"). The builder draws these five (from-description.js controlsOf) and
the case reaches round them. Where real boards put them:

- a knob or a big dial at the top-right, beside or above the last column (Keychron Q, GMMK Pro, K65 Plus);
- a volume roller and a few media buttons in a strip above the top row's right end (G915, K95, BlackWidow);
- a dial or knob at the top-left, above or beside Esc;
- a knob or scroll wheel in a column left of the keys (macro boards).

Its own random stream, so every other draw of a seed stays as it was, and only from FIRST_SEED (the seeds before it
were drawn without): a product with its own controls, a split board and an Apple board are left as they are.
"""

import random

FIRST_SEED = 716000
SHARE = 0.55                                                 # of pass 2's boards from FIRST_SEED
SPOTS = {"top-right": 4, "strip": 4, "top-left": 2, "left": 1}


def grid(keys):
    """The key grid's bounds in u (left, top, right, bottom), turned keys left out."""
    plain = [k for k in keys if not k.get("r")]
    return (min(k.get("x", 0) for k in plain), min(k.get("y", 0) for k in plain),
            max(k.get("x", 0) + (k.get("w") or 1) for k in plain), max(k.get("y", 0) + (k.get("h") or 1) for k in plain))


def finish(rand):
    """A control's colour: the builder's aluminium (none given), dark, or a colour of its own."""
    roll = rand.random()
    if roll < 0.5:
        return {}
    if roll < 0.8:
        g = rand.randint(0x18, 0x40)
        return {"colour": f"#{g:02x}{g:02x}{g + 4:02x}"}
    return {"colour": "#" + "".join(f"{rand.randint(0x30, 0xe0):02x}" for _ in range(3))}


def case_controls(seed, keys, skip=False):
    """The controls this board gets (keyboard/1 features.controls entries), or []."""
    if seed < FIRST_SEED or skip or not keys:
        return []
    rand = random.Random(seed * 7919 + 8191)
    if rand.random() >= SHARE:
        return []
    x0, y0, x1, y1 = grid(keys)
    out = []
    picked = set(rand.sample(list(SPOTS), k=min(len(SPOTS), rand.choice([1, 1, 2, 2, 3]))))
    free = x1                                                 # where the strip above the right end may start
    for spot in (s for s in SPOTS if s in picked):          # top-right first, so the strip keeps clear of it
        if spot == "top-right":
            big = rand.random() < 0.3
            d = round(rand.uniform(30, 40) if big else rand.uniform(16, 26), 1)
            beside = rand.random() < 0.5                      # right of the last column, or above it
            x = x1 + d / 19.05 / 2 + rand.uniform(0.25, 0.5) if beside else x1 - d / 19.05 / 2 - rand.uniform(0, 0.4)
            y = y0 + d / 19.05 / 2 if beside else y0 - d / 19.05 / 2 - rand.uniform(0.25, 0.5)
            out.append({"kind": "dial" if big else "knob", "x": round(x, 2), "y": round(y, 2), "diameterMm": d, **finish(rand)})
            if not beside:
                free = x - d / 19.05 / 2 - 0.3
        elif spot == "strip":                                 # a roller and media buttons above the right end
            y = y0 - rand.uniform(0.6, 0.9)
            x = free - rand.uniform(0.1, 0.6)
            if rand.random() < 0.75:
                w = round(rand.uniform(0.9, 1.6), 2)
                out.append({"kind": "roller", "x": round(x - w / 2, 2), "y": round(y, 2), "w": w, "diameterMm": round(rand.uniform(14, 20), 1), **finish(rand)})
                x -= w + 0.3
            look = finish(rand)
            pill = rand.random() < 0.4
            for _ in range(rand.choice([0, 2, 3, 4])):
                w = round(rand.uniform(0.4, 0.6), 2)
                out.append({"kind": "button", "x": round(x - w / 2, 2), "y": round(y, 2), "w": w, **({"h": round(w * 0.6, 2)} if pill else {}), **look})
                x -= w + rand.uniform(0.15, 0.3)
        elif spot == "top-left":
            big = rand.random() < 0.5
            d = round(rand.uniform(28, 38) if big else rand.uniform(16, 24), 1)
            out.append({"kind": "dial" if big else "knob", "x": round(x0 + d / 19.05 / 2 + rand.uniform(0, 0.5), 2),
                        "y": round(y0 - d / 19.05 / 2 - rand.uniform(0.25, 0.5), 2), "diameterMm": d, **finish(rand)})
        else:                                                 # a column left of the keys
            kind = rand.choice(["knob", "knob", "scroll-wheel"])
            d = round(rand.uniform(16, 24), 1)
            out.append({"kind": kind, "x": round(x0 - d / 19.05 / 2 - rand.uniform(0.3, 0.6), 2), "y": round(y0 + rand.uniform(0.5, 2.0), 2),
                        "diameterMm": d, **({"w": round(rand.uniform(0.5, 0.8), 2)} if kind == "scroll-wheel" else {}), **finish(rand)})
    return out
