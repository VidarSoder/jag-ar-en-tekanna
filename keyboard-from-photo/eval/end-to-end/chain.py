"""The whole chain on one photo, as the page will run it, with every key placed back on the photo:

1. step 1, the reader (training/reader): the case top's four corners and the names (layout, size,
   standard, language, ...) and colours, turned into keyboard/1 by the builder's describe();
2. the description built by the one builder (building/builder.py): every key's cap top in mm;
3. the camera recovered from the four corners (a pinhole through the photo's centre, its focal from the
   corners' homography), so every built cap top is drawn back where the chain itself puts it, at its
   height above the case top, and the built model's outline lands on the photo;
4. optionally pass 2 (training/keys): the board straightened through the corners, the aligner's cap-top
   marks, the layout fitted to them (aligner.fit, snap), and the key reader per key; each key's legend
   read with confidence goes into the description (and its provenance says so).

Everything is in photo pixels, so it can be compared with a reference board's hand fit (score.py) or, on
a photo nobody labelled, with the aligner's marks alone (agreement()).
"""

import copy
import importlib.util
import math
import os
import sys
from pathlib import Path

import numpy as np
import torch
from PIL import Image
from scipy.spatial.transform import Rotation

HERE = Path(__file__).resolve().parent
PART = HERE.parents[1]
RUNS = PART / "training" / "runs"
for p in ("building", "training/reader", "training/keys", "eval/references"):
    if str(PART / p) not in sys.path:
        sys.path.insert(0, str(PART / p))

from aligner import LONG_SIDE, PITCH_MM, GAP_U, AlignNet, _apply, _nearest, cap_boxes, fit, peaks, snap  # noqa: E402
from viewing.camera import TOP_DOWN, Camera  # noqa: E402
from keycrops import cut, straighten  # noqa: E402
from keynet import VOCAB as KEY_VOCAB, KeyNet  # noqa: E402
from model import load_run  # noqa: E402
from viewing.render import rasterize  # noqa: E402
import mask_case  # noqa: E402
import accent_colours  # noqa: E402
import media_row  # noqa: E402
import split_place  # noqa: E402

MASK_CASE = os.environ.get("MASK_CASE", "1") != "0"         # the case shaped by step 1's mask (mask_case.py); 0: the library's
# The language from the key reader's letters (2026-11-22): step 1 read 3 of the 6 Nordic gold boards in another
# language, while the key reader read their Å Ä Ö / Ø Æ. On since the 117-board check of 2026-11-23 (it acted once,
# raspberry-pi-keyboard-norwegian da-DK -> nb-NO, right; no board worse); LETTER_LANGUAGE=0 turns it off.
LETTER_LANGUAGE = os.environ.get("LETTER_LANGUAGE", "1") != "0"
LETTER_SURE = 0.5                                            # a letter read this sure counts
SAME_LANGUAGE = {"fi-FI": "sv-SE", "nordic": "sv-SE"}         # the layout library's aliases (legends.json) among the Nordic ones
# The case's height by kind (2026-11-24, CASE_HEIGHTS=1; off until checked end to end): the builder gives every case
# 18 mm at the front and 26 at the back, so a Magic Keyboard or a Corne was built as a tall slab. The medians of the
# 117 reference boards' case.heightMm by profile class and key exposure, for the classes of six boards or more
# (chiclet framed: four, laptops among them, keeps the builder's).
CASE_HEIGHTS = os.environ.get("CASE_HEIGHTS", "0") == "1"
# Accent caps from the key reader's per-key colours (accent_colours.py, 2026-11-24; on since the 117-board check:
# keys, sizes and legends unchanged on every board, cap colour error down in every group, all 0.0859 -> 0.0839, nordic
# 0.0681 -> 0.0615; up on 5 boards by 0.001-0.008; ACCENTS=0 turns it off).
ACCENTS = os.environ.get("ACCENTS", "1") == "1"
# A split board seen through one view per half (2026-11-24, SPLIT_VIEWS=1, off until checked): step 1's one quad round
# a split board ends inside a half (ergodox-wood's right half: 33 of 76 keys found), but its case mask falls in two
# parts, one per half. Where step 1 reads the board as split and the mask's two biggest parts each hold at least
# SPLIT_PART of it, pass 2 straightens each part through its own quad (frames.mask_quad) for the aligner and fits each
# layout half there, at that view's scale (view_fit), bringing its keys into the main view through the photo; where a
# half finds no fit in its own view (corne's left view: 8 marks), the marks of both views feed the main view's fit by
# halves. The pilot on 7 split boards and the whole check: ergodox-wood 0.400 -> 0.719, corne 0.693 -> 0.786.
SPLIT_VIEWS = os.environ.get("SPLIT_VIEWS", "1") == "1"
# A frame turned against the board (2026-11-25, FRAME_TURN): step 1's corners can hold the mask yet sit turned against
# the keys (razer-blackwidow-chroma-box: the keys lie 12 deg turned in it, rows climbing across the board). Where the
# found keys' median turn in step 1's frame is FRAME_TURN_DEG or more, the other frames are tried too and the least
# turned wins (frames.best by_turn): razer 0.799 -> 0.896 (outline 0.55 -> 0.89). The whole check at free_keys.TURN_DEG
# (5 deg) also switched two boards that ship the layout: macbook-air-11-table (11.7 deg; free placing 0.413 -> 0.470)
# and a private board (7.5 deg; free 0.963 -> 0.897, keys -0.06, sizes -0.11, legends -0.10), so it waits for 10 deg:
# a threshold resting on three boards, one of which ships its free keys.
FRAME_TURN = os.environ.get("FRAME_TURN", "1") == "1"
FRAME_TURN_DEG = 10.0
# A perspective frame from the layout (2026-11-25, LAYOUT_FRAME): the keys' own frame (free_keys.corners_from_keys) is
# affine, so on a board seen at a slant it squashes the rows (ducky-shine-3-yellow-desk: 16.6 x 12.0 mm a key, keys
# piled on each other in the built board). Where that frame is chosen on a unibody board and its pitch is off by more
# than LAYOUT_PITCH (either way from 19.05 mm, or across against down), the layout laid on the found keys (refit)
# gives a homography from its key centres to the photo, and the case is the layout's extent through it (layout_frame):
# ducky 0.894 -> 0.930, 18.8 x 18.4 mm a key. Not where the keys' frame lays a sane pitch: the pilot on 13 boards lost
# legends there (apple-adjustable-keyboard -0.025, a splayed board one homography cannot hold).
LAYOUT_FRAME = os.environ.get("LAYOUT_FRAME", "1") == "1"
LAYOUT_PITCH = 0.1
SPLIT_PART = 0.25
HEIGHTS_MM = {("standard", "floating"): (14.0, 20.0), ("standard", "framed"): (19.0, 30.0),
              ("standard", "recessed"): (20.0, 35.0), ("standard", "flush"): (20.5, 32.0),
              ("low-profile", "floating"): (12.5, 15.5), ("chiclet", "floating"): (4.5, 12.0)}


def with_accents(kb, reads, label):
    """kb with accent_colours' accent caps written in (ACCENTS): reads {key index: read cap hex}. Returns them too."""
    alpha = (((kb.get("keycaps") or {}).get("colourway") or {}).get("alpha") or {}).get("cap")
    got = accent_colours.accents(reads, alpha) if ACCENTS else {}
    for i, colour in got.items():
        kb["keys"][i]["colour"] = {**(kb["keys"][i].get("colour") or {}), "cap": colour}
        kb.setdefault("provenance", {})[f"/keys/{i}/colour"] = {"source": "seen", "by": label,
                                                                 "note": "An accent cap's colour as the key reader read it (accent_colours.py)."}
    return kb, got


def described(builder, picked, colours, name):
    """read_photo.describe, with the case's height by kind (CASE_HEIGHTS)."""
    kb = read_photo.describe(builder, picked, colours, name)
    if CASE_HEIGHTS:
        profile = picked.get("profile") if picked.get("profile") in ("chiclet", "low-profile") else "standard"
        h = HEIGHTS_MM.get((profile, picked.get("exposure")))
        if h:
            kb.setdefault("case", {})["heightMm"] = {"front": h[0], "back": h[1]}
    return kb


