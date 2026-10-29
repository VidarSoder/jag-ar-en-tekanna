"""How a keyboard assembles when it appears: the case rises out of the table, then the keys come in
a wave that starts at the homing keys (F and J, where the fingers rest) and spreads outward, each
key dropping in with a little turn, landing with a squash and a bounce; the space bar comes last,
heavier. One timing for every viewer: the GLB carries it as an animation ("build") and as a table
per key (the node's extras), so the site's own viewer can play the same thing in a shader.

All times in seconds, lengths in millimetres, the board's frame (x right, y back, z up).
"""

import math

CASE_RISE = 0.7             # the case grows up out of the table
FIRST_KEY = 0.55            # the homing keys start landing while the case finishes
PER_U = 0.075               # seconds per key unit of distance from the nearest homing key
KEY_TIME = 0.46             # one key: drop, land, bounce, settle
DROP_MM = 55.0
SPACE_DROP_MM = 80.0
STARTS = ("F", "J")         # where the wave starts; the main block's middle when a board has neither


def _jitter(i):
    """A small, fixed per-key offset, so a ring of keys does not land as one."""
    return ((math.sin(i * 12.9898) * 43758.5453) % 1.0 - 0.5) * 0.05


def schedule(keys):
    """keys: the builder's parts (index, u, w, legend). Returns {index: start time}."""
    centre = lambda k: (k["u"][0] + k["w"] / 2, k["u"][1] + 0.5)
    starts = [centre(k) for k in keys if k["legend"].strip().upper() in STARTS]
    if not starts:
        xs = sorted(centre(k)[0] for k in keys)
        ys = sorted(centre(k)[1] for k in keys)
        starts = [(xs[len(xs) // 2], ys[len(ys) // 2])]
    times = {}
    for k in keys:
        cx, cy = centre(k)
        d = min(math.hypot(cx - sx, (cy - sy) * 1.2) for sx, sy in starts)
        times[k["index"]] = FIRST_KEY + d * PER_U + _jitter(k["index"])
    spaces = [k["index"] for k in keys if k["w"] >= 4]      # the space bar(s): last, after a beat
    last = max(times.values()) if times else FIRST_KEY
    for n, i in enumerate(spaces):
        times[i] = last + 0.12 + 0.05 * n
    return times


def _ease_in(t):
    return t * t


def key_motion(t, heavy=False):
    """A key's offset t seconds into its own motion (KEY_TIME long): (lift mm, yaw deg, tilt deg,
    scale xyz). Falls (accelerating), lands at 62 % of it with a squash, bounces once and settles."""
    drop = SPACE_DROP_MM if heavy else DROP_MM
    land = 0.62
    t = t / KEY_TIME                                         # the key's own time, 0..1
    if t >= 1:
        return 0.0, 0.0, 0.0, (1.0, 1.0, 1.0)                # at rest
    if t <= 0:
        return drop, 9.0, 12.0, (0.0, 0.0, 0.0)             # not there yet
    if t < land:
        f = t / land
        e = _ease_in(f)
        grow = min(1.0, f * 4)                                # pops into being as it starts to fall
        return drop * (1 - e), 9.0 * (1 - e), 12.0 * (1 - e), (grow, grow, grow)
    f = (t - land) / (1 - land)                              # 0..1 after landing
    squash = math.exp(-6 * f) * math.cos(f * math.pi * 3)    # a damped wobble
    sq = (0.16 if heavy else 0.12) * squash
    lift = max(0.0, math.sin(f * math.pi) * (2.5 if heavy else 1.6) * (1 - f))
    return lift, 0.0, 0.0, (1 + sq * 0.4, 1 + sq * 0.4, 1 - sq)


def case_motion(t):
    """The case's vertical scale at t seconds (eases out of the table)."""
    f = min(max(t / CASE_RISE, 0.0), 1.0)
    return 1 - (1 - f) ** 3 if f > 0 else 0.0


def duration(times):
    return (max(times.values()) if times else 0) + KEY_TIME + 0.05
