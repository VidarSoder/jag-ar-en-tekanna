"""Synthetic keyboards for the reader: seeded keyboard/1 descriptions, each built by the one builder
(the page's, through building/builder.py) into a static GLB for render.html, with the labels the
reader learns.

A seed draws a key array (a standard layout in one of the legend languages, or a product layout),
a colourway (dark, light, retro, two-tone, coloured, with accent keys), a case (colour, finish,
height, border, keys framed or floating), a cap profile and a mechanism, and sometimes what a used
board shows: worn legends, stains and stickers, caps pulled or swapped. The description validates
as keyboard/1; its labels are indices into reader/vocab.py.

Writes training/data/synth/glb/<seed>.glb (the case, switches and caps; the inner layers, the ink
outlines and the build animation are left out, as a photo shows none of them) and
training/data/synth/boards/<seed>.json (the description, the labels, and the case top's four
corners in the GLB's metres, for the renderer to project).

    mug-from-photo/training/.venv/bin/python keyboard-from-photo/training/synth/describe.py --count 2000 [--start 0] [--jobs 8] [--catalog-share 0.3]

--catalog-share draws that share of the unnamed boards on the owner's catalogue's QMK layouts
(catalog_layouts.py); without it every seed is drawn as before. A board on one says so in its layout.ref
("qmk:keyboards/..."); to draw such a seed again, give the same share.
"""

import argparse
import colorsys
import copy
import json
import os
import random
import sys
from multiprocessing import Pool
from pathlib import Path

import numpy as np
from jsonschema import Draft202012Validator, FormatChecker

HERE = Path(__file__).resolve().parent
PART = HERE.parents[1]
sys.path.insert(0, str(PART / "building"))
sys.path.insert(0, str(HERE.parent / "reader"))
import catalog_layouts  # noqa: E402
from builder import Builder  # noqa: E402
from legend_layouts import legend_layouts  # noqa: E402
from vocab import COLOURS, LOOKS, MECHANISM, VOCAB, model_name, size_of, standard_of  # noqa: E402

OUT = HERE.parent / "data" / "synth"
PRODUCTS = json.loads((PART / "description" / "layouts" / "products.json").read_text())["layouts"]
BUILDER = None                                               # this process's builder (one Node process each)


def builder():
    global BUILDER
    if BUILDER is None:
        BUILDER = Builder()
    return BUILDER


def to_gl(v):
    """mm, z up -> the GLB's metres, y up, -z toward the back."""
    v = np.asarray(v, float)
    return v[..., [0, 2, 1]] * [1, 1, -1] / 1000.0
SCHEMA = Draft202012Validator(json.loads((PART / "description" / "keyboard-1.schema.json").read_text()), format_checker=FormatChecker())
# The product layouts that are two halves (each its own case); every other board is one piece.
SPLIT = {"catalog:dactyl-manuform-4x5", "catalog:dygma-defy", "catalog:glove80", "catalog:keyboardio-model-100",
         "catalog:kinesis-advantage-360", "catalog:kinesis-freestyle2", "catalog:kyria", "catalog:lily58", "catalog:lotus58",
         "catalog:sofle", "catalog:zsa-moonlander", "catalog:zsa-voyager", "kle:preset/ErgoDox", "qmk:split_3x5_2"} | catalog_layouts.SPLIT
MARKS = ["stain", "dirt", "scratch", "shine", "sticker", "discoloration"]
# How often each kind of board is drawn: the standard layouts are what people own.
LANGUAGE_WEIGHT = {"en-US": 4, "en-GB": 1, "sv-SE": 3, "nb-NO": 1, "da-DK": 1, "de-DE": 2}
PROFILE_WEIGHT = {"oem": 5, "cherry": 4, "sa": 1, "dsa": 1, "xda": 1, "kat": 1, "mt3": 1, "low-profile": 2, "chiclet": 2}


def hexof(rgb):
    return "#" + "".join(f"{max(0, min(255, round(c * 255))):02x}" for c in rgb)


def hsl(rand, h, s, l):
    r, g, b = colorsys.hls_to_rgb(h % 1, l, s)
    return hexof((r, g, b))


