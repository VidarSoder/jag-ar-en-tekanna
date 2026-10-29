"""What is inside a reference keyboard: its mechanism's layers and every key's switch, built from
description/mechanisms.json (each number with its source; the few without one marked
approximation there). Three builds cover the references and the default chain:

  mx-plate-pcb           a PCB, a steel plate 5.0 mm above it, and per key an MX switch (housing
                         15.6 mm across, 11.6 mm tall over the PCB, a cross stem); Cherry
                         stabilizers (housings and wire) under keys 2 u and wider
  rubber-dome-membrane   a membrane sheet on the case floor, a dome-sheet web and per key a rubber
                         dome with the key's slider
  scissor-membrane       a steel base plate, a membrane, and per key a small dome and a scissor

Everything is placed from the key's cap down, so the caps stay where the measurement put them:
the cap sits CAP_SEAT_MM above its switch (an approximation: no source gives it). Triangles carry a
group label ("layer:pcb", "switch:12", "stab:12") so the GLB writer makes each a part that can
be animated on its own.
"""

import json
import math
from pathlib import Path

MECH = json.loads((Path(__file__).resolve().parents[3] / "description" / "mechanisms.json").read_text())
CAP_SEAT_MM = 0.8           # cap bottom above the switch housing's top (approximation, mechanisms.json gaps)


def v(o, default):
    """A table value, or the default where the table has none."""
    if isinstance(o, dict):
        return o.get("value") if o.get("value") is not None else default
    return o if o is not None else default


def build_name(ref):
    """Which build: the description's (internals.resolution.build, or its mechanism's fallback
    build), else the default chain's form step by the keyboard's height (chiclet: scissor; else MX)."""
    own = ref["keyboard"].get("internals") or {}
    if (own.get("resolution") or {}).get("build") in BUILDS:
        return own["resolution"]["build"]
    mech = MECH["mechanisms"].get(own.get("mechanism"), {})
    if mech.get("fallbackBuild") in BUILDS:
        return mech["fallbackBuild"]
    return "scissor-membrane" if ref["keyboard"].get("form", {}).get("height") == "chiclet" else "mx-plate-pcb"


MX = MECH["mechanisms"]["cherry-mx"]["switch"]
MX_TOP = v(MX["housing"]["topOutlineMm"]["w"], 15.6)
MX_HEIGHT = v(MX["housing"]["heightMm"], 11.6)
MX_BELOW = v(MX["housing"]["belowPlateMm"], 5.0)
BUILDS = MECH["defaults"]["builds"]
PLATE_T = v(BUILDS["mx-plate-pcb"]["plate"]["thicknessMm"], 1.524)
PCB_T = v(BUILDS["mx-plate-pcb"]["pcb"]["thicknessMm"], 1.524)
SPACING = {k: v(o, None) for k, o in MECH["stabilizers"]["spacingMm"].items() if k != "about"}


# How far a key goes down when pressed, per build (mm), from mechanisms.json: MX's datasheet
# total travel; a rubber dome office board's measured travel (Logitech MK270, x360ce); a slim
# scissor board's datasheet travel (Cherry KC 6000 Slim).
TRAVEL = {"mx-plate-pcb": v(MX["travel"]["totalMm"], 4.0),
          "rubber-dome-membrane": v(MECH["mechanisms"]["rubber-dome-membrane"]["switch"]["travel"]["logitechMk270TotalMm"], 3.66),
          "scissor-membrane": v(MECH["mechanisms"]["scissor"]["switch"]["travel"]["cherryKc6000SlimTotalMm"], 2.0)}


def stack(build):
    """Heights of the build's top (where the cap's switch top is) above its zero, and its layers
    as (label, bottom, top) above zero, for one key's cap base."""
    if build == "mx-plate-pcb":
        # zero at the PCB's top; the housing's top MX_HEIGHT above it
        return MX_HEIGHT, [("layer:pcb", -PCB_T, 0.0), ("layer:plate", MX_BELOW - PLATE_T, MX_BELOW)]
    if build == "rubber-dome-membrane":
        return 5.2, [("layer:membrane", 0.0, 0.21), ("layer:domeweb", 0.21, 0.71)]
    return 2.2, [("layer:backplate", -0.5, 0.0), ("layer:membrane", 0.0, 0.21)]


def lowest(build):
    return min(b for _, b, _ in stack(build)[1])


