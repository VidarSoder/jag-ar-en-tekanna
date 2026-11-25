"""The frame the free key array is laid in: which four corners (and case size) the found keys are put on the board
through, when step 1's own corners cannot be trusted (docs/handoff.md, 2026-11-13: a twisted quad, or one that strays
off the case, as on split boards and t8's ducky-shine-3-yellow-desk).

Step 1's pixel head gives three readings of the case top: its soft-argmax corners (what the chain uses), the corners
decoded round each heat map's peak, and the case mask. A quad is checked against the mask (`quad_check`): chain.run
swaps step 1's corners for the peak-decoded ones or the mask's own quad when step 1's fail and one of those passes,
and keeps no layout fit through corners that fail with nothing to replace them. Candidate
frames are step 1's corners, the peak-decoded ones, the mask's own quad and a frame made from the found keys
(free_keys.corners_from_keys). chain.free_pass keeps step 1's frame when it holds (`holds`) and otherwise picks among
the candidates (`best`): most keys laid sanely, a quad the mask allows, the pitch most even across the board. Where
step 1's frame holds but the found keys lie turned in it (chain.FRAME_TURN), the others are tried too and the least
turned comes first (`best(by_turn=True)`); where the keys' own frame wins with a pitch far off 19.05 mm on a unibody
board, chain.layout_frame makes a perspective "layout" frame from the layout laid on the found keys. A frame
is never rescaled to make its pitch 19.05 mm: the free board is drawn back through the same camera, so a wrong case size
costs nothing, and a rescaled case moves the camera (tried on 2026-11-13: t8 end to end 0.833 -> 0.826, the Corsair
K100's sizes 0.97 -> 0.05). The pitch is still recorded.
"""

import math

import numpy as np
import torch
import torch.nn.functional as F
from PIL import Image, ImageDraw
from scipy.spatial import ConvexHull

from aligner import PITCH_MM
import free_keys

GUARD_OUTSIDE = 0.12          # a step-1 quad with more than this share of it outside the case mask is not the case top
GUARD_AREA = (0.30, 1.15)     # nor one whose area is outside this share of the mask's
SWAP_IOU = 0.6                # step 1's quad is swapped for another only when twisted, or off the mask and under this IoU
ON_CASE_GROW = 1.15           # step 1's quad grown this much round its middle, to say which clusters of keys are the board
ON_CASE_SHARE = 0.2           # a cluster of found keys with under this share in it is another keyboard's
ON_CASE_KEEP = 0.5            # and the quad is trusted to say so only when it keeps this share of the keys
LINK_U = 1.6                  # keys whose centres are within this many key sizes are one cluster
PEAK_WINDOW = 1 / 24          # the peak's window, half its side, as a share of the map (training/real/read-step1.py)


def read(readers, photo, step1_read):
    """Step 1 on the photo (step1_read: read-photo.py's read) with what its pixel head saw besides: the peak-decoded corners and
    their masses, and the case mask in the letterbox square. Returns (picked, sure, colours, corners, seen); seen
    holds cornersPeak (shares of the photo, as corners are), peakMass, and mask (bool, the square), square (size,
    ox, oy, nw, nh) to put photo shares into it."""
    net = readers.reader
    taps = {}
    hook = net.pixels.register_forward_hook(lambda m, i, o: taps.__setitem__("pixels", o.detach()))
    try:
        picked, sure, colours, corners = step1_read(net, photo)
    finally:
        hook.remove()
    size = net.input
    w, h = photo.size
    s = size / max(w, h)
    nw, nh = round(w * s), round(h * s)
    ox, oy = (size - nw) // 2, (size - nh) // 2
    pix = taps["pixels"].float().cpu()
    mask = (F.interpolate(pix[:, :1], size=(size, size), mode="bilinear", align_corners=False)[0, 0] > 0).numpy()
    peak, mass = peak_corners(pix[0, 1:])
    seen = {"cornersPeak": [[(x * size - ox) / nw, (y * size - oy) / nh] for x, y in peak], "peakMass": [round(m, 4) for m in mass],
            "mask": mask, "square": (size, ox, oy, nw, nh)}
    return picked, sure, colours, corners, seen


def peak_corners(maps):
    """K x H x W corner logits -> (K x 2 window means round each peak, as shares of the map; K peak masses)."""
    k, h, w = maps.shape
    p = torch.softmax(maps.flatten(1), -1).view(k, h, w).numpy()
    r = max(2, round(w * PEAK_WINDOW))
    out, mass = [], []
    for m in p:
        iy, ix = np.unravel_index(m.argmax(), m.shape)
        y0, x0 = max(0, iy - r), max(0, ix - r)
        win = m[y0:iy + r + 1, x0:ix + r + 1]
        yy, xx = np.mgrid[y0:y0 + win.shape[0], x0:x0 + win.shape[1]]
        out.append([float(((xx + 0.5) * win).sum() / win.sum() / w), float(((yy + 0.5) * win).sum() / win.sum() / h)])
        mass.append(float(win.sum()))
    return np.array(out), mass


