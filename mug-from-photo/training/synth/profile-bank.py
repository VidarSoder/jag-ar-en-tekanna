"""A bank of real cup wall profiles, measured on the 3D meshes in the owner's MugData copy on
the external disk, for the synthetic-photo generator to draw from (later: scene.js can pick a
real profile instead of a made-up family). Only kept items (quality good/usable) with a
permissive licence that is not noncommercial and not share-alike (MIT, CC BY, CC0) are used;
ShapeNetPart and every noncommercial item are skipped.

For each mesh: area-weighted surface points, then the cup's axis (the three coordinate axes and
the PCA axes are tried; the one whose height slices are most circular wins, the catalog's
up-axis for the source is preferred unless another is clearly better), each height slice
fitted with a circle to its outermost point per angle (a robust fit that drops the handle's
angles). Oriented base at 0, open rim at 1, heights normalised to 1. The outer radius is
measured at 16 evenly spaced heights, base (0) to rim (1), as a fraction of the height: the same
numbers as mug/1's body.profile. Implausible meshes are rejected with the reason (not round, a
bowl or plate, closed at the top, a saucer under it, jagged, radius out of mug/1's range).

Writes profile-bank.json next to this file: {about, made, profiles: [...], rejected: [...]},
each profile with its id, source, licence, credit, url, the 16 radii, height / rim diameter,
rim / base radius, handle (the catalog's, and whether one was measured), wall thickness where
measurable, the catalog's type and profile label, and a coarse shape (straight / tapered /
flared / bellied / waisted / curved). Toys4K's README asks that its data not be distributed:
its walls go to training/data/profile-bank-local.json (git-ignored), and the bank keeps their
slots, in order, with the id and credit only; synth/scene.js merges them back.

    /Volumes/SSD/MugData/.venv/bin/python -I mug-from-photo/training/synth/profile-bank.py [--from /Volumes/SSD/MugData] [--sheet out.png]

    .../python -I mug-from-photo/training/synth/profile-bank.py --add <manifest.json> <folder of .glb>

--add measures more cups into the bank as it stands, with no MugData catalog: each manifest
entry (id, name, author, license, source, kind; sketchfab-manifest.json) is its folder's
<id>.glb. Their licences may be noncommercial or share-alike (SeeKopp is free; every source is
credited), and a cup on a saucer has the saucer cut off before it is measured. Their entries
are replaced on a second run.

--sheet also draws a contact sheet (about 40 profiles beside the catalog thumbnails) to check by
eye; --only-sheet --flagged redraws it from the written bank with only the doubtful ones. CPU only, a few hundred MB of memory, no network.
"""

import csv
import gc
import json
import sys
from datetime import date
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
OUT = HERE / "profile-bank.json"
LOCAL = HERE.parent / "data" / "profile-bank-local.json"  # not distributed: Toys4K's walls
NOT_DISTRIBUTED = {"toys4k"}
POINTS = 16  # mug/1 PROFILE_POINTS
SAMPLES = 400_000  # surface points per mesh
ALLOWED = {"mit": "MIT", "mit (bop ycb-v release)": "MIT", "cc-by-4.0": "CC BY 4.0", "by": "CC BY 4.0", "cc0": "CC0", "cc0-1.0": "CC0"}
KEPT = {"good", "usable"}
UP_AXIS = {"toys4k": 2, "gso": 2, "objaverse": 1}  # the catalog's analyzer's up-axis per source (index into xyz)
RADIUS_RANGE = (0.05, 1.2)  # mug/1 RANGES.radius
BINS = 48  # angle bins for the outermost point per angle
HALF = 0.0125  # a slice is 2 * HALF of the height thick (one-sided at the ends)
# Items the contact sheet showed are not a single plain cup although the numbers look fine.
BY_EYE = {
    "objaverse_32e77e4dbaa64916a91e1338221fa6cb": "a teapot (spout and lid), not a cup",
    "objaverse_24116290afbc429b921a61856974da81": "garbled geometry, no clear cup wall",
    "toys4k_cup_033": "a lid on the cup (the rim is the lid's)",
    "toys4k_mug_059": "a lid on the cup (the rim is the lid's)",
    "toys4k_cup_009": "a lid on the cup (the rim is the lid's)",
    "toys4k_cup_040": "a lid on the cup (the rim is the lid's)",
    "objaverse_848e8db6ec734f06ac3920b58905b176": "a lid on the cup (the rim is the lid's)",
    "objaverse_2e6d9e77be114535b01d7ef028c2f49c": "a jug with a neck, not a cup",
}