def grey(rand, lo, hi, tint=0.02):
    v = rand.uniform(lo, hi)
    t = rand.uniform(-tint, tint)
    return hexof((v + t, v, v - t))


def colourway(rand):
    """Alpha cap and legend, modifier cap and legend, an accent cap, and the case colour."""
    kind = rand.choices(["dark", "light", "retro", "two-tone", "coloured", "pastel"], [5, 3, 1, 2, 2, 1])[0]
    if kind == "dark":
        alpha, legend = grey(rand, 0.08, 0.25), grey(rand, 0.8, 0.96)
        mod = alpha if rand.random() < 0.6 else grey(rand, 0.18, 0.4)
    elif kind == "light":
        alpha, legend = grey(rand, 0.78, 0.96), grey(rand, 0.05, 0.3)
        mod = alpha if rand.random() < 0.5 else grey(rand, 0.55, 0.75)
    elif kind == "retro":                                   # beige and grey, dark legends
        alpha, legend = hsl(rand, rand.uniform(0.09, 0.13), rand.uniform(0.15, 0.35), rand.uniform(0.72, 0.85)), grey(rand, 0.1, 0.3)
        mod = hsl(rand, rand.uniform(0.08, 0.12), rand.uniform(0.05, 0.15), rand.uniform(0.45, 0.6))
    elif kind == "two-tone":
        alpha, legend = grey(rand, 0.75, 0.95), grey(rand, 0.05, 0.25)
        mod = hsl(rand, rand.random(), rand.uniform(0.2, 0.7), rand.uniform(0.2, 0.45))
    elif kind == "coloured":
        h = rand.random()
        alpha = hsl(rand, h, rand.uniform(0.4, 0.8), rand.uniform(0.25, 0.6))
        legend = grey(rand, 0.85, 0.97) if rand.random() < 0.6 else grey(rand, 0.05, 0.2)
        mod = hsl(rand, h + rand.uniform(-0.08, 0.08), rand.uniform(0.3, 0.8), rand.uniform(0.15, 0.45))
    else:
        h = rand.random()
        alpha, legend = hsl(rand, h, rand.uniform(0.3, 0.6), rand.uniform(0.75, 0.88)), hsl(rand, h + 0.5, 0.4, rand.uniform(0.2, 0.4))
        mod = hsl(rand, h + rand.uniform(0.1, 0.4), rand.uniform(0.3, 0.6), rand.uniform(0.65, 0.8))
    accent = hsl(rand, rand.choice([0.0, 0.02, 0.08, 0.13, 0.55, 0.6, 0.75, rand.random()]), rand.uniform(0.55, 0.9), rand.uniform(0.35, 0.55))
    case = rand.choices([grey(rand, 0.05, 0.2), grey(rand, 0.55, 0.8), grey(rand, 0.85, 0.96), alpha, mod,
                         hsl(rand, rand.random(), rand.uniform(0.2, 0.6), rand.uniform(0.2, 0.7))], [5, 3, 2, 1, 1, 1])[0]
    return {"alphaCap": alpha, "alphaLegend": legend, "modifierCap": mod, "modifierLegend": legend, "accentCap": accent, "case": case}


# The study's named boards as they come from the factory (catalog/looks.json): a share of the
# synthetic boards is one of them, so the reader learns them by name. Each board a row has, with
# its row's name, when its layout is one the builder has.
NAMED = [(model_name(m["studyRow"]), b) for m in LOOKS for b in m["boards"]
         if b["layout"].get("ref") in VOCAB["ref"] and b.get("colourways")]
NAMED_SHARE = 0.35
# A look's cap profile -> the name the reader says for it (the builder draws the profile itself).
GENERIC = {"100": "fullsize", "tkl": "tkl", "75": "75", "65": "65", "60": "60"}   # a size -> its generic layout's name


