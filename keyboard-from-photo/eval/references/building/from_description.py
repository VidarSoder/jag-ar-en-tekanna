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
  case.decals                logos, text, labels, lights on the case (decals.py: from the photo when given)
  internals                  the mechanism and its build (internals.py)
Where a field is missing the defaults below are used; a description from a photo should say which
of its values are assumed (provenance), as the references do.
"""

import copy
import json
import math
from pathlib import Path

LIBRARY = Path(__file__).resolve().parents[3] / "description" / "layouts"
LAYOUTS = json.loads((LIBRARY / "layouts.json").read_text())["layouts"]
LEGENDS = json.loads((LIBRARY / "legends.json").read_text())
PRODUCTS = json.loads((LIBRARY / "products.json").read_text())["layouts"]   # boards outside the standard layouts
# The standard layout a form implies when a description names none (form.size, layout.standard).
BY_FORM = {("100", "ansi"): "qmk:fullsize_ansi", ("100", "iso"): "qmk:fullsize_iso", ("full-plus", "ansi"): "qmk:fullsize_ansi",
           ("full-plus", "iso"): "qmk:fullsize_iso", ("96", "ansi"): "qmk:fullsize_ansi", ("96", "iso"): "qmk:fullsize_iso",
           ("tkl", "ansi"): "qmk:tkl_ansi", ("tkl", "iso"): "qmk:tkl_iso", ("75", "ansi"): "qmk:75_ansi", ("75", "iso"): "qmk:75_iso",
           ("65", "ansi"): "qmk:65_ansi", ("65", "iso"): "qmk:65_iso", ("60", "ansi"): "qmk:60_ansi", ("60", "iso"): "qmk:60_iso",
           ("60", "hhkb"): "qmk:60_hhkb", ("40", "ansi"): "qmk:ortho_4x12", ("40", "ortholinear"): "qmk:ortho_4x12"}


class BuildError(ValueError):
    """A description the builder cannot make a keyboard from, and why (in plain words)."""


def language(kb):
    lang = ((kb.get("keycaps") or {}).get("legends") or {}).get("language") or "en-US"
    lang = LEGENDS["aliases"].get(lang, lang)
    if lang not in LEGENDS["byLanguage"]:
        lang = LEGENDS["aliases"].get(lang.split("-")[0], "en-US")
    return lang


def expand(kb):
    """The description with its full key array: its own keys when complete; else its layout.ref
    (or the standard layout its form implies, marked assumed) with the legends of its language,
    and its patch entries applied (each matched by iso position, id, the legend on a product layout
    without positions, or a point `at` inside a key:
    changed, removed with remove: true, or added when nothing matches). Returns (description,
    where the keys came from)."""
    keys = kb.get("keys") or []
    if keys and kb.get("keysMode", "complete") == "complete":
        if any("x" not in k or "y" not in k for k in keys):
            raise BuildError("some keys have no place on the key grid (x, y): devices placed by pose alone are not built yet")
        return kb, "keys"
    layout = kb.get("layout") or {}
    ref = layout.get("ref")
    origin = ref
    if ref in PRODUCTS:                                      # a product's own keys and the legends its caps print
        product = PRODUCTS[ref]
        base = copy.deepcopy(product["keys"])
        if not layout.get("pitchMm"):
            layout = {**layout, "pitchMm": {"x": product["pitchMm"], "y": product.get("pitchYMm", product["pitchMm"])}}
        features = kb.get("features") or {}
        if product.get("controls") and not features.get("controls"):   # its knobs and rollers off the key grid
            kb = {**kb, "features": {**features, "controls": [{k: v for k, v in c.items() if k != "source"} for c in product["controls"]]}}
        return _patched({**kb, "layout": layout}, base, keys), ref
    if ref not in LAYOUTS:
        form = (kb.get("form") or {})
        std = "hhkb" if "hhkb" in str(ref) else ("ortholinear" if form.get("arrangement") == "ortholinear" else layout.get("standard", "ansi"))
        ref = BY_FORM.get((form.get("size"), std)) or BY_FORM.get((form.get("size"), "ansi"))
        if not ref:
            raise BuildError(f"no key array: the layout {origin or 'is not named'} is not in the library and the form "
                             f"({form.get('size')}, {form.get('arrangement')}) implies no standard one")
        origin = f"{ref} (assumed from the form)"
    lang = language(kb)
    table, names = LEGENDS["byLanguage"][lang], LEGENDS["names"]
    base = []
    for key in copy.deepcopy(LAYOUTS[ref]):
        legend = table.get(key.get("iso", "")) or ({"main": names[key["id"]]} if key.get("id") in names else None)
        if legend and (legend.get("main") or len(legend) > 1):
            key["legend"] = dict(legend)
        base.append(key)
    return _patched(kb, base, keys), origin


def _patched(kb, base, keys):
    """The full key array `base` with the description's patch entries applied."""
    for entry in (keys if kb.get("keysMode") == "patch" else []):
        match = _match(base, entry)
        if match is not None and entry.get("remove"):
            base.remove(match)
        elif match is not None:
            for f, v in entry.items():
                if f in ("at", "remove"):
                    continue
                match[f] = {**match.get(f, {}), **v} if f == "legend" and isinstance(v, dict) else v
        elif not entry.get("remove") and "x" in entry and "y" in entry:
            base.append({f: v for f, v in entry.items() if f not in ("at", "remove")})
    return {**kb, "keys": base, "keysMode": "complete"}


