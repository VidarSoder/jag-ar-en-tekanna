"""Every scenario a photo can show, built and checked: the builder and the build animation must turn
any keyboard/1 description into exactly the keyboard it says, so the reading model can be trained
on descriptions alone and iterated on. Each scenario is generated (seeded, so a failure repeats)
from the 3D references and from the layout library, validated as keyboard/1, built with its
animation, and checked against what the description says:

  missing      caps pulled (the switch shows), switches out (the hole shows), empty slots
  recoloured   single caps in another cap and legend colour; a whole role group (modifiers)
  swapped      two caps exchanged (capSwap moved): each position shows the other's legend
  marked       stains, dirt, scratches, shine, stickers, yellowing painted on the cap
  pressed      keys held down: a key's travel lower
  patched      a standard layout plus changes (layout.ref + keysMode patch), in other languages
  products     every product layout (split, contoured, vintage, gaming, steno), patched by legend

    mug-from-photo/training/.venv/bin/python keyboard-from-photo/tests/test_scenarios.py
"""

import copy
import json
import random
import struct
import sys
import unittest
from pathlib import Path

from jsonschema import Draft202012Validator, FormatChecker

PART = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PART / "building"))
from builder import Builder  # noqa: E402

SCHEMA = Draft202012Validator(json.loads((PART / "description" / "keyboard-1.schema.json").read_text()), format_checker=FormatChecker())
# Built references only: a board still being read has its layout and no model yet.
BOARDS = sorted(b for b in (PART / "eval" / "references" / "boards").iterdir() if (b / "model.glb").exists())
REFERENCES = {b.name: json.loads((b / "reference.json").read_text())["keyboard"] for b in BOARDS}
MARK_KINDS = ["stain", "dirt", "scratch", "shine", "sticker", "discoloration"]


def hexcolour(rand):
    return "#" + "".join(f"{rand.randrange(256):02x}" for _ in range(3))


def scenario(kb, seed):
    """A seeded variation of a description: some keys missing, recoloured, swapped, marked or
    pressed. Returns it and what was done (key index lists)."""
    rand = random.Random(seed)
    kb = copy.deepcopy(kb)
    keys = kb["keys"]
    picks = rand.sample(range(len(keys)), min(len(keys), 14))
    done = {"cap-missing": picks[0:1], "switch-missing": picks[1:2], "empty": picks[2:3], "recoloured": picks[3:5],
            "swapped": picks[5:7], "marked": picks[7:10], "pressed": picks[10:11]}
    for name in ("cap-missing", "switch-missing", "empty"):
        for i in done[name]:                                 # no cap there, so nothing about one (keyboard/1 says so)
            keys[i]["state"] = name
            for f in ("legend", "capSwap", "profile", "profileRow", "capHeightMm", "homing", "material", "construction", "geometryRef", "display", "switch"):
                keys[i].pop(f, None)
    for i in done["recoloured"]:
        keys[i]["colour"] = {"cap": hexcolour(rand), "legend": hexcolour(rand)}
    a, b = done["swapped"]
    la, lb = keys[a].get("legend"), keys[b].get("legend")
    keys[a]["legend"], keys[b]["legend"] = copy.deepcopy(lb) or {}, copy.deepcopy(la) or {}
    for i, other in ((a, b), (b, a)):
        keys[i]["capSwap"] = {"kind": "moved", **({"fromIso": keys[other]["iso"]} if keys[other].get("iso") else {})}
        if not keys[i]["legend"]:
            del keys[i]["legend"]
    for n, i in enumerate(done["marked"]):
        keys[i]["marks"] = [{"kind": MARK_KINDS[(seed + n) % len(MARK_KINDS)], "at": [0.5, 0.5], "size": 0.5, "opacity": 1.0, "seed": seed}]
    for i in done["pressed"]:
        keys[i]["pressed"] = True
    return kb, done


B = None


def setUpModule():
    global B
    B = Builder()


def tearDownModule():
    B.close()


def expand(kb):
    return B.expand(kb)


def key_colours(kb, key):
    return tuple(B.call({"op": "keyColours", "description": kb, "key": key})["colours"])


def glb_json(kb, atlas=False):
    """The description built by the one builder: its GLB's JSON, the build's parts and (atlas=True)
    the legend atlas."""
    b = B.build(kb, parts=True, mesh=atlas)
    n = struct.unpack("<I", b.glb[12:16])[0]
    return json.loads(b.glb[20:20 + n]), b.parts, (b.atlas if atlas else None)