def sample_surface(mesh, n, rng):
    """Area-weighted random points on the faces."""
    tri = mesh.triangles
    area = mesh.area_faces
    if area.sum() <= 0:
        return None
    cum = np.cumsum(area)
    idx = np.searchsorted(cum, rng.random(n) * cum[-1])
    idx = np.minimum(idx, len(tri) - 1)
    a, b, c = tri[idx, 0], tri[idx, 1], tri[idx, 2]
    u, v = rng.random(n), rng.random(n)
    flip = u + v > 1
    u[flip], v[flip] = 1 - u[flip], 1 - v[flip]
    return a + (b - a) * u[:, None] + (c - a) * v[:, None]


def load_points(path, rng):
    import trimesh

    scene = trimesh.load(str(path), force="scene", skip_materials=True)
    mesh = scene.to_geometry() if hasattr(scene, "to_geometry") else scene.dump(concatenate=True)
    if mesh is None or len(getattr(mesh, "faces", [])) == 0:
        return None
    pts = sample_surface(mesh, SAMPLES, rng)
    del scene, mesh
    return pts


def fit_circle(p, keep=0.7, rounds=3):
    """Kasa circle fit that keeps the best-fitting share of the points, so a handle drops out."""
    sel = np.ones(len(p), bool)
    c, r = p.mean(0), 0.0
    for _ in range(rounds):
        q = p[sel]
        if len(q) < 5:
            break
        A = np.c_[2 * q, np.ones(len(q))]
        sol = np.linalg.lstsq(A, (q ** 2).sum(1), rcond=None)[0]
        c = sol[:2]
        r = float(np.sqrt(max(sol[2] + c @ c, 0)))
        res = np.abs(np.linalg.norm(p - c, axis=1) - r)
        sel = res <= np.quantile(res, keep)
    return c, r, np.linalg.norm(p - c, axis=1) - r


def outermost(xy, c):
    """The point farthest from c in each angle bin: the outer wall, handle included where it is."""
    d = xy - c
    r = np.hypot(d[:, 0], d[:, 1])
    b = ((np.arctan2(d[:, 1], d[:, 0]) + np.pi) / (2 * np.pi) * BINS).astype(int) % BINS
    order = np.lexsort((r, b))
    last = np.r_[b[order][1:] != b[order][:-1], True]
    keep = order[last]
    return xy[keep], r[keep], b[keep]


def slice_circle(P, lo, hi):
    """Outer circle (centre, radius, relative misfit, share of angles filled) of the points with lo <= z < hi."""
    s = P[(P[:, 2] >= lo) & (P[:, 2] < hi)][:, :2]
    if len(s) < 60:
        return None
    c = (np.quantile(s, 0.03, axis=0) + np.quantile(s, 0.97, axis=0)) / 2
    for _ in range(3):
        pts, _, _ = outermost(s, c)
        if len(pts) < 8:
            return None
        c, r, res = fit_circle(pts)
    pts, rr, _ = outermost(s, c)
    c, r, res = fit_circle(pts)
    fit = np.abs(res)
    return c, r, float(np.median(fit) / max(r, 1e-9)), len(pts) / BINS


def axis_frame(V, axis_vec):
    """Rotate so that axis_vec is z; return the rotation (rows are the new x, y, z)."""
    z = axis_vec / np.linalg.norm(axis_vec)
    t = np.array([1.0, 0, 0]) if abs(z[0]) < 0.9 else np.array([0, 1.0, 0])
    x = np.cross(t, z)
    x /= np.linalg.norm(x)
    return np.stack([x, np.cross(z, x), z])


