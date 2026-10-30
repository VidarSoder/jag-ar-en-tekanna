"""What is inside a keyboard, as it looks opened up: its mechanism's layers and every key's switch,
built from the description (internals, switches, keys) and description/mechanisms.json (each
number with its source; the few without one marked approximation below). Three builds cover the
references and the default chain:

  mx-plate-pcb           a PCB with the switch matrix routed in copper (rows through a diode per
                         key, columns through the switches' pins), the MX pin pads and centre-post
                         holes (ai03's footprint), a controller chip and a USB-C port where there is
                         room, screw holes; a steel plate with a 14.0 mm cut-out per switch and a
                         6.65 x 12.3 mm one per stabilizer housing (Cherry's drawings); per key an MX
                         switch (bottom and top housing in its colours, cross stem, two pins and the
                         centre post below), Cherry stabilizers with their 1.6 mm wire
  rubber-dome-membrane   the membrane stack as mechanisms.json lists it: a bottom circuit sheet
                         (rows in silver, a contact pad per key, the controller board on its tail),
                         a spacer with a hole per key, a top circuit sheet (columns in silver), the
                         dome sheet; per key a rubber dome with the key's slider
  scissor-membrane       a steel base plate with hooks per key, the same three membrane sheets, and
                         per key a small dome and a scissor (two frames)

The switch matrix (rows by key row, columns by key column), the controller's place (the free space
nearest the back, else under the board) and the screws' places are derived from the key layout and
returned as data (`anatomy`), so a model built anywhere from the same description is the same.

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


# Layers of each build: (label, bottom, top) above the build's zero, bottom first.
SHEET = v(MECH["mechanisms"]["rubber-dome-membrane"]["layers"]["circuitSheetMm"], 0.06)
SPACER = v(MECH["mechanisms"]["rubber-dome-membrane"]["layers"]["spacerMm"], 0.09)
WIRE = v(MECH["stabilizers"]["wire"]["diameterMm"], 1.6)
HOLES = MX["pcb"]["holes"]
PIN1 = v(HOLES["switchPin1"], [-3.81, -2.54])            # KiCad frame: y down = toward the typist
PIN2 = v(HOLES["switchPin2"], [2.54, -5.08])
POST = v(HOLES["centrePost"], [0, 0, 3.9878])[2]
CUT = v(MX["plate"]["cutoutMm"]["w"], 14.0)
STAB_CUT = (v(MECH["stabilizers"]["types"]["cherry-plate-mount"]["plateCutout"]["housingWidthMm"], 6.65),
            v(MECH["stabilizers"]["types"]["cherry-plate-mount"]["plateCutout"]["housingHeightMm"], 12.3))
PIN_LENGTH = v(MX["housing"]["pinLengthBelowHousingMm"], 3.3)
# Approximations (no source in mechanisms.json yet): a SOD-123 diode's body, a 7 mm QFN controller,
# a USB-C receptacle's outline, M2 screw holes, a membrane board's controller board.
DIODE = (2.7, 1.6, 1.1)
CHIP = (7.0, 7.0, 0.9)
USB_C = (8.94, 7.35, 3.26)
SCREW = 1.1
MEMBRANE_BOARD = (46.0, 20.0, 1.2)


def stack(build):
    """Heights of the build's top (where the cap's switch top is) above its zero, and its layers
    as (label, bottom, top) above zero, bottom first."""
    if build == "mx-plate-pcb":
        # zero at the PCB's top; the housing's top MX_HEIGHT above it
        return MX_HEIGHT, [("layer:pcb", -PCB_T, 0.0), ("layer:plate", MX_BELOW - PLATE_T, MX_BELOW)]
    a, b, c = SHEET, SHEET + SPACER, 2 * SHEET + SPACER
    if build == "rubber-dome-membrane":
        return 5.2, [("layer:membrane-bottom", 0.0, a), ("layer:spacer", a, b), ("layer:membrane-top", b, c),
                     ("layer:domeweb", c, c + 0.5)]
    return 2.2, [("layer:backplate", -0.5, 0.0), ("layer:membrane-bottom", 0.0, a), ("layer:spacer", a, b),
                 ("layer:membrane-top", b, c)]


def lowest(build):
    return min(b for _, b, _ in stack(build)[1])


# --- shapes -------------------------------------------------------------------------------------

def box(mesh, model, x0, y0, x1, y1, z0, z1, mat, r=0.15):
    ring = model.rounded_rect(x0, y0, x1, y1, r, seg=1)
    model.prism(mesh, [(x, y, z0) for x, y in ring], [(x, y, z1) for x, y in ring], mat, mat, None, mat)


def cylinder(mesh, model, cx, cy, r, z0, z1, mat, n=10):
    ring = [(cx + r * math.cos(a), cy + r * math.sin(a)) for a in (k * 2 * math.pi / n for k in range(n))]
    model.prism(mesh, [(x, y, z0) for x, y in ring], [(x, y, z1) for x, y in ring], mat, mat, None, mat)


def disc(mesh, cx, cy, r, z, mat, n=10):
    for k in range(n):
        a, b = k * 2 * math.pi / n, (k + 1) * 2 * math.pi / n
        mesh.tri((cx, cy, z), (cx + r * math.cos(a), cy + r * math.sin(a), z), (cx + r * math.cos(b), cy + r * math.sin(b), z), mat)


def sheet(mesh, model, area, holes, zb, zt, mat):
    """A flat sheet over area (x0, y0, x1, y1) from zb(y) to zt(y), less rectangular holes: its top
    and bottom faces (cut into bands at the holes' edges), its outer edges and the holes' walls."""
    holes = [(max(a, area[0] + 0.3), max(b, area[1] + 0.3), min(c, area[2] - 0.3), min(d, area[3] - 0.3)) for a, b, c, d in holes]
    holes = [h for h in holes if h[0] < h[2] and h[1] < h[3]]
    model.deck(mesh, area, holes, zt, mat)
    flipped = []
    model.deck(_Flip(mesh, flipped), area, holes, zb, mat)
    x0, y0, x1, y1 = area
    for (ax, ay), (bx, by) in (((x0, y0), (x1, y0)), ((x1, y0), (x1, y1)), ((x1, y1), (x0, y1)), ((x0, y1), (x0, y0))):
        mesh.quad((ax, ay, zb(ay)), (bx, by, zb(by)), (bx, by, zt(by)), (ax, ay, zt(ay)), mat)
    for hx0, hy0, hx1, hy1 in holes:
        for (ax, ay), (bx, by) in (((hx1, hy0), (hx0, hy0)), ((hx1, hy1), (hx1, hy0)), ((hx0, hy1), (hx1, hy1)), ((hx0, hy0), (hx0, hy1))):
            mesh.quad((ax, ay, zb(ay)), (bx, by, zb(by)), (bx, by, zt(by)), (ax, ay, zt(ay)), mat)


class _Flip:
    """A mesh whose quads face the other way (a sheet's underside)."""
    def __init__(self, mesh, _):
        self.mesh = mesh

    def quad(self, a, b, c, d, mat):
        self.mesh.quad(a, d, c, b, mat)


def ring_lines(cx, cy, r, z, n=12):
    pts = [(cx + r * math.cos(a), cy + r * math.sin(a), z) for a in (k * 2 * math.pi / n for k in range(n))]
    return [(pts[k], pts[(k + 1) % n]) for k in range(n)]


def route(a, b, z):
    """A PCB-style trace from a to b (mm): straight, then 45 degrees across, then straight."""
    (x1, y1), (x2, y2) = a, b
    dx, dy = x2 - x1, y2 - y1
    run = min(abs(dx), abs(dy) * 0.8)
    sx, sy = math.copysign(1, dx) if dx else 0, math.copysign(1, dy) if dy else 0
    p = [(x1, y1)]
    if abs(dx) > 1e-6:
        mid = y1 + dy / 2
        p += [(x1, mid - sy * run / 2), (x1 + sx * run, mid + sy * run / 2)]
        if abs(abs(dx) - run) > 1e-6:
            p += [(x2, mid + sy * run / 2)]
    p.append((x2, y2))
    return [((ax, ay, z), (bx, by, z)) for (ax, ay), (bx, by) in zip(p, p[1:])]


# --- layout -------------------------------------------------------------------------------------

def matrix(keys_mm):
    """The switch matrix: a row per line of keys (by their centre's height), a column per key
    width along each row. Returns {index: (row, col)} and the rows' and columns' members."""
    centres = {i: ((x0 + x1) / 2, (y0 + y1) / 2) for i, _, x0, y0, x1, y1, _ in keys_mm}
    ys = sorted({round(y / 4.0) for _, y in centres.values()}, reverse=True)
    rows, cols, at = {}, {}, {}
    for i, (x, y) in centres.items():
        r = ys.index(round(y / 4.0))
        c = int(math.floor(x / 19.05))
        at[i] = (r, c)
        rows.setdefault(r, []).append(i)
        cols.setdefault(c, []).append(i)
    return at, rows, cols, centres


def free_spots(area, blocked, size, step=2.0):
    """Places (centre x, y) in area where a size (w, d) rectangle, with 1 mm round it, misses every
    blocked rectangle; ordered back first, then nearest the middle."""
    x0, y0, x1, y1 = area
    w, d = size[0] / 2 + 1, size[1] / 2 + 1
    out = []
    y = y1 - d
    while y >= y0 + d:
        x = x0 + w
        while x <= x1 - w:
            if not any(bx0 < x + w and x - w < bx1 and by0 < y + d and y - d < by1 for bx0, by0, bx1, by1 in blocked):
                out.append((x, y))
            x += step
        y -= step
    mid = (x0 + x1) / 2
    return sorted(out, key=lambda p: (-round(p[1] / 10), abs(p[0] - mid)))


# --- the builds ---------------------------------------------------------------------------------

def add(mesh, model, ref, keys_mm, plane_z, area):
    """Add the internals to mesh. keys_mm: [(index, key, x0, y0, x1, y1, state)]; plane_z(y): the
    cap base's height at y (mm); area: the key area's bbox (x0, y0, x1, y1). model: building.model
    (for its shape helpers). Returns the build's name, its layers and its zero (a function of y);
    add.lines holds the line parts per group ({group: [(material, segments)]}) and add.anatomy what
    was derived (matrix, controller, connector, screws)."""
    kb = ref["keyboard"]
    build = build_name(ref)
    top, layers = stack(build)
    zero = lambda y: plane_z(y) - CAP_SEAT_MM - top        # the stack's zero under a cap whose base is plane_z(y)
    present = [k for k in keys_mm if k[6] not in ("switch-missing", "empty")]
    at, rows, cols, centres = matrix([k for k in keys_mm if k[6] != "empty"])
    lines = {}
    def line(group, mat, segs):
        lines.setdefault(group, []).append((mat, segs))
    own = kb.get("internals") or {}
    sw = kb.get("switches") or {}
    colours = {"housingBottom": sw.get("housingBottomColour") or "#1c1d20", "housingTop": sw.get("housingTopColour") or "#232428",
               "stem": sw.get("stemColour") or "#c42630"}
    paint = lambda c: f"int:#{c.lstrip('#').lower()}"
    anatomy = {"build": build, "matrix": {"rows": len(rows), "cols": len(cols), "of": {str(i): list(rc) for i, rc in sorted(at.items())}}}

    add.subs = []
    if build == "mx-plate-pcb":
        _mx(mesh, model, kb, keys_mm, present, zero, area, rows, cols, centres, line, colours, paint, own, anatomy)
    else:
        _membrane(mesh, model, build, keys_mm, present, zero, area, layers, rows, cols, centres, line, anatomy)
    mesh.group = "case"
    add.lines, add.anatomy = lines, anatomy
    return build, layers, zero


def _stab_span(x0, y0, x1, y1):
    width = round((x1 - x0) / 19.05 * 4) / 4
    tall = (y1 - y0) > (x1 - x0) * 1.4
    span = SPACING.get(f"{width:g}") or (SPACING.get("2") if (width >= 2 or tall) else None)
    return span, tall


def _mx(mesh, model, kb, keys_mm, present, zero, area, rows, cols, centres, line, colours, paint, own, anatomy):
    pcb_mat = paint(own["pcb"]["colour"]) if (own.get("pcb") or {}).get("colour") else "int:pcb"
    plate_mat = paint(own["plate"]["colour"]) if (own.get("plate") or {}).get("colour") else "int:plate"
    z_at = lambda y: zero(y)
    # The PCB, its pads, holes, diodes and the matrix in copper.
    mesh.group = "layer:pcb"
    model.prism(mesh, *[[(x, y, zero(y) + dz) for x, y in model.rounded_rect(*area, 1.5, seg=2)] for dz in (-PCB_T, 0.0)],
                pcb_mat, pcb_mat, None, pcb_mat)
    pins = {}
    row_of = {i: r for r, members in rows.items() for i in members}
    for i, key, x0, y0, x1, y1, state in present:
        cx, cy = centres[i]
        z = zero(cy) + 0.02
        mesh.group = f"layer:pcb:row:{row_of[i]}"           # a row's pads and diodes, placed together
        p1, p2 = (cx + PIN1[0], cy - PIN1[1]), (cx + PIN2[0], cy - PIN2[1])   # KiCad y down -> our y back
        pins[i] = (p1, p2)
        for px, py in (p1, p2):
            disc(mesh, px, py, 1.125, z, "int:copper", 10)
            disc(mesh, px, py, 0.74, z + 0.01, "int:hole", 8)
        disc(mesh, cx, cy, POST / 2, z + 0.01, "int:hole", 12)
        dx, dy = cx, cy - 5.6                                # the row's diode, south of the post
        box(mesh, model, dx - DIODE[0] / 2, dy - DIODE[1] / 2, dx + DIODE[0] / 2, dy + DIODE[1] / 2, z, z + DIODE[2], "int:chip")
        for sx in (-1, 1):
            box(mesh, model, dx + sx * DIODE[0] / 2 - 0.35, dy - 0.6, dx + sx * DIODE[0] / 2 + 0.35, dy + 0.6, z, z + 0.5, "int:solder", 0.05)
        line(f"layer:pcb:row:{row_of[i]}", "line:copper", route(p2, (p2[0], dy), z + 0.02) + route((p2[0], dy), (dx + DIODE[0] / 2, dy), z + 0.02))
    mesh.group = "layer:pcb"
    for r, members in rows.items():                          # each row through its diodes
        ms = sorted((centres[i][0], centres[i][1] - 5.6) for i in members if i in pins)
        for a, b in zip(ms, ms[1:]):
            line("layer:pcb:traces", "line:copper", route((a[0] - DIODE[0] / 2, a[1]), (b[0] - DIODE[0] / 2, b[1]), zero(a[1]) + 0.05))
    for c, members in cols.items():                          # each column through its switches' first pins
        ms = sorted((pins[i][0] for i in members if i in pins), key=lambda p: -p[1])
        for a, b in zip(ms, ms[1:]):
            line("layer:pcb:traces", "line:copper", route(a, b, zero(a[1]) + 0.05))
    # The controller and its USB-C port in the free space nearest the back, screw holes in the rest.
    blocked = [(centres[i][0] - CUT / 2 - 0.5, centres[i][1] - CUT / 2 - 0.5, centres[i][0] + CUT / 2 + 0.5, centres[i][1] + CUT / 2 + 0.5)
               for i, *_ in present]
    spots = free_spots(area, blocked, CHIP[:2])
    if spots:
        mx_, my_ = spots[0]
        side, zc = "top", zero(my_) + 0.02
    else:
        mx_, my_ = (area[0] + area[2]) / 2, (area[1] + area[3]) / 2
        side, zc = "bottom", zero(my_) - PCB_T - CHIP[2] - 0.02
    mesh.group = "layer:pcb:controller"                     # the chip and its port, placed last
    box(mesh, model, mx_ - CHIP[0] / 2, my_ - CHIP[1] / 2, mx_ + CHIP[0] / 2, my_ + CHIP[1] / 2, zc, zc + CHIP[2], "int:chip", 0.3)
    legs = []
    for k in range(7):                                       # its pins, round the edge
        t = -CHIP[0] / 2 + 0.6 + k * (CHIP[0] - 1.2) / 6
        for (px, py) in ((mx_ + t, my_ - CHIP[1] / 2 - 0.4), (mx_ + t, my_ + CHIP[1] / 2 + 0.4), (mx_ - CHIP[0] / 2 - 0.4, my_ + t), (mx_ + CHIP[0] / 2 + 0.4, my_ + t)):
            box(mesh, model, px - 0.15, py - 0.15, px + 0.15, py + 0.15, zc, zc + 0.15, "int:solder", 0.02)
            legs.append((px, py))
    ux, uy = min(max(mx_, area[0] + USB_C[0]), area[2] - USB_C[0]), area[3] - USB_C[1] / 2 + 1.0
    zu = zero(uy) + (0.02 if side == "top" else -PCB_T - USB_C[2] - 0.02)
    box(mesh, model, ux - USB_C[0] / 2, uy - USB_C[1] / 2, ux + USB_C[0] / 2, uy + USB_C[1] / 2, zu, zu + USB_C[2], "int:usb", 0.8)
    for k in range(4):                                       # its lines to the chip
        off = (k - 1.5) * 0.8
        line("layer:pcb:controller", "line:copper", route((ux + off, uy - USB_C[1] / 2), (mx_ + off, my_ + CHIP[1] / 2 + 0.6), zero(uy) + 0.05))
    mesh.group = "layer:pcb"
    screws = [p for p in free_spots(area, blocked + [(mx_ - 6, my_ - 6, mx_ + 6, my_ + 6)], (2 * SCREW + 2, 2 * SCREW + 2), 6.0)]
    picked = []
    for p in screws:
        if all(math.dist(p, q) > 60 for q in picked):
            picked.append(p)
        if len(picked) == 6:
            break
    for sx, sy in picked:
        disc(mesh, sx, sy, SCREW + 0.8, zero(sy) + 0.02, "int:copper", 12)
        disc(mesh, sx, sy, SCREW, zero(sy) + 0.03, "int:hole", 12)
    anatomy["controller"] = {"atMm": [round(mx_, 2), round(my_, 2)], "side": side, "package": "qfn-7mm (approximation)"}
    # The PCB's parts that are placed one after the other in the build: the traces, a row of pads and
    # diodes at a time (back row first), then the controller.
    add.subs = ([{"label": "layer:pcb:traces", "parent": "layer:pcb", "kind": "traces"}]
                + [{"label": f"layer:pcb:row:{r}", "parent": "layer:pcb", "kind": "row", "row": r} for r in sorted(rows)]
                + [{"label": "layer:pcb:controller", "parent": "layer:pcb", "kind": "controller"}])
    anatomy["connector"] = {"type": "usb-c", "atMm": [round(ux, 2), round(uy, 2)]}
    anatomy["screws"] = [[round(x, 2), round(y, 2)] for x, y in picked]
    # The plate, cut out for every switch and stabilizer housing.
    mesh.group = "layer:plate"
    cuts = []
    stabs = {}
    for i, key, x0, y0, x1, y1, state in present:
        cx, cy = centres[i]
        cuts.append((cx - CUT / 2, cy - CUT / 2, cx + CUT / 2, cy + CUT / 2))
        span, tall = _stab_span(x0, y0, x1, y1)
        if span:
            stabs[i] = (span, tall)
            for s in (-span, span):
                w, d = (STAB_CUT if not tall else STAB_CUT[::-1])
                sx, sy = (cx + s, cy) if not tall else (cx, cy + s)
                cuts.append((sx - w / 2, sy - d / 2, sx + w / 2, sy + d / 2))
    cuts = [(max(a, area[0] + 0.5), max(b, area[1] + 0.5), min(c, area[2] - 0.5), min(d, area[3] - 0.5)) for a, b, c, d in cuts]
    sheet(mesh, model, area, cuts, lambda y: zero(y) + MX_BELOW - PLATE_T, lambda y: zero(y) + MX_BELOW, plate_mat)
    # The switches and stabilizers.
    for i, key, x0, y0, x1, y1, state in present:
        cx, cy = centres[i]
        z = zero(cy)
        mesh.group = f"switch:{i}"
        if key.get("kind") == "encoder":                     # a rotary encoder (EC11-like): body on the PCB, bushing, shaft
            box(mesh, model, cx - 6.2, cy - 6.6, cx + 6.2, cy + 6.6, z, z + MX_BELOW - PLATE_T, "int:housing", 0.4)
            cylinder(mesh, model, cx, cy, 3.5, z + MX_BELOW - PLATE_T, z + MX_HEIGHT, "int:usb", 16)
            cylinder(mesh, model, cx, cy, 3.0, z + MX_HEIGHT, z + MX_HEIGHT + 3.6, "int:usb", 16)
            continue
        h = CUT / 2
        box(mesh, model, cx - h, cy - h, cx + h, cy + h, z, z + MX_BELOW - PLATE_T, paint(colours["housingBottom"]), 0.6)
        lo = model.rounded_rect(cx - MX_TOP / 2, cy - MX_TOP / 2, cx + MX_TOP / 2, cy + MX_TOP / 2, 0.8, seg=1)
        hi = model.rounded_rect(cx - 6.4, cy - 6.4, cx + 6.4, cy + 6.4, 1.2, seg=1)
        top = paint(colours["housingTop"])
        model.prism(mesh, [(x, y, z + MX_BELOW) for x, y in lo], [(x, y, z + MX_HEIGHT) for x, y in hi], top, top, None, top)
        box(mesh, model, cx - 2.6, cy + 4.2, cx + 2.6, cy + 6.0, z + MX_HEIGHT, z + MX_HEIGHT + 0.05, "int:hole", 0.3)   # the light window
        for (w, d) in ((4.0, 1.31), (1.31, 4.0)):            # the cross stem, 3.6 mm proud
            box(mesh, model, cx - w / 2, cy - d / 2, cx + w / 2, cy + d / 2, z + MX_HEIGHT, z + MX_HEIGHT + 3.6, paint(colours["stem"]), 0.1)
        for px, py in pins.get(i, ()):                       # the two pins and the centre post below
            box(mesh, model, px - 0.3, py - 0.75, px + 0.3, py + 0.75, z - PIN_LENGTH, z, "int:pin", 0.05)
        cylinder(mesh, model, cx, cy, POST / 2 - 0.1, z - 3.0, z, paint(colours["housingBottom"]), 12)
        if i in stabs:
            span, tall = stabs[i]
            mesh.group = f"stab:{i}"
            w, d = (STAB_CUT if not tall else STAB_CUT[::-1])
            ends = []
            for s in (-span, span):
                sx, sy = (cx + s, cy) if not tall else (cx, cy + s)
                box(mesh, model, sx - w / 2 + 0.2, sy - d / 2 + 0.2, sx + w / 2 - 0.2, sy + d / 2 - 0.2, z + MX_BELOW - 2.6, z + MX_HEIGHT - 1.0, "int:stab", 0.5)
                box(mesh, model, sx - 1.2, sy - 1.2, sx + 1.2, sy + 1.2, z + MX_HEIGHT - 1.0, z + MX_HEIGHT + 2.6, "int:stab", 0.2)
                ends.append((sx, sy))
            r = WIRE / 2
            zw = z + MX_BELOW + 0.6
            if not tall:                                    # the wire: a bar along the back, its ends bent into the housings
                (ax, _), (bx, _) = ends
                box(mesh, model, ax, cy + 5.6 - r, bx, cy + 5.6 + r, zw, zw + WIRE, "int:wire", r)
                for ex in (ax, bx):
                    box(mesh, model, ex - r, cy - 1.0, ex + r, cy + 5.6 + r, zw, zw + WIRE, "int:wire", r)
            else:
                (_, ay), (_, by) = ends
                box(mesh, model, cx + 5.6 - r, ay, cx + 5.6 + r, by, zw, zw + WIRE, "int:wire", r)
                for ey in (ay, by):
                    box(mesh, model, cx - 1.0, ey - r, cx + 5.6 + r, ey + r, zw, zw + WIRE, "int:wire", r)


def _membrane(mesh, model, build, keys_mm, present, zero, area, layers, rows, cols, centres, line, anatomy):
    span_of = {label: (b, t) for label, b, t in layers}
    # The steel base plate (scissor boards), with a pair of hooks per key for its scissor.
    if "layer:backplate" in span_of:
        b, t = span_of["layer:backplate"]
        mesh.group = "layer:backplate"
        model.prism(mesh, *[[(x, y, zero(y) + dz) for x, y in model.rounded_rect(*area, 1.0, seg=2)] for dz in (b, t)],
                    "int:backplate", "int:backplate", None, "int:backplate")
        for i, *_ in present:
            cx, cy = centres[i]
            for sx in (-5.2, 5.2):
                box(mesh, model, cx + sx - 0.6, cy - 4.6, cx + sx + 0.6, cy - 3.4, zero(cy) + t, zero(cy) + t + 1.2, "int:backplate", 0.1)
    # The three membrane sheets: rows printed on the bottom one, columns on the top one, a contact
    # pad per key on both, the spacer holed between them.
    for label, mat in (("layer:membrane-bottom", "int:pet"), ("layer:spacer", "int:spacer"), ("layer:membrane-top", "int:pet")):
        b, t = span_of[label]
        mesh.group = label
        holes = [(centres[i][0] - 4.5, centres[i][1] - 4.5, centres[i][0] + 4.5, centres[i][1] + 4.5) for i, *_ in present] if label == "layer:spacer" else []
        sheet(mesh, model, area, holes, lambda y, b=b: zero(y) + b, lambda y, t=t: zero(y) + t, mat)
        if label == "layer:spacer":
            continue
        for i, *_ in present:
            cx, cy = centres[i]
            disc(mesh, cx, cy, 3.6, zero(cy) + t + 0.01, "int:silver", 12)
        groups = rows if label == "layer:membrane-bottom" else cols
        for members in groups.values():
            ms = sorted((centres[i] for i in members), key=(lambda p: p[0]) if label == "layer:membrane-bottom" else (lambda p: -p[1]))
            for a, c in zip(ms, ms[1:]):
                line(label, "line:silver", route(a, c, zero(a[1]) + t + 0.02))
    # The dome sheet (rubber dome boards): one silicone sheet the domes are moulded in.
    if "layer:domeweb" in span_of:
        b, t = span_of["layer:domeweb"]
        mesh.group = "layer:domeweb"
        sheet(mesh, model, area, [], lambda y: zero(y) + b, lambda y: zero(y) + t, "int:dome")
    # The controller board on the bottom sheet's tail, where there is room (else under the sheets).
    b, t = span_of["layer:membrane-bottom"]
    mesh.group = "layer:membrane-bottom"
    blocked = [(centres[i][0] - 9, centres[i][1] - 9, centres[i][0] + 9, centres[i][1] + 9) for i, *_ in present]
    spots = free_spots(area, blocked, MEMBRANE_BOARD[:2])
    bx, by = spots[0] if spots else (area[2] - MEMBRANE_BOARD[0] / 2 - 2, area[3] - MEMBRANE_BOARD[1] / 2 - 2)
    side = "top" if spots else "bottom"
    zb = zero(by) + (t + 0.02 if spots else b - MEMBRANE_BOARD[2] - 0.02)
    W2, D2 = MEMBRANE_BOARD[0] / 2, MEMBRANE_BOARD[1] / 2
    box(mesh, model, bx - W2, by - D2, bx + W2, by + D2, zb, zb + MEMBRANE_BOARD[2], "int:pcb", 0.8)
    box(mesh, model, bx - 4, by - 4, bx + 4, by + 4, zb + MEMBRANE_BOARD[2], zb + MEMBRANE_BOARD[2] + 0.8, "int:chip", 0.3)
    for k in range(3):                                       # its three lock lights
        lx = bx + W2 - 6 - k * 6
        box(mesh, model, lx - 1, by + D2 - 4, lx + 1, by + D2 - 2, zb + MEMBRANE_BOARD[2], zb + MEMBRANE_BOARD[2] + 0.8, "int:led", 0.2)
    for k in range(8):                                       # the sheet's traces running onto it
        off = (k - 3.5) * 1.6
        line("layer:membrane-bottom", "line:silver", route((bx + off, by - D2), (bx + off * 2, by - D2 - 14), zero(by) + t + 0.02))
    anatomy["controller"] = {"atMm": [round(bx, 2), round(by, 2)], "side": side, "package": "membrane controller board (approximation)"}
    # Per key: a rubber dome (and the key's slider) or a scissor's small dome and two frames.
    for i, key, x0, y0, x1, y1, state in present:
        cx, cy = centres[i]
        z = zero(cy)
        mesh.group = f"switch:{i}"
        if build == "rubber-dome-membrane":
            c = span_of["layer:domeweb"][1]
            dome_lo = [(cx + 6.0 * math.cos(a), cy + 6.0 * math.sin(a)) for a in [k * math.pi / 8 for k in range(16)]]
            dome_hi = [(cx + 3.6 * math.cos(a), cy + 3.6 * math.sin(a)) for a in [k * math.pi / 8 for k in range(16)]]
            model.prism(mesh, [(x, y, z + c) for x, y in dome_lo], [(x, y, z + 4.2) for x, y in dome_hi], "int:dome", "int:dome", None)
            box(mesh, model, cx - 2.8, cy - 2.8, cx + 2.8, cy + 2.8, z + 4.2, z + 5.2, "int:housing", 0.5)
        else:
            c = span_of["layer:membrane-top"][1]
            dome_lo = [(cx + 3.2 * math.cos(a), cy + 3.2 * math.sin(a)) for a in [k * math.pi / 6 for k in range(12)]]
            dome_hi = [(cx + 1.8 * math.cos(a), cy + 1.8 * math.sin(a)) for a in [k * math.pi / 6 for k in range(12)]]
            model.prism(mesh, [(x, y, z + c) for x, y in dome_lo], [(x, y, z + 1.4) for x, y in dome_hi], "int:dome", "int:dome", None)
            for (hw, hd, z0, z1) in ((6.2, 4.8, 0.3, 1.0), (4.6, 3.4, 1.1, 1.8)):   # outer and inner frame
                for bx0, by0, bx1, by1 in ((cx - hw, cy - hd, cx + hw, cy - hd + 0.9), (cx - hw, cy + hd - 0.9, cx + hw, cy + hd),
                                           (cx - hw, cy - hd, cx - hw + 0.9, cy + hd), (cx + hw - 0.9, cy - hd, cx + hw, cy + hd)):
                    box(mesh, model, bx0, by0, bx1, by1, z + z0, z + z1, "int:scissor", 0.1)
            for ang in (32, -32):                           # the crossed arms
                a = math.radians(ang)
                hw, hd = 6.0, 0.6
                ring = [(cx + px * math.cos(a) - py * math.sin(a), cy + px * math.sin(a) + py * math.cos(a)) for px, py in ((-hw, -hd), (hw, -hd), (hw, hd), (-hw, hd))]
                model.prism(mesh, [(x, y, z + 0.6) for x, y in ring], [(x, y, z + 1.6) for x, y in ring], "int:scissor", "int:scissor", None, "int:scissor")