class Scenarios(unittest.TestCase):
    def check(self, kb, done=None):
        errors = [f"{'/'.join(map(str, e.path))}: {e.message}" for e in SCHEMA.iter_errors(kb)]
        self.assertEqual(errors, [], "the scenario is not valid keyboard/1")
        full, _ = expand(kb)
        gltf, parts, atlas = glb_json(kb)
        names = {n.get("name") for n in gltf["nodes"]}
        for i, key in enumerate(full["keys"]):
            state = key.get("state", "complete")
            cap = state not in ("cap-missing", "switch-missing", "empty")
            switch = state not in ("switch-missing", "empty")
            self.assertEqual(f"key-{i}" in names, cap, f"key {i} ({state}): its cap")
            self.assertEqual(f"switch-{i}" in names, switch, f"key {i} ({state}): its switch")
        by_index = {k["index"]: k for k in parts["keys"]}
        for i, k in by_index.items():                       # every cap in the colour the description gives it
            self.assertEqual(k["cap"], key_colours(full, full["keys"][i])[0], f"key {i}: its colour")
        anim = gltf["animations"][0]
        duration = gltf["scenes"][0]["extras"]["assembly"]["durationS"]
        for ch in anim["channels"]:
            self.assertLess(ch["target"]["node"], len(gltf["nodes"]))
        for sm in anim["samplers"]:
            first = lambda v: v[0] if isinstance(v, list) else v
            lo, hi = first(gltf["accessors"][sm["input"]]["min"]), first(gltf["accessors"][sm["input"]]["max"])
            self.assertTrue(0 <= lo and hi <= duration + 1e-3, "a track runs outside the build")
        animated = {gltf["nodes"][c["target"]["node"]].get("name") for c in anim["channels"]}
        self.assertTrue({f"key-{i}" for i in by_index} <= animated, "every cap lands")
        beats = gltf["scenes"][0]["extras"]["assembly"]["beats"]
        self.assertEqual([b["at"] for b in beats], sorted(b["at"] for b in beats))
        if done:
            for i in done["swapped"]:                       # the legend moved with the cap
                self.assertEqual(by_index[i]["legend"], (full["keys"][i].get("legend") or {}).get("main", ""))
            for i in done["pressed"]:
                if i in by_index:
                    plain = copy.deepcopy(kb)
                    plain["keys"][i].pop("pressed")
                    _, p2, _ = glb_json(plain)
                    z = {k["index"]: k["pivotMm"][2] for k in p2["keys"]}
                    self.assertAlmostEqual(z[i] - by_index[i]["pivotMm"][2], parts["travelMm"], places=3)
        return gltf, parts

    def test_each_reference_in_every_scenario(self):
        for name, kb in REFERENCES.items():
            for seed in (1, 2):
                with self.subTest(board=name, seed=seed):
                    self.check(*scenario(kb, seed))

    def test_marks_are_painted(self):
        """Each kind of mark changes the cap's texture where it is."""
        kb = copy.deepcopy(REFERENCES["office-black-100"])
        _, _, plain = glb_json(kb, atlas=True)
        for n, kind in enumerate(MARK_KINDS):
            with self.subTest(kind=kind):
                k = copy.deepcopy(kb)
                k["keys"][30]["marks"] = [{"kind": kind, "colour": "#ff00ff", "at": [0.5, 0.5], "size": 0.8, "opacity": 1.0, "seed": 3}]
                _, _, atlas = glb_json(k, atlas=True)
                self.assertNotEqual(atlas.tobytes(), plain.tobytes(), f"{kind} left the texture as it was")

    def test_a_standard_layout_with_changes(self):
        """layout.ref plus patch entries, in several languages: the library's keys, the language's
        legends, and each change landing on its key."""
        for ref, lang in (("qmk:tkl_iso", "sv-SE"), ("qmk:fullsize_ansi", "en-US"), ("qmk:75_iso", "de-DE"),
                          ("qmk:65_ansi_blocker", "en-US"), ("qmk:60_hhkb", "en-US"), ("qmk:60_iso", "nb-NO")):
            with self.subTest(ref=ref, lang=lang):
                kb = {"schema": "keyboard/1", "form": {"size": "other", "arrangement": "row-stagger", "split": "unibody", "height": "standard"},
                      "layout": {"standard": "iso" if "iso" in ref else "ansi", "ref": ref}, "keysMode": "patch",
                      "keycaps": {"profile": "oem", "legends": {"language": lang}, "colourway": {"alpha": {"cap": "#202020", "legend": "#eeeeee"},
                                                                                               "modifier": {"cap": "#606060"}}},
                      "case": {"colour": "#303030"},
                      "keys": [{"iso": "D01", "colour": {"cap": "#cc2222"}}, {"iso": "C01", "state": "cap-missing"},
                               {"iso": "B01", "remove": True}, {"id": "lshift", "marks": [{"kind": "stain"}]}]}
                full, origin = expand(kb)
                self.assertEqual(origin, ref)
                by = {k.get("iso") or k.get("id"): k for k in full["keys"]}
                self.assertNotIn("B01", by)
                self.assertEqual(by["D01"]["colour"]["cap"], "#cc2222")
                self.assertEqual(by["D01"]["legend"]["main"], "Q")
                if lang == "sv-SE":
                    self.assertEqual(by["C10"]["legend"]["main"], "Ö")
                if lang == "de-DE":
                    self.assertEqual(by["D06"]["legend"]["main"], "Z")
                self.assertEqual(key_colours(full, by["lshift"])[0], "#606060")   # a modifier, by its group
                self.check(kb)

    def test_every_product_layout_builds(self):
        """Each product layout (description/layouts/products.json: split, contoured, vintage, gaming,
        steno boards) builds with its own keys, legends and pitch, and a patch matched by legend."""
        products = json.loads((PART / "description" / "layouts" / "products.json").read_text())["layouts"]
        for ref, product in products.items():
            with self.subTest(ref=ref):
                first = next(k for k in product["keys"] if (k.get("legend") or {}).get("main"))
                kb = {"schema": "keyboard/1", "form": {"size": "other", "arrangement": "column-stagger", "split": "unibody", "height": "standard"},
                      "layout": {"standard": "none", "ref": ref}, "keysMode": "patch",
                      "keycaps": {"profile": "oem", "colourway": {"alpha": {"cap": "#2a2c31", "legend": "#eeeeee"}}}, "case": {"colour": "#303030"},
                      "keys": [{"legend": {"main": first["legend"]["main"]}, "colour": {"cap": "#cc2222"}}]}
                full, origin = expand(kb)
                self.assertEqual(origin, ref)
                self.assertEqual(len(full["keys"]), len(product["keys"]))
                self.assertIn("#cc2222", [(k.get("colour") or {}).get("cap") for k in full["keys"]])
                self.assertEqual(full["layout"]["pitchMm"]["x"], product["pitchMm"])
                self.check(kb)

    def test_knobs_rollers_and_buttons(self):
        """A key of kind encoder is drawn as a knob (with a rotary encoder under it, no switch); a
        knob, roller and button off the key grid are drawn on the case, which reaches round them."""
        base = {"schema": "keyboard/1", "form": {"size": "75", "arrangement": "row-stagger", "split": "unibody", "height": "standard"},
                "layout": {"standard": "ansi", "ref": "qmk:75_ansi"}, "case": {"colour": "#2b2d31"},
                "keycaps": {"profile": "cherry", "colourway": {"alpha": {"cap": "#e8e4dc", "legend": "#222222"}}}}
        kb = {**base, "keysMode": "patch", "keys": [{"id": "del", "kind": "encoder"}],
              "features": {"controls": [{"kind": "roller", "x": 13.0, "y": -1.2, "diameterMm": 14},
                                        {"kind": "button", "x": 11.5, "y": -1.2, "w": 0.5}]}}
        self.assertEqual(SCHEMA.is_valid(kb), True, sorted(e.message for e in SCHEMA.iter_errors(kb)))
        built = B.build(kb, mesh=True)
        mats, groups = built.mats, built.groups
        knob_key = next(i for i, k in enumerate(expand(kb)[0]["keys"]) if k.get("kind") == "encoder")
        self.assertIn("knob", {m for m, g in zip(mats, groups) if g == f"key:{knob_key}"})
        self.assertNotIn("keys", {m for m, g in zip(mats, groups) if g == f"key:{knob_key}"})   # no cap
        self.assertGreater(sum(1 for m, g in zip(mats, groups) if m == "knob" and g == "case"), 100)  # the roller
        back = B.ref(kb)[0]["case"]["extentU"][1]             # the case's back edge (u) reaches past the roller's
        self.assertLess(back, -1.2 - 14 / 19.05 / 2)
        self.assertLess(back, B.ref(base)[0]["case"]["extentU"][1])
        self.check(kb)

    def test_a_layout_the_library_lacks_builds_from_its_form(self):
        """A layout the library has no key array for: the standard layout of its form, marked assumed."""
        kb = {"schema": "keyboard/1", "form": {"size": "tkl", "arrangement": "row-stagger", "split": "unibody", "height": "standard"},
              "layout": {"standard": "iso", "ref": "catalog:some-nordic-tkl"}, "case": {"colour": "#2a2a2a"},
              "keycaps": {"profile": "oem", "legends": {"language": "sv-SE"}, "colourway": {"alpha": {"cap": "#dddddd"}}}}
        full, origin = expand(kb)
        self.assertIn("assumed", origin)
        self.assertEqual(len(full["keys"]), 88)
        self.check(kb)


if __name__ == "__main__":
    unittest.main()
