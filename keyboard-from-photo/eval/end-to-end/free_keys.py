"""Free key arrays (docs/free-shapes.md, stage A): the keys the photo shows become the board, not the layout
library's keys laid on it.

Today's pass 2 lays the layout step 1 named on the aligner's marks, so a key the layout lacks is lost and a key
it has is built whether the photo shows it or not. Here the teacher's own key head (a reader run trained with
--keys) finds every cap top on the photo, and (chain.free_pass runs these):

1. each found cap top is laid on the board (lay): its corners through the camera from step 1's corners onto the
   plane of step 1's built cap tops (world mm: x right, y to the back). Where step 1's corners cannot hold the keys
   (a twisted quad, or under FRAME_SHARE of the keys landing as cap tops can, as on a split board), the frame is made
   from the keys themselves (corners_from_keys);
2. each key keeps its place in that frame's mm, so the built key lands where it was found; its size in u comes from
   the pitch measured on the keys themselves (pitch_of: neighbours' spacing in each key's own frame): 1 u plus its
   top's excess over a 1 u key's top on this photo (one_u_top), snapped to the sizes keys are made in; a turn under TURN_DEG is none;
   a row of keys no taller than ROW_U shares one line;
3. each found key is matched one to one with the layout's keys where pass 2 put them, where step 1 put them, or
   laid on the found keys themselves as pass 2 lays them on marks (refit), whichever meets the most: a matched key
   keeps the layout's role, ISO place, profile row and colour, and its legend (as pass 2 patched it) unless the key
   reader, reading the found cap top itself, says otherwise (legend_for: SURE, or LOOSE where the layout does not
   explain the board, as a wrong layout's legends are wrong); an unmatched key takes the reader's legend where it is
   LOOSE sure, its role from the key head, the nearest layout key's profile row; a
   layout key no found key took is kept only where pass 2's fit holds (KEEP_SHARE), the aligner marked it and no
   found key is near (two detectors say it is there);
4. the case is step 1's: its border on each side is what is left between the keys and its edge, at least the
   schema's -10 mm (where keys stick out further, the case grows and how["shiftMm"] says by how much).

The library stays a prior: when the layout explains the photo, or the key head plainly missed keys the layout has
(library()), the chain keeps today's description; otherwise the free one. Both are returned, so the end-to-end
check scores both (placings "free" and "auto").
"""

import copy
import math
import os

import numpy as np
import torch
from scipy.optimize import linear_sum_assignment

from aligner import GAP_U, PITCH_MM  # noqa: E402
from finder import ROLES, decode, image_order, letterbox, short_side  # noqa: E402
import legend_rules  # noqa: E402

THRESHOLD = 0.5                     # a key head peak this sure is a key (score-finder.py's default)
SIZES_U = (1, 1.25, 1.5, 1.75, 2, 2.25, 2.5, 2.75, 3, 6, 6.25, 7)   # widths keys are made in
ONE_U_SHARE = 0.3                   # the found tops' widths at this quantile are a 1 u key's (corners_from_keys's too)
SNAP_U = 0.2                        # a measured width this close to one of them is it; else to the nearest quarter
HEIGHTS_U = (1, 2)
LAYOUT_SIZE_U = float(os.environ.get("FREE_LAYOUT_SIZE", 0.3))   # a found key matched to a layout key takes the layout's width
                                    # and height where its measured one (before snapping) is within this many u of it: the
                                    # tops measure to about 0.1 u, so 1 u keys snapped to 1.25 on whole boards (2026-11-22:
                                    # razer-blackwidow-chroma-box sizes 0.63 on free keys, 1.0 on the layout's; 35 boards
                                    # place by free keys). Pilot on 9 free-keys boards (Pro): 0.12 changes nothing, 0.2
                                    # +0.073, 0.3 +0.152 summed (razer 0.728 -> 0.808, ducky 0.848 -> 0.901; filco and
                                    # logitech-mx-keys -0.005 each); 0 turns it off
LAYOUT_BIAS_U = float(os.environ.get("FREE_LAYOUT_BIAS", 0.06))   # ... but only where the measure is off: the median
                                    # measure, less 1, of the LAYOUT_BIAS_NEAR nearest keys the layout makes 1 u is past this.
                                    # The whole check (2026-11-23) found the layout's sizes wrong where the measure was right:
                                    # apple-keyboard-ii-blue (Delete, Tab 1.75 made 1.5, ...) -2.2, apple-keyboard-m0116
                                    # (arrows 1 made 1.25) -1.9 points, while on razer and ducky the nav keys and the number
                                    # pad's measured 1.25. Over the whole board the median is 0.005-0.044 on all 11 pilot
                                    # boards (how["oneBias"]): the measure goes off in places (the far side of the photo)