def symmetry_score(Q):
    """Median relative misfit of the height slices' outer circles (lower is rounder), and the slices' fill."""
    z0, z1 = Q[:, 2].min(), Q[:, 2].max()
    H = z1 - z0
    if H <= 0:
        return 9.0
    scores, fills = [], []
    for t in np.linspace(0.12, 0.88, 12):
        f = slice_circle(Q, z0 + (t - 0.02) * H, z0 + (t + 0.02) * H)
        if f:
            scores.append(f[2])
            fills.append(f[3])
    if len(scores) < 5:
        return 9.0
    return float(np.median(scores) + 0.5 * (1 - np.median(fills)))


def find_axis(P, source):
    """The cup's axis: the candidate axis whose height slices are most circular."""
    cands = []
    for i in range(3):
        v = np.zeros(3)
        v[i] = 1
        cands.append((f"xyz"[i], v))
    w, vecs = np.linalg.eigh(np.cov((P[::8] - P[::8].mean(0)).T))
    for k in range(3):
        cands.append((f"pca{k}", vecs[:, k]))
    hint = UP_AXIS.get(source)
    sub = P[::4]
    score = lambda v: symmetry_score(sub @ axis_frame(sub, v).T)  # noqa: E731
    scored = {}
    if hint is not None:
        scored[hint] = (score(cands[hint][1]), cands[hint][0], cands[hint][1])
        if scored[hint][0] < 0.02:  # round enough: the catalog's up-axis it is
            return scored[hint][2], scored[hint][0], scored[hint][1]
    for i, (name, v) in enumerate(cands):
        if i not in scored:
            scored[i] = (score(v), name, v)
    best = min(scored.values(), key=lambda s: s[0])
    if hint is not None and scored[hint][0] <= best[0] * 2 + 0.01:  # keep the catalog's up-axis unless another is clearly rounder
        best = scored[hint]
    return best[2], best[0], best[1]