# Half-height top rows (2026-11-22): Apple's 2007-2021 boards and MacBooks, iBooks, the Raspberry Pi keyboard and
# others print their function row half a key tall right against the number row, while the library's layouts the
# reader names (apple() in description/layouts/make-layouts.py, the 2021+ boards) have it full height: 14-18 keys a
# board built too tall (16 reference boards; their key sizes 0.75-0.88). Pass 2 measures where the aligner's marks
# put the top row against where the layout's fit does (top_row): a half row sits about a quarter key nearer the row
# below than a full one, so its keys' offsets down the board exceed the next row's by HALF_ROW_SHIFT; then the row is
# halved, the rows below move up by half a key and the board is laid again (halved_top). Recorded on every board
# (halfRow); HALF_ROWS=0 turns the change off.
HALF_ROWS = os.environ.get("HALF_ROWS", "1") != "0"
# The teacher pick (run_best) picks the run whose pass 2 share is largest. Two gaps (2026-11-25, forced-ref ceiling runs):
# - MARKS_PICK: a layout that explains under MARKS_FLOOR of the aligner's marks, where another teacher's is within
#   NEAR_SHARE on share and explains MARKS_LIFT more of them, gives way to it. apple-iie-bilby: t15's 6x4 numpad (21 keys,
#   share 0.8095, marks on keys 0.53) beat t17's Apple II layout (0.8077, 0.74 in the single run) by 0.002: 0.428, where
#   t17 scores 0.824. On the four saved single-teacher results it changes no board up to NEAR_SHARE 0.02 (at 0.05 it
#   costs powerbook-180c 10.7 points and a private board 4.2). Only another layout (ref) counts: the pilot (10 boards)
#   also switched a private split board between two teachers reading the same layout, whose marks differed (0.893 ->
#   0.845).
# - LAPTOP_REF: a board step 1 reads as a scissor-membrane, chiclet 60 % layout is a laptop: the MacBook layout of its
#   standard (a standard read "none" in US English: ANSI) is laid too and kept where its share is larger. Of the 117
#   boards it fires on two: ibook-g3-clamshell-blue (read standard "none")
#   (t17 forced: share 0.742 -> 0.795, e2e 0.731 -> 0.904) and macbook-air-11-table (0.918 -> 0.795: the 60 % stays).
MARKS_PICK = os.environ.get("MARKS_PICK", "1") == "1"
MARKS_FLOOR, NEAR_SHARE, MARKS_LIFT = 0.6, 0.01, 0.15
LAPTOP_REF = os.environ.get("LAPTOP_REF", "1") == "1"
HALF_ROW_KEYS = 6                                              # each row has at least this many keys to judge
HALF_ROW_REACH = 0.5                                           # a key's mark within this share of the pitch counts
HALF_ROW_FOUND = 0.6                                           # at least this share of the top row's keys found a mark
HALF_ROW_DEPTH = 5.5                                           # u: a layout this deep has a function row on top (a 60 % or the
                                                               # Apple II's, 5 u, tops with the number row: pilot 3 halved those,
                                                               # ibook-g3-clamshell-blue -21 points)
# The whole check (117 boards, 0.08) halved three private 75 % and 65 % boards built on qmk:75_ansi and
# qmk:65_iso_blocker at shifts 0.093-0.094 (-0.6 to -5.2 points; their top rows are full), while the half rows
# measured 0.131-0.352: the threshold sits between. And halving each teacher's run changed its share, so the pick
# swapped teachers on 5 boards (luck either way: apple-ii-1977-chm, full rows, +9.5; imac-g3-keyboard -3.1); picking
# on each run's share before halving (before its case is grown) swapped others (macbook-pro-thai -11). So the teachers
# are picked unhalved, as before, and only the chosen one is laid again halved (run_best).
HALF_ROW_SHIFT = float(os.environ.get("HALF_ROW_SHIFT", 0.115))  # u: the top row's median offset down past the next row's