LAYOUT_BIAS_NEAR = 6
TURN_DEG = 5                        # a key turned less than this is straight
ROW_U = 0.2                         # keys whose centres are this close across share a row line
MATCH_U = 0.45                      # a found key and a layout key are one within this many key widths
LIBRARY_SHARE = 0.95                # the layout explains the photo's keys: both shares at least this
LIBRARY_FOUND = 0.9                 # or this share of the found keys, when the head saw fewer than the layout has
HEAD_SAW = 0.45                     # or the head found under this share of the layout's keys: it failed on this photo
GEOMETRY = ("x", "y", "w", "h", "x2", "y2", "w2", "h2", "r", "rx", "ry", "shape", "polygon", "at", "remove")
ROLE_SURE = 0.6                     # the key head's role this sure is written in
KEEP_SHARE = 0.6                    # layout keys are kept (where the aligner marked them) only when the fit holds this well
KEEP_APART_U = 0.7                  # and no found key is this near
SURE = 0.9                          # the key reader this sure is written in over the layout's legend (chain.SURE)
LOOSE = float(os.environ.get("FREE_LOOSE", 0.5))    # where no layout explains the board: the reader this sure is written in
DROP = os.environ.get("FREE_DROP", "0") == "1"     # and a layout legend it does not confirm then goes (blank, not wrong; off:
                                                   # on 2026-11-14 it cut invented legends 1,607 -> 1,133 but cost 7 boards
                                                   # up to 0.09 e2e, where the layout was mostly right)
FRAME_SHARE = 0.6                   # step 1's frame holds when at least this share of the found keys lie sanely on it
BORDER_U = 0.4                      # the case border round the keys when the frame is made from them
APART_U = 1.0                       # groups of found keys this far apart (edge to edge, u) are bodies of their own
APART_SHARE = 0.2                   # each holding at least this share of the keys (a smaller group joins the nearest)
BODIES_EVEN = float(os.environ.get("BODIES_EVEN", 0.5))   # unless step 1 read the board as split, groups apart are bodies
                                    # only when the smaller holds at least this share of the larger's keys: a split board's
                                    # halves are about even, a keypad beside the main block of one case is not (lisa-2-museum:
                                    # 41 + 13 keys 1.6 u apart, read unibody, built as two thin shells; a real split stands
                                    # 1.2 u apart on corne, so no gap tells them apart). 0: any groups apart are bodies
BODY_BORDER_MM = 5.0                # a body's shell round its keys (split halves are thin: a PCB, a slim case)


@torch.no_grad()
def find(readers, photo):
    """The teacher's key head on the photo: [{quad (4 x 2 photo px, clockwise from the top-left as seen),
    sure, kind, role (name, p)}], most sure first. None when the step-1 run has no key head."""
    if readers.reader is None or not readers.key_input:
        return None
    img, (s, ox, oy) = letterbox(photo, readers.key_input)
    x = torch.from_numpy(np.asarray(img, np.float32) / 255).permute(2, 0, 1)[None].to(readers.device)
    k = readers.reader(x)["keys"]
    got = decode(k["heat"][0], k["quad"][0], THRESHOLD, anatomy=k["anatomy"][0] if "anatomy" in k else None)
    out = []
    for q, sure, *extra in got:
        e = extra[0] if extra else {}
        out.append({"quad": (np.asarray(q, float) - [ox, oy]) / s, "sure": float(sure), "kind": e.get("kind"), "role": e.get("role")})
    return out


def cap_plane(tops):
    """The plane of the built cap tops (world mm): z = a x + b y + c, least squares over every top's corners."""
    p = np.concatenate(list(tops.values()))
    a, b, c = np.linalg.lstsq(np.c_[p[:, 0], p[:, 1], np.ones(len(p))], p[:, 2], rcond=None)[0]
    return a, b, c


def on_plane(cam, pixels, plane):
    """Photo px (n, 2) -> world mm (n, 3) on the plane z = a x + b y + c (the camera has no lens bend here)."""
    a, b, c = plane
    px = np.asarray(pixels, float)
    rays = np.c_[(px[:, 0] - cam.W / 2) / cam.f, (px[:, 1] - cam.H / 2) / cam.f, np.ones(len(px))] @ cam.R   # camera -> world
    o = cam.position()
    n = np.array([a, b, -1.0])
    t = -(n @ o + c) / (rays @ n)
    t = np.where(t > 0, t, np.nan)                            # behind the camera: nowhere
    return o + t[:, None] * rays


