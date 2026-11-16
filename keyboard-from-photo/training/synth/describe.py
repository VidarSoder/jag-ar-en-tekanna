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

--variety keys makes the second pass's boards (docs/pass-two-renders.md), into training/data/keys/ by
default: languages and profiles drawn evenly, many more keys that differ from the set (key_traits), and
per key what the key reader learns (key_labels): legends, colours, state and what is special, its place
in the layout and its cap top in the GLB's metres, from the builder's own triangles. From seed 220000 a
share of them carry what people put on their own boards (personalise.py: custom legends, icons,
stickers, caps from other sets, artisans), all in the description and in the key labels. From seed 342000
5 % of the unnamed boards are Apple's (the Magic Keyboard and the MacBooks' layouts, catalog:apple-*), in Apple's
look: chiclet caps on scissors, aluminium, black caps on every MacBook, drawn from their own random stream so
every other draw of a seed stays as it was. From seed 380000, 8 % are the classic 101/102-key full-size boards (no
Windows keys), the same way. From seed 600000 a share carries a cap theme over many keys (custom prints, icons,
blank, rainbow, artisans, stickers, heavy wear) and odd cap shapes (stepped Caps, split space bars, knobs), for the
key finder (finder_variety.py, its own stream); from seed 606000 also icons where real boards print them (Windows
and Menu keys, a laptop's F-row, multimedia keys) and retro pictures (printed_icons.py, its own stream).
From seed 620000 45 % of the unnamed boards' layouts are drawn evenly by kind (60 %, 65 %, 75 %, TKL, full-size, split,
ortholinear, Apple: layout_mix.py, its own stream), and their scenes get hard light, hands, close-ups, far and low shots
(scene.js, `finder: 2`); from seed 917000 (the path-traced set) 80 % of the unnamed boards are odd shapes instead (split,
bowls, Alice, numpads and macropads, 40 %, grids, Apple: layout_mix.ODD_*) and only half the boards are named; 22 % carry language stickers on their letter keys (Cyrillic, Greek, Swedish, Norwegian,
German: in a corner on clear film or paper, or over the whole cap; language_stickers.py, its own stream).
From seed 660000 the scenes are lit as people photograph boards (scene.js, `finder: 3`: a desk lamp, RGB backlight,
a monitor's glow, night, window light, the flash, shiny caps, several lights at once). From seed 681000 they look like a
real desk (`finder: 4`): no pasted background photos, no capsule hands or balls, a real mug, phone or notebook at times.
From seed 1000000 15 % of the boards that are neither named nor Apple's are Japanese (JIS: qmk:fullsize_jis,
qmk:tkl_jis) with ja-JP legends, kana beside the letters (legend layout letter-kana), from their own random stream;
the refs added to the vocab then (LATE) stay out of the other pools, so every older seed draws as before. From seed
1001000 half the boards that are neither named nor Apple's are drawn on one of QMK's community layouts the vocab gained
that day (COMMUNITY: tsangan, winkeyless, split Backspace, arrow and F13 variants, TKLs without an F-row, 96 %, Alice, a
36-key split, the Planck with a 2 u space, a 5x15 grid, numpads; make-layouts.py takes each from the catalogue's boards),
evenly, from their own stream; a catalogue board on one of them is labelled with it. A named
look whose real build the vocab knows (an HHKB or Realforce is topre, a Model M buckling-spring: vocab.REAL_BUILD)
is labelled with it, though it is built with its stand-in mechanism. From seed 1300000 75 % of pass 2's boards spell
their keys in one of the families real boards print (word case, ⇧ ↵ ⇥ ⇪ alone or with the word, Apple's words, the nav
keys' spellings, arrows as triangles or carets, a media F-row: spelling_styles.py, its own stream). From seed 1600000
35 % of the boards that are neither named, Apple's, JIS nor a laptop's are boards from Swedish shops (a shop product's
ISO layout or a standard ISO size as the Nordic listings run, Swedish legends; NORDIC_*), the other ISO boards lean
Swedish, and named looks take their ISO version more often: about 29 % of the boards Swedish (was 11 %), 47 % ISO (was 28 %).

    mug-from-photo/training/.venv/bin/python keyboard-from-photo/training/synth/describe.py --count 2000 [--start 0] [--jobs 8] [--variety keys] [--out <folder>] [--catalog-share 0.3]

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
from functools import partial
from multiprocessing import Pool
from pathlib import Path

import numpy as np
from jsonschema import Draft202012Validator, FormatChecker

HERE = Path(__file__).resolve().parent
PART = HERE.parents[1]
sys.path.insert(0, str(PART / "building"))
sys.path.insert(0, str(HERE.parent / "reader"))
import catalog_layouts  # noqa: E402
from case_controls import case_controls  # noqa: E402
from builder import Builder  # noqa: E402
from legend_layouts import legend_layouts  # noqa: E402
from spelling_styles import spelling_styles  # noqa: E402
from finder_variety import FIRST_SEED as FINDER_FROM, finder_variety  # noqa: E402
from language_stickers import language_stickers  # noqa: E402
import laptop_decks  # noqa: E402
from layout_mix import FIRST_SEED as SCENES_FROM, ODD_NAMED_SHARE, kinds, mixed_ref, odd, odd_kinds  # noqa: E402
LIGHTS_FROM = 660000          # scene.js level 3: the lights people photograph boards in
DESK_FROM = 681000            # scene.js level 4: a real desk (no pasted photos, capsule hands or balls)
from personalise import personalise  # noqa: E402
from printed_icons import printed_icons  # noqa: E402
from vocab import COLOURS, LOOKS, MECHANISM, REAL_BUILD, VOCAB, model_name, size_of, standard_of  # noqa: E402

OUT = HERE.parent / "data" / "synth"
PRODUCTS = json.loads((PART / "description" / "layouts" / "products.json").read_text())["layouts"]
BUILDER = None                                               # this process's builder (one Node process each)


def jis_share(seed):
    """The share of a seed's unnamed, non-Apple boards drawn as JIS."""
    return JIS_CALM if seed >= JIS_CALM_FROM else JIS_LEAN if seed >= LEAN_FROM else JIS_SHARE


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
         "catalog:sofle", "catalog:zsa-moonlander", "catalog:zsa-voyager", "kle:preset/ErgoDox", "qmk:split_3x5_2",
         "qmk:split_3x5_3"} | catalog_layouts.SPLIT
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
# KB_NAMED_SHARE overrides it for a whole set (the path-traced set from 900000 draws 0.7: the reference boards first);
# every set drawn without it keeps 0.35, so its seeds draw as before. In layout_mix.ODD_RANGES it is at most ODD_NAMED_SHARE.
NAMED_SHARE = float(os.environ.get("KB_NAMED_SHARE", "0.35"))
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


APPLE = ["catalog:apple-magic-keyboard-ansi", "catalog:apple-magic-keyboard-iso", "catalog:apple-macbook-ansi", "catalog:apple-macbook-iso"]
APPLE_FROM, APPLE_SHARE = 342000, 0.05
# The classic 101/102-key full-size boards (no Windows keys), from seed 380000, 8 % of the unnamed boards, from their
# own random stream like Apple's; kept out of the standard pool so that every earlier seed draws as before.
WKL_FULL = ["qmk:fullsize_ansi_wkl", "qmk:fullsize_iso_wkl"]
WKL_FROM, WKL_SHARE = 380000, 0.08
APPLE_POOL_FROM = 340500
# Japanese (JIS) boards, from seed JIS_FROM (2026-11-10; never drawn before): JIS_SHARE of the unnamed, non-Apple boards
# are drawn on one of JIS with ja-JP legends (kana beside the letters), from their own random stream. The layouts the
# vocab gained with them (LATE) stay out of the seed's other pools, so every seed before JIS_FROM draws as it did.
JIS = ["qmk:fullsize_jis", "qmk:tkl_jis"]
JIS_FROM, JIS_SHARE = 1000000, 0.15
# The language lean (2026-11-13, from t7's gold misses: ja-JP read as en-US/en-GB/de-DE 15 times, en-US and en-GB swapped
# 12, JIS read as ISO/ANSI 10): from LEAN_FROM, JIS_LEAN of the unnamed, non-Apple boards are JIS and an ISO board's
# language leans to en-GB (ISO_LEAN: en-GB 3 of 11, was 2 of 10; Swedish, the app's first audience, keeps 4). Same draws
# as before, other weights: no earlier seed moves.
LEAN_FROM, JIS_LEAN = 1200000, 0.30
# The lean overshot (2026-11-14): t9, trained with synth512g (seeds 1,200,000-1,229,999, about a quarter of its boards
# JIS), read ja-JP on 71 of gold's 322 photos where 20 are Japanese (39 false; t7: 6 false, 15 missed) and lost end to
# end (0.866 -> 0.858). From JIS_CALM_FROM, JIS_CALM of the unnamed, non-Apple boards are JIS (about 9 % of all boards,
# as synth512h has and gold's 20 of 245 with a language); same draw, another weight.
JIS_CALM_FROM, JIS_CALM = 1500000, 0.12
ISO_LEAN = [3, 4, 1, 1, 2]                                    # en-GB, sv-SE, nb-NO, da-DK, de-DE
# Swedish shops' boards (2026-11-16, the owner: "a little bit more emphasis on swedish keyboards ... all keyboard currently
# sold at all normal swedish retailers should work out of the box"; catalog/swedish-retail.json): until then about 11 % of
# the boards were Swedish (synth768a-0: 1,119 of 10,500) and 30 % ISO. From NORDIC_FROM, NORDIC_SHARE of the boards that are
# neither named, Apple's, JIS nor a laptop's deck are drawn, from their own stream, as a board on sale in Sweden: half on a
# shop product's own ISO layout the vocab holds (NORDIC_PRODUCTS), half on a standard ISO size as the Nordic listings'
# sizes run (NORDIC_SIZES: full size 40 %, TKL 37 %, 75 % 13 %, 65 % 6 %, 60 % 2 %, 96 % 1 %), in Swedish (Norwegian and
# Danish now and then: NORDIC_LANGUAGES); every other ISO board's language leans Swedish (ISO_NORDIC, sv-SE 6 of 13, en-GB kept at 3; the
# second pass's even draw gives sv-SE twice the others' weight). A named look takes its ISO version 60 % of the time (was
# 40 %), the draw itself unchanged, so no seed before NORDIC_FROM moves.
NORDIC_FROM, NORDIC_SHARE = 1600000, 0.35
NORDIC_SIZES = {"qmk:fullsize_iso": 40, "qmk:tkl_iso": 37, "qmk:75_iso": 13, "qmk:65_iso": 6, "qmk:60_iso": 2, "qmk:96_iso": 1}
NORDIC_PRODUCTS = [r for r in VOCAB["ref"] if r.startswith("catalog:") and r.endswith("-iso") and "apple" not in r]
NORDIC_LANGUAGES = {"sv-SE": 8, "nb-NO": 1, "da-DK": 1}
ISO_NORDIC = [3, 6, 1, 1, 2]                                  # en-GB, sv-SE, nb-NO, da-DK, de-DE
ISO_NORDIC_EVEN = [1, 2, 1, 1, 1]
# QMK's community layouts the vocab gained the same day (make-layouts.py COMMUNITY: tsangan, winkeyless, split Backspace,
# arrow and F13 variants of the standard sizes, TKLs without an F-row, 96 %, Alice, a 36-key split, the Planck with a
# 2 u space, a 5x15 grid, numpads): from COMMUNITY_FROM (after the JIS check's seeds 1000000-1000079) COMMUNITY_SHARE of
# the unnamed, non-Apple boards are drawn on one of them, evenly, from their own random stream (before the JIS draw, so
# JIS keeps its share). In LATE, so no earlier seed's pools change.
COMMUNITY = [r for r in VOCAB["ref"] if r.startswith("qmk:") and r.split(":", 1)[1] in json.loads(
    (PART / "description" / "layouts" / "layouts.json").read_text())["community"]]
COMMUNITY_FROM, COMMUNITY_SHARE = 1001000, 0.5
LATE = set(JIS) | {"catalog:hp-960-ergonomic"} | set(COMMUNITY)
# Apple's finishes (case, caps, legends): silver, space grey, midnight and starlight MacBooks, always with
# black caps; the Magic Keyboard white on silver, or black caps on a black case.
MACBOOK_CASES = ["#c9cbcd", "#7d7f82", "#2e3239", "#e3dccf"]
MAGIC_LOOKS = [("#d9dadc", "#f6f6f6", "#3a3a3c"), ("#2b2b2d", "#1d1d1f", "#e8e8e8")]


def apple_look(rand, ref):
    """Colours and case for an Apple board: the MacBooks' keys sit in the deck (framed), the Magic Keyboard's
    stand on a thin aluminium plate with a hairline border."""
    if "macbook" in ref:
        case, cap, legend = rand.choice(MACBOOK_CASES), "#1c1c1e", "#e6e6e6"
        exposure, front, bezel_mm, sink = "framed", rand.uniform(9, 15), rand.uniform(6, 20), rand.uniform(0.3, 1.0)
    else:
        case, cap, legend = rand.choice(MAGIC_LOOKS)
        exposure, front, bezel_mm, sink = "floating", rand.uniform(4, 6), rand.uniform(1.5, 3), rand.uniform(-1, 0)
    colours = {"case": jitter(rand, case, 0.015), "alphaCap": jitter(rand, cap, 0.015), "modifierCap": jitter(rand, cap, 0.015),
               "alphaLegend": legend, "modifierLegend": legend}
    side = round(bezel_mm, 1)
    shape = {"material": "aluminium", "finish": "anodised", "keyExposure": exposure,
             "heightMm": {"front": round(front, 1), "back": round(front + (rand.uniform(4, 8) if "magic" in ref else rand.uniform(0, 1)), 1)},
             "bezelMm": {"left": side, "right": side, "top": round(side + rand.uniform(0, 4), 1), "bottom": side},
             "cornerRadiusMm": round(rand.uniform(3, 8), 1), "keySinkMm": round(sink, 1)}
    return colours, shape


def jitter(rand, hex_colour, by=0.035):
    return hexof([min(1, max(0, int(hex_colour[i:i + 2], 16) / 255 + rand.uniform(-by, by))) for i in (1, 3, 5)])


def bezel(rand, floating):
    """The border round the keys: thin on a floating board, wider at the back on many framed ones."""
    side = rand.uniform(0.5, 4) if floating else rand.uniform(4, 16)
    back = side + (rand.uniform(0, 25) if rand.random() < 0.4 else rand.uniform(-1, 3))
    return {"left": round(side, 1), "right": round(side, 1), "top": round(max(0.5, back), 1), "bottom": round(side + rand.uniform(-1, 4), 1)}


def describe(seed, variety="photo", before=False):
    """A seeded keyboard/1 description and its labels. variety "keys" (the second pass's boards): languages
    and profiles drawn evenly, and many more keys that differ from the set (key_traits). before: a product
    drawn as before 2026-11-01 (standard "none", so US legends on an ISO product), to label the photos
    made then again."""
    rand = random.Random(seed)
    even = variety == "keys"
    refs = [r for r in VOCAB["ref"] if r not in LATE]
    standard_refs = [r for r in refs if r.startswith("qmk:") and r != "qmk:split_3x5_2" and r not in WKL_FULL]
    # the product pool as each seed was drawn: Apple's layouts joined it from seed 340500 (set E's chunks after the 2026-11-02
    # 10:12 sync); the 101/102-key ones never do (their own share below)
    pool = [r for r in refs if r not in standard_refs and r not in WKL_FULL and (seed >= APPLE_POOL_FROM or r not in APPLE)]
    ref = rand.choice(standard_refs) if rand.random() < 0.8 else rand.choice(pool)
    named_share = min(NAMED_SHARE, ODD_NAMED_SHARE) if odd(seed) else NAMED_SHARE   # odd ranges: at most half named
    named, look = rand.choice(NAMED) if rand.random() < named_share else ("none", None)
    if look:                                                  # a named board: its layout, sometimes its ISO version
        iso_share = 0.6 if seed >= NORDIC_FROM else 0.4
        ref = look["layout"]["isoRef"] if look["layout"].get("isoRef") in refs and rand.random() < iso_share else look["layout"]["ref"]
    else:                                                     # a share on the owner's catalogue's layouts, when asked (catalog_layouts.py)
        ref = catalog_layouts.pick(seed, ref)
    arand = random.Random(f"apple-{seed}")                    # its own stream: no other draw of the seed moves
    apple = not look and seed >= APPLE_FROM and arand.random() < APPLE_SHARE
    if apple:
        ref = arand.choice(APPLE)
    wrand = random.Random(f"wkl-{seed}")
    if not look and not apple and seed >= WKL_FROM and wrand.random() < WKL_SHARE:
        ref = wrand.choice(WKL_FULL)
    if not look:                                              # from its first seed, layouts drawn evenly by kind (layout_mix.py)
        ref = mixed_ref(seed, ref, kinds(standard_refs, WKL_FULL, SPLIT, APPLE, size_of),
                        odd_kinds(sorted(set(refs) | set(catalog_layouts.LAYOUTS)), SPLIT, APPLE, size_of))
        apple = ref in APPLE if odd(seed) else apple or (seed >= SCENES_FROM and ref in APPLE)   # never Apple's look on a drawn-over layout
    crand = random.Random(f"community-{seed}")
    if not look and not apple and seed >= COMMUNITY_FROM and crand.random() < COMMUNITY_SHARE:
        ref = crand.choice(COMMUNITY)
    jrand = random.Random(f"jis-{seed}")
    if not look and not apple and seed >= JIS_FROM and jrand.random() < jis_share(seed):
        ref = jrand.choice(JIS)
    deck = laptop_decks.drawn(seed, look)                    # a laptop's deck or a home computer (its own stream, from its seed)
    if deck:
        ref, apple = deck["ref"], deck["apple"]
    nrand = random.Random(f"nordic-{seed}")                  # a board from a Swedish shop (its own stream)
    shop = (not look and not apple and not deck and ref not in JIS and seed >= NORDIC_FROM and nrand.random() < NORDIC_SHARE)
    if shop:
        ref = nrand.choice(NORDIC_PRODUCTS) if nrand.random() < 0.5 else nrand.choices(list(NORDIC_SIZES), list(NORDIC_SIZES.values()))[0]
    product, catalog = ref in PRODUCTS, ref in catalog_layouts.LAYOUTS
    std = "none" if before and product else (catalog_layouts.form(ref)["standard"] if catalog else standard_of(ref))
    if std == "iso":
        nordic = seed >= NORDIC_FROM
        lang = rand.choices(["en-GB", "sv-SE", "nb-NO", "da-DK", "de-DE"],
                            (ISO_NORDIC_EVEN if nordic else [1] * 5) if even else ISO_NORDIC if nordic else ISO_LEAN if seed >= LEAN_FROM else [2, 4, 1, 1, 2])[0]
        if shop:                                              # the draw above still made, so the seed's later draws stay put
            lang = nrand.choices(list(NORDIC_LANGUAGES), list(NORDIC_LANGUAGES.values()))[0]
    elif std == "ansi":
        lang = "en-US"
    elif std == "jis":
        lang = "ja-JP"
    else:
        lang = "en-US"
    c = colourway(rand)
    profile = rand.choice(list(PROFILE_WEIGHT)) if even else rand.choices(list(PROFILE_WEIGHT), list(PROFILE_WEIGHT.values()))[0]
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
    if apple:                                                 # Apple's own look over what was drawn
        profile, build_kind, low = "chiclet", "scissor-membrane", True
        mechanism = MECHANISM.get(build_kind)
        colours, shape = apple_look(arand, ref)
        c.update(colours)
        case.update({"colour": c["case"], **shape})
    if deck:                                                  # its case as the deck's or the computer's
        keys_as = laptop_decks.dress(seed, deck, case, c)
        if keys_as:
            profile, build_kind = keys_as
            low, mechanism = True, MECHANISM.get(build_kind)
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
    if deck:                                                  # its trackpad and grilles, and what it is part of
        laptop_decks.place(seed, deck, kb, full, PRODUCTS[ref]["pitchMm"] if product else 19.05)
    accents = []
    if look:                                                  # a named board's accents are its stock ones
        names = stock.get("accentKeys") if stock.get("accentCap") else []
    else:                                                     # Esc, Enter, the space bar or the arrows in an accent colour
        names = rand.choice([["esc"], ["esc", "enter"], ["enter"], ["space"], ["up", "down", "left", "right"]]) if rand.random() < 0.5 else []
    if names and not apple and not deck:                      # Apple boards and laptops come in one colour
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
    personal = []
    if even:                                                  # the second pass's boards: their own, wider set of differences
        used = key_traits(rand, seed, kb, keys, lang, c)
        # and what people put on their own (personalise.py: its own stream, from its first seed)
        personal, decals = personalise(seed, kb, keys, {e.get("iso") or e.get("id") for e in used},
                                       PRODUCTS[ref]["pitchMm"] if product else 19.05)
        if decals:
            case["decals"] = decals
        # and, from its first seed, cap themes and odd shapes for the key finder (finder_variety.py: its own stream)
        personal += finder_variety(seed, kb, keys, {e.get("iso") or e.get("id") for e in used + personal})
        # and, from its first seed, icons where real boards print them and retro pictures (printed_icons.py: its own stream)
        personal += printed_icons(seed, keys, {e.get("iso") or e.get("id") for e in used + personal})
        # and, from its first seed, language stickers over the letter keys (language_stickers.py: its own stream)
        personal += language_stickers(seed, keys, {e.get("iso") or e.get("id") for e in used + personal})
        # and, from its first seed, knobs, dials, rollers and buttons on the case (case_controls.py: its own stream)
        # and, from its first seed, how the board spells its keys (spelling_styles.py: its own stream)
        # (a key another patch only marked, pressed or coloured still takes it; one whose legend or cap was replaced not)
        personal += spelling_styles(seed, keys, {e.get("iso") or e.get("id") for e in used + personal
                                                 if any(f in e for f in ("legend", "stickers", "custom", "capSwap", "artisan", "state"))})
        controls = case_controls(seed, keys, skip=product or apple or ref in SPLIT or (full.get("features") or {}).get("controls"))
        if controls:
            kb["features"] = {**(kb.get("features") or {}), "controls": controls}
    kb["keys"] = accents + used + legend_layouts(seed, keys)[1] + personal   # how its legends are printed (legend_layouts.py)
    if not kb["keys"]:                                       # the layout as it is
        del kb["keys"], kb["keysMode"]
    errors = sorted(e.message for e in SCHEMA.iter_errors(kb))
    if errors:
        raise ValueError(f"seed {seed}: not keyboard/1: {errors[:3]}")
    said_ref, said_std, said_size = catalog_layouts.labels(ref) if catalog else named_labels(ref)
    macro = catalog_layouts.community_ref(ref) if catalog else None
    if macro in VOCAB["ref"] and (macro in COMMUNITY or not catalog_layouts.form(ref)["generic"]):
        said_ref, said_std, said_size = macro, standard_of(macro), size_of(macro)   # a catalogue board on a layout the vocab names
    labels = {**({"ref": VOCAB["ref"].index(said_ref)} if said_ref in VOCAB["ref"] else {}),   # a catalogue board may have neither
              "language": VOCAB["language"].index(lang), "standard": VOCAB["standard"].index(said_std),
              **({"size": VOCAB["size"].index(said_size)} if said_size in VOCAB["size"] else {}),
              "profile": VOCAB["profile"].index(PROFILE_SAID.get(profile, profile)), "model": VOCAB["model"].index(named),
              # a named Topre or buckling-spring board is drawn with MX stems but labelled what it is (vocab.REAL_BUILD)
              **({"build": REAL_BUILD.get(VOCAB["model"].index(named), VOCAB["build"].index(build_kind))} if build_kind in VOCAB["build"] else {}), "exposure": VOCAB["exposure"].index(case["keyExposure"]),
              "split": int(ref in SPLIT),
              "colours": {k: c[k] for k in COLOURS}, "accent": bool(accents)}
    return kb, labels


ISO_LANGUAGES = ["en-GB", "sv-SE", "nb-NO", "da-DK", "de-DE"]


def key_traits(rand, seed, kb, keys, lang, c):
    """The second pass's per-key variety: on 60 % of boards up to 25 keys differ from the set, each in one
    way the key reader must see: a worn legend, marks, a pulled cap or switch, an empty slot, a key held
    down, a cap from another language's set or another position, a blank cap, a cap in another colour,
    or a knob in the key's place. Keys are found by their ISO position or id (a product layout's keys by
    legend are left alone)."""
    if rand.random() >= 0.6:
        return []
    placed = [i for i, k in enumerate(keys) if k.get("iso") or k.get("id")]
    picks = rand.sample(placed, min(len(placed), rand.randint(1, 25)))
    other = None
    if kb["layout"]["standard"] == "iso":                     # the same positions' legends in another language
        theirs = rand.choice([g for g in ISO_LANGUAGES if g != lang])
        swapped = copy.deepcopy(kb)
        swapped["keycaps"]["legends"]["language"] = theirs
        swapped.pop("keys", None)
        swapped.pop("keysMode", None)
        other = (theirs, {k["iso"]: k.get("legend") for k in builder().expand(swapped)[0]["keys"] if k.get("iso")})
    out = []
    for n, i in enumerate(picks):
        k = keys[i]
        at = {"iso": k["iso"]} if k.get("iso") else {"id": k["id"]}
        legend = k.get("legend") or {}
        kinds = [("worn", 15 if legend.get("main") else 0), ("marks", 20), ("cap-missing", 10), ("switch-missing", 6), ("empty", 3),
                 ("pressed", 6), ("language", 10 if other and other[1].get(k.get("iso")) and other[1][k["iso"]] != legend else 0),
                 ("moved", 8 if k.get("iso") and (k.get("w") or 1) == 1 else 0), ("blank", 8 if legend.get("main") else 0), ("colour", 10),
                 ("knob", 2 if (k.get("w") or 1) == 1 else 0)]
        kind = rand.choices([x for x, _ in kinds], [w for _, w in kinds])[0]
        if kind == "worn":
            out.append({**at, "legend": {**legend, "worn": rand.choice(["all", "main"])}})
        elif kind == "marks":
            out.append({**at, "marks": [{"kind": rand.choice(MARKS), "at": [round(rand.uniform(0.2, 0.8), 2), round(rand.uniform(0.2, 0.8), 2)],
                                         "size": round(rand.uniform(0.2, 0.7), 2), "opacity": round(rand.uniform(0.4, 1), 2), "seed": seed + n}]})
        elif kind in ("cap-missing", "switch-missing", "empty"):
            out.append({**at, "state": kind})
        elif kind == "pressed":
            out.append({**at, "pressed": True})
        elif kind == "language":
            out.append({**at, "legend": other[1][k["iso"]], "capSwap": {"kind": "other-language", "fromLanguage": other[0]}})
        elif kind == "moved":                                 # another 1u cap of this board, moved here
            donors = [d for d in keys if d.get("iso") and (d.get("w") or 1) == 1 and d.get("legend") and d is not k and d.get("legend") != legend]
            if donors:
                d = rand.choice(donors)
                out.append({**at, "legend": d["legend"], "capSwap": {"kind": "moved", "fromIso": d["iso"]}})
        elif kind == "blank":
            out.append({**at, "legend": {"main": ""}, "capSwap": {"kind": "blank"}})
        elif kind == "colour":                                # an accent or replacement cap in a colour of its own
            out.append({**at, "colour": {"cap": hsl(rand, rand.random(), rand.uniform(0.3, 0.9), rand.uniform(0.2, 0.8))}, "capSwap": {"kind": "other-set"}})
        else:
            out.append({**at, "kind": "encoder"})
    return out


SEEN = ("case", "deck", "decal", "key:", "switch:", "stab:")
DRAWN_CONTROLS = ("knob", "dial", "roller", "scroll-wheel", "button")   # what the builder draws (from-description.js controlsOf)


def cap_tops(built, keys):
    """Each key's cap top from the builder's triangles (each tagged with its key): the up-facing ones in the
    key's upper half (a dished or sculpted top is not flat), as four corners in mm (z up) at their own
    heights. A key with no cap (pulled, or no switch) gets its footprint at its highest point."""
    tri, kid = built.points.reshape(-1, 3, 3), built.key_ids
    normal = np.cross(tri[:, 1] - tri[:, 0], tri[:, 2] - tri[:, 0])
    normal /= np.linalg.norm(normal, axis=1, keepdims=True) + 1e-12
    tops = {}
    for k in keys:
        mine = kid == k["index"]
        if not mine.any():
            continue
        z0, z1 = k["pivotMm"][2], tri[mine][..., 2].max()
        up = mine & (normal[:, 2] > 0.6) & (tri[..., 2].mean(1) > z0 + 0.5 * (z1 - z0))
        if up.sum() >= 2 and z1 - z0 > 3:
            p = tri[up].reshape(-1, 3)
            x0, y0, x1, y1 = p[:, 0].min(), p[:, 1].min(), p[:, 0].max(), p[:, 1].max()
            near = lambda x, y: p[np.argmin((p[:, 0] - x) ** 2 + (p[:, 1] - y) ** 2), 2]   # noqa: E731 - the top's height at a corner
        else:
            (cx, cy), (sx, sy) = k["pivotMm"][:2], k["sizeMm"]
            x0, y0, x1, y1 = cx - sx / 2, cy - sy / 2, cx + sx / 2, cy + sy / 2
            near = lambda x, y: z1                            # noqa: E731
        tops[k["index"]] = [[x0, y1, near(x0, y1)], [x1, y1, near(x1, y1)], [x1, y0, near(x1, y0)], [x0, y0, near(x0, y0)]]
    return tops


def missing_tops(built, layout_keys, tops):
    """Where a key with no cap (pulled, or its switch gone too) is: its layout rectangle placed by the
    affine map from the other keys' layout centres (u) to their pivots (mm), at its switch's height, or
    the plate's (the lowest key base). Rotated keys are left out of the fit and get no place."""
    parts = built.parts["keys"]
    plain = [p for p in parts if not layout_keys[p["index"]].get("r")]
    if len(plain) < 3:
        return {}
    u = np.array([[layout_keys[p["index"]].get("x", 0) + layout_keys[p["index"]].get("w", 1) / 2,
                   layout_keys[p["index"]].get("y", 0) + layout_keys[p["index"]].get("h", 1) / 2, 1] for p in plain])
    fit, *_ = np.linalg.lstsq(u, np.array([p["pivotMm"][:2] for p in plain]), rcond=None)
    switch_z = {s["index"]: s["pivotMm"][2] for s in built.parts["switches"]}
    floor = min(p["pivotMm"][2] for p in parts)
    out = {}
    for i, k in enumerate(layout_keys):
        if i in tops or k.get("state") == "empty" or k.get("r"):
            continue
        x, y, w, h = k.get("x", 0), k.get("y", 0), k.get("w", 1), k.get("h", 1)
        z = switch_z.get(i, floor)
        (x0, y1), (x1, y0) = np.array([x, y, 1]) @ fit, np.array([x + w, y + h, 1]) @ fit
        out[i] = [[x0, y1, z], [x1, y1, z], [x1, y0, z], [x0, y0, z]]
    return out


def control_labels(kb, built, first):
    """Each control on the case (features.controls, as built: a product's own too) with its top in the GLB's metres,
    numbered on from the keys (first), for the key finder to find and name: its place in the layout (u), its kind and
    its top (back-left, back-right, front-right, front-left, as the keys'). The top is its footprint at the highest point
    built there (a knob's face, a roller's crest); its place comes from the same affine map as missing_tops'."""
    full = builder().expand(kb)[0]
    controls = [c for c in (full.get("features") or {}).get("controls") or [] if c.get("kind") in DRAWN_CONTROLS and "x" in c and "y" in c]
    parts = built.parts["keys"]
    plain = [p for p in parts if not full["keys"][p["index"]].get("r")]
    if not controls or len(plain) < 3 or getattr(built, "points", None) is None:
        return []
    u = np.array([[full["keys"][p["index"]].get("x", 0) + full["keys"][p["index"]].get("w", 1) / 2,
                   full["keys"][p["index"]].get("y", 0) + full["keys"][p["index"]].get("h", 1) / 2, 1] for p in plain])
    fit, *_ = np.linalg.lstsq(u, np.array([p["pivotMm"][:2] for p in plain]), rcond=None)
    pitch = float(np.linalg.norm(fit[0]))                     # mm per u along x
    centres = built.points.reshape(-1, 3, 3).mean(1)
    out = []
    for n, ctl in enumerate(controls):
        d = ctl.get("diameterMm") or (30.0 if ctl["kind"] == "dial" else 18.0 if ctl["kind"] == "knob" else 16.0)
        if ctl["kind"] in ("knob", "dial"):
            sx = sy = d
        elif ctl["kind"] in ("roller", "scroll-wheel"):
            sx, sy = (ctl.get("w") or 1.0) * pitch * 0.9, d * 0.7
        else:
            sx = (ctl.get("w") or 0.5) * pitch
            sy = ctl["h"] * pitch if ctl.get("h") else sx * 2 / 3
        cx, cy = np.array([ctl["x"], ctl["y"], 1]) @ fit
        x0, x1, y0, y1 = cx - sx / 2, cx + sx / 2, cy - sy / 2, cy + sy / 2
        inside = (centres[:, 0] > x0) & (centres[:, 0] < x1) & (centres[:, 1] > y0) & (centres[:, 1] < y1)
        if not inside.any():
            continue
        z = float(centres[inside, 2].max())
        w, h = sx / pitch, sy / pitch
        out.append({"index": first + n, "kind": "control", "control": ctl["kind"], "u": [round(ctl["x"] - w / 2, 3), round(ctl["y"] - h / 2, 3), round(w, 3), round(h, 3)],
                    "role": None, "state": "complete", "top": to_gl(np.array([[x0, y1, z], [x1, y1, z], [x1, y0, z], [x0, y0, z]])).round(5).tolist()})
    return out


def key_labels(kb, built, tops):
    """What the key reader learns per key, from the description as built: legends, colours, state and what
    is special, its place in the layout (u) and its cap top in the GLB's metres (back-left, back-right,
    front-right, front-left, as the case top's corners). What a person added says what the cap shows:
    custom (the glyphs printed on its top: text or icon, with place, size and typeface), font (the
    legends' typeface when not the set's sans), stickers (each sticker's picture: icon or text),
    artisan (its form) and profile (a cap from another set's)."""
    full = builder().expand(kb)[0]
    tops = {**tops, **missing_tops(built, full["keys"], tops)}
    caps = {k["index"]: k["cap"] for k in built.parts["keys"]}
    way = kb["keycaps"]["colourway"]
    out = []
    for i, k in enumerate(full["keys"]):
        group = "alpha" if (k.get("role") or "alpha") == "alpha" else "modifier"
        legend = k.get("legend") or {}
        out.append({"index": i, **({"iso": k["iso"]} if k.get("iso") else {}), **({"id": k["id"]} if k.get("id") else {}),
                    "u": [k.get("x", 0), k.get("y", 0), k.get("w", 1), k.get("h", 1)], "role": k.get("role"),
                    "legend": {f: legend[f] for f in ("main", "shift", "altgr", "front", "layout", "worn") if f in legend},
                    "cap": caps.get(i), "legendColour": (k.get("colour") or {}).get("legend") or way[group]["legend"],
                    "state": k.get("state", "complete"), "pressed": bool(k.get("pressed")), "kind": k.get("kind", "key"),
                    "marks": [m["kind"] for m in k.get("marks") or []], "capSwap": (k.get("capSwap") or {}).get("kind"),
                    **({"custom": custom} if (custom := [{f: g[f] for f in ("text", "icon", "pos", "size", "font") if f in g}
                                                         for g in legend.get("glyphs") or [] if g.get("surface", "top") == "top"]) else {}),
                    **({"font": legend["font"]} if legend.get("font", "sans") != "sans" else {}),
                    **({"stickers": stickers} if (stickers := [{f: m[f] for f in ("icon", "text") if f in m} for m in k.get("marks") or []
                                                               if m["kind"] == "sticker" and (m.get("icon") or m.get("text"))]) else {}),
                    **({"artisan": k["artisan"]["shape"]} if k.get("artisan") else {}), **({"profile": k["profile"]} if k.get("profile") else {}),
                    "top": to_gl(np.array(tops[i])).round(5).tolist() if i in tops else None})
    return out


def make(seed, variety="photo", out_dir=OUT):
    """Build one seed: its static GLB and board file. Returns None, or why it was skipped."""
    out = out_dir / "boards" / f"{seed}.json"
    if out.exists():
        return None
    try:
        kb, labels = describe(seed, variety)
        built = builder().build(kb, keep=list(SEEN), finish=kb["case"]["finish"], metal=kb["case"]["finish"] == "brushed", parts=True, mesh=variety == "keys")
        data = built.glb
        case = built.parts["case"]
        W, D = case["widthMm"], case["depthMm"]
        fh, bh = built.ref["case"]["frontHeightMm"], built.ref["case"]["backHeightMm"]
        corners = [[0, D, bh], [W, D, bh], [W, 0, fh], [0, 0, fh]]     # back-left, back-right, front-right, front-left
        keys = key_labels(kb, built, cap_tops(built, built.parts["keys"])) if variety == "keys" else None
        controls = control_labels(kb, built, len(keys)) if keys else []
    except Exception as err:                                  # noqa: BLE001 - a seed the builder refuses is skipped and said
        return f"{seed}: {type(err).__name__}: {err}"
    (out_dir / "glb" / f"{seed}.glb").write_bytes(data)
    out.write_text(json.dumps({"seed": seed, "keyboard": kb, "labels": labels, "cornersGl": to_gl(np.array(corners, float)).round(5).tolist(),
                               "sizeMm": [round(W, 1), round(D, 1)], **({"variety": variety, "keys": keys} if keys else {}), **({"controls": controls} if controls else {}),
                               **({"finder": 4 if seed >= DESK_FROM else 3 if seed >= LIGHTS_FROM else 2 if seed >= SCENES_FROM else True} if keys and seed >= FINDER_FROM else {})}, ensure_ascii=False))   # scene.js: the finder's photos
    return None


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--count", type=int, default=100)
    ap.add_argument("--start", type=int, default=0)
    ap.add_argument("--jobs", type=int, default=6)
    ap.add_argument("--variety", choices=["photo", "keys"], default="photo", help="keys: the second pass's boards, with per-key labels")
    ap.add_argument("--out", type=Path, help="where boards/ and glb/ go (default data/synth; data/keys for --variety keys)")
    ap.add_argument("--catalog-share", type=float, help="the share of boards on the catalogue's layouts (catalog_layouts.py; default 0)")
    a = ap.parse_args()
    if a.catalog_share is not None:                           # the pool's workers read it from the environment
        os.environ["KB_CATALOG_SHARE"] = str(a.catalog_share)
    out = a.out or (OUT.parent / "keys" if a.variety == "keys" else OUT)
    for d in ("glb", "boards"):
        (out / d).mkdir(parents=True, exist_ok=True)
    seeds = range(a.start, a.start + a.count)
    with Pool(a.jobs) as pool:
        skipped = [s for s in pool.imap_unordered(partial(make, variety=a.variety, out_dir=out), seeds, chunksize=4) if s]
    for s in skipped:
        print("skipped", s)
    print(f"{a.count - len(skipped)} of {a.count} boards in {out}")


if __name__ == "__main__":
    main()