def measure(P, source):
    """Oriented cup, base at z=0 and rim at z=1: (profile, extras) or (None, why)."""
    v, score, how = find_axis(P, source)
    if score > 0.06:
        return None, f"not rotationally symmetric about any axis (roundness misfit {score:.3f})"
    Q = P @ axis_frame(P, v).T
    # centre the axis on the body: the circle centres of the middle slices
    z0, z1 = Q[:, 2].min(), Q[:, 2].max()
    H = z1 - z0
    mid = [slice_circle(Q, z0 + (t - 0.02) * H, z0 + (t + 0.02) * H) for t in np.linspace(0.2, 0.8, 7)]
    mid = [m for m in mid if m]
    if len(mid) < 4:
        return None, "too few filled slices on the body"
    c = np.median([m[0] for m in mid], axis=0)
    Q[:, :2] -= c
    Q[:, 2] -= z0
    R = float(np.median([m[1] for m in mid]))
    # which end is the base: the closed end has surface near the axis (the floor)
    near = np.hypot(Q[:, 0], Q[:, 1]) < 0.35 * R
    zn = Q[near, 2] / H
    n_bot, n_top = int((zn < 0.12).sum()), int((zn > 0.88).sum())
    flipped = n_top > n_bot
    if flipped:
        Q[:, 2] = H - Q[:, 2]
        Q[:, 0] = -Q[:, 0]  # keep the frame right-handed
    notes = []
    top = zn[zn > 0.88] if not flipped else zn[zn < 0.12]
    if flipped:
        top = 1 - top
    # a lid or a solid cylinder: as much surface near the axis at the very top as on the floor
    top_closed = bool(len(top) > 0.5 * max(n_bot, n_top, 1) and len(top) > 50 and np.median(top) > 0.95)
    if min(n_bot, n_top) > 0.5 * max(n_bot, n_top, 1) and max(n_bot, n_top) > 50:
        notes.append("surface near the axis at both ends (liquid or lid)")
    Q = Q / H  # now z in 0..1
    radii, centres = [], []
    for i in range(POINTS):
        t = i / (POINTS - 1)
        lo, hi = max(t - HALF, 0), min(t + HALF, 1.0000001)
        if i == 0:
            hi = 2 * HALF
        if i == POINTS - 1:
            lo = 1 - 2 * HALF
        f = slice_circle(Q, lo, hi)
        if not f or f[3] < 0.5:
            radii.append(None)
            continue
        radii.append(f[1])
        centres.append((t, f[0]))
    if any(r is None for r in radii):
        gaps = [i for i, r in enumerate(radii) if r is None]
        if len(gaps) > 3 or 0 in gaps[:1] and radii[1] is None or POINTS - 1 in gaps and radii[-2] is None:
            return None, f"slices missing at heights {gaps}"
        xs = [i for i, r in enumerate(radii) if r is not None]
        radii = list(np.interp(range(POINTS), xs, [radii[i] for i in xs]))
    profile = np.array(radii)
    # handle: angles where the outermost point at mid heights sticks far out
    sticks = []
    for t in (0.3, 0.45, 0.6, 0.75):
        s = Q[(Q[:, 2] >= t - 0.02) & (Q[:, 2] < t + 0.02)][:, :2]
        if len(s) < 60:
            continue
        pts, rr, _ = outermost(s, np.zeros(2))
        sticks.append(float((rr > 1.3 * np.median(rr)).mean()))
    handle_measured = bool(sticks and max(sticks) > 0.06)
    # wall thickness: the inner wall is the largest radius below the outer wall at mid heights
    walls = []
    for t in (0.4, 0.5, 0.6):
        s = Q[(Q[:, 2] >= t - 0.015) & (Q[:, 2] < t + 0.015)][:, :2]
        if len(s) < 100:
            continue
        d = np.hypot(s[:, 0], s[:, 1])
        b = ((np.arctan2(s[:, 1], s[:, 0]) + np.pi) / (2 * np.pi) * BINS).astype(int) % BINS
        outer = np.interp(t, np.linspace(0, 1, POINTS), profile)
        ws = []
        for k in range(BINS):
            rk = d[b == k]
            if len(rk) < 4 or rk.max() > 1.15 * outer:
                continue  # handle bin or empty
            inner = rk[rk < rk.max() - 0.006]
            if len(inner):
                ws.append(rk.max() - inner.max())
        if len(ws) >= BINS // 3:
            walls.append(float(np.median(ws)))
    wall = float(np.median(walls)) if walls else None
    if wall is not None and not 0.01 <= wall <= 0.15:
        wall = None
    extras = dict(top_closed=top_closed, handle_measured=handle_measured, wall=wall, flipped=flipped, axis=how, roundness=round(score, 4), notes=notes)
    return profile, extras


def shape_of(p):
    """A coarse word for the wall: straight, tapered (narrower at the base), flared (narrower at the rim),
    bellied (fullest in the middle), waisted (narrowest in the middle) or curved."""
    body = p[1:-1]
    base, rim = body[:3].mean(), body[-3:].mean()
    mid = body[5:9].mean()
    ref = body.mean()
    spread = (body.max() - body.min()) / ref
    if spread < 0.07:
        return "straight"
    ends = (base + rim) / 2
    if mid > ends * 1.07:
        return "bellied"
    if mid < ends * 0.93:
        return "waisted"
    if rim > base * 1.07:
        return "tapered"  # wider at the rim, as a mug is
    if base > rim * 1.07:
        return "flared"
    return "curved"