def named_labels(ref):
    """The layout, standard and size a reading names, as the gold answers name them: a board on a product
    layout whose size has a generic layout is that generic layout (the board itself is the model label),
    else its product layout; its standard and size are the product's form (vocab.json refForm: ANSI or
    ISO as the product is sold, at any size). Until 2026-11-01 every product was standard "none" and
    nearly every one size "other", so a reader trained on them read many ordinary boards that way."""
    std, size = standard_of(ref), size_of(ref)
    generic = f"qmk:{GENERIC[size]}_{std}" if ref.startswith("catalog:") and size in GENERIC and std != "none" else None
    return (generic if generic in VOCAB["ref"] else ref), std, size


PROFILE_SAID = {"ksa": "sa", "asa": "sa", "osa": "oem", "dcs": "cherry", "topre": "oem", "ibm-cylindrical": "oem"}
# A look's build -> how it is drawn and described (choc boards: drawn, but not one of the reader's builds).
BUILDS = {"choc-v1-plate-pcb": ("kailh-choc-v1", None)}


def jitter(rand, hex_colour, by=0.035):
    return hexof([min(1, max(0, int(hex_colour[i:i + 2], 16) / 255 + rand.uniform(-by, by))) for i in (1, 3, 5)])


def bezel(rand, floating):
    """The border round the keys: thin on a floating board, wider at the back on many framed ones."""
    side = rand.uniform(0.5, 4) if floating else rand.uniform(4, 16)
    back = side + (rand.uniform(0, 25) if rand.random() < 0.4 else rand.uniform(-1, 3))
    return {"left": round(side, 1), "right": round(side, 1), "top": round(max(0.5, back), 1), "bottom": round(side + rand.uniform(-1, 4), 1)}