def _match(keys, entry):
    for f in ("iso", "id"):
        if entry.get(f):
            hit = next((k for k in keys if k.get(f) == entry[f]), None)
            if hit is not None:
                return hit
    main = ((entry.get("legend") or {}).get("main") or "").lower()
    if main and not any(k.get("iso") for k in keys):        # a product layout has no ISO positions: by what the cap says
        hit = next((k for k in keys if ((k.get("legend") or {}).get("main") or "").lower() == main), None)
        if hit is not None:
            return hit
    if entry.get("at"):
        px, py = entry["at"]
        return next((k for k in keys if any(x <= px <= x + w and y <= py <= y + h for x, y, w, h in key_rects(k))), None)
    return None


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
    if any(f in key for f in ("x2", "y2", "w2", "h2")):         # a stepped key's second rectangle (KLE's defaults)
        rects.append((key["x"] + key.get("x2", 0), key["y"] + key.get("y2", 0), key.get("w2", key.get("w", 1)), key.get("h2", key.get("h", 1))))
    return rects


def key_turn(key):
    """A key's rotation (KLE's: r degrees clockwise on the layout, round rx, ry in u), or None."""
    r = key.get("r") or 0
    return (r, key.get("rx", 0), key.get("ry", 0)) if r else None


def turned(points, turn):
    """Points in u, rotated as the key is (KLE: clockwise on the layout, y down)."""
    if not turn:
        return points
    r, rx, ry = turn
    a = math.radians(r)
    return [(rx + (x - rx) * math.cos(a) - (y - ry) * math.sin(a), ry + (x - rx) * math.sin(a) + (y - ry) * math.cos(a)) for x, y in points]


def key_corners(key):
    """Each of a key's rectangles as its four corners in u, rotated as the key is."""
    return [turned([(x, y), (x + w, y), (x + w, y + h), (x, y + h)], key_turn(key)) for x, y, w, h in key_rects(key)]


def bodies(keys, gap=0.8, split=False, whole=False):
    """The keys in groups that sit together: a split board's halves, a keypad apart from its
    board. Keys within `gap` u of each other (their bounding boxes) are one body. A board said to
    be split (form.split) whose halves come that close (thumb fans reaching to the middle) is cut
    in two where its keys' middles leave the widest gap across; a board said to be one piece
    (form.split unibody) is one body however far its blocks stand apart (a Model M's F-row)."""
    if whole:
        return [list(range(len(keys)))]
    boxes = []
    for k in keys:
        pts = [p for c in key_corners(k) for p in c]
        boxes.append((min(p[0] for p in pts), min(p[1] for p in pts), max(p[0] for p in pts), max(p[1] for p in pts)))
    parent = list(range(len(keys)))
    def root(i):
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i
    for i, a in enumerate(boxes):
        for j in range(i + 1, len(boxes)):
            b = boxes[j]
            if a[0] - gap <= b[2] and b[0] - gap <= a[2] and a[1] - gap <= b[3] and b[1] - gap <= a[3]:
                parent[root(i)] = root(j)
    groups = {}
    for i in range(len(keys)):
        groups.setdefault(root(i), []).append(i)
    if split and len(groups) == 1 and len(keys) > 1:
        mid = sorted(((a[0] + a[2]) / 2, i) for i, a in enumerate(boxes))
        cut = max(range(1, len(mid)), key=lambda n: mid[n][0] - mid[n - 1][0])
        return [sorted(i for _, i in mid[:cut]), sorted(i for _, i in mid[cut:])]
    return sorted(groups.values(), key=lambda g: min(boxes[i][0] for i in g))


def key_grid(keys):
    """The key grid's bounds (u): left, top, right, bottom (rotated keys by their corners)."""
    pts = [p for k in keys for c in key_corners(k) for p in c]
    return (min(p[0] for p in pts), min(p[1] for p in pts), max(p[0] for p in pts), max(p[1] for p in pts))


def bezel_of(keys, extent_u, pitch=PITCH):
    """The border (mm) between the key grid and a case outline given in u (left, back, right, front)."""
    gx0, gy0, gx1, gy1 = key_grid(keys)
    left, back, right, front = extent_u
    return {"left": round((gx0 - left) * pitch, 2), "top": round((gy0 - back) * pitch, 2),
            "right": round((right - gx1) * pitch, 2), "bottom": round((front - gy1) * pitch, 2)}


def controls_of(kb):
    """The controls off the key grid that the builder draws (knobs, dials, rollers, wheels,
    buttons), each with its place in u."""
    drawn = ("knob", "dial", "roller", "scroll-wheel", "button")
    return [c for c in ((kb.get("features") or {}).get("controls") or []) if c.get("kind") in drawn and "x" in c and "y" in c]


def to_ref(kb, pitch=None, photo=None, camera=None):
    """The builder's input from a keyboard/1 description (its key array expanded first); with the
    photo and the camera fitted to it, the case's decals take their pixels from it (decals.py).
    The key pitch: as given (a reference's measured one), else the layout's, else 19.05 mm."""
    kb, origin = expand(kb)
    pitch = pitch or ((kb.get("layout") or {}).get("pitchMm") or {}).get("x") or PITCH
    case = kb.get("case", {})
    gx0, gy0, gx1, gy1 = key_grid(kb["keys"])
    for c in controls_of(kb):                                # the case reaches round its controls too
        rx = (c.get("w") or (c.get("diameterMm") or 18.0) / pitch) / 2
        ry = (c.get("h") or (c.get("diameterMm") or 18.0) / pitch) / 2
        gx0, gy0, gx1, gy1 = min(gx0, c["x"] - rx), min(gy0, c["y"] - ry), max(gx1, c["x"] + rx), max(gy1, c["y"] + ry)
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
        "keysFrom": origin,
        "photo": photo,
        "camera": camera,
    }