def without_saucer(P, source):
    """The points of a cup standing on a saucer, without the saucer: along the cup's axis, the
    wide flat slices at the foot (much wider than the body) are cut off with a little margin.
    Unchanged when there is no such disc."""
    v, score, how = find_axis(P, source)
    Q = P @ axis_frame(P, v).T
    z0, z1 = Q[:, 2].min(), Q[:, 2].max()
    H = z1 - z0
    mid = [slice_circle(Q, z0 + (t - 0.02) * H, z0 + (t + 0.02) * H) for t in np.linspace(0.45, 0.85, 5)]
    mid = [m for m in mid if m]
    if len(mid) < 3:
        return P
    c = np.median([m[0] for m in mid], axis=0)
    R = float(np.median([m[1] for m in mid]))
    d = np.hypot(Q[:, 0] - c[0], Q[:, 1] - c[1])
    z = (Q[:, 2] - z0) / H
    # the saucer is at the end with the wider slices (a saucer is far wider than any cup's rim)
    edges = np.linspace(0, 1, 41)
    wide = [float(np.percentile(d[(z >= a) & (z < b)], 98)) if ((z >= a) & (z < b)).sum() > 30 else 0.0 for a, b in zip(edges[:-1], edges[1:])]
    low, high = max(wide[:8]), max(wide[-8:])
    if max(low, high) < 1.35 * R:
        return P
    if high > low:  # turn it so the saucer is at the bottom
        z = 1 - z
        wide = wide[::-1]
    cut = max((i for i in range(16) if wide[i] > 1.3 * R), default=None)
    if cut is None:
        return P
    keep = z > edges[cut + 1] + 0.01
    return Q[keep]


def plausibility(p, extras):
    """The reason a measured profile is not a usable cup wall, or None."""
    lo, hi = RADIUS_RANGE
    body = p[1:-1]
    if p.min() < lo * 0.8 and p[-1] < lo:
        return f"radius at the rim is {p[-1]:.3f} of the height (closed or broken)"
    if extras["top_closed"]:
        return "closed at the top (a lid or a solid cylinder)"
    if p[-1] < 0.65 * p[2:].max():
        return "the rim is much narrower than the body (a lid, a neck or a closed top)"
    if p.max() > hi:
        return f"radius {p.max():.2f} of the height is outside {lo}-{hi} (a plate or bowl)"
    if p[-1] < lo:
        return f"radius at the rim is {p[-1]:.3f} of the height"
    h_d = 1 / (2 * p[-1])
    if h_d < 0.3:
        return f"height / rim diameter {h_d:.2f}: a bowl or plate, not a cup"
    if h_d > 2.6:
        return f"height / rim diameter {h_d:.2f}: a tube, not a cup"
    if max(p[0], p[1]) > 1.12 * p[2:].max():
        return "the base is wider than the body (a saucer or a foot plate under the cup)"
    if np.abs(np.diff(p)).max() > 0.5 * p.max():
        return "the profile jumps between neighbouring heights (jagged geometry)"
    if body.min() < lo:
        return f"radius {body.min():.3f} of the height inside the body is below {lo}"
    return None