def add(mesh, model, ref, keys_mm, plane_z, area):
    """Add the internals to mesh. keys_mm: [(index, key, x0, y0, x1, y1, state)]; plane_z(y): the
    cap base's height at y (mm); area: the key area's bbox (x0, y0, x1, y1). model: building.model
    (for its shape helpers). Returns the build's name, its layers and its zero (a function of y)."""
    build = build_name(ref)
    top, layers = stack(build)
    zero = lambda y: plane_z(y) - CAP_SEAT_MM - top        # the stack's zero under a cap whose base is plane_z(y)
    x0, y0, x1, y1 = area
    for label, b, t in layers:
        mesh.group = label
        mat = {"layer:pcb": "int:pcb", "layer:plate": "int:plate", "layer:membrane": "int:membrane",
               "layer:domeweb": "int:dome", "layer:backplate": "int:backplate"}[label]
        ring = model.rounded_rect(x0, y0, x1, y1, 1.5, seg=2)
        model.prism(mesh, [(x, y, zero(y) + b) for x, y in ring], [(x, y, zero(y) + t) for x, y in ring], mat, mat, None, mat)
    for i, key, kx0, ky0, kx1, ky1, state in keys_mm:
        if state in ("switch-missing", "empty"):
            continue
        cx, cy = (kx0 + kx1) / 2, (ky0 + ky1) / 2
        z = zero(cy)
        mesh.group = f"switch:{i}"
        if build == "mx-plate-pcb":
            h = MX_TOP / 2
            below = model.rounded_rect(cx - 7.0, cy - 7.0, cx + 7.0, cy + 7.0, 0.6, seg=1)
            model.prism(mesh, [(x, y, z) for x, y in below], [(x, y, z + MX_BELOW - PLATE_T) for x, y in below], "int:housing", "int:housing", None, "int:housing")
            lo = model.rounded_rect(cx - h, cy - h, cx + h, cy + h, 0.8, seg=1)
            hi = model.rounded_rect(cx - 6.4, cy - 6.4, cx + 6.4, cy + 6.4, 1.2, seg=1)
            model.prism(mesh, [(x, y, z + MX_BELOW) for x, y in lo], [(x, y, z + MX_HEIGHT) for x, y in hi], "int:housing", "int:housing", None, "int:housing")
            for (w, d) in ((4.0, 1.31), (1.31, 4.0)):                 # the cross stem, 3.6 mm proud
                r = model.rounded_rect(cx - w / 2, cy - d / 2, cx + w / 2, cy + d / 2, 0.1, seg=1)
                model.prism(mesh, [(x, y, z + MX_HEIGHT) for x, y in r], [(x, y, z + MX_HEIGHT + 3.6) for x, y in r], "int:stem", "int:stem", None)
            width = round((kx1 - kx0) / 19.05 * 4) / 4
            tall = (ky1 - ky0) > (kx1 - kx0) * 1.4
            span = SPACING.get(f"{width:g}") or (SPACING.get("2") if (width >= 2 or tall) else None)
            if span:
                mesh.group = f"stab:{i}"
                for s in (-span, span):
                    sx, sy = (cx + s, cy) if not tall else (cx, cy + s)
                    r = model.rounded_rect(sx - 3.3, sy - 6.1, sx + 3.3, sy + 6.1, 0.6, seg=1) if not tall else \
                        model.rounded_rect(sx - 6.1, sy - 3.3, sx + 6.1, sy + 3.3, 0.6, seg=1)
                    model.prism(mesh, [(x, y, z + MX_BELOW) for x, y in r], [(x, y, z + MX_HEIGHT - 1.0) for x, y in r], "int:stab", "int:stab", None, "int:stab")
                wy = cy + 5.5
                wire = model.rounded_rect(cx - span, wy - 0.6, cx + span, wy + 0.6, 0.2, seg=1) if not tall else \
                    model.rounded_rect(cx + 5.5 - 0.6, cy - span, cx + 5.5 + 0.6, cy + span, 0.2, seg=1)
                model.prism(mesh, [(x, y, z + MX_BELOW + 0.2) for x, y in wire], [(x, y, z + MX_BELOW + 1.4) for x, y in wire], "int:wire", "int:wire", None, "int:wire")
        elif build == "rubber-dome-membrane":
            dome_lo = [(cx + 6.0 * math.cos(a), cy + 6.0 * math.sin(a)) for a in [k * math.pi / 8 for k in range(16)]]
            dome_hi = [(cx + 3.6 * math.cos(a), cy + 3.6 * math.sin(a)) for a in [k * math.pi / 8 for k in range(16)]]
            model.prism(mesh, [(x, y, z + 0.71) for x, y in dome_lo], [(x, y, z + 4.2) for x, y in dome_hi], "int:dome", "int:dome", None)
            slider = model.rounded_rect(cx - 2.8, cy - 2.8, cx + 2.8, cy + 2.8, 0.5, seg=1)
            model.prism(mesh, [(x, y, z + 4.2) for x, y in slider], [(x, y, z + top) for x, y in slider], "int:housing", "int:housing", None)
        else:
            dome_lo = [(cx + 3.2 * math.cos(a), cy + 3.2 * math.sin(a)) for a in [k * math.pi / 6 for k in range(12)]]
            dome_hi = [(cx + 1.8 * math.cos(a), cy + 1.8 * math.sin(a)) for a in [k * math.pi / 6 for k in range(12)]]
            model.prism(mesh, [(x, y, z + 0.21) for x, y in dome_lo], [(x, y, z + 1.4) for x, y in dome_hi], "int:dome", "int:dome", None)
            for ang in (32, -32):                                       # the scissor: two crossed arms
                a = math.radians(ang)
                hw, hd = 6.0, 0.9
                corners = [(-hw, -hd), (hw, -hd), (hw, hd), (-hw, hd)]
                ring = [(cx + px * math.cos(a) - py * math.sin(a), cy + px * math.sin(a) + py * math.cos(a)) for px, py in corners]
                model.prism(mesh, [(x, y, z + 0.6) for x, y in ring], [(x, y, z + 1.6) for x, y in ring], "int:scissor", "int:scissor", None, "int:scissor")
    mesh.group = "case"
    return build, layers, zero