def footprint(world):
    """A cap top's four corners on the board (world xy) -> centre, the width and depth of its top (mm) and its turn
    (degrees, the edge nearest the board's x axis, counter-clockwise seen from above)."""
    q = np.asarray(world, float)[:, :2]
    centre = q.mean(0)
    edges = np.roll(q, -1, 0) - q
    lengths = np.linalg.norm(edges, axis=1)
    angles = np.degrees(np.arctan2(edges[:, 1], edges[:, 0]))
    across = [i for i in range(4) if abs(((angles[i] + 45) % 90) - 45) == min(abs(((a + 45) % 90) - 45) for a in angles)][0]
    turn = ((angles[across] + 45) % 90) - 45
    x_like = abs(math.cos(math.radians(angles[across] - turn))) > 0.5   # this edge runs along x (else along y)
    first, second = (lengths[[0, 2]].mean(), lengths[[1, 3]].mean())
    w, d = (first, second) if (across % 2 == 0) == x_like else (second, first)
    return centre, w, d, float(turn)


def pitch_of(keys):
    """The board's key pitch (mm across, mm down) from the keys themselves: the median distance to the next key on
    the right and to the nearest key below, each seen in the key's own frame (a turned half's rows run turned), among
    keys of one width. Where too few neighbours are found: the keys' own tops (the median short side is about one key
    less the gap round a cap). The board's mm are step 1's, which may be stretched when it read the wrong layout:
    measured here, a key's size in u comes out right anyway."""
    own = float(np.median([min(k["w"], k["d"]) for k in keys])) / (1 - GAP_U) if keys else PITCH_MM
    if len(keys) < 8:
        return own, own
    c = np.array([k["centre"] for k in keys])
    widths = np.array([k["w"] for k in keys])
    across, down = [], []
    for i, k in enumerate(keys):
        t = math.radians(k["turn"])
        d = c - c[i]
        along, side = d @ [math.cos(t), math.sin(t)], d @ [-math.sin(t), math.cos(t)]   # side: to the back
        right = (along > 0.5 * own) & (np.abs(side) < 0.45 * own) & (np.abs(widths - widths[i]) < 0.15 * own)   # a column stagger too
        if right.any():
            j = np.flatnonzero(right)[np.argmin(along[right])]
            if along[j] < 1.4 * own:
                across.append(along[j] - (widths[j] - widths[i]) / 2)
        below = (-side > 0.6 * own) & (np.abs(along) < 0.6 * own)
        if below.any():
            j = np.flatnonzero(below)[np.argmin(-side[below])]
            if -side[j] < 1.4 * own:
                down.append(-side[j])
    ok = lambda v: 0.75 * own < v < 1.35 * own   # noqa: E731 - a neighbour about a key away
    across, down = [v for v in across if ok(v)], [v for v in down if ok(v)]
    px = float(np.median(across)) if len(across) >= 5 else own
    py = float(np.median(down)) if len(down) >= 5 else px
    return px, py


def one_u_top(keys, pitch):
    """A 1 u key's top (mm across, mm down) as the key head draws it on this photo: most keys are 1 u, so the widths'
    ONE_U_SHARE quantile and the depths' median. A key is 1 u plus its top's excess over that, in pitches. Where the
    head draws cap tops (a flat modern cap) this is the pitch less the gap round a cap, the sizes as GAP_U gives them;
    on tall sculpted caps seen from the front (vintage boards) the head takes in their sides too, and a gap of GAP_U
    made their 1 u keys 1.25 to 2 u (gold's Apple II, IIe and Lisa, 2026-11-15)."""
    if len(keys) < 8:
        return pitch[0] * (1 - GAP_U), pitch[1] * (1 - GAP_U)
    return float(np.quantile([k["w"] for k in keys], ONE_U_SHARE)), float(np.median([k["d"] for k in keys]))


def snapped(v, sizes):
    """A measured size (u) as keys are made: the nearest of sizes within SNAP_U, else the nearest quarter."""
    best = min(sizes, key=lambda s: abs(s - v))
    return float(best) if abs(best - v) <= SNAP_U else max(0.5, round(v * 4) / 4)