def build(root):
    rng = np.random.default_rng(0)
    rows = list(csv.DictReader(open(root / "catalog.csv", encoding="utf-8")))
    cands, skipped = [], {}
    for r in rows:
        if not r["local_path"].startswith("3d/"):
            continue
        why = None
        if r["quality"] not in KEPT:
            why = "quality " + r["quality"]
        elif r["noncommercial"] == "TRUE":
            why = "noncommercial"
        elif r["license"].lower() not in ALLOWED:
            why = "licence " + r["license"]
        elif not r["local_path"].endswith((".glb", ".ply")):
            why = "point cloud"
        if why:
            skipped[why] = skipped.get(why, 0) + 1
            continue
        cands.append(r)
    print(f"{len(cands)} meshes to measure; skipped by rule: {skipped}", flush=True)
    profiles, rejected = [], []
    for n, r in enumerate(cands):
        cid = r["id"]
        try:
            P = load_points(root / r["local_path"], rng)
            if P is None:
                rejected.append({"id": cid, "why": "no faces to sample"})
                continue
            prof, extras = measure(P, r["source_dataset"])
            del P
        except Exception as e:  # a broken file is a rejection, not a crash
            rejected.append({"id": cid, "why": f"could not be read: {type(e).__name__}"})
            continue
        finally:
            gc.collect()
        if prof is None:
            rejected.append({"id": cid, "why": extras})
            continue
        why = BY_EYE.get(cid) or plausibility(prof, extras)
        if why:
            rejected.append({"id": cid, "why": why})
            continue
        base = max(prof[0], prof[1])
        profiles.append({
            "id": cid,
            "source": r["source_dataset"],
            "license": ALLOWED[r["license"].lower()],
            "credit": r["author"] + (f" - {r['original_name']}" if r["source_dataset"] == "objaverse" and r["original_name"] else ""),
            "url": r["source_url"],
            "profile": [round(float(x), 4) for x in prof],
            "heightToRim": round(float(1 / (2 * prof[-1])), 3),
            "rimToBase": round(float(prof[-1] / base), 3),
            "handle": r["handle"] or None,
            "handleMeasured": extras["handle_measured"],
            "wall": None if extras["wall"] is None else round(extras["wall"], 4),
            "type": r["type"],
            "profileLabel": r["profile"],
            "shape": shape_of(prof),
            "notes": extras["notes"],
        })
        if n % 25 == 0:
            print(f"{n}/{len(cands)} kept {len(profiles)} rejected {len(rejected)}", flush=True)
    about = ("Outer wall profiles of real cups: radius / height at 16 evenly spaced heights from base (0) to rim (1), "
             "measured on 3D meshes from the owner's MugData copy (kept items under MIT, CC BY or CC0 only; ShapeNetPart, "
             "noncommercial and share-alike items are not used). heightToRim is height / rim diameter, rimToBase the "
             "rim radius over the base radius, handle the catalog's label, handleMeasured whether an angle sticks out at "
             "mid heights. Written by profile-bank.py; credit and url are the sources' attribution. Toys4K's slots hold "
             "only their id here: their measurements stay in training/data/profile-bank-local.json, not distributed "
             "(Toys4K asks that its data not be), merged in by synth/scene.js where present.")
    local = {p["id"]: p for p in profiles if p["source"] in NOT_DISTRIBUTED}
    LOCAL.write_text(json.dumps({"about": "The Toys4K cup walls of profile-bank.json, kept on the machines that train and never committed.", "profiles": local}, indent=1))
    shared = [{"id": p["id"], "source": p["source"], "local": True, "credit": p.get("credit"), "url": p.get("url")} if p["id"] in local else p for p in profiles]
    OUT.write_text(json.dumps({"about": about, "made": date.today().isoformat(), "profiles": shared, "rejected": rejected}, indent=1) + "\n")
    print(f"kept {len(profiles)}, rejected {len(rejected)} -> {OUT}")


def doubtful(p):
    """Profiles worth a second look: a lid or liquid, a wide foot, very tall, a narrow rim."""
    r = p["profile"]
    body = max(r[2:])
    return bool(p["notes"]) or max(r[0], r[1]) > 1.12 * body or p["heightToRim"] > 2.3 or r[-1] < 0.7 * body


