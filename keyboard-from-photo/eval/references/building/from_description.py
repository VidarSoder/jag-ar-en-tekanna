"""A keyboard/1 description -> the builder's input (model.build's `ref`). This is the only way in:
the hand-made references go through it, and so will the reading model's output, so a description
alone builds the same keyboard, legends, colours, internals and animation.

    ref = to_ref(description)
    points, tris, mats, uvs, atlas = model.build(ref)

What it reads, all keyboard/1 fields:
  keys[]                     place and size (u), legend (and legend.layout, legend.worn), role and
                             colour (key_colours: own, else the role's group, else alpha), state,
                             pressed (drawn at the bottom of its travel)
  keycaps.profile            the cap shape from keycap-profiles.json, or keycaps.profileGeometry
  keycaps.colourway          cap and legend colours per role group
  case.heightMm              front and back height (mm)
  case.bezelMm               the border round the key grid (mm), which places the case's outline
  case.cornerRadiusMm, case.keySinkMm, case.colour, case.finish
  internals                  the mechanism and its build (internals.py)
Where a field is missing the defaults below are used; a description from a photo should say which
of its values are assumed (provenance), as the references do.
"""

PITCH = 19.05
DEFAULTS = {"heightMm": {"front": 18.0, "back": 26.0}, "bezelMm": 8.0, "cornerRadiusMm": 7.0,
            "keySinkMm": 3.0, "legend": "#e6e6e6"}


# keyboard/1's colourway fallback (key.role): these groups use the modifier colours when the set
# has none of their own, and modifier and accent use alpha's.
FALLBACK = {"function": "modifier", "nav": "modifier", "numpad": "modifier", "macro": "modifier", "media": "modifier",
            "thumb": "modifier", "system": "modifier", "space": "modifier", "modifier": "alpha", "accent": "alpha"}


def key_colours(kb, key):
    """A key's cap and legend colours (#rrggbb): its own (key.colour), else its role's group in the
    colourway, else down the fallback chain to alpha, else the defaults."""
    way = kb.get("keycaps", {}).get("colourway") or {}
    own = key.get("colour") or {}
    chain, role = [], key.get("role", "alpha")
    while role and role not in chain:
        chain.append(role)
        role = FALLBACK.get(role)
    if "alpha" not in chain:
        chain.append("alpha")
    pick = lambda field: own.get(field) or next((way[g][field] for g in chain if (way.get(g) or {}).get(field)), None)
    return pick("cap") or "#e8e8e8", pick("legend") or DEFAULTS["legend"]


def key_rects(key):
    """A key's slots on the grid (u): one, or two for an ISO Enter or other stepped key."""
    rects = [(key["x"], key["y"], key.get("w", 1), key.get("h", 1))]
    if "x2" in key:
        rects.append((key["x"] + key["x2"], key["y"] + key["y2"], key["w2"], key["h2"]))
    return rects


def key_grid(keys):
    """The key grid's bounds (u): left, top, right, bottom."""
    rects = [r for k in keys for r in key_rects(k)]
    return (min(x for x, _, _, _ in rects), min(y for _, y, _, _ in rects),
            max(x + w for x, _, w, _ in rects), max(y + h for _, y, _, h in rects))


def bezel_of(keys, extent_u, pitch=PITCH):
    """The border (mm) between the key grid and a case outline given in u (left, back, right, front)."""
    gx0, gy0, gx1, gy1 = key_grid(keys)
    left, back, right, front = extent_u
    return {"left": round((gx0 - left) * pitch, 2), "top": round((gy0 - back) * pitch, 2),
            "right": round((right - gx1) * pitch, 2), "bottom": round((front - gy1) * pitch, 2)}


def to_ref(kb, pitch=PITCH):
    """The builder's input from a keyboard/1 description."""
    case = kb.get("case", {})
    gx0, gy0, gx1, gy1 = key_grid(kb["keys"])
    bezel = {side: (case.get("bezelMm") or {}).get(side) for side in ("left", "top", "right", "bottom")}
    bezel = {side: DEFAULTS["bezelMm"] if v is None else v for side, v in bezel.items()}
    height = {**DEFAULTS["heightMm"], **{k: v for k, v in (case.get("heightMm") or {}).items() if v is not None}}
    alpha = (kb.get("keycaps", {}).get("colourway") or {}).get("alpha") or {}
    sink = case.get("keySinkMm")
    drawing = {}
    for i, key in enumerate(kb["keys"]):
        legend = key.get("legend") or {}
        drawing[str(i)] = {"style": legend.get("layout", "center"), **({"worn": legend["worn"]} if "worn" in legend else {})}
    return {
        "keyboard": kb,
        "pitchMm": pitch,
        "case": {"extentU": [gx0 - bezel["left"] / pitch, gy0 - bezel["top"] / pitch,
                             gx1 + bezel["right"] / pitch, gy1 + bezel["bottom"] / pitch],
                 "frontHeightMm": height["front"], "backHeightMm": height["back"],
                 "cornerRadiusMm": case.get("cornerRadiusMm") or DEFAULTS["cornerRadiusMm"],
                 "keySinkMm": DEFAULTS["keySinkMm"] if sink is None else sink},
        "legendColour": alpha.get("legend") or DEFAULTS["legend"],
        "legendDrawing": drawing,
    }
