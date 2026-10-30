"""How a keyboard assembles when it appears: an anatomy, then the build. One timing for every
viewer: the GLB carries it as an animation ("build"), and as a table per part (the nodes' extras)
and per beat (the scene's extras), so a page can narrate it and the site's own viewer can redo it
in shaders.

  1. Plan: the board's plan is drawn on the mat in cyan lines, from the middle out: the case's
     outline, every key's outline and two dimension lines.
  2. Extrude: the parts grow out of nothing, each at its height in an exploded stack over the
     plan, bottom first: the case on the mat, the mechanism's layers above it, every switch (and
     stabilizer) in a wave, every cap in a wave above those. A part grows upward from its own base.
  3. Anatomy: the stack holds, every level breathing a little out of step with the next.
  4. Assemble, bottom up: each layer drops into place (falling, not easing: a drop speeds up),
     seats with a small click and settles; the switches drop into the plate in a wave from the
     middle out; then the caps, each landing on its switch, pressing it a key's travel and
     springing back, with a cyan contact frame flashing out from it. The space bar comes last.
  5. Power on: a band of light sweeps under the caps left to right, each key lifting as it passes.
  6. Type: the board types SEETANGENT, key by key (and, on the desk, the words appear on the
     monitor: merge_setting.py).
  7. With a photo and special caps (stains, wear, stickers): their real print is laid on from the
     photo, swept left to right behind a second pass of the light (model.photo_skin).

A board with a PCB is populated on the spot while it grows: its copper traces printed across it
left to right, then its pads and diodes a row at a time from the back, then its controller and
USB port set down.

Parts move only straight up and down and grow only upward: nothing spins or swings through a
neighbour, nothing squashes sideways. All times in seconds, lengths in millimetres, the board's
frame (x right, y back, z up).
"""

import math

PLAN = (0.0, 0.7)            # the plan draws on, from the middle out
EXTRUDE_AT = 0.45            # the case starts to grow
EXTRUDE = 0.34               # one part's growth
LAYER_EVERY = 0.2            # between one layer's growth and the next
WAVE = 0.5                   # a wave of switches or caps growing, middle out
GAP_MM = 34.0                # between levels of the exploded stack
CAP_GAP_MM = 12.0            # extra air over the switches, for the caps
SHEET_GAP_MM = 16.0          # between a membrane board's thin sheets
SHEETS = ("layer:membrane-bottom", "layer:spacer", "layer:membrane-top")
HOLD = 0.9                   # the anatomy, held
BREATH_MM = 1.2              # each level's float while held
FALL_MM_S2 = 6000.0          # a drop's acceleration (about 0.6 g): a little slow, so the eye can follow it
SEAT_MM = 0.5                # a layer's or switch's click below its place, then back
TRAVEL_MM = 1.2              # a cap's press into its switch as it lands
SETTLE = 0.16
SWITCH_GAP = 0.08            # after the last layer seats, before the first switch drops
SWITCH_WAVE = 0.6
CAP_LEAD = 0.42              # the first cap drops this long after the first switch
CAP_WAVE = 0.95
FLASH = 0.24                 # a contact frame's flash
TRACE_SWEEP = 0.75           # the copper traces printed across the board, left to right
ROW_EVERY = 0.07             # between one row of pads and diodes and the next
PLACE = 0.32                 # the controller and its port, dropped in
POP = 0.22                   # a row's parts popping up
SCAN = 0.8                   # the power-on light, across the board
BUMP_MM = 0.9                # each key's lift as the light passes under it
SKIN_SWEEP = 1.1             # the photo laid onto the model, across the board
TYPE_GAP = 0.3               # after the last cap, before typing
TYPE_EVERY = 0.15
TYPE_DOWN, TYPE_HOLD, TYPE_UP = 0.045, 0.03, 0.07   # 0.145 s: a double letter stays two presses
TYPE_MM = 3.2                # a typed key goes all the way down
WORD = "SEETANGENT"
STARTS = ("F", "J")          # the middle of the waves (the middle of the board if neither)


def ease_out(f):
    return 1 - (1 - f) ** 3


def smooth(f):
    f = min(max(f, 0.0), 1.0)
    return f * f * (3 - 2 * f)


def fall_time(h):
    """How long a part takes to fall h millimetres from rest."""
    return math.sqrt(2 * h / FALL_MM_S2) if h > 0 else 0.0


def _jitter(i):
    """A small, fixed per-part offset, so a wave does not move as one."""
    return ((math.sin(i * 12.9898) * 43758.5453) % 1.0 - 0.5) * 0.03