def rows(keys):
    """Straight keys in one row share its line: keys sorted down the board split where the next centre is more than
    ROW_U below the last; a group no taller than ROW_U takes its median line (a column-staggered or curved run of
    keys, taller than that, keeps its own places)."""
    straight = sorted((k for k in keys if not k.get("r")), key=lambda k: k["cy"])
    groups, group = [], []
    for k in straight:
        if group and k["cy"] - group[-1]["cy"] > ROW_U / 2:
            groups.append(group)
            group = []
        group.append(k)
    groups.append(group)
    for g in groups:
        if g and g[-1]["cy"] - g[0]["cy"] <= ROW_U:
            line = float(np.median([k["cy"] for k in g]))
            for k in g:
                k["cy"] = line


def unit_of(quad):
    """Photo px per key width at a cap top (its short side is about 1 - GAP_U of a key)."""
    return short_side(quad) / (1 - GAP_U)


def matched(found, layout):
    """Found keys and layout keys (photo px centres) one to one within MATCH_U key widths: {found index: layout
    index}."""
    if not found or not layout:
        return {}
    fc = np.array([f["photoCentre"] for f in found])
    lc = np.array([k["at"] for k in layout])
    units = np.array([unit_of(f["quad"]) for f in found])
    cost = np.linalg.norm(fc[:, None] - lc[None], axis=-1) / np.maximum(units, 1e-6)[:, None]
    big = 1e6
    rows_, cols = linear_sum_assignment(np.where(cost <= MATCH_U, cost, big))
    return {int(r): int(c) for r, c in zip(rows_, cols) if cost[r, c] <= MATCH_U}


def sane(f):
    """A found key laid on the board as a cap top can be (mm)."""
    return bool(np.isfinite(f["centre"]).all() and 3 < f["w"] < 200 and 3 < f["d"] < 60)


def lay(found, cam, plane):
    """Each found key laid on the board's cap plane through the camera: its photo centre, board centre, top's width,
    depth (mm) and turn, in place; returns the share laid sanely."""
    for f in found:
        f["photoCentre"] = f["quad"].mean(0)
        world = on_plane(cam, f["quad"], plane)
        f["centre"], f["w"], f["d"], f["turn"] = footprint(world) if np.isfinite(world).all() else (np.full(2, np.nan), 0, 0, 0)
    return sum(map(sane, found)) / max(1, len(found))


def convex(corners):
    """Four corners in order make a convex quad (step 1 can give a twisted one, as on a split board)."""
    q = np.asarray(corners, float)
    cross = lambda a, b: a[0] * b[1] - a[1] * b[0]   # noqa: E731
    turns = [cross(q[(i + 1) % 4] - q[i], q[(i + 2) % 4] - q[(i + 1) % 4]) for i in range(4)]
    return all(t > 0 for t in turns) or all(t < 0 for t in turns)


def corners_from_keys(found):
    """A case top's four corners (photo px: back-left, back-right, front-right, front-left) and size (W, D mm) from
    the found keys alone, for when step 1's corners cannot hold them: the board's axes are the keys' median top and
    side edges, a key's width the shorter tops' (most keys are 1 u), the corners a border of BORDER_U round them.
    An affine frame (no perspective): rough, but the keys are laid back where they were found."""
    q = [image_order(f["quad"]) for f in found]
    ex = np.array([((b[1] - b[0]) + (b[2] - b[3])) / 2 for b in q])
    ey = np.array([((b[3] - b[0]) + (b[2] - b[1])) / 2 for b in q])
    unit = lambda v: v / np.maximum(np.linalg.norm(v, axis=1, keepdims=True), 1e-9)   # noqa: E731
    dx, dy = np.median(unit(ex), 0), np.median(unit(ey), 0)
    dx, dy = dx / np.linalg.norm(dx), dy / np.linalg.norm(dy)
    lx, ly = np.percentile(np.linalg.norm(ex, axis=1), 30) / (1 - GAP_U), np.median(np.linalg.norm(ey, axis=1)) / (1 - GAP_U)
    A = np.c_[dx * lx, dy * ly]                               # u -> photo px
    centres = np.array([f["quad"].mean(0) for f in found])
    o = centres.mean(0)
    uv = np.linalg.solve(A, (centres - o).T).T
    half = np.c_[np.linalg.norm(ex, axis=1) / lx + GAP_U, np.linalg.norm(ey, axis=1) / ly + GAP_U] / 2
    (u0, v0), (u1, v1) = (uv - half).min(0) - BORDER_U, (uv + half).max(0) + BORDER_U
    corners = [o + A @ [u, v] for u, v in ((u0, v0), (u1, v0), (u1, v1), (u0, v1))]
    return np.array(corners), ((u1 - u0) * PITCH_MM, (v1 - v0) * PITCH_MM)


