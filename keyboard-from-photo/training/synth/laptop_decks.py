"""Laptop decks and home computers for the teacher's boards, from FIRST_SEED. The references (eval/references) draw a
laptop as its whole top case: the keys, a palm rest with the trackpad, the sides (MacBook Pro 15", 2006: 117 mm of
palm rest, 42-46 mm sides), and a home computer as the whole computer round its keys (Apple II, Commodore 64, BBC
Micro). Their gold masks and corners are that case. The renders drew MacBooks with 6-20 mm round the keys and no home
computer case, so on 2026-11-14 t7's corners on the 7 laptop and 4 computer references landed between the keys and the
case's edge (quad IoU 0.75 and 0.73, built model 0.57 and 0.64; the standalone boards 0.90 and 0.85).

In the seed ranges RANGES, a share of the boards are drawn as one of them (drawn); everywhere from FIRST_SEED their
cases (dress) and what is printed on them (place) follow:

- a laptop: a MacBook (Apple's layouts and look, apple_look in describe.py) or another maker's (a 75 % or full-size
  layout, chiclet keys framed in a black, grey, silver or white deck), its palm rest 70-130 mm deep with a trackpad
  (a slightly lighter or darker panel, as a decal: the builder prints it on the case top) and, on some, speaker
  grilles beside the keys;
- a home computer: its keyboard at the front of the computer's case, the case deep behind it (Apple II, IIe, III),
  or round it (Commodore 64's bread bin, BBC Micro, IIc), in the computers' beige, brown or black.

Its own random streams, and only from FIRST_SEED: every board drawn before redraws as it was.
"""

import random

FIRST_SEED = 1_400_000
RANGES = ((1_400_000, 1_500_000),)                   # the sets that lean to them (synth512h)
LAPTOP_SHARE = 0.35                                  # of the boards in RANGES
COMPUTER_SHARE = 0.12
APPLE_LAPTOP = 0.55                                  # of the laptops: MacBooks
MACBOOKS = ["catalog:apple-macbook-ansi", "catalog:apple-macbook-iso"]
OTHER_LAPTOPS = [("qmk:75_ansi", 4), ("qmk:75_iso", 2), ("qmk:fullsize_ansi", 2), ("qmk:fullsize_iso", 1), ("qmk:65_ansi", 1)]
LAPTOP_LOOKS = [("#1e1f22", "#141416", "#e6e6e6"), ("#3a3b3f", "#1c1c1e", "#e6e6e6"), ("#c4c6c9", "#1c1c1e", "#e6e6e6"),
                ("#c4c6c9", "#d9dadc", "#2a2a2c"), ("#e8e8e6", "#f4f4f2", "#3a3a3c")]       # deck, caps, legends
COMPUTERS = {"catalog:apple-ii-plus": "behind", "catalog:apple-iie": "behind", "catalog:apple-iie-platinum": "behind",
             "catalog:apple-iii": "behind", "catalog:apple-iic": "round", "catalog:commodore-64": "breadbin",
             "catalog:bbc-micro": "round"}
COMPUTER_CASES = ["#cbbf9f", "#d8cfb4", "#bfb39a", "#6b5a48", "#2b2a28", "#e3dccb"]


def drawn(seed, look):
    """What this seed's board is drawn as: None, or {"kind": "laptop" | "computer", "ref": layout, "apple": a MacBook}.
    Only unnamed boards (look None) in RANGES."""
    if look or not any(a <= seed < b for a, b in RANGES):
        return None
    rand = random.Random(f"laptop deck {seed}")
    roll = rand.random()
    if roll < LAPTOP_SHARE:
        if rand.random() < APPLE_LAPTOP:
            return {"kind": "laptop", "ref": rand.choice(MACBOOKS), "apple": True}
        refs, weights = zip(*OTHER_LAPTOPS)
        return {"kind": "laptop", "ref": rand.choices(refs, weights)[0], "apple": False}
    if roll < LAPTOP_SHARE + COMPUTER_SHARE:
        return {"kind": "computer", "ref": rand.choice(sorted(COMPUTERS)), "apple": False}
    return None


