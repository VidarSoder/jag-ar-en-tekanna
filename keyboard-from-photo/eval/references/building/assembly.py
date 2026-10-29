"""How a keyboard assembles when it appears: a teleporter. One timing for every viewer: the GLB
carries it as an animation ("build") with its effect parts, and as a table per key (the nodes'
extras), so the site's own viewer can redo it in shaders (glow, dissolve, bloom).

  1. A hologram of the case (a translucent cyan box) flickers up.
  2. A scan beam sweeps the board from front to back; the real case is printed out of the table
     behind it.
  3. As the beam passes, every key gets a glowing landing pad and a column of light; the key
     teleports down the column from high above, spinning a full turn and growing from a third of
     its size, lands with a squash and settles; the column collapses into the pad, which fades.
     The wave follows the beam front to back, with a lean left to right; the space bar comes last,
     heavier.
  4. A system check: once every key is in, a ripple runs out from F and J, each key dipping as if
     pressed.

All times in seconds, lengths in millimetres, the board's frame (x right, y back, z up).
"""

import math

HOLO_IN = 0.25              # the hologram flickers up
SWEEP_START = 0.3           # the scan beam starts at the front edge
SWEEP = 1.15                # and reaches the back edge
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


def schedule(keys, case):
    """keys: the builder's parts (index, pivotMm, w, legend); case: widthMm, depthMm. Returns
    {index: landing time} and the check ripple's {index: dip time}."""
    W, D = case["widthMm"], case["depthMm"]
    land = {}
    for k in keys:
        x, y = k["pivotMm"][0], k["pivotMm"][1]
        beam_at = SWEEP_START + SWEEP * min(max(y / D, 0), 1)       # when the beam passes the key
        land[k["index"]] = beam_at + FLIGHT + 0.08 + LEAN * x / W + _jitter(k["index"])
    spaces = [k["index"] for k in keys if k["w"] >= 4]
    last = max(land.values()) if land else SWEEP_START + SWEEP
    for n, i in enumerate(spaces):
        land[i] = last + 0.14 + 0.06 * n
    starts = [k["pivotMm"][:2] for k in keys if k["legend"].strip().upper() in STARTS] or [[W / 2, D / 2]]
    check_from = max(land.values()) + SETTLE + CHECK_GAP
    check = {k["index"]: check_from + CHECK_PER_MM * min(math.dist(k["pivotMm"][:2], s) for s in starts) for k in keys}
    return land, check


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


def duration(land, check):
    return max(max(land.values()) + SETTLE, max(check.values()) + CHECK_TIME) + 0.05