def free_description(full, keys, readers, found, case, cam, plane, photo, read_legend=None, refit=None):
    """The free key array as keyboard/1 (from step 1's expanded description, `full`, as pass 2 patched it), and how
    it was made. keys: the chain's keys (run()'s entries, with pass 2's fitCentre and onMark where it ran); found:
    find()'s keys, laid on the board (lay()); case: the board's case (W, D, front and back height, mm); plane: its cap
    tops' plane (cap_plane). read_legend(quads) -> [{"main": (legend, p), "shift": ...}]: the key reader on every found key (legend_for).
    refit(found centres (photo px), layout keys) -> [(centre, quad) photo px] or None: the layout fitted to the found
    keys. how["shiftMm"]: where step 1's world lies in the free board's (its case grows where keys stick out of
    step 1's by more than the schema's -10 mm border), so step 1's camera draws the free board moved by it."""
    W, D = case[0], case[1]
    found = dedupe([f for f in found if sane(f)])
    pitch = pitch_of(found)                                   # for sizes only: the places stay in step 1's mm
    one = one_u_top(found, pitch)                             # a 1 u key's top as the head draws it on this photo
    placed = [k for k in keys if k["state"] != "empty"]
    best = None                                               # the layout where pass 2 put it, or step 1: whichever the found keys meet
    if refit is not None:                                     # the layout laid on the found keys, as pass 2 lays it on marks
        for k, (c, q) in zip(placed, refit(np.array([f["photoCentre"] for f in found]), placed) or []):
            k["refitCentre"], k["refitQuad"] = c, q
    for where, quad_of in (("fitCentre", "fitQuad"), ("centre", "quad"), ("refitCentre", "refitQuad")):
        layout = [{"index": k["index"], "at": k[where], "quad": k.get(quad_of), "onMark": k.get("onMark") if where == "fitCentre" else None}
                  for k in placed if k.get(where) is not None]
        pairs = matched(found, layout)
        if best is None or len(pairs) > len(best[1]):
            best = (layout, pairs, where)
    layout, pairs, where = best
    found_share = len(pairs) / max(1, len(found))
    layout_share = len(pairs) / max(1, len(layout))
    taken = {layout[j]["index"] for j in pairs.values()}
    measured = [(1 + (f["w"] - one[0]) / pitch[0], 1 + (f["d"] - one[1]) / pitch[1]) for f in found]   # in u
    bias = [float(np.median([measured[i][d] - 1 for i, j in pairs.items() if keys[layout[j]["index"]]["u"][2 + d] == 1] or [0.0]))
            for d in (0, 1)]                                  # how far off the layout's 1 u keys measure, across and down
    ones = [i for i, j in pairs.items() if keys[layout[j]["index"]]["u"][2] == 1 and keys[layout[j]["index"]]["u"][3] == 1]
    oc = np.array([found[i]["centre"] for i in ones], float).reshape(-1, 2)
    om = np.array([measured[i] for i in ones], float).reshape(-1, 2) - 1

    def off_near(i):                                          # how far off the nearest 1 u keys measure here, across and down
        if len(ones) < LAYOUT_BIAS_NEAR:
            return bias
        d = np.linalg.norm(oc - np.asarray(found[i]["centre"], float), axis=1)
        d[[n for n, k in enumerate(ones) if k == i]] = np.inf  # not the key itself
        return np.median(om[np.argsort(d)[:LAYOUT_BIAS_NEAR]], axis=0)
    sized = 0
    out_keys = []
    for i, f in enumerate(found):
        mw, mh = measured[i]
        entry = {"cx": f["centre"][0] / PITCH_MM, "cy": (D - f["centre"][1]) / PITCH_MM,
                 "w": snapped(mw, SIZES_U), "h": snapped(mh, HEIGHTS_U),
                 "r": round(-f["turn"], 1) if abs(f["turn"]) >= TURN_DEG else 0, "found": i, "sure": f["sure"]}
        if i in pairs:
            entry["from"] = layout[pairs[i]]["index"]
            lw, lh = keys[entry["from"]]["u"][2:4]                  # the layout's size where the measure agrees with it
            near = off_near(i)
            if abs(near[0]) > LAYOUT_BIAS_U and abs(mw - lw) <= LAYOUT_SIZE_U:
                sized += entry["w"] != float(lw)
                entry["w"] = float(lw)
            if abs(near[1]) > LAYOUT_BIAS_U and abs(mh - lh) <= LAYOUT_SIZE_U:
                sized += entry["h"] != float(lh)
                entry["h"] = float(lh)
        out_keys.append(entry)
    kept = []
    if where == "fitCentre" and found_share >= KEEP_SHARE and layout_share >= KEEP_SHARE:   # the layout holds: its marked keys
        fc = np.array([f["photoCentre"] for f in found]) if found else np.zeros((0, 2))
        units = np.array([unit_of(f["quad"]) for f in found]) if found else np.zeros(0)
        for k in layout:
            if k["index"] in taken or not k.get("onMark") or k.get("quad") is None:
                continue
            if len(fc) and (np.linalg.norm(fc - k["at"], axis=1) / units).min() < KEEP_APART_U:
                continue                                      # a found key is there already
            world = on_plane(cam, np.asarray(k["quad"], float), plane)
            if not np.isfinite(world).all():
                continue
            c = footprint(world)[0]
            src = keys[k["index"]]
            kept.append(k)
            out_keys.append({"cx": c[0] / PITCH_MM, "cy": (D - c[1]) / PITCH_MM, "w": float(src["u"][2]), "h": float(src["u"][3]),
                             "r": 0, "from": k["index"], "assumedPlace": True})
    rows(out_keys)
    unmatched = [k for k in out_keys if "from" not in k]
    stands = library(found_share, layout_share)                # the layout explains the photo: its legends hold
    seen = [k for k in out_keys if "found" in k]
    reads = read_legend([found[k["found"]]["quad"] for k in seen]) if (read_legend and seen) else [None] * len(seen)
    for k, got in zip(seen, reads):
        k["words"] = got
    tally = {"read": 0, "kept": 0, "dropped": 0}
    kb = copy.deepcopy(full)
    lib = kb["keys"]
    new, reads = [], []                                       # reads: per new key, the reader's words and the layout's legend
    for k in sorted(out_keys, key=lambda k: (round(k["cy"], 2), k["cx"])):
        if "from" in k:
            key = {f: v for f, v in lib[k["from"]].items() if f not in GEOMETRY}
            before = key.get("legend") or {}
            if k.get("words"):
                legend = legend_for(key.get("legend") or {}, k["words"], stands, tally)
                if legend:
                    key["legend"] = legend
                else:
                    key.pop("legend", None)
        else:
            key, before = {}, {}
            f = found[k["found"]]
            role = f.get("role")
            if role and role[1] >= ROLE_SURE and role[0] in ROLES:
                key["role"] = role[0]
            if layout:                                         # the profile row of the nearest layout key on the photo
                near = min(layout, key=lambda p: float(np.linalg.norm(np.asarray(p["at"]) - f["photoCentre"])))
                if lib[near["index"]].get("profileRow"):
                    key["profileRow"] = lib[near["index"]]["profileRow"]
            if k.get("words"):
                legend = legend_for({}, k["words"], False, tally)
                if legend:
                    key["legend"] = legend
        x, y = k["cx"] - k["w"] / 2, k["cy"] - k["h"] / 2
        key.update(x=round(x, 3), y=round(y, 3), w=k["w"], h=k["h"])
        if k["r"]:
            key.update(r=k["r"], rx=round(k["cx"], 3), ry=round(k["cy"], 3))
        for f in ("half", "body", "cluster"):                  # no bodies or halves in stage A: one board
            key.pop(f, None)
        new.append(key)
        reads.append({"read": k.get("words"), "layoutMain": before.get("main") or "", "layoutShift": before.get("shift") or ""})
    if not new:
        return None
    gx0 = min(k["x"] for k in new)
    gy0 = min(k["y"] for k in new)
    gx1 = max(k["x"] + k["w"] for k in new)
    gy1 = max(k["y"] + k["h"] for k in new)
    clamp = lambda v: round(float(min(2000.0, max(-10.0, v))), 2)   # noqa: E731
    bezel = {"left": clamp(gx0 * PITCH_MM), "top": clamp(gy0 * PITCH_MM), "right": clamp(W - gx1 * PITCH_MM), "bottom": clamp(D - gy1 * PITCH_MM)}
    shift = (bezel["left"] - gx0 * PITCH_MM, bezel["bottom"] - (D - gy1 * PITCH_MM))   # how far the case grew left and to the front
    for key in new:
        key["x"], key["y"] = round(key["x"] - gx0, 3), round(key["y"] - gy0, 3)
        if "rx" in key:
            key["rx"], key["ry"] = round(key["rx"] - gx0, 3), round(key["ry"] - gy0, 3)
    kb["keys"] = new
    kb["keysMode"] = "complete"
    for drop in ("bodies", "clusters"):
        kb.pop(drop, None)
    kb.setdefault("case", {})["bezelMm"] = bezel
    kb["case"].pop("outlineMm", None)
    apart = apart_groups(new)                                 # a split board's halves (or a keypad standing apart)
    if apart and ((full.get("form") or {}).get("split") != "split"
                  and min(map(len, apart)) < BODIES_EVEN * max(map(len, apart))):
        apart = None                                          # one board with a keypad (or cluster) set apart: one case
    if apart:
        kb["bodies"] = []
        names = ("left", "right") if len(apart) == 2 else tuple(f"body-{n + 1}" for n in range(len(apart)))
        outlines = []
        for name, members in zip(names, apart):
            outline = body_outline([new[i] for i in members], BODY_BORDER_MM)
            outlines.append(outline)
            kb["bodies"].append({"id": name, "role": name if len(apart) == 2 else "other",
                                 "shell": {"outline": "polygon", "outlineMm": outline}})
            for i in members:
                new[i]["body"] = name
        kb.setdefault("form", {})["split"] = "split"
        kb.pop("split", None)                                 # the bodies say where the halves are
        pts = np.concatenate(outlines)
        left, front = -pts[:, 0].min(), pts[:, 1].max() - (gy1 - gy0) * PITCH_MM   # the keys' grid inside the bodies' extent
        shift = (left - gx0 * PITCH_MM, front - (D - gy1 * PITCH_MM))
    prov = kb.setdefault("provenance", {})
    if apart:
        prov["/bodies"] = {"source": "seen", "by": readers.label, "note": (
            f"{len(apart)} groups of found keys standing at least {APART_U} u apart, each its own body; its shell "
            f"{BODY_BORDER_MM} mm round its keys.")}
    for path in [p for p in prov if p.startswith("/keys")]:
        del prov[path]
    label = readers.label
    prov["/keys"] = {"source": "seen", "by": label, "note": (
        f"A free key array: the {len(found)} keys the key head found on the photo, at the place and size it shows; "
        f"{len(pairs)} of them matched to the layout's keys (their legends, roles and rows), {len(kept)} layout keys "
        f"kept where the aligner marked them, {len(unmatched)} keys the layout lacks.")}
    prov["/case/bezelMm"] = {"source": "seen", "by": label, "note": "Between the found keys and the case's corners."}
    how = {"found": len(found), "matched": len(pairs), "kept": len(kept), "new": len(unmatched), "keys": len(new),
           "layoutFrom": where, "foundShare": round(found_share, 4), "layoutShare": round(layout_share, 4),
           "pitchMm": [round(pitch[0], 2), round(pitch[1], 2)], "oneBias": [round(b, 3) for b in bias], "layoutSized": sized, "shiftMm": [round(float(shift[0]), 2), round(float(shift[1]), 2)],
           "library": stands, "legends": tally, "bodies": [len(m) for m in apart] if apart else None,
           "reads": reads}                                    # chain.free pops it onto the keys (score's keyRows)
    return kb, how


