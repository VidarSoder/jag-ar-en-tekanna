"""How a keyboard assembles when it appears: a teleporter that builds it as it is built, from the
inside out. One timing for every viewer: the GLB carries it as an animation ("build") with its
effect parts, and as a table per part (the nodes' extras), so the site's own viewer can redo it in
shaders (glow, dissolve, bloom).

  1. A hologram of the case (a translucent cyan box) flickers up.
  2. A scan beam sweeps the board from front to back; the case (a tray) is printed out of the
     table behind it.
  3. The mechanism's layers drop into the tray one after the other, bottom first (a PCB and its
     plate; a membrane and its dome sheet; a base plate and its membrane).
  4. Every key's switch (or dome) lands in its place, in a wave front to back with a lean left to
     right, spinning a quarter turn and growing from half its size; a key's stabilizer lands just
     before its switch.
  5. Shortly after its switch, every key gets a glowing landing pad and a column of light; the cap
     teleports down the column from high above, spinning a full turn and growing from a third of
     its size, lands on its switch with a squash and settles; the column collapses into the pad,
     which fades. The space bar comes last, heavier.
  6. A system check: once every key is in, a ripple runs out from F and J, each key dipping as if
     pressed.

All times in seconds, lengths in millimetres, the board's frame (x right, y back, z up).
"""

import math

HOLO_IN = 0.25              # the hologram flickers up
SWEEP_START = 0.3           # the scan beam starts at the front edge
SWEEP = 0.95                # and reaches the back edge
LAYER_GAP = 0.08            # after the case is printed, before the first layer
LAYER_FALL = 0.3            # a layer's drop into the tray
LAYER_EVERY = 0.28          # between one layer and the next
LAYER_DROP_MM = 45.0
SWITCH_GAP = 0.06           # after the last layer, before the first switch
SWITCH_SPAN = 0.85          # the switch wave, front to back
SWITCH_LEAN = 0.2           # and left to right
SWITCH_FALL = 0.3
SWITCH_DROP_MM = 50.0
STAB_BEFORE = 0.06          # a stabilizer lands this long before its switch
CAP_AFTER = 0.55            # a cap lands this long after its switch
FLIGHT = 0.42               # a key's fall down its column
SETTLE = 0.26               # its squash and settle after landing
LEAN = 0.28                 # extra delay across the board, left to right
COLUMN_MM = 110.0           # the light column's height (the key starts at its top)
SPACE_COLUMN_MM = 150.0
CHECK_GAP = 0.18            # after the last key, before the check ripple
CHECK_PER_MM = 0.0016       # the ripple's delay per millimetre from the homing keys
CHECK_DIP_MM = 1.4
CHECK_TIME = 0.2
STARTS = ("F", "J")         # where the check ripple starts (the middle of the board if neither)


def _jitter(i):
    """A small, fixed per-key offset, so a row does not land as one."""
    return ((math.sin(i * 12.9898) * 43758.5453) % 1.0 - 0.5) * 0.04


def ease_out(f):
    return 1 - (1 - f) ** 3


def schedule(parts):
    """parts: the builder's (keys, switches, layers, case). Returns {"layers": {label: landing},
    "switches": {index: landing}, "stabs": {index: landing}, "keys": {index: landing}, "check":
    {index: dip time}}."""
    keys, case = parts["keys"], parts["case"]
    W, D = case["widthMm"], case["depthMm"]
    printed = SWEEP_START + SWEEP
    layers = {label: printed + LAYER_GAP + LAYER_FALL + n * LAYER_EVERY for n, label in enumerate(parts.get("layers", []))}
    first = (max(layers.values()) if layers else printed) + SWITCH_GAP + SWITCH_FALL
    switches = {}
    for k in parts.get("switches", []):
        x, y = k["pivotMm"][0], k["pivotMm"][1]
        switches[k["index"]] = first + SWITCH_SPAN * min(max(y / D, 0), 1) + SWITCH_LEAN * x / W + _jitter(k["index"])
    stabs = {i: t - STAB_BEFORE for i, t in switches.items()}
    land = {}
    for k in keys:
        x, y = k["pivotMm"][0], k["pivotMm"][1]
        under = switches.get(k["index"], first + SWITCH_SPAN * min(max(y / D, 0), 1) + SWITCH_LEAN * x / W)
        land[k["index"]] = under + CAP_AFTER + _jitter(k["index"] + 101)
    spaces = [k["index"] for k in keys if k["w"] >= 4]
    last = max(land.values()) if land else first
    for n, i in enumerate(spaces):
        land[i] = last + 0.14 + 0.06 * n
    starts = [k["pivotMm"][:2] for k in keys if k["legend"].strip().upper() in STARTS] or [[W / 2, D / 2]]
    check_from = max(land.values(), default=first) + SETTLE + CHECK_GAP
    check = {k["index"]: check_from + CHECK_PER_MM * min(math.dist(k["pivotMm"][:2], s) for s in starts) for k in keys}
    return {"layers": layers, "switches": switches, "stabs": stabs, "keys": land, "check": check}