def schedule(parts):
    """parts: the builder's (keys, switches, stabs, layers, case). Returns the levels' heights,
    every part's growth and landing time, the typing, the beats and the duration."""
    keys, case = parts["keys"], parts["case"]
    W, D = case["widthMm"], case["depthMm"]
    layers = parts.get("layers", [])
    nl = len(layers)
    lift, h = {"case": 0.0}, 0.0
    for label in layers:                                     # thin sheets sit closer together than boards
        h += SHEET_GAP_MM if label in SHEETS else GAP_MM
        lift[label] = h
    lift["switch"] = h + GAP_MM
    lift["key"] = h + 2 * GAP_MM + CAP_GAP_MM
    starts = [k["pivotMm"][:2] for k in keys if k["legend"].strip().upper() in STARTS] or [[W / 2, D / 2]]
    far = max(math.dist(p, s) for p in ([0, 0], [W, 0], [0, D], [W, D]) for s in starts)
    reach = lambda xy: min(math.dist(xy, s) for s in starts) / far          # 0 at F/J .. 1 at the far corner

    grow, subs = {"case": EXTRUDE_AT}, {}
    t = EXTRUDE_AT
    for label in layers:
        t += LAYER_EVERY
        grow[label] = t
        mine = [p for p in parts.get("subs", []) if p["parent"] == label]
        if mine:                                             # a board populated on the spot: traces, rows, chip
            at = t + EXTRUDE * 0.7
            for p in mine:
                if p["kind"] == "traces":
                    subs[p["label"]] = at
                    at += TRACE_SWEEP * 0.45
                elif p["kind"] == "row":
                    subs[p["label"]] = at
                    at += ROW_EVERY
                else:
                    subs[p["label"]] = at + 0.1
                    at += 0.1 + PLACE
            t = at - LAYER_EVERY * 0.4
    first_switch = t + LAYER_EVERY
    switches = {s["index"]: s for s in parts.get("switches", [])}
    grow_switch = {i: first_switch + WAVE * reach(s["pivotMm"][:2]) + _jitter(i) for i, s in switches.items()}
    first_cap = first_switch + WAVE * 0.55
    grow_key = {k["index"]: first_cap + WAVE * reach(k["pivotMm"][:2]) + _jitter(k["index"] + 7) for k in keys}
    grown = max([EXTRUDE_AT, *grow.values(), *grow_switch.values(), *grow_key.values()]) + EXTRUDE

    hold_from, assemble = grown, grown + HOLD
    land = {}
    t = assemble
    for label in layers:                                     # the layers, bottom first
        t += fall_time(lift[label])
        land[label] = t
        t += SETTLE * 0.6
    switch_from = t + SWITCH_GAP
    land_switch = {i: switch_from + SWITCH_WAVE * reach(s["pivotMm"][:2]) + _jitter(i) + fall_time(lift["switch"])
                   for i, s in switches.items()}
    land_stab = {i: t0 - 0.05 for i, t0 in land_switch.items()}
    cap_from = switch_from + CAP_LEAD
    land_key = {}
    for k in keys:
        t0 = cap_from + CAP_WAVE * reach(k["pivotMm"][:2]) + _jitter(k["index"] + 13) + fall_time(lift["key"])
        land_key[k["index"]] = max(t0, land_switch.get(k["index"], 0.0) + 0.12)    # never before its switch
    spaces = [k["index"] for k in keys if k["w"] >= 4]
    last = max(land_key.values(), default=cap_from)
    for n, i in enumerate(spaces):
        land_key[i] = last + 0.16 + 0.08 * n
    built = max(land_key.values(), default=cap_from) + SETTLE
    power = built + 0.15                                     # the power-on scan, left to right
    scan_key = {k["index"]: power + SCAN * min(max(k["pivotMm"][0] / W, 0), 1) for k in keys}
    built = power + SCAN + 0.2

    typed = []
    by_letter = {}
    for k in keys:
        by_letter.setdefault(k["legend"].strip().upper(), []).append(k["index"])
    t = built + TYPE_GAP
    for ch in WORD:
        if by_letter.get(ch):
            typed.append((by_letter[ch][0], t))
            t += TYPE_EVERY
    done = (typed[-1][1] + TYPE_DOWN + TYPE_HOLD + TYPE_UP if typed else built) + 0.15
    texture = None
    if parts.get("skins"):                                   # the photo laid on, left to right, behind a second light
        texture = done + 0.2
        done = texture + SKIN_SWEEP + POP + 0.3

    beats = [{"part": "plan", "at": PLAN[0]}, {"part": "case", "at": grow["case"]}]
    for label in layers:
        beats.append({"part": label, "at": grow[label]})
        for p in parts.get("subs", []):
            if p["parent"] == label and p["kind"] in ("traces", "controller"):
                beats.append({"part": p["kind"], "at": subs[p["label"]]})
            elif p["parent"] == label and p["kind"] == "row" and p.get("row") == 0:
                beats.append({"part": "components", "at": subs[p["label"]], "count": sum(1 for q in parts["subs"] if q["kind"] == "row")})
    if switches:
        beats.append({"part": "switches", "at": first_switch, "count": len(switches)})
    if parts.get("stabs"):
        beats.append({"part": "stabs", "at": first_switch + 0.12, "count": len(parts["stabs"])})
    beats.append({"part": "keys", "at": first_cap, "count": len(keys)})
    beats.append({"part": "anatomy", "at": hold_from})
    beats.append({"part": "assemble", "at": assemble})
    beats.append({"part": "power", "at": power})
    if typed:
        beats.append({"part": "type", "at": built + TYPE_GAP})
    if texture is not None:
        beats.append({"part": "texture", "at": texture})
    beats.append({"part": "done", "at": done})
    beats.sort(key=lambda b: b["at"])
    skin = {p["label"]: texture + SKIN_SWEEP * p["at"] for p in parts.get("skins", [])} if texture is not None else {}
    return {"lift": lift, "grow": grow, "subs": subs, "power": power, "texture": texture, "skin": skin, "scanKey": scan_key, "growSwitch": grow_switch, "growKey": grow_key,
            "hold": (hold_from, assemble), "land": land, "landSwitch": land_switch, "landStab": land_stab,
            "landKey": land_key, "typed": typed, "built": built, "beats": beats, "duration": done}