def to_square(corners_px, photo_size, square):
    """Photo px -> px of the letterbox square."""
    size, ox, oy, nw, nh = square
    w, h = photo_size
    return np.asarray(corners_px, float) / [w, h] * [nw, nh] + [ox, oy]


def from_square(points, photo_size, square):
    size, ox, oy, nw, nh = square
    w, h = photo_size
    return (np.asarray(points, float) - [ox, oy]) / [nw, nh] * [w, h]


def quad_check(corners_px, photo_size, seen):
    """A quad (photo px) against step 1's case mask: convex, the share of it outside the mask, its area over the
    mask's, and whether it holds by GUARD_OUTSIDE and GUARD_AREA."""
    mask = seen["mask"]
    q = to_square(corners_px, photo_size, seen["square"])
    im = Image.new("L", mask.shape[::-1], 0)
    ImageDraw.Draw(im).polygon([tuple(p) for p in q], fill=1)
    inside = np.asarray(im, bool)
    convex = free_keys.convex(corners_px)
    area_q, area_m = int(inside.sum()), int(mask.sum())
    outside = 1 - (inside & mask).sum() / area_q if area_q else 1.0
    area = area_q / area_m if area_m else 0.0
    ok = bool(convex and area_m and outside <= GUARD_OUTSIDE and GUARD_AREA[0] <= area <= GUARD_AREA[1])
    union = area_q + area_m - (inside & mask).sum()
    iou = (inside & mask).sum() / union if union else 0.0
    return {"convex": convex, "outside": round(float(outside), 3), "area": round(float(area), 3), "iou": round(float(iou), 3), "holds": ok}


def broken(check):
    """Step 1's quad is so far off the case that the chain swaps it (quad_check's answer): twisted, or both off the
    mask (over GUARD_OUTSIDE of it outside) and under SWAP_IOU with it. A quad that only just fails the guard is kept:
    on a board of two parts (gold's apple-adjustable-keyboard) the mask is no quad, and its own quad was worse (end to
    end 0.72 -> 0.28); so is one inside the mask, which can hold more than the case top (t7 on gold's lisa-2-museum:
    0.54 -> 0.17 with the mask's quad)."""
    return not check["convex"] or (check["outside"] > GUARD_OUTSIDE and check["iou"] < SWAP_IOU)


def on_case(found, corners_px):
    """The found keys on this board, not another keyboard's beside it (the key head also finds a laptop's keys, as on
    gold's ducky-shine-3-yellow-desk, where step 1's mask covers both but its corners only the board): the keys fall in
    clusters (keys within LINK_U key sizes of each other), and a cluster goes when under ON_CASE_SHARE of its keys lie
    in step 1's quad grown by ON_CASE_GROW round its middle. Both halves of a split board stay where the quad holds
    either in part. All of them when step 1's quad is twisted, or when this would keep under ON_CASE_KEEP of them.
    chain.free_pass asks only through a quad the mask check passes (t7's quad on gold's corne-split-oled-wood covers one
    half: the other half went, 0.61 -> 0.46)."""
    if len(found) < 8 or not free_keys.convex(corners_px):
        return found
    q = np.asarray(corners_px, float)
    middle = q.mean(0)
    grown = middle + (q - middle) * ON_CASE_GROW
    centres = np.array([f["quad"].mean(0) for f in found])
    size = np.array([free_keys.unit_of(f["quad"]) for f in found])
    inside = np.array([_in_quad(c, grown) for c in centres])
    group = list(range(len(found)))                          # union-find over keys near each other

    def root(i):
        while group[i] != i:
            group[i] = group[group[i]]
            i = group[i]
        return i
    d = np.linalg.norm(centres[:, None] - centres[None], axis=2)
    near = d < LINK_U * np.minimum(size[:, None], size[None])
    for i, j in zip(*np.nonzero(np.triu(near, 1))):
        group[root(i)] = root(j)
    roots = np.array([root(i) for i in range(len(found))])
    keep = [f for f, r in zip(found, roots) if inside[roots == r].mean() >= ON_CASE_SHARE]
    return keep if len(keep) >= ON_CASE_KEEP * len(found) else found


def _in_quad(p, q):
    """A point inside a convex quad (either winding)."""
    cross = [(q[(i + 1) % 4][0] - q[i][0]) * (p[1] - q[i][1]) - (q[(i + 1) % 4][1] - q[i][1]) * (p[0] - q[i][0]) for i in range(4)]
    return all(c >= 0 for c in cross) or all(c <= 0 for c in cross)