def dress(seed, deck, case, colours):
    """The case (describe.py's case dict, in place) as a laptop deck's or a computer's; colours (in place) for another
    maker's laptop. Returns the profile and build the keys take (None: as drawn)."""
    rand = random.Random(f"laptop dress {seed}")
    if deck["kind"] == "laptop":
        if not deck["apple"]:                         # another maker's: chiclet keys framed in the deck
            body, cap, legend = rand.choice(LAPTOP_LOOKS)
            colours.update({"case": body, "alphaCap": cap, "modifierCap": cap, "alphaLegend": legend, "modifierLegend": legend})
            case.update({"colour": body, "finish": rand.choice(["matte", "matte", "brushed"]),
                         "material": rand.choice(["plastic", "aluminium"]), "keyExposure": "framed",
                         "keySinkMm": round(rand.uniform(0.3, 1.2), 1), "cornerRadiusMm": round(rand.uniform(3, 10), 1)})
        front = rand.uniform(7, 16)
        side = rand.uniform(12, 48)
        case["heightMm"] = {"front": round(front, 1), "back": round(front + rand.uniform(0, 4), 1)}
        case["bezelMm"] = {"left": round(side, 1), "right": round(side + rand.uniform(-3, 3), 1),
                           "top": round(rand.uniform(8, 28), 1), "bottom": round(rand.uniform(70, 130), 1)}
        return ("chiclet", "scissor-membrane")
    how = COMPUTERS[deck["ref"]]
    case.update({"colour": rand.choice(COMPUTER_CASES), "finish": "matte", "material": "plastic", "keyExposure": "framed",
                 "keySinkMm": round(rand.uniform(1.5, 5), 1), "cornerRadiusMm": round(rand.uniform(2, 12), 1)})
    if how == "behind":                               # the computer behind its keyboard (Apple II): deep at the back
        side, front = rand.uniform(15, 45), rand.uniform(30, 55)
        bezel = {"left": side, "right": side, "top": rand.uniform(120, 260), "bottom": rand.uniform(12, 35)}
        height = (front, front + rand.uniform(30, 70))
    elif how == "breadbin":                           # the Commodore 64: a wedge round its keys
        side, front = rand.uniform(15, 35), rand.uniform(25, 40)
        bezel = {"left": side, "right": side + rand.uniform(0, 25), "top": rand.uniform(30, 70), "bottom": rand.uniform(30, 60)}
        height = (front, front + rand.uniform(25, 45))
    else:                                             # round its keys (BBC Micro, Apple IIc)
        side, front = rand.uniform(15, 50), rand.uniform(25, 45)
        bezel = {"left": side, "right": side, "top": rand.uniform(40, 110), "bottom": rand.uniform(15, 40)}
        height = (front, front + rand.uniform(15, 45))
    case["bezelMm"] = {k: round(v, 1) for k, v in bezel.items()}
    case["heightMm"] = {"front": round(height[0], 1), "back": round(height[1], 1)}
    return None


def place(seed, deck, kb, full, pitch_mm):
    """What the deck shows outside the keys (kb["case"]["decals"]) and the form's integration. full: the expanded
    description (its keys give the key area, u from the top-left); pitch_mm: the layout's key pitch."""
    kb["form"]["integration"] = deck["kind"]
    if deck["kind"] != "laptop":
        return
    rand = random.Random(f"laptop place {seed}")
    keys = full["keys"]
    width = max(k.get("x", 0) + k.get("w", 1) for k in keys) * pitch_mm
    depth = max(k.get("y", 0) + k.get("h", 1) for k in keys) * pitch_mm
    bez = kb["case"]["bezelMm"]
    case_w = bez["left"] + width + bez["right"]
    palm = bez["bottom"]
    pad_d = min(rand.uniform(55, 105), palm - 14)
    pad_w = min(rand.uniform(1.3, 1.9) * pad_d, width * 0.8)
    centre = bez["left"] + width / 2 + (rand.uniform(-0.12, 0) * width if rand.random() < 0.3 else 0)   # some sit under the space bar
    shade = rand.choice([-0.06, -0.04, 0.03, 0.05])
    decals = [{"kind": "other", "atMm": [round(centre, 1), round(palm / 2 + rand.uniform(-4, 6), 1)],
               "sizeMm": [round(pad_w, 1), round(pad_d, 1)], "background": shaded(kb["case"]["colour"], shade)}]
    if bez["left"] > 30 and rand.random() < 0.4:      # speaker grilles beside the keys
        grille = shaded(kb["case"]["colour"], -0.12)
        for x in (bez["left"] / 2, case_w - bez["right"] / 2):
            decals.append({"kind": "other", "atMm": [round(x, 1), round(palm + depth / 2, 1)],
                           "sizeMm": [round(min(bez["left"], bez["right"]) * 0.7, 1), round(depth * 0.85, 1)], "background": grille})
    kb["case"]["decals"] = (kb["case"].get("decals") or []) + decals


def shaded(hex_colour, by):
    """A colour a little lighter (by > 0) or darker."""
    rgb = [min(255, max(0, round(int(hex_colour[i:i + 2], 16) + by * 255))) for i in (1, 3, 5)]
    return "#" + "".join(f"{v:02x}" for v in rgb)