def key_corners(key):
    """A description key's four corners (u, y down), turned by its r round (rx, ry) as the builder turns it
    (from-description.js keyCorners)."""
    x, y, w, h = key["x"], key["y"], key["w"], key["h"]
    pts = np.array([[x, y], [x + w, y], [x + w, y + h], [x, y + h]], float)
    r = key.get("r") or 0
    if r:
        a, c = math.radians(r), np.array([key.get("rx", x), key.get("ry", y)], float)
        d = pts - c
        pts = c + np.c_[d[:, 0] * math.cos(a) - d[:, 1] * math.sin(a), d[:, 0] * math.sin(a) + d[:, 1] * math.cos(a)]
    return pts


def apart_groups(keys):
    """The keys (a description's, in u) in groups standing at least APART_U apart, edge to edge (their turned
    boxes), each of at least APART_SHARE of the keys (a smaller group, a stray key, joins the group nearest it);
    sorted left to right. None when they make one group: a board of one body."""
    if len(keys) < 8:
        return None
    boxes = np.array([np.r_[c.min(0), c.max(0)] for c in map(key_corners, keys)])
    gap = lambda a, b: max(a[0] - b[2], b[0] - a[2], a[1] - b[3], b[1] - a[3])   # noqa: E731  (<= 0: they touch)
    parent = list(range(len(keys)))

    def root(i):
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i
    for i in range(len(keys)):
        for j in range(i + 1, len(keys)):
            if gap(boxes[i], boxes[j]) < APART_U:
                parent[root(i)] = root(j)
    groups = {}
    for i in range(len(keys)):
        groups.setdefault(root(i), []).append(i)
    big = [g for g in groups.values() if len(g) >= APART_SHARE * len(keys)]
    if len(big) < 2:
        return None
    for g in groups.values():
        if len(g) < APART_SHARE * len(keys):
            near = min(big, key=lambda b: min(gap(boxes[i], boxes[j]) for i in g for j in b))
            near.extend(g)
    return sorted((sorted(g) for g in big), key=lambda g: boxes[g, 0].min())