def describe(seed, before=False):
    """A seeded keyboard/1 description and its labels. before: a product drawn as before 2026-11-01
    (standard "none", so US legends on an ISO product), to label the photos made then again."""
    rand = random.Random(seed)
    refs = VOCAB["ref"]
    standard_refs = [r for r in refs if r.startswith("qmk:") and r != "qmk:split_3x5_2"]
    ref = rand.choice(standard_refs) if rand.random() < 0.8 else rand.choice([r for r in refs if r not in standard_refs])
    named, look = rand.choice(NAMED) if rand.random() < NAMED_SHARE else ("none", None)
    if look:                                                  # a named board: its layout, sometimes its ISO version
        ref = look["layout"]["isoRef"] if look["layout"].get("isoRef") in refs and rand.random() < 0.4 else look["layout"]["ref"]
    else:                                                     # a share on the owner's catalogue's layouts, when asked (catalog_layouts.py)
        ref = catalog_layouts.pick(seed, ref)
    product, catalog = ref in PRODUCTS, ref in catalog_layouts.LAYOUTS
    std = "none" if before and product else (catalog_layouts.form(ref)["standard"] if catalog else standard_of(ref))
    if std == "iso":
        lang = rand.choices(["en-GB", "sv-SE", "nb-NO", "da-DK", "de-DE"], [2, 4, 1, 1, 2])[0]
    elif std == "ansi":
        lang = "en-US"
    else:
        lang = "en-US"
    c = colourway(rand)
    profile = rand.choices(list(PROFILE_WEIGHT), list(PROFILE_WEIGHT.values()))[0]
    if look:                                                  # its stock caps and colours
        if look["keycaps"].get("profile") not in (None, "other", "unknown"):
            profile = look["keycaps"]["profile"]
        stock = rand.choice(look["colourways"])
        for k in ("case", "alphaCap", "alphaLegend", "modifierCap", "modifierLegend", "accentCap"):
            if stock.get(k):
                c[k] = jitter(rand, stock[k])
        c["modifierLegend"] = c.get("modifierLegend") or c["alphaLegend"]
    if product and PRODUCTS[ref]["pitchMm"] < 16:            # a phone's or a pocket board's small keys: flat caps
        profile = "chiclet"
    low = profile in ("low-profile", "chiclet")
    build_kind = ("scissor-membrane" if profile == "chiclet" else rand.choice(["mx-plate-pcb", "scissor-membrane"])) if low else \
        rand.choices(["mx-plate-pcb", "rubber-dome-membrane"], [3, 1])[0]
    floating = rand.random() < (0.55 if build_kind == "mx-plate-pcb" else 0.15)
    finish = rand.choices(["matte", "glossy", "brushed"], [5, 1, 2])[0]
    mechanism = MECHANISM.get(build_kind)
    if look:
        drawn = look["build"].get("drawAs")
        if drawn in VOCAB["build"]:
            build_kind, mechanism = drawn, MECHANISM[drawn]
        elif drawn in BUILDS:
            build_kind, mechanism = drawn, BUILDS[drawn][0]
        if look["case"].get("keyExposure"):
            floating = look["case"]["keyExposure"] == "floating"
        if look["case"].get("finish") in ("matte", "glossy", "brushed", "anodised"):
            finish = look["case"]["finish"]
    front = rand.uniform(8, 14) if low else rand.uniform(14, 24)
    case = {"colour": c["case"], "finish": finish, "material": "aluminium" if finish in ("brushed", "anodised") else "plastic",
            "keyExposure": "floating" if floating else "framed",
            "heightMm": {"front": round(front, 1), "back": round(front + rand.uniform(0, 12), 1)},
            "bezelMm": bezel(rand, floating),
            "cornerRadiusMm": round(rand.uniform(1, 9), 1),
            "keySinkMm": round(rand.uniform(-2, 0.5) if floating else rand.uniform(1.5, 4.5), 1)}
    kb = {"schema": "keyboard/1", "id": f"synth-{seed}",
          "form": {"size": catalog_layouts.form(ref)["size"] if catalog else size_of(ref) if not product else "other",
                   "arrangement": catalog_layouts.form(ref)["arrangement"] if catalog else
                   "ortholinear" if "ortho" in ref else ("row-stagger" if not product else "unknown"),
                   "split": "split" if ref in SPLIT else "unibody", "height": "low-profile" if low else "standard"},
          "layout": {"standard": std, "ref": ref}, "keysMode": "patch",
          "keycaps": {"profile": profile, "legends": {"language": lang},
                      "colourway": {"alpha": {"cap": c["alphaCap"], "legend": c["alphaLegend"]},
                                    "modifier": {"cap": c["modifierCap"], "legend": c["modifierLegend"]}}},
          "internals": {"mechanism": mechanism, "resolution": {"step": "description", "build": build_kind}},
          "case": case, "keys": []}
    if ref in SPLIT:                                          # how the halves sit: as the layout draws them
        kb["split"] = {"gapMm": None}
    full, _ = builder().expand(kb)
    keys = full["keys"]
    accents = []
    if look:                                                  # a named board's accents are its stock ones
        names = stock.get("accentKeys") if stock.get("accentCap") else []
    else:                                                     # Esc, Enter, the space bar or the arrows in an accent colour
        names = rand.choice([["esc"], ["esc", "enter"], ["enter"], ["space"], ["up", "down", "left", "right"]]) if rand.random() < 0.5 else []
    if names:
        for k in keys:
            main = ((k.get("legend") or {}).get("main") or "").lower()
            if (k.get("id") in names) or main in names:
                accents.append({**({"iso": k["iso"]} if k.get("iso") else {"id": k["id"]} if k.get("id") else {"legend": {"main": k["legend"]["main"]}}),
                                "colour": {"cap": c["accentCap"]}})
    used = []
    if rand.random() < 0.35:                                 # a used board: worn, marked, pulled caps
        picks = rand.sample(range(len(keys)), min(len(keys), 8))
        for n, i in enumerate(picks):
            k = keys[i]
            at = {"iso": k["iso"]} if k.get("iso") else ({"id": k["id"]} if k.get("id") else
                                                            ({"legend": {"main": k["legend"]["main"]}} if (k.get("legend") or {}).get("main") else None))
            if at is None:
                continue
            roll = rand.random()
            if roll < 0.35 and k.get("legend"):
                used.append({**at, "legend": {**k["legend"], "worn": rand.choice(["all", "main"])}})
            elif roll < 0.75:
                used.append({**at, "marks": [{"kind": rand.choice(MARKS), "at": [round(rand.uniform(0.2, 0.8), 2), round(rand.uniform(0.2, 0.8), 2)],
                                              "size": round(rand.uniform(0.2, 0.7), 2), "opacity": round(rand.uniform(0.4, 1), 2), "seed": seed + n}]})
            elif roll < 0.88 and "legend" not in at:          # a product's key is found by its legend, so stays capped
                used.append({**at, "state": "cap-missing"})
    kb["keys"] = accents + used + legend_layouts(seed, keys)[1]   # how its legends are printed (legend_layouts.py)
    if not kb["keys"]:                                       # the layout as it is
        del kb["keys"], kb["keysMode"]
    errors = sorted(e.message for e in SCHEMA.iter_errors(kb))
    if errors:
        raise ValueError(f"seed {seed}: not keyboard/1: {errors[:3]}")
    said_ref, said_std, said_size = catalog_layouts.labels(ref) if catalog else named_labels(ref)
    labels = {**({"ref": VOCAB["ref"].index(said_ref)} if said_ref in VOCAB["ref"] else {}),   # a catalogue board may have neither
              "language": VOCAB["language"].index(lang), "standard": VOCAB["standard"].index(said_std),
              **({"size": VOCAB["size"].index(said_size)} if said_size in VOCAB["size"] else {}),
              "profile": VOCAB["profile"].index(PROFILE_SAID.get(profile, profile)), "model": VOCAB["model"].index(named),
              **({"build": VOCAB["build"].index(build_kind)} if build_kind in VOCAB["build"] else {}), "exposure": VOCAB["exposure"].index(case["keyExposure"]),
              "split": int(ref in SPLIT),
              "colours": {k: c[k] for k in COLOURS}, "accent": bool(accents)}
    return kb, labels


