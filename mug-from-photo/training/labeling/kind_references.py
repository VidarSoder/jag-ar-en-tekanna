"""References for naming a photo's kind of mug (review.py): what the reviewer compares against
instead of guessing from a one-line description.

- `shape_facts(mask)`: the outlined mug's proportions measured from its mask, as the photo
  shows them: height to rim width, rim to base width, whether a hole is enclosed (a handle
  seen side on) and whether something sticks out on one side (a handle seen edge on).
- `kinds_table()`: every kind in the catalog (catalog/types.json) with its shape ranges, its
  handle, its size and up to two real products with their measured sizes (products.json).
"""

import json
from pathlib import Path

import numpy as np
from scipy import ndimage

CATALOG = Path(__file__).resolve().parents[2] / "catalog"
TYPES = json.loads((CATALOG / "types.json").read_text())["types"]
PRODUCTS = json.loads((CATALOG / "products.json").read_text())
PRODUCTS = PRODUCTS.get("products", PRODUCTS) if isinstance(PRODUCTS, dict) else PRODUCTS
MAKERS = json.loads((CATALOG / "manufacturers.json").read_text())
MAKERS = {m["id"]: m["name"] for m in (MAKERS.get("manufacturers", MAKERS) if isinstance(MAKERS, dict) else MAKERS)}


def shape_facts(mask):
    """Proportions of the mask's largest piece; None if there is too little to measure."""
    labels, n = ndimage.label(mask)
    if n == 0:
        return None
    m = labels == 1 + int(np.argmax(ndimage.sum(mask, labels, range(1, n + 1))))
    rows = np.flatnonzero(m.any(1))
    top, bottom = rows[0], rows[-1]
    height = bottom - top + 1
    if height < 20:
        return None
    left = np.array([np.flatnonzero(m[y])[0] if m[y].any() else -1 for y in range(top, bottom + 1)], float)
    right = np.array([np.flatnonzero(m[y])[-1] if m[y].any() else -1 for y in range(top, bottom + 1)], float)
    at = lambda a, b: slice(int(a * height), max(int(a * height) + 1, int(b * height)))  # noqa: E731
    # The body's axis from the widest row near the rim (a handle seldom reaches the very top);
    # each row's body half-width is its nearer edge, so a handle on one side does not count.
    rim_rows = at(0.0, 0.2)
    widest = rim_rows.start + int(np.argmax((right - left)[rim_rows]))
    axis = (left[widest] + right[widest]) / 2
    half = np.minimum(axis - left, right - axis)
    rim = 2 * half[rim_rows].max() + 1
    base = 2 * half[at(0.8, 0.95)].max() + 1  # the base's widest row: seen from above, its bottom edge curves away
    body = 2 * np.median(half[at(0.3, 0.7)]) + 1
    # Something beside the body in the middle rows: how far past the body each side reaches.
    out_left, out_right = np.median((axis - left)[at(0.3, 0.7)] - half[at(0.3, 0.7)]), np.median((right - axis)[at(0.3, 0.7)] - half[at(0.3, 0.7)])
    side = max(out_left, out_right) / rim
    holes = ndimage.binary_fill_holes(m) & ~m
    hole = holes.sum() > 0.003 * m.sum()
    return {"height_to_rim": round(height / rim, 2), "rim_to_base": round(rim / base, 2), "middle_to_rim": round(body / rim, 2),
            "hole": bool(hole), "sticks_out": ("left" if out_left > out_right else "right") if side > 0.12 else None}


def facts_text(f):
    if not f:
        return "Measured from the outline: nothing usable."
    out = f"sticks out on the {f['sticks_out']} by more than a tenth of the rim width" if f["sticks_out"] else "nothing sticks out beside the body"
    # Not rim / base: seen from a little above, the base's bottom edge curves in, so a straight
    # wall measures as tapered (a trial named three straight mugs conical); it stays in the record.
    return (f"Measured from the outline, as the photo shows it (a camera above shortens the height and shows the rim as an ellipse): "
            f"height / rim width {f['height_to_rim']}, middle / rim width {f['middle_to_rim']}; "
            f"{'an enclosed hole (a handle seen from the side)' if f['hole'] else 'no enclosed hole'}; {out}.")


def kinds_table():
    def rng(r):
        return f"{r[0]}-{r[1]}" if r else "?"

    by_type = {}
    for p in PRODUCTS:
        by_type.setdefault(p["type"], []).append(p)
    lines = []
    for t in TYPES:
        pr, size, handle = t.get("profile", {}), t.get("size", {}), t.get("handle", {})
        handles = "no handle" if handle.get("count", [0, 0])[1] == 0 else f"handle {'/'.join(handle.get('kinds', []))}" + (", sometimes none" if handle.get("count", [1])[0] == 0 else "")
        examples = []
        for p in by_type.get(t["id"], [])[:2]:
            s = p.get("size") or {}
            dims = ", ".join(x for x in (f"{s['heightMm']} mm high" if s.get("heightMm") else "", f"rim {s['rimDiameterMm']} mm" if s.get("rimDiameterMm") else "") if x)
            examples.append(f"{MAKERS.get(p['manufacturer'], p['manufacturer'])} {p['name']}" + (f" ({dims})" if dims else ""))
        lines.append(f"- {t['id']}: {t['description']} Shape {pr.get('family', '?')}, height/rim {rng(pr.get('heightToRim'))}, rim/base {rng(pr.get('rimToBase'))}; "
                     f"{handles}; {rng(size.get('heightMm'))} mm high, rim {rng(size.get('rimDiameterMm'))} mm; {', '.join(t.get('materials', []))}."
                     + (f" E.g. {'; '.join(examples)}." if examples else ""))
    return "\n".join(lines)