def body_outline(keys, border_mm):
    """A body's shell outline (mm in the layout frame, y down, counter-clockwise as drawn): the convex hull of its
    keys' corners grown by border_mm on every side (the hull of each corner's square of that half-width)."""
    pts = np.concatenate([key_corners(k) for k in keys]) * PITCH_MM
    pts = np.concatenate([pts + [dx, dy] for dx in (-border_mm, border_mm) for dy in (-border_mm, border_mm)])
    pts = sorted(map(tuple, np.round(pts, 2)))
    cross = lambda o, a, b: (a[0] - o[0]) * (b[1] - o[1]) - (a[1] - o[1]) * (b[0] - o[0])   # noqa: E731
    hull = []
    for seq in (pts, pts[::-1]):                              # Andrew's monotone chain: lower half, then upper
        part = []
        for p in seq:
            while len(part) >= 2 and cross(part[-2], part[-1], p) <= 0:
                part.pop()
            part.append(p)
        hull.extend(part[:-1])
    return [[float(x), float(y)] for x, y in hull]


def legend_for(legend, words, stands, tally):
    """A found key's legend: the layout's (as pass 2 patched it; {} for a key the layout lacks) and the key reader's
    reading of the found cap top, words {"main": (legend, p), "shift": ...}. The reader's legend is written in where
    it is SURE; where the layout does not explain the board (stands False, or the key is not the layout's), also
    where it is LOOSE sure, and with DROP a layout legend it did not confirm goes: a wrong layout's legends are wrong.
    "?" (outside the vocabulary), a person's own print and blank are never written in (chain.patched)."""
    out = dict(legend)
    for which in ("main", "shift"):
        value, p = words[which]
        have = out.get(which) or ""
        valid = bool(value) and value not in ("?", "<custom>")
        if valid and value == have:
            continue
        sure = legend_rules.take_main(value, p, have) if which == "main" else p >= SURE   # look-alikes, numpad, same key
        if valid and (sure or (not stands and p >= LOOSE and (which != "main" or not legend_rules.keep_layout(value, have)))):
            out[which] = value
            tally["read"] += 1
            if which == "main":
                out.pop("extra", None)                       # the layout's small legends belonged to its main one
                out.pop("layout", None)
        elif have and not stands and DROP:
            out.pop(which)
            tally["dropped"] += 1
        elif have:
            tally["kept"] += 1
    return out