def _module(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


read_photo = _module("read_photo", PART / "training" / "reader" / "read-photo.py")

SEEN_PARTS = ["case", "deck", "decal", "key:", "switch:", "stab:"]   # what a photo can show of a built board
PAD = (LONG_SIDE, 768)                                         # the aligner's canvas (train-aligner.py)
import legend_rules                                              # when a main legend read replaces the layout's (2026-11-17)
SURE = 0.9                                                     # a key reader's legend this sure goes into the description
                                                               # (0.7 on 2026-11-14: e2e +0.0007, a board 0.03 worse; 0.5: 13 worse)
MATCH = 0.3                                                    # a key and a mark agree within this share of the pitch
GROW_BELOW = 0.88                                              # the marks span less than this of the keys' extent: grow the case
GROW_MOST = 6.0                                                # (the case at most this many times its size on an axis)
GROW_MARKS = 12                                                # marks it needs on the case to judge
GROW_GAIN = 0.05                                               # the grown case kept if pass 2's keys and marks agree this much better
                                                               # (agreement both ways: a dense field of marks lays every key on one)
HALF_TURNS = range(-90, 91, 10)                                # a split layout's half fitted at each of these turns on the board (deg):
                                                               # halves lie splayed, even crossed, and aligner.fit finds no turn
HALF_CUT_U = 0.4                                               # a split board's layout cut in two at a gap across at least this wide
HALF_LINK = 1.6                                                # marks within this many pitches of each other are one half's
HALF_TRUST = 0.7                                               # a fit by halves whose keys and marks agree this well stands where the
                                                               # key head failed, even when step 1's corners failed the mask check


class Readers:
    """The networks one chain runs: the step-1 reader, and optionally the aligner and the key reader."""

    def __init__(self, reader, aligner=None, keys=None, device="cpu", load_reader=True):
        self.name, self.device = reader, device
        self.reader = load_run(RUNS / reader) if load_reader else None   # None: step 1 read elsewhere (run's reading=)
        self.key_input = None                                    # the key head's input size, when the run has one (free keys)
        if self.reader is not None:
            import json
            args = json.loads((RUNS / reader / "metrics.json").read_text())["args"]
            self.key_input = args.get("key_input", 1024) if args.get("keys") else None
        self.aligner = self.keys = None
        if aligner:
            self.aligner = AlignNet(pretrained=False)
            self.aligner.load_state_dict(torch.load(RUNS / aligner / "model.pt", map_location="cpu"))
            self.aligner.to(device).eval()
        if keys:
            import json
            args = json.loads((RUNS / keys / "metrics.json").read_text())["args"]
            self.keys = KeyNet(args.get("backbone", "repvit_m0_9"), pretrained=False)
            self.keys.load(torch.load(RUNS / keys / "model.pt", map_location="cpu"))
            self.keys.to(device).eval()
        self.label = reader + (f"+{aligner}" if aligner else "") + (f"+{keys}" if keys else "")
        if device != "cpu":                       # a GPU (the RTX 5070): the chain's code stays on the CPU around it
            torch.backends.cudnn.allow_tf32 = False           # full fp32, so the scores match a CPU's
            torch.set_float32_matmul_precision("highest")
            self.reader, self.aligner, self.keys = (None if m is None else OnDevice(m, device)
                                                    for m in (self.reader, self.aligner, self.keys))


class Teachers:
    """Several step-1 runs as one teacher (2026-11-18): each reads the photo and lays its keys, and the reading whose
    pass 2 lays the most keys on the marks the aligner sees (secondPass share) is kept (run_best). The runs since t11
    trade boards: t14 and t15 each win 10-20 points on some boards (splits, laptops, odd outlines) and lose as much on
    others, so none ships alone. Replayed on their e2e results (t11+a1+k7, t15+a1+k7, t14+a1+k5) before this was
    written: t11 alone 0.8990, the three by share +0.64 points (public +1.02, private +0.17, nordic 0.00, study +0.89;
    the two halves of the boards by id hash +0.63 and +0.67); by agreement or keysOnMarks a little less, and a better
    pick on every board (the gold's) +1.4. The aligner and key reader are shared; the first run wins ties."""

    def __init__(self, names, aligner=None, keys=None, device="cpu"):
        first = Readers(names[0], aligner, keys, device=device)
        self.members = [first]
        for n in names[1:]:
            m = Readers(n, None, None, device=device)
            m.aligner, m.keys, m.label = first.aligner, first.keys, n + first.label[len(names[0]):]
            self.members.append(m)
        self.name, self.device, self.key_input = first.name, device, first.key_input
        self.aligner, self.keys, self.reader = first.aligner, first.keys, first.reader
        self.label = ",".join(names) + first.label[len(names[0]):]


def run_best(photo, readers, builder, pass2=True, **kw):
    """run() with each of Teachers' runs, keeping the one whose pass 2 has the largest share (out["teacher"] says
    which, and every run's share); one Readers: run() itself."""
    if not hasattr(readers, "members"):
        return run(photo, readers, builder, pass2, **kw)
    best, shares, runs = None, {}, {}
    for m in readers.members:
        try:
            got = run(photo, m, builder, pass2, **{**kw, "halve": False})
        except Exception as err:  # noqa: BLE001 - one teacher failing leaves the others
            shares[m.name] = f"failed: {type(err).__name__}: {err}"[:200]
            continue
        share = (got.get("secondPass") or {}).get("share", 0.0)
        shares[m.name] = share
        runs[m.name] = got
        if best is None or share > best[0]:
            best = (share, m.name, got)
    if best is None:
        raise RuntimeError(f"every teacher failed: {shares}")
    picked_by = None
    marks = lambda got: (got.get("secondPass") or {}).get("marksOnKeys", 1.0)   # noqa: E731
    if MARKS_PICK and marks(best[2]) < MARKS_FLOOR:          # a layout that leaves most marks unexplained (MARKS_PICK)
        ref = lambda g: g["reading"]["picked"].get("ref")   # noqa: E731 - another layout, not the same one's marks found again
        near = [(shares[n], n, g) for n, g in runs.items() if n != best[1] and best[0] - shares[n] <= NEAR_SHARE
                and marks(g) >= marks(best[2]) + MARKS_LIFT and ref(g) != ref(best[2])]
        if near:
            best, picked_by = max(near, key=lambda t: t[0]), "marks"
    p = best[2]["reading"]["picked"]
    standard = p.get("standard") if p.get("standard") in ("ansi", "iso") else "ansi" if p.get("language") == "en-US" else None
    if (LAPTOP_REF and kw.get("reading") is None and p.get("build") == "scissor-membrane" and p.get("profile") == "chiclet"
            and str(p.get("ref", "")).startswith("qmk:60_") and standard):
        m = next(m for m in readers.members if m.name == best[1])
        laptop = f"catalog:apple-macbook-{standard}"
        try:
            got = run(photo, m, builder, pass2, **{**kw, "halve": False, "ref": laptop})
            share = (got.get("secondPass") or {}).get("share", 0.0)
            shares[f"{m.name}+{laptop}"] = share
            if share > best[0]:
                best, picked_by = (share, m.name, got), "laptop"
        except Exception as err:  # noqa: BLE001 - the candidate failing leaves the teachers' pick
            shares[f"{m.name}+{laptop}"] = f"failed: {type(err).__name__}: {err}"[:200]
    if half_row_due(best[2].get("halfRow")):                 # the chosen teacher's top row halved, the pick unchanged
        m = next(m for m in readers.members if m.name == best[1])
        halved = run(photo, m, builder, pass2, **{**kw, **({"ref": best[2]["reading"]["picked"]["ref"]} if picked_by == "laptop" else {})})
        library = [((got.get("free") or {}).get("how") or {}).get("library") for got in (best[2], halved)]
        if library == [False, True]:                         # halving made a layout the free keys had beaten good enough to
            best[2]["halfRow"]["kept"] = False               # trust (imac-g3-keyboard, qmk:96_iso, 12 keys made up, -3.9
            best[2]["halfRow"]["why"] = "the free keys won unhalved"   # points): the free keys stay
        else:
            best = (best[0], best[1], halved)
    best[2]["teacher"] = {"chosen": best[1], "shares": shares, **({"by": picked_by} if picked_by else {})}
    return best[2]


def on_cpu(x):
    """A network's outputs (tensors in dicts, lists and tuples) moved to the CPU."""
    if torch.is_tensor(x):
        return x.cpu()
    if isinstance(x, dict):
        return {k: on_cpu(v) for k, v in x.items()}
    if isinstance(x, (list, tuple)):
        return type(x)(on_cpu(v) for v in x)
    return x


class OnDevice:
    """A network run on a GPU as if it were on the CPU: its input moved there, its outputs brought back;
    everything else (net.input, ...) is the network's own."""

    def __init__(self, net, device):
        self.net, self.device = net.to(device).eval(), device

    def __call__(self, x):
        return on_cpu(self.net(x.to(self.device)))

    def __getattr__(self, name):
        return getattr(self.net, name)


def turned_centre(key):
    """A layout key's centre (u): the middle of its rectangles' box, turned as the key is (r round rx, ry)."""
    x, y, w, h = key.get("x", 0), key.get("y", 0), key.get("w", 1), key.get("h", 1)
    xs, ys = [x, x + w], [y, y + h]
    if "x2" in key:
        xs += [x + key["x2"], x + key["x2"] + key.get("w2", w)]
        ys += [y + key["y2"], y + key["y2"] + key.get("h2", h)]
    cx, cy = (min(xs) + max(xs)) / 2, (min(ys) + max(ys)) / 2
    r = math.radians(key.get("r", 0))
    if r:
        rx, ry = key.get("rx", 0), key.get("ry", 0)
        cx, cy = rx + (cx - rx) * math.cos(r) - (cy - ry) * math.sin(r), ry + (cx - rx) * math.sin(r) + (cy - ry) * math.cos(r)
    return cx, cy


def camera_from_corners(corners_px, case, size):
    """The camera that puts the built case top's corners (mm: back-left, back-right, front-right, front-left
    at the case's back and front heights) on the photo's: the corners' homography from the case top's own
    plane, the focal from it (square pixels, the axis through the photo's centre: Zhang's two constraints),
    held between half and four times the photo's long side (a photo from straight above cannot tell focal
    from distance), then decomposed. Returns the Camera and the focal it found (None: held at its start)."""
    W, D, fh, bh = case
    o = np.array([0, 0, fh], float)
    ex, ey = np.array([1, 0, 0], float), np.array([0, D, bh - fh], float)
    depth = np.linalg.norm(ey)
    ey /= depth
    plane = np.array([[0, depth], [W, depth], [W, 0], [0, 0]], float)
    w, h = size
    pix = np.asarray(corners_px, float) - [w / 2, h / 2]
    H = straighten.homography(plane, pix)
    (h11, h12, _), (h21, h22, _), (h31, h32, _) = H
    guesses = []
    if abs(h31 * h32) > 1e-12:
        guesses.append(-(h11 * h12 + h21 * h22) / (h31 * h32))
    if abs(h31 ** 2 - h32 ** 2) > 1e-12:
        guesses.append(-(h11 ** 2 + h21 ** 2 - h12 ** 2 - h22 ** 2) / (h31 ** 2 - h32 ** 2))
    found = [math.sqrt(g) for g in guesses if g > 0]
    lo, hi = 0.5 * max(w, h), 4.0 * max(w, h)
    f = float(np.clip(np.median(found), lo, hi)) if found else 1.2 * max(w, h)
    B = np.diag([1 / f, 1 / f, 1]) @ H
    lam = 1 / np.linalg.norm(B[:, 0])
    if B[2, 2] * lam < 0:                                    # the plane in front of the camera
        lam = -lam
    r1, r2, t = lam * B[:, 0], lam * B[:, 1], lam * B[:, 2]
    R = np.c_[r1, r2, np.cross(r1, r2)]
    u, _, vt = np.linalg.svd(R)
    R = u @ vt                                               # plane frame -> camera, the nearest rotation
    world = R @ np.array([ex, ey, np.cross(ex, ey)])         # world -> camera
    if np.linalg.det(world) < 0:
        world[:, 2] *= -1
    t = t - world @ o
    cam = Camera(f, Rotation.from_matrix(world @ TOP_DOWN).as_rotvec(), t, 0.0, size)
    return cam, (f if found and lo < np.median(found) < hi else None)


def cap_tops(built):
    """Each built key's cap top: its centre (mm, at the top's height) and its four corners (back-left,
    back-right, front-right, front-left), from the up-facing triangles in the key's upper half (as
    synth/describe.py cap_tops); a key with no cap: its footprint at its highest point."""
    tri, kid = built.points.reshape(-1, 3, 3), built.key_ids
    normal = np.cross(tri[:, 1] - tri[:, 0], tri[:, 2] - tri[:, 0])
    normal /= np.linalg.norm(normal, axis=1, keepdims=True) + 1e-12
    out = {}
    for k in built.parts["keys"]:
        mine = kid == k["index"]
        if not mine.any():
            continue
        z0, z1 = k["pivotMm"][2], tri[mine][..., 2].max()
        up = mine & (normal[:, 2] > 0.6) & (tri[..., 2].mean(1) > z0 + 0.5 * (z1 - z0))
        if up.sum() >= 2 and z1 - z0 > 3:
            p = tri[up].reshape(-1, 3)
            x0, y0, x1, y1, z = p[:, 0].min(), p[:, 1].min(), p[:, 0].max(), p[:, 1].max(), p[:, 2].mean()
        else:
            (cx, cy), (sx, sy) = k["pivotMm"][:2], k["sizeMm"]
            x0, y0, x1, y1, z = cx - sx / 2, cy - sy / 2, cx + sx / 2, cy + sy / 2, z1
        out[k["index"]] = np.array([[x0, y1, z], [x1, y1, z], [x1, y0, z], [x0, y0, z]])
    return out


def silhouette(built, cam, long_side=1024):
    """The built model drawn through the camera: a mask at the photo's size shrunk to long_side."""
    s = min(1.0, long_side / max(cam.W, cam.H))
    small = Camera(cam.f * s, cam.rotvec, cam.t, cam.k1, (round(cam.W * s), round(cam.H * s)))
    _, tri_id = rasterize(built.points, built.tris, small)
    return tri_id >= 0


def board_frame(corners_px, size_mm):
    """The straightened board's frame (board_view's, without the picture): its size, the case top's rect in it, px
    per mm, the homography (photo px -> board px)."""
    size, rect = straighten.target(size_mm, LONG_SIDE)
    shrink = min(1.0, PAD[1] / size[1])
    if shrink < 1:
        size, rect = straighten.target(size_mm, LONG_SIDE * shrink)
    hu = straighten.homography(np.asarray(corners_px, float), rect)
    return size, rect, (rect[1][0] - rect[0][0]) / size_mm[0], hu


def board_view(photo, corners_px, size_mm):
    """The board straightened through the corners for the aligner, as train-aligner.board_view does: the
    canvas, the case top's rect in it, px per mm, the homography (photo px -> board px)."""
    size, rect, _, hu = board_frame(corners_px, size_mm)
    back = np.linalg.inv(hu)
    flat = photo.transform(size, Image.PERSPECTIVE, tuple((back / back[2, 2]).ravel()[:8]), Image.BILINEAR, fillcolor=(128, 128, 128))
    canvas = Image.new("RGB", PAD, (128, 128, 128))
    canvas.paste(flat, (0, 0))
    return canvas, rect, (rect[1][0] - rect[0][0]) / size_mm[0], hu


def agreement(marks, centres, pitch, tolerance=MATCH):
    """How well the layout's fitted keys and the aligner's marks find each other (both board px): the
    share of keys with a mark within tolerance of the pitch, the share of marks with a key, and their
    mean (the per-photo agreement used without a reference)."""
    marks, centres = np.asarray(marks, float), np.asarray(centres, float)
    if not len(marks) or not len(centres):
        return {"keysOnMarks": 0.0, "marksOnKeys": 0.0, "agreement": 0.0, "marks": int(len(marks))}
    d = np.linalg.norm(centres[:, None] - marks[None], axis=-1)
    keys_on = float((d.min(1) < tolerance * pitch).mean())
    marks_on = float((d.min(0) < tolerance * pitch).mean())
    return {"keysOnMarks": round(keys_on, 4), "marksOnKeys": round(marks_on, 4), "agreement": round((keys_on + marks_on) / 2, 4), "marks": int(len(marks))}


def layout_halves(placed, split=False):
    """A split layout's halves: its keys (run()'s entries) in two groups standing apart (free_keys.apart_groups on
    their u boxes, each round its turned centre), left to right; on a board step 1 calls split, whose layout draws
    its halves closer (the library's lotus58 and split_3x5_3 half a key apart), cut at the widest gap across of at
    least HALF_CUT_U, as the builder cuts it (from-description.js bodies). None for a layout of one piece."""
    import free_keys
    boxes = [{"x": k["centreU"][0] - k["u"][2] / 2, "y": k["centreU"][1] - k["u"][3] / 2, "w": k["u"][2], "h": k["u"][3]}
             for k in placed]
    groups = free_keys.apart_groups(boxes)
    if groups and len(groups) == 2:
        return groups
    if not split or groups or len(placed) < 8:
        return None
    order = sorted(range(len(boxes)), key=lambda i: boxes[i]["x"])
    best = None
    reach = -math.inf                                         # the furthest right a key left of the cut reaches
    for n in range(1, len(order)):
        reach = max(reach, boxes[order[n - 1]]["x"] + boxes[order[n - 1]]["w"])
        gap = boxes[order[n]]["x"] - reach
        if min(n, len(order) - n) >= free_keys.APART_SHARE * len(order) and gap >= HALF_CUT_U and (best is None or gap > best[0]):
            best = (gap, n)
    return None if best is None else [sorted(order[:best[1]]), sorted(order[best[1]:])]


def mark_halves(marks, pitch):
    """The marks (board px) in two groups standing apart: linked within HALF_LINK pitches, the two biggest groups
    (the smaller at least a fifth of the marks), every other mark with the nearer; None when they are one group."""
    m = np.asarray(marks, float)
    if len(m) < 12:
        return None
    near = np.linalg.norm(m[:, None] - m[None], axis=-1) < HALF_LINK * pitch
    parent = list(range(len(m)))

    def root(i):
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i
    for i, j in zip(*np.nonzero(np.triu(near, 1))):
        parent[root(i)] = root(j)
    groups = {}
    for i in range(len(m)):
        groups.setdefault(root(i), []).append(i)
    groups = sorted(groups.values(), key=len, reverse=True)
    if len(groups) < 2 or len(groups[1]) < 0.2 * len(m):
        return None
    a, b = groups[0], groups[1]
    for g in groups[2:]:
        (a if _nearest(m[g], m[a])[1].min() <= _nearest(m[g], m[b])[1].min() else b).extend(g)
    return a, b


def fit_turned(marks, u, px_per_mm):
    """aligner.fit with the marks turned round their middle by each of HALF_TURNS: the homography (u -> board px)
    whose keys and marks find each other most, both ways; None when no turn lays six keys on marks."""
    m = np.asarray(marks, float)
    c = m.mean(0)
    pitch = PITCH_MM * px_per_mm
    best = (-1, None)
    for deg in HALF_TURNS:
        t = math.radians(deg)
        cs, sn = math.cos(t), math.sin(t)
        T = np.array([[cs, -sn, c[0] - cs * c[0] + sn * c[1]], [sn, cs, c[1] - sn * c[0] - cs * c[1]], [0, 0, 1]])
        g, _ = fit(_apply(T, m), u, px_per_mm)
        if g is None:
            continue
        g = np.linalg.inv(T) @ g
        q = _apply(g, u)
        both = int((_nearest(q, m)[1] < MATCH * pitch).sum() + (_nearest(m, q)[1] < MATCH * pitch).sum())
        if both > best[0]:
            best = (both, g)
    return best[1]


def split_said(kb):
    """Whether the description says the board is split (form.split, as step 1 read it)."""
    return ((kb or {}).get("form") or {}).get("split") == "split"


def fit_halves(marks, placed, px_per_mm, split=False):
    """A split layout laid on the marks half by half (pass 2's one homography lays one rectangle, so a split
    board's halves, apart and splayed, land in the gap): each half of the layout (layout_halves) fitted on its own
    to the marks of one half of the board (mark_halves), at the best turn (fit_turned), its keys snapped to its own
    marks; the halves paired with the marks' groups whichever way the keys and marks agree best. Returns per key
    its centre and cap-top box (board px), or None for a layout or marks not in two halves."""
    halves = layout_halves(placed, split)
    pitch = PITCH_MM * px_per_mm
    groups = mark_halves(marks, pitch) if halves else None
    if not groups:
        return None
    m = np.asarray(marks, float)
    laid = {}
    for h, keys in enumerate(halves):
        u = [placed[i]["centreU"] for i in keys]
        for s, group in enumerate(groups):
            g = fit_turned(m[group], u, px_per_mm)
            if g is None:
                continue
            at = _apply(g, u) + snap(g, u, m[group], px_per_mm)
            boxes = []
            for i, c in zip(keys, u):                         # the cap top round its turned centre (a thumb key turns)
                w, d = placed[i]["u"][2] - GAP_U, placed[i]["u"][3] - GAP_U
                q = _apply(g, [[c[0] - w / 2, c[1] - d / 2], [c[0] + w / 2, c[1] - d / 2], [c[0] + w / 2, c[1] + d / 2], [c[0] - w / 2, c[1] + d / 2]])
                q = q - _apply(g, [c])[0]
                boxes.append(q)
            laid[h, s] = (at, boxes)
    best = None
    for pairing in ((0, 1), (1, 0)):
        if (0, pairing[0]) not in laid or (1, pairing[1]) not in laid:
            continue
        centres = np.zeros((len(placed), 2))
        boxes = [None] * len(placed)
        for h, s in enumerate(pairing):
            at, bx = laid[h, s]
            for n, i in enumerate(halves[h]):
                centres[i] = at[n]
                q = bx[n] + at[n]
                boxes[i] = (*q.min(0), *q.max(0))
        score = agreement(m, centres, pitch)["agreement"]
        if best is None or score > best[0]:
            best = (score, centres, boxes)
    return None if best is None else (best[1], best[2])


def language_from_letters(keys):
    """The language the key reader's letters name, or None: Ø left of Æ Norwegian, Æ left of Ø Danish; Å with Ä or Ö
    Swedish; Ü with Ä or Ö (no Å), or ß, German. Two letters each, so one misread cap (a lone Ü) names nothing. Å
    beside Ü or ß is one misread cap too, and names nothing (2026-11-28: a German board's Ä read as Å at 0.78 beside
    Ü and ß at 0.99 named it Swedish; the only gold or new photo the guard changes)."""
    seen = {}
    for k in keys:
        main, p = (k.get("read") or {}).get("main") or (None, 0)
        if main and p >= LETTER_SURE and main.upper() in ("Å", "Ä", "Ö", "Ø", "Æ", "Ü", "SS"):
            seen.setdefault(main.upper(), k["centreU"][0])
    if "Å" in seen and ("Ü" in seen or "SS" in seen):
        return None
    if "Ø" in seen and "Æ" in seen:
        return "nb-NO" if seen["Ø"] < seen["Æ"] else "da-DK"
    if "Å" not in seen and ("Ü" in seen and ("Ä" in seen or "Ö" in seen) or "SS" in seen):
        return "de-DE"
    if "Å" in seen and ("Ä" in seen or "Ö" in seen):
        return "sv-SE"
    return None


def legend_words(net_out, i):
    """The key reader's main and shift legend for crop i and how sure it is of each."""
    out = {}
    for which in ("main", "shift"):
        p = torch.softmax(net_out["legends"][which][i], -1)
        out[which] = (KEY_VOCAB["legend"][int(p.argmax())], float(p.max()))
    return out


# The key reader's probabilities for the legends real boards spell in styles (2026-11-21), kept per key beside its
# top reading (keyRows' last column) so a board-level style decision can pool them over every key of a kind: the
# reader seldom reads a printed style as its top guess, but may give it weight on every arrow or every F-key.
STYLE_LEGENDS = set("☼☀⧉▦◡◠⏪⏯⏩🔇🔉🔊🔈←↑→↓◀▲▶▼◁△▷▽‹˄›˅<>^v⬅⬆➡⬇⟵⇠⇡⇢⇣∧∨⇧⇪⇥↹↵↩⏎⌅⌫⌦-–−") | \
    {f"F{i}" for i in range(1, 13)} | {n for names in legend_rules.ROLES.values() for n in names}
STYLE_IDS = [i for i, v in enumerate(KEY_VOCAB["legend"]) if v in STYLE_LEGENDS]
STYLE_MIN = 0.002


def style_p(net_out, i):
    """The key reader's main-legend probabilities for STYLE_LEGENDS on crop i, those of STYLE_MIN or more."""
    p = torch.softmax(net_out["legends"]["main"][i], -1)
    return {KEY_VOCAB["legend"][j]: round(float(p[j]), 4) for j in STYLE_IDS if float(p[j]) >= STYLE_MIN}


def hexof(c):
    return "#" + "".join(f"{round(float(v) * 255):02x}" for v in c)


def run(photo, readers, builder, pass2=True, outline=True, reading=None, free=False, halve=True, ref=None):
    """The chain on a photo (PIL RGB). Returns a dict: reading (names, sureness, colours, corners in photo
    px), description (keyboard/1, patched by pass 2 where it read a key with confidence), case (W, D,
    front and back heights, mm), camera (and the focal found from the corners, or None), keys (per key of
    the description: layout u box and centre, legends, cap colour, cap-top quad and centre in photo px as
    the camera draws it, and with pass 2 the quad and centre where the aligner's fit puts it and what the
    key reader read), silhouette (the built model's outline through that camera, a bool array at most
    1024 px across) and, with pass 2, the marks' agreement with the layout. outline=False skips the mesh,
    the cap tops through the camera and the silhouette (what a photo without a reference does not need).
    The corners are step 1's unless its quad is twisted or far off its own case mask (frames.broken): then the
    peak-decoded ones or the mask's own quad, the first that passes the mask check and fits the mask better
    (reading's cornersFrom says which).
    reading: step 1 read elsewhere (training/real/read-step1.py; picked, sure, colours, corners as shares of
    the photo), in place of readers' own reader. free: also the free key array (free_keys.py, docs/free-shapes.md
    stage A) from the step-1 run's key head, as out["free"] (its description, keys, case, camera and silhouette,
    or why it could not be made), when the run has one and outline is on."""
    w, h = photo.size
    seen = None                                              # what step 1's pixel head saw besides its corners (frames.read)
    if reading is None:
        import frames
        picked, sure, colours, corners, seen = frames.read(readers, photo, read_photo.read)
    else:
        picked, sure, colours, corners = (reading[k] for k in ("picked", "sure", "colours", "corners"))
    if ref:                                                  # run_best's candidate layout (laptop_ref) in place of step 1's
        picked = {**picked, "ref": ref}
    corners_px = np.asarray(corners, float) * [w, h]
    corners_from, guard = "step 1", None
    if seen is not None:                                     # step 1's quad checked against its own case mask (frames.py)
        guard = frames.quad_check(corners_px, photo.size, seen)
        if frames.broken(guard):                             # a twisted or stray quad: the peak-decoded corners, or the mask's own
            for name, alt in (("peak", np.asarray(seen["cornersPeak"]) * [w, h]), ("mask", frames.mask_quad(corners_px, photo.size, seen))):
                check = None if alt is None else frames.quad_check(alt, photo.size, seen)
                if check and check["holds"] and check["iou"] > guard["iou"]:
                    corners_px, corners_from = np.asarray(alt, float), name
                    break
    kb = described(builder, picked, colours, readers.name)
    do_pass2 = pass2 and readers.aligner is not None
    views = split_views(seen, corners_px, photo.size) if SPLIT_VIEWS and seen is not None and picked.get("split") == "split" else None
    laid = lay(photo, readers, builder, kb, corners_px, outline, do_pass2, views)
    lettered = said = None
    if do_pass2 and readers.keys is not None:                # recorded always (lettersSay); acted on unless LETTER_LANGUAGE=0
        said, was = language_from_letters(laid["keys"]), picked.get("language")
        if LETTER_LANGUAGE and said and SAME_LANGUAGE.get(said, said) != SAME_LANGUAGE.get(was, was):
            lettered = {"from": was, "to": said}
            picked = {**picked, "language": said}
            kb = described(builder, picked, colours, readers.name)
            laid = lay(photo, readers, builder, kb, corners_px, outline, do_pass2, views)
    half = None
    if do_pass2 and (laid["pass2"] or {}).get("topRow"):     # a half-height top row (top_row, halved_top)
        half = dict(laid["pass2"]["topRow"], kept=False)
        if halve and half_row_due(half):
            kb_half = halved_top(laid["full"], half["y"])
            if kb_half is not None:
                laid_half = lay(photo, readers, builder, kb_half, corners_px, outline, do_pass2, views)
                before, after = laid["pass2"]["secondPass"], laid_half["pass2"]["secondPass"]
                half.update(share=[before["share"], after["share"]], agreement=[before["agreement"], after["agreement"]], kept=True)
                kb, laid = kb_half, laid_half
    grown = None
    if do_pass2:
        grown = grown_case(laid, corners_px)
        if grown:                                            # a deck or computer round the keys: the case grown to the marks
            kb2 = {**kb, "case": {**(kb.get("case") or {}), "bezelMm": grown["bezelMm"]}}
            laid2 = lay(photo, readers, builder, kb2, corners_px, outline, do_pass2, views)
            before, after = laid["pass2"]["secondPass"], laid2["pass2"]["secondPass"]
            grown.update(share=[before["share"], after["share"]], agreement=[before["agreement"], after["agreement"]],
                         kept=after["agreement"] >= before["agreement"] + GROW_GAIN)
            if grown["kept"]:
                laid = laid2
    full, built, case, cam, found, tops, keys = (laid[k] for k in ("full", "built", "case", "cam", "found", "tops", "keys"))
    out = {"reading": {"picked": picked, "sure": sure, "colours": colours, "cornersPx": corners_px.round(2).tolist(),
                       "cornersFrom": corners_from,
                       **({"cornersStep1Px": (np.asarray(corners, float) * [w, h]).round(2).tolist(), "guard": guard,
                           "cornersPeakPx": (np.asarray(seen["cornersPeak"]) * [w, h]).round(2).tolist(), "peakMass": seen["peakMass"]} if seen else {})},
           "case": case, "camera": cam, "focalFound": found, "keys": keys, "silhouette": silhouette(built, cam) if outline else None}
    if grown:
        out["caseGrown"] = grown
    if half:
        out["halfRow"] = half
    if said:
        out["lettersSay"] = said
    if lettered:
        out["languageFromLetters"] = lettered
    if do_pass2:
        out.update(laid["pass2"])
        if readers.keys is not None:
            out["description"] = patched(full, keys, readers.label)
            icons = media_row.with_icons(out["description"], {k["index"]: k["read"].get("styleP") for k in keys if k.get("read")}, readers.label)
            for k in keys:                                   # a media row's icons as the main legends scored
                k["main"] = icons.get(k["index"], k["main"])
            if icons:
                out["mediaRow"] = len(icons)
    out.setdefault("description", full)
    plain = out["description"]                               # before the accents: free keys take their own (free_pass)
    if do_pass2 and readers.keys is not None:
        out["description"], got = with_accents(copy.deepcopy(plain), {k["index"]: k["read"]["cap"] for k in keys if (k.get("read") or {}).get("cap")}, readers.label)
        out["accents"] = len(got)
    if free and outline and readers.key_input:
        halved = (out.get("secondPass") or {}).get("halves") or {}   # each half laid on its own marks: the corners only straighten
        out["free"] = free_pass(photo, readers, builder, plain, keys, case, cam, tops, corners_px, seen,
                                trusted=guard is None or guard["holds"] or corners_from != "step 1",
                                halved=bool(halved.get("kept") and halved["halves"] >= HALF_TRUST))
    for k in keys if out.get("accents") else ():           # the layout's keys as scored carry its accents (as the
        k["cap"] = got.get(k["index"], k["cap"])           # free keys' do, built); after free_pass, which reads them
    halved = (out.get("secondPass") or {}).get("halves") or {}
    if split_place.SPLIT_PLACE and outline and seen is not None and do_pass2 and split_said(kb) and halved.get("kept"):
        halves = layout_halves(keys, True)                   # the halves moved where the fit by halves lays them
        if halves:
            build = lambda d: builder.build(d, keep=SEEN_PARTS, parts=True, mesh=True)   # noqa: E731
            got = split_place.place(out["description"], built, cam, tops, keys, halves, build, silhouette, Camera,
                                    mask_case.photo_mask(seen, photo.size, out["silhouette"].shape), out["silhouette"])
            if got:
                out["splitPlaced"] = got["how"]
                if got["how"]["kept"]:
                    out.update(description=got["description"], silhouette=got["silhouette"], camera=got["camera"])
    if outline and seen is not None:                         # step 1's own case mask over the photo, and the case shaped by it
        out["caseMask"] = mask = mask_case.photo_mask(seen, photo.size, out["silhouette"].shape)
        build = lambda d: builder.build(d, keep=SEEN_PARTS, parts=True, mesh=True)   # noqa: E731
        fr = out.get("free") or {}
        for where, (desc, b, c, ca) in (("layout", (out["description"], built, cam, case)),
                                        ("free", tuple(fr.get(k) for k in ("description", "built", "camera", "case")))):
            if not MASK_CASE or b is None:
                continue
            got = mask_case.shape(desc, b, c, ca, mask, build, silhouette, Camera)
            if got is None:
                continue
            target = out if where == "layout" else fr
            target["caseShaped"] = got["how"]
            target["caseTries"] = got["silhouettes"]       # score.py scores each on gold (caseShaped.goldIoU), then drops them
            if got["how"]["kept"]:
                target.update(description=got["description"], silhouette=got["silhouette"], cameraShaped=got["camera"])
        fr.pop("built", None)
    return out


def lay(photo, readers, builder, kb, corners_px, outline, pass2, views=None):
    """A description built and laid through the corners: the expanded description, the built board, its case (W, D,
    front and back heights, mm), the camera and the focal it found, the cap tops, the keys (key_entries) and, with
    pass2, pass 2 on them (second_pass, which fills the keys' fit in place)."""
    full, _ = builder.expand(kb)
    built = builder.build(full, keep=SEEN_PARTS, parts=True, mesh=outline)
    c = built.parts["case"]
    case = (c["widthMm"], c["depthMm"], built.ref["case"]["frontHeightMm"], built.ref["case"]["backHeightMm"])
    cam, found = camera_from_corners(corners_px, case, photo.size)
    tops = cap_tops(built) if outline else {}
    caps = {k["index"]: k["cap"] for k in built.parts["keys"]}
    keys = key_entries(full, caps, tops, cam)
    return {"full": full, "built": built, "case": case, "cam": cam, "found": found, "tops": tops, "keys": keys,
            "pass2": second_pass(photo, readers, corners_px, case, keys, split_said(kb), views) if pass2 else None}


def grown_case(laid, corners_px):
    """The bezels (mm, per side) that lay the layout's keys where the aligner's marks are, when the marks fill clearly
    less of the corners' case than the layout's keys do (GROW_BELOW, on either axis): a laptop's top case with its palm
    rest, or a home computer round its keys (synth/laptop_decks.py), whose corners the reader puts on the whole case
    since t10 while the layout library's case is the keyboard's alone, so pass 2 straightened a squashed board and its
    fit failed (2026-11-15: the 2006 MacBook's keys found 0.99 -> 0.44, end to end 0.81 -> 0.35). The marks' extent on
    the case (their third from each end, past a stray mark or two) against the keys' (their pivots): the case grows on
    that axis until both extents are the same share, each side by where the marks sit. None when it need not grow, or
when the marks would grow either axis more than GROW_MOST times (2026-11-15: the Apple II+ grown on one axis only, at
a limit of 4, fell 0.27 -> 0.06; at 6 both axes grew, its case 313 mm deep behind the keys as the computer is: 0.93).
    Returns {"bezelMm", "span": the marks' extent over the keys' per axis}."""
    marks = np.asarray(laid["pass2"].get("marksPx") or [], float)
    built, case = laid["built"], laid["case"]
    pivots = np.array([k["pivotMm"][:2] for k in built.parts["keys"]], float)
    if len(marks) < max(GROW_MARKS, 0.4 * len(pivots)) or len(pivots) < 8:
        return None
    W, D = case[:2]
    _, rect, _, hu = board_frame(corners_px, (W, D))
    m = straighten.apply(hu, marks)
    fx = (m[:, 0] - rect[0][0]) / (rect[1][0] - rect[0][0])          # shares of the case, from the left and the back
    fy = (m[:, 1] - rect[0][1]) / (rect[2][1] - rect[0][1])
    on = (fx > -0.05) & (fx < 1.05) & (fy > -0.05) & (fy < 1.05)
    if on.sum() < GROW_MARKS:
        return None
    full = laid["full"]
    bezel = {side: 8.0 for side in ("left", "top", "right", "bottom")}   # from-description.js DEFAULTS.bezelMm
    given = (full.get("case") or {}).get("bezelMm")
    if isinstance(given, dict):
        bezel.update({k: float(v) for k, v in given.items() if k in bezel})
    elif isinstance(given, (int, float)):
        bezel = {k: float(given) for k in bezel}
    out, span = dict(bezel), []
    for marks_f, keys_f, size, low, high in ((np.sort(fx[on]), pivots[:, 0] / W, W, "left", "right"),
                                             (np.sort(fy[on]), 1 - pivots[:, 1] / D, D, "top", "bottom")):
        m0, m1 = marks_f[2], marks_f[-3]
        k0, k1 = keys_f.min(), keys_f.max()
        s = (m1 - m0) / max(k1 - k0, 1e-6)
        span.append(round(float(s), 3))
        if s <= 1 / GROW_MOST:                               # past what a case grows: the marks are not the keys
            return None
        if s >= GROW_BELOW:
            continue
        new = (k1 - k0) * size / (m1 - m0)                   # the case that gives the keys the marks' share of it
        grow_low = m0 * new - k0 * size
        grow_high = new - size - grow_low
        if grow_low < 0:
            grow_low, grow_high = 0.0, new - size
        if grow_high < 0:
            grow_low, grow_high = new - size, 0.0
        out[low] += grow_low
        out[high] += grow_high
    if out == bezel:
        return None
    return {"bezelMm": {k: round(v, 1) for k, v in out.items()}, "span": span}


def key_entries(full, caps, tops, cam):
    """Per key of an expanded description: its u box and centre, legends, cap colour, and its cap top's quad and
    centre on the photo where the camera draws it."""
    keys = []
    for i, k in enumerate(full["keys"]):
        legend = k.get("legend") or {}
        entry = {"index": i, "u": [k.get("x", 0), k.get("y", 0), k.get("w", 1), k.get("h", 1)], "centreU": list(turned_centre(k)),
                 "r": k.get("r", 0), "main": legend.get("main") or "", "shift": legend.get("shift") or "", "cap": caps.get(i),
                 "layoutMain": legend.get("main") or "", "layoutShift": legend.get("shift") or "",
                 "state": k.get("state", "complete"), "kind": k.get("kind", "key")}
        if i in tops:
            quad, depth = cam.project(tops[i])
            centre, _ = cam.project(tops[i].mean(0)[None])
            if (depth > 0).all() and np.isfinite(quad).all():       # corners that make no camera put keys behind it: no place
                entry.update(quad=quad.round(2).tolist(), centre=centre[0].round(2).tolist())
        keys.append(entry)
    return keys


def free_pass(photo, readers, builder, description, keys, case, cam, tops, corners_px, seen=None, trusted=True, halved=False):
    """The free key array (free_keys.py) on the photo: found by the step-1 run's key head, written as keyboard/1,
    built, and drawn back through a camera from the same corners on the free board's own case. Returns its
    description, how it was made, its keys (as run()'s), case, camera and silhouette; or {"failed": why}.
    The keys are laid through step 1's frame when it holds, else through the best of the candidate frames
    (frames.py: step 1's corners, the peak-decoded ones, the mask's quad, a frame from the keys); seen: what step 1's
    pixel head saw (frames.read), None when read elsewhere; trusted: False when the chain's corners failed the mask
    check and nothing replaced them, so the layout's fit through them is not kept (how["library"]), unless halved: pass 2
    laid a split layout half by half on its own marks (HALF_TRUST) and the key head found under HEAD_SAW of its keys."""
    import free_keys
    import frames
    found = free_keys.find(readers, photo)
    if not found:
        return {"failed": "the key head found no keys"}
    head_found = len(found)
    corners_hold = seen is None or frames.quad_check(corners_px, photo.size, seen)["holds"]
    if corners_hold:
        found = frames.on_case(found, corners_px)          # not another keyboard's keys beside this one
    p = np.concatenate(list(tops.values()))
    fh, bh = case[2], case[3]
    lift = float(np.median(p[:, 2] - (fh + (bh - fh) * p[:, 1] / case[1])))   # the cap tops above the case top

    def frame(name, corners, size_mm, plane=None):
        c = (float(size_mm[0]), float(size_mm[1]), fh, bh)
        cam_, _ = camera_from_corners(corners, c, photo.size)
        pl = plane or (0.0, (bh - fh) / c[1], fh + lift)
        f = {"name": name, "corners": np.asarray(corners, float), "case": c, "cam": cam_, "plane": pl,
             **frames.laid(found, cam_, pl)}
        if seen is not None and name not in ("keys", "layout"):
            f["guard"] = frames.quad_check(corners, photo.size, seen)
        return f

    step = frame("step 1", corners_px, case[:2], free_keys.cap_plane(tops))
    tried = [step]
    chosen = step
    turned = FRAME_TURN and abs(step.get("turn", 0)) >= FRAME_TURN_DEG
    if not frames.holds(step) or turned:
        if seen is not None:
            tried.append(frame("peak", np.asarray(seen["cornersPeak"]) * photo.size, case[:2]))
            mq = frames.mask_quad(corners_px, photo.size, seen)
            if mq is not None:
                tried.append(frame("mask", mq, case[:2]))
        kc, size = free_keys.corners_from_keys(found)
        tried.append(frame("keys", kc, size))
        chosen = frames.best(tried, by_turn=turned)
        off = lambda p: abs(p - 1) > LAYOUT_PITCH                                    # noqa: E731
        laid_u = np.asarray(chosen["pitch"], float) / PITCH_MM          # the chosen frame's pitch, in keys
        if (LAYOUT_FRAME and chosen["name"] == "keys" and not halved and not split_said(description)
                and (off(laid_u[0]) or off(laid_u[1]) or off(laid_u[0] / laid_u[1]))):
            made_frame = layout_frame(found, [k for k in keys if k["state"] != "empty"], chosen["corners"], chosen["case"])
            if made_frame is not None:
                lf = frame("layout", *made_frame)
                lf["made"] = [np.round(made_frame[0], 1).tolist(), [round(v, 1) for v in made_frame[1]]]
                tried.append(lf)
                if lf["share"] >= chosen["share"]:
                    chosen = lf
    free_keys.lay(found, chosen["cam"], chosen["plane"])      # the keys as the chosen frame lays them
    if chosen is not step:
        corners_px, case, cam, plane = chosen["corners"], chosen["case"], chosen["cam"], chosen["plane"]
        if chosen["name"] != "step 1":                        # step 1's placings are where step 1's corners put them
            keys = [{k: v for k, v in key.items() if k not in ("centre", "quad", "fitCentre", "fitQuad", "onMark")} for key in keys]
    else:
        plane = step["plane"]
    read_legend = (lambda quads: read_quads(photo, readers, corners_px, case, quads)) if readers.keys is not None else None
    made = free_keys.free_description(description, keys, readers, found, case, cam, plane, photo, read_legend,
                                      refit=lambda centres, placed: refit(centres, placed, corners_px, case, split_said(description)))
    if made is None:
        return {"failed": "no keys on the board"}
    kb, how = made
    reads = how.pop("reads", None)                           # kept off the result's how (one entry per key)
    if reads is not None and len(reads) == len(kb["keys"]):  # the free keys' media row, as the layout's (media_row)
        icons = media_row.with_icons(kb, {i: r["read"].get("styleP") for i, r in enumerate(reads) if r.get("read")}, readers.label)
        if icons:
            how["mediaRow"] = len(icons)
    if reads is not None and len(reads) == len(kb["keys"]):  # the free keys' accent caps, as the layout's (with_accents)
        kb, got = with_accents(kb, {i: r["read"]["cap"] for i, r in enumerate(reads) if (r.get("read") or {}).get("cap")}, readers.label)
        how["accents"] = len(got)
    how["frame"] = chosen["name"]
    how["frames"] = [{k: f[k] for k in ("name", "share", "pitch", "spread", "turn", "guard", "made") if k in f} for f in tried]
    head_failed = how["foundShare"] and how["layoutShare"] / how["foundShare"] < free_keys.HEAD_SAW
    if not trusted and how["library"] and not (halved and head_failed):   # the layout's fit went through corners the mask
        how["library"], how["libraryWhy"] = False, "the corners failed the mask check"   # rejects (unless laid half by half
    elif not trusted and how["library"]:                                   # where the key head failed: each half found its
        how["libraryWhy"] = "fitted half by half where the key head failed"  # own marks)
    how["offCase"] = head_found - len(found)
    how["caseMm"] = [round(case[0], 1), round(case[1], 1)]
    errors = sorted(e.message for e in read_photo.SCHEMA.iter_errors(kb))
    if errors:
        print("free keys: not keyboard/1:", errors[:3], flush=True)
        return {"failed": "the free description is not keyboard/1", "how": how}
    full, _ = builder.expand(kb)
    built = builder.build(full, keep=SEEN_PARTS, parts=True, mesh=True)
    c = built.parts["case"]
    case2 = (c["widthMm"], c["depthMm"], built.ref["case"]["frontHeightMm"], built.ref["case"]["backHeightMm"])
    sx, sy = how["shiftMm"]                                  # step 1's camera, the free board moved back by the case's growth
    cam2 = Camera(cam.f, cam.rotvec, cam.t - cam.R @ np.array([sx, sy, 0.0]), cam.k1, photo.size)
    caps = {k["index"]: k["cap"] for k in built.parts["keys"]}
    entries = key_entries(full, caps, cap_tops(built), cam2)
    if reads is not None and len(reads) == len(entries):     # the reader's words and the layout's legend per key (keyRows)
        for e, r in zip(entries, reads):
            e.update(layoutMain=r["layoutMain"], layoutShift=r["layoutShift"])
            if r["read"]:
                e["read"] = {**{w: list(r["read"][w]) for w in ("main", "shift") if r["read"].get(w)},
                             **({"styleP": r["read"]["styleP"]} if r["read"].get("styleP") is not None else {}),
                             **({"cap": r["read"]["cap"]} if r["read"].get("cap") else {})}
    return {"description": full, "how": how, "keys": entries, "case": case2,
            "camera": cam2, "silhouette": silhouette(built, cam2), "built": built}


def homography(src, dst):
    """The plane-to-plane homography taking src points to dst (direct linear transform, least squares)."""
    rows = []
    for (x, y), (u, v) in zip(src, dst):
        rows += [[-x, -y, -1, 0, 0, 0, u * x, u * y, u], [0, 0, 0, -x, -y, -1, v * x, v * y, v]]
    h = np.linalg.svd(np.asarray(rows, float))[2][-1].reshape(3, 3)
    return h / h[2, 2]


def through(h, points):
    p = np.c_[np.asarray(points, float), np.ones(len(points))] @ h.T
    return p[:, :2] / p[:, 2:]


def layout_frame(found, placed, corners_px, case):
    """A perspective frame from the layout laid on the found keys (refit): the homography from the layout's key
    centres (mm, 19.05 a key) to the found keys they land on (photo px), the case the layout's extent plus BORDER_U.
    The keys' own frame is affine, so on a photo seen at a slant it squashes the rows (ducky: 12 mm a row).
    -> (corners photo px, (W, D) mm) or None."""
    import free_keys
    if len(found) < 8 or not placed:
        return None
    fc = np.array([f["photoCentre"] for f in found], float)
    got = refit(fc, placed, corners_px, case)
    if not got:
        return None
    at = np.array([c for c, _ in got], float)
    u = np.array([k["centreU"] for k in placed], float) * PITCH_MM
    pitch = float(np.median(np.sort(np.linalg.norm(fc[:, None] - fc[None], axis=-1), 1)[:, 1]))
    d = np.linalg.norm(at[:, None] - fc[None], axis=-1)
    j, on = d.argmin(1), d.min(1) < MATCH * pitch
    if on.sum() < max(8, len(found) // 2):
        return None
    src, dst = u[on], fc[j[on]]
    keep = np.ones(len(src), bool)
    for _ in range(3):
        h = homography(src[keep], dst[keep])
        keep = np.linalg.norm(through(h, src) - dst, axis=1) < 0.35 * pitch
        if keep.sum() < 8:
            return None
    h = homography(src[keep], dst[keep])
    half = np.array([k["u"][2:4] for k in placed], float) * PITCH_MM / 2
    lo = (u - half).min(0) - free_keys.BORDER_U * PITCH_MM
    hi = (u + half).max(0) + free_keys.BORDER_U * PITCH_MM
    corners = through(h, [[lo[0], lo[1]], [hi[0], lo[1]], [hi[0], hi[1]], [lo[0], hi[1]]])
    if not free_keys.convex(corners):
        return None
    return corners, (float(hi[0] - lo[0]), float(hi[1] - lo[1]))


def refit(centres, placed, corners_px, case, split=False):
    """The layout's keys (run()'s entries) laid on the found keys' centres (photo px) as pass 2 lays them on the
    aligner's marks (aligner.fit, snap, on the board straightened through step 1's corners): per key its centre and
    cap-top quad in photo px, or None when the fit fails."""
    if len(centres) < 4 or not placed:
        return None
    _, rect, px_per_mm, hu = board_frame(corners_px, case[:2])
    marks = straighten.apply(hu, np.asarray(centres, float))
    u = [k["centreU"] for k in placed]
    g, _ = fit(marks, u, px_per_mm)
    halves = fit_halves(marks, placed, px_per_mm, split)      # a split layout: half by half, where that agrees better
    if g is None and halves is None:
        return None
    if g is not None:
        offsets = snap(g, u, marks, px_per_mm)
        at = _apply(g, u) + offsets
        boxes = cap_boxes(g, [k["u"] for k in placed], offsets)
    pitch = PITCH_MM * px_per_mm
    if halves is not None and (g is None or agreement(marks, halves[0], pitch)["agreement"] > agreement(marks, at, pitch)["agreement"]):
        at, boxes = halves
    back = np.linalg.inv(hu)
    return [(straighten.apply(back, [c])[0], straighten.apply(back, [[x0, y0], [x1, y0], [x1, y1], [x0, y1]]))
            for c, (x0, y0, x1, y1) in zip(at, boxes)]


def read_quads(photo, readers, corners_px, case, quads):
    """The key reader on cap tops given as photo quads: per quad {"main": (legend, p), "shift": (legend, p)}, its
    reading and how sure it is of each (free_keys.legend_for decides what is written in), the style spellings'
    probabilities and the cap's colour as read."""
    _, _, _, hu = board_frame(corners_px, case[:2])
    boxes = []
    for q in quads:
        b = straighten.apply(hu, np.asarray(q, float))
        boxes.append((float(b[:, 0].min()), float(b[:, 1].min()), float(b[:, 0].max()), float(b[:, 1].max())))
    crops = cut(photo, np.linalg.inv(hu), list(enumerate(boxes)))
    xs = torch.from_numpy(np.stack([np.asarray(c, np.float32) for _, c in crops]) / 255).permute(0, 3, 1, 2).to(readers.device)
    with torch.no_grad():
        got = readers.keys(xs)
    return [{**legend_words(got, n), "styleP": style_p(got, n), "cap": hexof(got["cap"][n])} for n in range(len(quads))]


def split_views(seen, corners_px, photo_size):
    """Step 1's case mask in two big parts (SPLIT_VIEWS): each part's own quad (frames.mask_quad, photo px), left part
    first; None when the mask is one piece or its second part is under SPLIT_PART of it."""
    import frames
    from scipy import ndimage
    mask = seen["mask"]
    lab, n = ndimage.label(mask)
    if n < 2:
        return None
    sizes = ndimage.sum(mask, lab, range(1, n + 1))
    big = np.argsort(-sizes)[:2]
    if sizes[big[1]] < SPLIT_PART * mask.sum():
        return None
    quads = [frames.mask_quad(corners_px, photo_size, {**seen, "mask": lab == k + 1}) for k in big]
    if any(q is None for q in quads):
        return None
    return sorted((np.asarray(q, float) for q in quads), key=lambda q: q[:, 0].mean())


def view_fit(photo, readers, views, case, placed, split, hu):
    """The layout laid half by half, each half in its own view (split_views): each half straightened through its own
    quad at its own size (its keys' span and the case's bezel, the case's depth), the aligner's marks read there, the
    half fitted to them at that view's scale and turn (fit_turned) and snapped, then its keys and cap tops brought
    through the photo into the main view (hu: photo px -> board px). Returns (centres, boxes, marks) in the main view;
    (None, None, marks) when a half finds no fit in its view (corne-split-oled-wood's left view holds 8 marks): the
    marks of both views alone, for the main view's fit by halves; None when the layout is not in two halves."""
    halves = layout_halves(placed, split)
    if halves is None:
        return None
    span = lambda ks: (min(placed[i]["centreU"][0] - placed[i]["u"][2] / 2 for i in ks),   # noqa: E731
                       max(placed[i]["centreU"][0] + placed[i]["u"][2] / 2 for i in ks))
    halves = sorted(halves, key=lambda ks: span(ks)[0])
    lo, hi = span(range(len(placed)))
    bezel = max(0.0, (case[0] - (hi - lo) * PITCH_MM) / 2)
    centres, boxes, seen, fitted = np.zeros((len(placed), 2)), [None] * len(placed), [], True
    for quad, ks in zip(views, halves):
        a, b = span(ks)
        canvas, _, ppm, hv = board_view(photo, quad, ((b - a) * PITCH_MM + 2 * bezel, case[1]))
        x = torch.from_numpy(np.asarray(canvas, np.float32) / 255).permute(2, 0, 1)[None].to(readers.device)
        with torch.no_grad():
            m, _ = peaks(torch.sigmoid(readers.aligner(x))[0, 0].float().cpu())
        m = np.asarray(m, float).reshape(-1, 2)
        u = [placed[i]["centreU"] for i in ks]
        to_main = lambda pts: straighten.apply(hu, straighten.apply(np.linalg.inv(hv), pts))   # noqa: E731
        if len(m):
            seen.append(to_main(m))
        g = fit_turned(m, u, ppm) if len(m) >= 6 else None
        if g is None:
            fitted = False
            continue
        at = _apply(g, u) + snap(g, u, m, ppm)
        for n, (i, c) in enumerate(zip(ks, u)):
            w, d = placed[i]["u"][2] - GAP_U, placed[i]["u"][3] - GAP_U
            q = _apply(g, [[c[0] - w / 2, c[1] - d / 2], [c[0] + w / 2, c[1] - d / 2], [c[0] + w / 2, c[1] + d / 2], [c[0] - w / 2, c[1] + d / 2]])
            q = to_main(q - _apply(g, [c])[0] + at[n])
            centres[i] = to_main([at[n]])[0]
            boxes[i] = (*q.min(0), *q.max(0))
    marks = np.concatenate(seen) if seen else np.zeros((0, 2))
    return (centres, boxes, marks) if fitted else (None, None, marks)


def second_pass(photo, readers, corners_px, case, keys, split=False, views=None):
    """Pass 2 on the chain's keys: the aligner's marks on the board straightened through step 1's corners,
    the layout fitted to them and each key snapped to its mark; then each key cut where the fit puts it
    and read. Fills each key's "fitQuad", "fitCentre", "onMark" and "read" in place; returns the marks'
    agreement and the fit's share."""
    canvas, rect, px_per_mm, hu = board_view(photo, corners_px, case[:2])
    x = torch.from_numpy(np.asarray(canvas, np.float32) / 255).permute(2, 0, 1)[None].to(readers.device)
    with torch.no_grad():
        marks, _ = peaks(torch.sigmoid(readers.aligner(x))[0, 0].float().cpu())
    pitch = PITCH_MM * px_per_mm
    placed = [k for k in keys if k["state"] != "empty"]
    u = [k["centreU"] for k in placed]
    viewed = view_fit(photo, readers, views, case, placed, split, hu) if views else None
    if viewed is not None and (viewed[0] is not None or len(viewed[2]) >= 12):   # the halves' own views see what the
        marks = viewed[2]                                    # one view cut off
    else:
        viewed = None
    g, share = fit(marks, u, px_per_mm)
    back = np.linalg.inv(hu)
    halves = viewed[:2] if viewed is not None and viewed[0] is not None else fit_halves(marks, placed, px_per_mm, split)   # a split layout: half by half
    if g is None and halves is None:
        return {"secondPass": {"fit": False, "share": 0.0, **agreement(marks, [], pitch)}, "marksPx": straighten.apply(back, marks).round(1).tolist() if len(marks) else []}
    split = None
    if g is not None:
        offsets = snap(g, u, marks, px_per_mm)
        centres = _apply(g, u) + offsets
        boxes = cap_boxes(g, [k["u"] for k in placed], offsets)
    if halves is not None:
        one = agreement(marks, centres, pitch)["agreement"] if g is not None else 0.0
        two = agreement(marks, halves[0], pitch)["agreement"]
        split = {"one": one, "halves": two, "kept": two > one}
        if two > one:
            centres, boxes = halves
            share = float((np.linalg.norm(centres[:, None] - np.asarray(marks)[None], axis=-1).min(1) < MATCH * pitch).mean())
    row = top_row(g, placed, marks, pitch) if g is not None and not (split and split["kept"]) else None
    near = np.linalg.norm(centres[:, None] - np.asarray(marks)[None], axis=-1).min(1) < MATCH * pitch if len(marks) else np.zeros(len(placed), bool)
    for k, (x0, y0, x1, y1), c, on in zip(placed, boxes, centres, near):
        k["fitQuad"] = straighten.apply(back, [[x0, y0], [x1, y0], [x1, y1], [x0, y1]]).round(2).tolist()
        k["fitCentre"] = straighten.apply(back, [c])[0].round(2).tolist()
        k["onMark"] = bool(on)
    if readers.keys is not None:
        crops = cut(photo, back, list(enumerate(boxes)))
        xs = torch.from_numpy(np.stack([np.asarray(c, np.float32) for _, c in crops]) / 255).permute(0, 3, 1, 2).to(readers.device)
        with torch.no_grad():
            got = readers.keys(xs)
        state = torch.softmax(got["classes"]["state"], -1)
        for n, k in enumerate(placed):
            k["read"] = {**{which: [v, round(p, 3)] for which, (v, p) in legend_words(got, n).items()}, "styleP": style_p(got, n),
                         "state": [KEY_VOCAB["state"][int(state[n].argmax())], round(float(state[n].max()), 3)],
                         "cap": hexof(got["cap"][n]), "legendColour": hexof(got["legendColour"][n])}
        out_crops = crops
    else:
        out_crops = None
    return {"secondPass": {"fit": True, "share": round(share, 4), **agreement(marks, centres, pitch), **({"halves": split} if split else {}),
                           **({"views": "fitted" if viewed[0] is not None else "marks"} if viewed is not None else {})},
            "marksPx": straighten.apply(back, marks).round(1).tolist(), "crops": out_crops, **({"topRow": row} if row else {})}


def top_row(g, placed, marks, pitch):
    """Where the aligner's marks put the layout's top row, when it is full height (h 1) and a full-height row lies
    right against it (y + 1): per key, its nearest mark's offset from where the fit g puts it, along the board's
    down direction in u; the top row's median less the next row's ("shift", u), the share of the top row's keys
    with a mark ("found") and the row's y. None for a layout without such a row (a gap under the function row) or
    without a function row (shallower than HALF_ROW_DEPTH)."""
    ys = sorted({round(k["u"][1], 3) for k in placed})
    if len(ys) < 3 or not len(marks):
        return None
    y0 = ys[0]
    if max(k["u"][1] + k["u"][3] for k in placed) - y0 < HALF_ROW_DEPTH:
        return None
    flat = [k for k in placed if not k.get("r")]
    top = [k for k in flat if round(k["u"][1], 3) == y0]
    below = [k for k in flat if abs(k["u"][1] - (y0 + 1)) < 1e-3 and k["u"][3] == 1]
    if len(top) < HALF_ROW_KEYS or len(below) < HALF_ROW_KEYS or any(k["u"][3] != 1 for k in top):
        return None
    marks = np.asarray(marks, float)

    def offsets(keys):
        c = np.asarray([k["centreU"] for k in keys], float)
        q = _apply(g, c)
        down = _apply(g, c + [0, 0.5]) - _apply(g, c - [0, 0.5])            # one u down the board, in board px
        j, d = _nearest(q, marks)
        ok = d < HALF_ROW_REACH * pitch
        dy = ((marks[j] - q) * down).sum(1) / (down * down).sum(1)
        return dy[ok], float(ok.mean())

    dt, found = offsets(top)
    db, _ = offsets(below)
    if not len(dt) or not len(db):
        return None
    return {"y": y0, "keys": len(top), "found": round(found, 3), "shift": round(float(np.median(dt) - np.median(db)), 3)}


def half_row_due(half):
    """Whether pass 2's measure of the top row (top_row, as run() records it in halfRow) says to halve it."""
    return bool(HALF_ROWS and half and half["found"] >= HALF_ROW_FOUND and half["shift"] >= HALF_ROW_SHIFT)


def halved_top(full, y0):
    """The expanded description with its top row (at y0) half a key tall and every key below it half a key higher."""
    import copy
    if any(k.get("r") for k in full["keys"]):                # turned keys place y about their own origin: left alone
        return None
    kb = copy.deepcopy(full)
    for k in kb["keys"]:
        y = k.get("y", 0)
        if abs(y - y0) < 1e-3 and k.get("h", 1) == 1:
            k["h"] = 0.5
        elif y >= y0 + 1 - 1e-3:
            k["y"] = round(y - 0.5, 4)
    return kb


def patched(full, keys, label):
    """The description with each key's legend as the key reader read it, where it was sure (SURE) of a legend
    in its vocabulary: "?" (outside it), a person's own print and blank are never written in, since on real
    caps the reader calls printed keys blank too often (eval/end-to-end/README.md). A legend it read the same
    as the layout's is marked seen; the others stay the layout's, assumed."""
    import copy
    kb = copy.deepcopy(full)
    prov = kb.setdefault("provenance", {})
    seen = written = 0
    for k in keys:
        got = k.get("read")
        if not got:
            continue
        legend = dict(kb["keys"][k["index"]].get("legend") or {})
        changed = confirmed = False
        for which in ("main", "shift"):
            value, p = got[which]
            if value and value == (legend.get(which) or ""):
                confirmed = True
            elif (legend_rules.take_main(value, p, legend.get(which) or "") if which == "main"
                  else p >= SURE and value and value not in ("?", "<custom>")):
                legend[which] = value
                changed = True
        if changed:
            kb["keys"][k["index"]]["legend"] = legend
            k["main"], k["shift"] = legend.get("main") or "", legend.get("shift") or ""
            written += 1
        if changed or confirmed:
            prov[f"/keys/{k['index']}/legend"] = {"source": "seen", "by": label,
                                                 "note": "Read off the photo by the key reader (pass 2)." if changed else "The layout's legend, read the same off the photo by the key reader (pass 2)."}
            seen += 1
    prov.setdefault("/keys", {"source": "assumed", "by": label,
                              "note": f"The layout library's keys; {seen} keys' legends seen in the photo by pass 2 ({written} of them written in from its reading)."})
    return kb