def grow_share(t, start):
    """How much of a part has grown (0..1) at time t: up from its base, slowing as it finishes."""
    return ease_out(min(max((t - start) / EXTRUDE, 0.0), 1.0))


def breath(t, hold, level):
    """A level's float (mm) while the anatomy is held: out of step with its neighbours, and zero
    at the hold's start and end, so nothing jumps."""
    a, b = hold
    if not a < t < b:
        return 0.0
    f = (t - a) / (b - a)
    return BREATH_MM * math.sin(f * math.pi) * math.sin(f * math.pi * 1.5 + level * 0.9)


def drop(t, land, height, seat=SEAT_MM):
    """Height over its place (mm) of a part dropped from `height` to land at `land`: still until it
    lets go, then falling (speeding up) to its place, a click `seat` below it, and settling back."""
    start = land - fall_time(height)
    if t <= start:
        return height
    if t < land:
        f = (t - start) / (land - start)
        return height * (1 - f * f)
    f = (t - land) / SETTLE
    if f >= 1:
        return 0.0
    return -seat * math.sin(f * math.pi) * math.exp(-2.2 * f)


def press(t, typed):
    """A typed key's depth (mm, negative down) at time t, from its typing times."""
    depth = 0.0
    for t0 in typed:
        d = t - t0
        if 0 <= d < TYPE_DOWN:
            depth = min(depth, -TYPE_MM * smooth(d / TYPE_DOWN))
        elif TYPE_DOWN <= d < TYPE_DOWN + TYPE_HOLD:
            depth = min(depth, -TYPE_MM)
        elif TYPE_DOWN + TYPE_HOLD <= d < TYPE_DOWN + TYPE_HOLD + TYPE_UP:
            depth = min(depth, -TYPE_MM * (1 - smooth((d - TYPE_DOWN - TYPE_HOLD) / TYPE_UP)))
    return depth


def sweep(t, start):
    """How far the traces are printed (0..1) at time t, from the left."""
    return smooth((t - start) / TRACE_SWEEP)


def pop(t, start):
    """A row of small parts appearing: from nothing to a little past full size and back."""
    f = (t - start) / POP
    if f <= 0:
        return 0.0
    if f >= 1:
        return 1.0
    return ease_out(f) * (1 + 0.25 * math.sin(f * math.pi))


def placed(t, start, height=18.0):
    """A part set down from height (mm) onto its place."""
    return drop(t, start + PLACE, height, 0.2)


def bump(t, at):
    """A key's small lift (mm) as the power-on light passes under it."""
    f = (t - at) / 0.22
    return BUMP_MM * math.sin(f * math.pi) if 0 < f < 1 else 0.0


def scan_x(t, power, width, texture=None):
    """The light's place across the board (mm from the left), or None when it is off: the power-on
    sweep, and again as the photo is laid on."""
    for start, span in ((power, SCAN), (texture, SKIN_SWEEP)):
        if start is None:
            continue
        f = (t - start) / span
        if -0.05 <= f <= 1.05:
            return -0.1 * width + 1.2 * width * min(max(f, 0), 1)
    return None


def flash(t, at):
    """A contact frame's scale (0 hidden) at time t: out from the key, then gone."""
    f = (t - at) / FLASH
    if f < 0 or f >= 1:
        return 0.0
    return 1.0 + 0.32 * ease_out(f)


def plan_share(t, end):
    """How much of the plan is drawn (0..1): out from the middle, held, then folded away once the
    board stands on it."""
    if t < PLAN[1]:
        return ease_out(max(t - PLAN[0], 0.0) / (PLAN[1] - PLAN[0]))
    if t < end:
        return 1.0
    return max(0.0, 1 - (t - end) / 0.3)