def sheet(root, out, count=40, flagged=False):
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from PIL import Image

    bank = json.loads(OUT.read_text())
    local = json.loads(LOCAL.read_text())["profiles"] if LOCAL.exists() else {}
    ps = [local.get(p["id"], p) for p in bank["profiles"] if "profile" in p or p["id"] in local]
    if flagged:
        ps = [p for p in ps if doubtful(p)][:count]
    else:
        ps = ps[:: max(len(ps) // count, 1)][:count]
    cols = 8
    rows_n = (len(ps) + cols - 1) // cols
    fig, axes = plt.subplots(rows_n * 2, cols, figsize=(cols * 2.2, rows_n * 4.6), gridspec_kw={"height_ratios": [1, 1.2] * rows_n})
    for a in axes.ravel():
        a.axis("off")
    z = np.linspace(0, 1, POINTS)
    for i, p in enumerate(ps):
        top, bot = axes[(i // cols) * 2, i % cols], axes[(i // cols) * 2 + 1, i % cols]
        th = root / "thumbs" / f"{p['id']}.png"
        if th.exists():
            top.imshow(Image.open(th))
        top.set_title(p["id"].replace("objaverse_", "obj_")[:16] + f"\n{p['shape']} {p['handle']} H/D {p['heightToRim']}", fontsize=6)
        r = np.array(p["profile"])
        bot.fill_betweenx(z, -r, r, color="#c8d4e6")
        bot.plot(r, z, "k", lw=1)
        bot.plot(-r, z, "k", lw=1)
        bot.plot(r, z, "r.", ms=3)
        bot.set_xlim(-0.8, 0.8)
        bot.set_ylim(-0.02, 1.02)
        bot.set_aspect("equal")
    fig.tight_layout()
    fig.savefig(out, dpi=90)
    print("sheet ->", out)


SKETCHFAB_LICENCES = {"CC Attribution": "CC BY 4.0", "CC Attribution-ShareAlike": "CC BY-SA 4.0",
                      "CC Attribution-NonCommercial": "CC BY-NC 4.0", "CC Attribution-NonCommercial-ShareAlike": "CC BY-NC-SA 4.0",
                      "CC0 Public Domain": "CC0"}


def add(manifest, folder):
    """More cups into the bank as it stands (see --add above)."""
    rng = np.random.default_rng(0)
    entries = json.loads(Path(manifest).read_text())
    bank = json.loads(OUT.read_text())
    ids = {f"sketchfab_{e['id']}" for e in entries}
    profiles = [p for p in bank["profiles"] if p["id"] not in ids]
    rejected = [r for r in bank["rejected"] if r["id"] not in ids]
    kept = 0
    for e in entries:
        cid = f"sketchfab_{e['id']}"
        path = Path(folder) / f"{e['id']}.glb"
        if not path.exists():
            rejected.append({"id": cid, "why": "no mesh here (not downloaded)"})
            continue
        try:
            P = load_points(path, rng)
            if P is not None and "saucer" in e.get("kind", ""):
                P = without_saucer(P, "sketchfab")
            prof, extras = measure(P, "sketchfab") if P is not None else (None, "no faces to sample")
        except Exception as ex:
            rejected.append({"id": cid, "why": f"could not be read: {type(ex).__name__}"})
            continue
        finally:
            gc.collect()
        why = extras if prof is None else plausibility(prof, extras)
        if why:
            rejected.append({"id": cid, "why": why})
            continue
        base = max(prof[0], prof[1])
        profiles.append({
            "id": cid, "source": "sketchfab", "license": SKETCHFAB_LICENCES[e["license"]],
            "credit": f"{e['author']} - {e['name']}", "url": e["source"],
            "profile": [round(float(x), 4) for x in prof],
            "heightToRim": round(float(1 / (2 * prof[-1])), 3), "rimToBase": round(float(prof[-1] / base), 3),
            "handle": "none" if e.get("kind", "").startswith(("handleless", "yunomi", "tumbler")) else None,
            "handleMeasured": extras["handle_measured"],
            "wall": None if extras["wall"] is None else round(extras["wall"], 4),
            "type": e.get("kind"), "profileLabel": None, "shape": shape_of(prof), "notes": extras["notes"],
        })
        kept += 1
        print(f"{cid}: {shape_of(prof)}, height/rim {1 / (2 * prof[-1]):.2f}", flush=True)
    bank["profiles"], bank["rejected"], bank["made"] = profiles, rejected, date.today().isoformat()
    OUT.write_text(json.dumps(bank, indent=1) + "\n")
    print(f"added {kept} of {len(entries)}; the bank has {len(profiles)} -> {OUT}")


def main():
    if "--add" in sys.argv:
        i = sys.argv.index("--add")
        return add(sys.argv[i + 1], sys.argv[i + 2])
    root = Path(sys.argv[sys.argv.index("--from") + 1]) if "--from" in sys.argv else Path("/Volumes/SSD/MugData")
    if "--sheet" in sys.argv and "--only-sheet" in sys.argv:
        return sheet(root, sys.argv[sys.argv.index("--sheet") + 1], flagged="--flagged" in sys.argv)
    build(root)
    if "--sheet" in sys.argv:
        sheet(root, sys.argv[sys.argv.index("--sheet") + 1])


if __name__ == "__main__":
    main()