def layer_motion(t, land):
    """A layer at time t: (lift mm, scale). Hidden until its drop, materialises as it starts, falls
    into the tray and lands with a small bounce."""
    start = land - LAYER_FALL
    if t < start:
        return LAYER_DROP_MM, 0.0
    if t < land:
        f = (t - start) / LAYER_FALL
        return LAYER_DROP_MM * (1 - f * f), min(1.0, f / 0.25)          # accelerating, like a drop
    f = (t - land) / 0.18
    return (0.9 * math.sin(f * math.pi) if f < 1 else 0.0), 1.0


def switch_motion(t, land):
    """A switch (or stabilizer) at time t: (lift mm, yaw deg, scale). Hidden until its drop, then
    falls spinning a quarter turn and growing from half its size, and seats with a small bounce."""
    start = land - SWITCH_FALL
    if t < start:
        return SWITCH_DROP_MM, 90.0, 0.0
    if t < land:
        e = ease_out((t - start) / SWITCH_FALL)
        return SWITCH_DROP_MM * (1 - e), 90.0 * (1 - e), 0.5 + 0.5 * e
    f = (t - land) / 0.14
    return (0.6 * math.sin(f * math.pi) if f < 1 else 0.0), 0.0, 1.0


def key_motion(t, land, dip_at, heavy=False):
    """A key at time t: (lift mm, yaw deg, tilt deg, scale). Hidden (scale 0) until it enters its
    column, then falls spinning and growing, lands with a squash, settles, and dips in the check."""
    top = SPACE_COLUMN_MM if heavy else COLUMN_MM
    start = land - FLIGHT
    if t < start:
        return top, 360.0, 18.0, (0.0, 0.0, 0.0)
    if t < land:
        e = ease_out((t - start) / FLIGHT)
        g = 0.35 + 0.65 * e
        return top * (1 - e), 360.0 * (1 - e), 18.0 * (1 - e), (g, g, g)
    if t < land + SETTLE:
        f = (t - land) / SETTLE
        sq = (0.18 if heavy else 0.13) * math.exp(-5 * f) * math.cos(f * math.pi * 3)
        return 0.0, 0.0, 0.0, (1 + 0.45 * sq, 1 + 0.45 * sq, 1 - sq)
    if dip_at <= t < dip_at + CHECK_TIME:
        f = (t - dip_at) / CHECK_TIME
        return -CHECK_DIP_MM * math.sin(f * math.pi), 0.0, 0.0, (1.0, 1.0, 1.0)
    return 0.0, 0.0, 0.0, (1.0, 1.0, 1.0)


def column_height(t, land, heavy=False):
    """The light column's height share (0..1) at time t: rises fast from the pad just before the
    key enters it, holds while the key falls, collapses into the pad as the key lands."""
    start = land - FLIGHT
    rise = 0.1
    if t < start - rise:
        return 0.0
    if t < start:
        return ease_out((t - (start - rise)) / rise)
    if t < land:
        return 1.0
    if t < land + 0.14:
        return 1 - (t - land) / 0.14
    return 0.0


def pad_scale(t, land):
    """The landing pad's scale (0..1): pops up as the column rises, fades after the key lands."""
    start = land - FLIGHT - 0.1
    if t < start:
        return 0.0
    if t < start + 0.08:
        return (t - start) / 0.08
    if t < land + 0.12:
        return 1.0
    if t < land + 0.32:
        return 1 - (t - land - 0.12) / 0.2
    return 0.0


def hologram_scale(t):
    """The hologram's scale: flickers up, holds while the beam prints the case, then folds away."""
    if t < 0:
        return 0.0
    if t < HOLO_IN:
        f = t / HOLO_IN
        return f * (0.75 + 0.25 * math.cos(f * math.pi * 6) ** 2)     # a flicker
    end = SWEEP_START + SWEEP
    if t < end:
        return 1.0
    if t < end + 0.25:
        return 1 - (t - end) / 0.25
    return 0.0


def beam_position(t):
    """The scan beam's place across the board (0 front .. 1 back), or None when it is not there."""
    f = (t - SWEEP_START) / SWEEP
    return None if f < 0 or f > 1 else f


def case_depth(t):
    """How much of the case the beam has printed (0..1, from the front edge)."""
    f = (t - SWEEP_START) / SWEEP
    return min(max(f, 0.0), 1.0)


def printed():
    """When the case is fully printed."""
    return SWEEP_START + SWEEP


def duration(times):
    ends = [t + SETTLE for t in times["keys"].values()] + [t + CHECK_TIME for t in times["check"].values()]
    ends += [t + 0.2 for t in [*times["layers"].values(), *times["switches"].values()]]
    return max(ends, default=printed()) + 0.05