def library(found_share, layout_share):
    """Whether the layout's keys (today's description) stand rather than the free ones. Scored on the 65 public
    reference boards (2026-11-13: e2e 0.765 with the layout always, 0.757 free always, 0.799 with this):
    - the layout explains the photo: LIBRARY_SHARE of the found keys and of its own keys matched;
    - or it explains LIBRARY_FOUND of the found keys and the head saw fewer keys than it has: the head missed keys
      (white caps on a white MacBook, a vintage board) that the layout has right;
    - or the head found under HEAD_SAW of the layout's keys: it failed on this photo.
    Otherwise the free keys: the layout's fit collapsed, or the board is not the layout."""
    if found_share >= LIBRARY_SHARE and layout_share >= LIBRARY_SHARE:
        return True
    if found_share >= LIBRARY_FOUND and layout_share < found_share:
        return True
    return bool(found_share and layout_share / found_share < HEAD_SAW)


def dedupe(found):
    """Two peaks on one cap (a long key can give two): the less sure one goes when its centre lies inside the
    other's top."""
    keep = []
    for f in sorted(found, key=lambda f: -f["sure"]):
        inside = False
        for g in keep:
            d = np.asarray(f["centre"]) - g["centre"]
            t = math.radians(g["turn"])
            along, across = d @ [math.cos(t), math.sin(t)], d @ [-math.sin(t), math.cos(t)]
            if abs(along) < g["w"] / 2 and abs(across) < g["d"] / 2:
                inside = True
                break
        if not inside:
            keep.append(f)
    return keep