def mask_quad(corners_px, photo_size, seen):
    """The mask's own four corners (photo px, clockwise as seen from the one nearest step 1's first corner, or from the
    top left where step 1's quad is twisted): the two outline points furthest apart (a diagonal of a case top seen in
    perspective) and the outline point furthest from that diagonal on each side. None without a mask."""
    mask = seen["mask"]
    pts = np.argwhere(mask[::2, ::2])[:, ::-1] * 2.0 + 1     # x, y in the square, every other pixel
    if len(pts) < 50:
        return None
    hull = pts[ConvexHull(pts).vertices]
    d = np.linalg.norm(hull[:, None] - hull[None], axis=2)
    i, j = np.unravel_index(d.argmax(), d.shape)
    a, b = hull[i], hull[j]
    n = np.array([-(b - a)[1], (b - a)[0]])
    side = (hull - a) @ n
    if side.max() <= 0 or side.min() >= 0:
        return None
    quad = np.array([a, hull[side.argmax()], b, hull[side.argmin()]])
    middle = quad.mean(0)
    quad = quad[np.argsort(np.arctan2(quad[:, 1] - middle[1], quad[:, 0] - middle[0]))]   # clockwise on screen (y down)
    first = to_square(corners_px, photo_size, seen["square"])[0] if free_keys.convex(corners_px) else middle - [1e6, 1e6]
    quad = np.roll(quad, -int(np.argmin(np.linalg.norm(quad - first, axis=1))), 0)
    return from_square(quad, photo_size, seen["square"])


def local_pitches(keys):
    """Each key's distance to its next key on the right and to its nearest key below (mm, in the key's own frame), as
    free_keys.pitch_of measures them, with where the key is: ([(centre, across)], [(centre, down)])."""
    own = float(np.median([min(k["w"], k["d"]) for k in keys])) / (1 - free_keys.GAP_U)
    c = np.array([k["centre"] for k in keys])
    widths = np.array([k["w"] for k in keys])
    across, down = [], []
    for i, k in enumerate(keys):
        t = math.radians(k["turn"])
        d = c - c[i]
        along, side = d @ [math.cos(t), math.sin(t)], d @ [-math.sin(t), math.cos(t)]
        right = (along > 0.5 * own) & (np.abs(side) < 0.45 * own) & (np.abs(widths - widths[i]) < 0.15 * own)
        if right.any():
            j = np.flatnonzero(right)[np.argmin(along[right])]
            v = along[j] - (widths[j] - widths[i]) / 2
            if 0.75 * own < v < 1.35 * own:
                across.append((c[i], v))
        below = (-side > 0.6 * own) & (np.abs(along) < 0.6 * own)
        if below.any():
            j = np.flatnonzero(below)[np.argmin(-side[below])]
            if 0.75 * own < -side[j] < 1.35 * own:
                down.append((c[i], -side[j]))
    return across, down


def spread(found):
    """How uneven the pitch is across the board (a frame with the wrong perspective lays the far keys smaller than the
    near ones): the largest relative difference between the median pitch measured on the keys of the left and right
    halves of the board, and of its back and front halves, on each axis. 0 with too few keys to tell."""
    keys = [f for f in found if free_keys.sane(f)]
    if len(keys) < 16:
        return 0.0
    worst = 0.0
    for measured in local_pitches(keys):
        if len(measured) < 12:
            continue
        at = np.array([m[0] for m in measured])
        v = np.array([m[1] for m in measured])
        for axis in (0, 1):
            cut = np.median(at[:, axis])
            lo, hi = v[at[:, axis] < cut], v[at[:, axis] >= cut]
            if len(lo) >= 5 and len(hi) >= 5:
                worst = max(worst, abs(np.median(lo) / np.median(hi) - 1))
    return round(float(worst), 4)


def laid(found, cam, plane):
    """The found keys laid through a frame: the sane share, the pitch (mm across, down) and its spread."""
    share = free_keys.lay(found, cam, plane)
    keys = free_keys.dedupe([f for f in found if free_keys.sane(f)])
    pitch = free_keys.pitch_of(keys) if keys else (np.nan, np.nan)
    turn = float(np.median([f["turn"] for f in keys])) if keys else 0.0   # the keys' common turn: a frame turned against the board
    return {"share": round(float(share), 4), "pitch": [round(float(p), 2) for p in pitch], "spread": spread(keys), "turn": round(turn, 1)}


def holds(frame):
    """Step 1's frame is kept as it is: a convex quad the mask allows (or no mask to ask), enough keys laid sanely."""
    return bool(free_keys.convex(frame["corners"]) and (frame.get("guard") or {"holds": True})["holds"]
                and frame["share"] >= free_keys.FRAME_SHARE)


ORDER = ("step 1", "peak", "mask", "keys", "layout")    # on a tie, the frame nearer step 1's own reading
SPREAD_STEP = 0.04            # spreads this close are a tie (the measure's noise on a board laid right)


def best(frames, by_turn=False):
    """The candidate frame the found keys say is the board: enough keys laid sanely first, then a quad the mask allows
    (the keys' own frame always is), then the most even pitch across the board, then the frame nearer step 1's."""
    ok = [f for f in frames if np.isfinite(f["pitch"]).all()]
    return max(ok or frames, key=lambda f: (f["share"] >= free_keys.FRAME_SHARE, (f.get("guard") or {"holds": True})["holds"],
                                           -round(abs(f.get("turn", 0)) / free_keys.TURN_DEG) if by_turn else 0,
                                           -round(f["spread"] / SPREAD_STEP), -ORDER.index(f["name"])))