SEEN = ("case", "deck", "decal", "key:", "switch:", "stab:")


def make(seed):
    """Build one seed: its static GLB and board file. Returns None, or why it was skipped."""
    out = OUT / "boards" / f"{seed}.json"
    if out.exists():
        return None
    try:
        kb, labels = describe(seed)
        built = builder().build(kb, keep=list(SEEN), finish=kb["case"]["finish"], metal=kb["case"]["finish"] == "brushed", parts=True)
        data = built.glb
        case = built.parts["case"]
        W, D = case["widthMm"], case["depthMm"]
        fh, bh = built.ref["case"]["frontHeightMm"], built.ref["case"]["backHeightMm"]
        corners = [[0, D, bh], [W, D, bh], [W, 0, fh], [0, 0, fh]]     # back-left, back-right, front-right, front-left
    except Exception as err:                                  # noqa: BLE001 - a seed the builder refuses is skipped and said
        return f"{seed}: {type(err).__name__}: {err}"
    (OUT / "glb" / f"{seed}.glb").write_bytes(data)
    out.write_text(json.dumps({"seed": seed, "keyboard": kb, "labels": labels, "cornersGl": to_gl(np.array(corners, float)).round(5).tolist(),
                               "sizeMm": [round(W, 1), round(D, 1)]}, ensure_ascii=False))
    return None


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--count", type=int, default=100)
    ap.add_argument("--start", type=int, default=0)
    ap.add_argument("--jobs", type=int, default=6)
    ap.add_argument("--catalog-share", type=float, help="the share of boards on the catalogue's layouts (catalog_layouts.py; default 0)")
    a = ap.parse_args()
    if a.catalog_share is not None:                           # the pool's workers read it from the environment
        os.environ["KB_CATALOG_SHARE"] = str(a.catalog_share)
    for d in ("glb", "boards"):
        (OUT / d).mkdir(parents=True, exist_ok=True)
    seeds = range(a.start, a.start + a.count)
    with Pool(a.jobs) as pool:
        skipped = [s for s in pool.imap_unordered(make, seeds, chunksize=4) if s]
    for s in skipped:
        print("skipped", s)
    print(f"{a.count - len(skipped)} of {a.count} boards in {OUT}")


if __name__ == "__main__":
    main()
