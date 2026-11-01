"""Every 3D reference's description is a valid keyboard/1 and, alone, rebuilds its model byte for
byte with the one builder (building/builder.py: the page's, in Node), with the photo and its camera
for the case's decals and special caps: the case, every key and legend, the colours, the decals,
the internals and the build animation. So the
reading model only has to output keyboard/1 to get exactly this result. And a description shaped
like a reader's (fields left out, keys missing or held down, colours by role) still builds a whole
keyboard that animates, each key as the description says. The photo's print lands only on caps the
description calls special, and only on their tops.

    mug-from-photo/training/.venv/bin/python keyboard-from-photo/tests/test_descriptions_build.py
"""

import copy
import json
import struct
import sys
import unittest
from pathlib import Path

from jsonschema import Draft202012Validator, FormatChecker

PART = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PART / "eval" / "references"))
sys.path.insert(0, str(PART / "building"))
from builder import Builder  # noqa: E402
import numpy as np  # noqa: E402
from PIL import Image, ImageDraw  # noqa: E402
from viewing.camera import Camera  # noqa: E402

SCHEMA = Draft202012Validator(json.loads((PART / "description" / "keyboard-1.schema.json").read_text()),
                              format_checker=FormatChecker())
# Built references only: a board still being read has its layout and no model yet.
BOARDS = sorted(b for b in (PART / "eval" / "references" / "boards").iterdir() if (b / "model.glb").exists())
# Private gold photos (no open licence, never committed): their models are built without the photo.
PRIVATE = {e["id"] for e in json.loads((PART / "eval" / "gold" / "gold.json").read_text()).get("private", [])}
B = None


def setUpModule():
    global B
    B = Builder()


def tearDownModule():
    B.close()


class DescriptionsBuild(unittest.TestCase):
    def test_every_description_is_keyboard_1(self):
        for board in BOARDS:
            with self.subTest(board=board.name):
                kb = json.loads((board / "reference.json").read_text())["keyboard"]
                errors = [f"{'/'.join(map(str, e.path))}: {e.message}" for e in SCHEMA.iter_errors(kb)]
                self.assertEqual(errors, [])

    def test_the_description_alone_rebuilds_the_model(self):
        """The description, plus the photo and its fitted camera (for the case's decals, whose
        pixels come from the photo), rebuilds the model byte for byte."""
        for board in BOARDS:
            with self.subTest(board=board.name):
                ref = json.loads((board / "reference.json").read_text())
                kb = ref["keyboard"]
                photo = None if board.name in PRIVATE else Image.open(PART / "eval" / "gold" / "photos" / f"{board.name}.jpg").convert("RGB")
                glb = B.build(kb, photo=photo, camera=ref["camera"]).glb
                self.assertTrue(glb == (board / "model.glb").read_bytes(),
                                "the model built from reference.json's keyboard differs from model.glb")

    def test_the_photo_lands_only_on_special_caps(self):
        """The photo's print goes onto a cap only when the description calls the cap special (here a
        sticker in `marks`), only onto that cap's top, and normal caps keep their drawn legends, even
        with the same sticker in the photo."""
        board = PART / "eval" / "references" / "boards" / "logitech-k835-norwegian"
        ref = json.loads((board / "reference.json").read_text())
        camera = Camera.from_json(ref["camera"])
        photo = Image.open(PART / "eval" / "gold" / "photos" / f"{board.name}.jpg").convert("RGB")
        kb = copy.deepcopy(ref["keyboard"])
        i = next(n for n, k in enumerate(kb["keys"]) if (k.get("legend") or {}).get("main") == "G")
        b = B.build(kb, photo=photo, camera=ref["camera"], mesh=True)
        points, tris, mats = b.points, b.tris, b.mats
        top = [t for t, m, key in zip(tris, mats, b.key_ids) if key == i and m == "keys"]
        v = points[np.array(top).ravel()]
        top_z = v[:, 2].max()
        cx, cy = v[:, 0].mean(), v[:, 1].mean()
        square = np.array([[cx + dx, cy + dy, top_z] for dx in np.linspace(-3, 3, 13) for dy in np.linspace(-3, 3, 13)])
        px, _ = camera.project(square)
        stickered = photo.copy()                             # a magenta sticker on G's cap in the photo
        draw = ImageDraw.Draw(stickered)
        draw.polygon([tuple(p) for p in px[[0, 12, 168, 156]]], fill=(230, 20, 200))

        def skins(desc):
            return [sk["label"] for sk in B.build(desc, photo=stickered, camera=ref["camera"], parts=True).parts["skins"]]

        self.assertEqual(skins(kb), [], "a normal cap took the photo")
        kb["keys"][i]["marks"] = [{"kind": "sticker", "colour": "#e614c8"}]
        self.assertEqual(skins(kb), [f"skin:key:{i}"], "the sticker's cap, and only it, takes the photo")
        b2 = B.build(kb, photo=stickered, camera=ref["camera"], mesh=True)
        skin = b2.points[b2.tris[np.array(b2.groups) == f"skin:key:{i}"].ravel()]
        self.assertTrue((skin[:, 0] >= v[:, 0].min() - 1e-6).all() and (skin[:, 0] <= v[:, 0].max() + 1e-6).all()
                        and (skin[:, 1] >= v[:, 1].min() - 1e-6).all() and (skin[:, 1] <= v[:, 1].max() + 1e-6).all(),
                        "the skin reaches past its cap's top")

    def test_a_sparse_description_still_builds_and_animates(self):
        """What a reader may leave out (internals, border, depth, heights, cap shape, legend
        arrangements, provenance) falls back to defaults: still every key, switch and beat."""
        for board in BOARDS:
            with self.subTest(board=board.name):
                kb = json.loads((board / "reference.json").read_text())["keyboard"]
                for field in ("internals", "provenance"):
                    kb.pop(field, None)
                for field in ("bezelMm", "keySinkMm", "heightMm", "cornerRadiusMm"):
                    kb["case"].pop(field, None)
                kb["keycaps"].pop("profileGeometry", None)
                for key in kb["keys"]:
                    (key.get("legend") or {}).pop("layout", None)
                gltf = glb_json(B.build(kb).glb)
                names = {n.get("name") for n in gltf["nodes"]}
                state = [key.get("state", "complete") for key in kb["keys"]]   # a pulled cap or switch has no node
                self.assertTrue(all((f"key-{i}" in names or s in ("cap-missing", "switch-missing", "empty"))
                                    and (f"switch-{i}" in names or s in ("switch-missing", "empty")) for i, s in enumerate(state)))
                assembly = gltf["scenes"][0]["extras"]["assembly"]
                beats = [b["part"] for b in assembly["beats"]]
                self.assertTrue({"plan", "case", "switches", "keys", "anatomy", "assemble"} <= set(beats) and beats[-1] == "done")
                self.assertGreater(assembly["durationS"], 3)
                self.assertEqual([a["name"] for a in gltf["animations"]], ["build"])
                self.assertTrue(all(c["target"]["node"] < len(gltf["nodes"]) for c in gltf["animations"][0]["channels"]))

    def test_keys_and_form_alone_build(self):
        """The least a description can say and still be built: its keys (with legends) and its
        form. Every colour, size and the mechanism come from the defaults."""
        kb = json.loads((BOARDS[0] / "reference.json").read_text())["keyboard"]
        bare = {"schema": "keyboard/1", "form": kb["form"], "layout": kb["layout"],
                "keys": [{f: k[f] for f in ("x", "y", "w", "h", "x2", "y2", "w2", "h2", "legend") if f in k} for k in kb["keys"]]}
        gltf = glb_json(B.build(bare).glb)
        self.assertEqual(sum(1 for n in gltf["nodes"] if n.get("name", "").startswith("key-")), len(bare["keys"]))
        expected = "scissor-membrane" if bare["form"].get("height") == "chiclet" else "mx-plate-pcb"   # the default chain's form step
        self.assertEqual(gltf["scenes"][0]["extras"]["assembly"]["internals"], expected)

    def test_key_states_are_built_as_described(self):
        """cap-missing shows the switch, switch-missing leaves the hole, empty is nothing, pressed
        sits a key's travel lower; the animation only moves what is there."""
        kb = json.loads((BOARDS[0] / "reference.json").read_text())["keyboard"]
        plain = glb_json(B.build(copy.deepcopy(kb)).glb)
        kb["keys"][10]["state"], kb["keys"][11]["state"], kb["keys"][12]["state"] = "cap-missing", "switch-missing", "empty"
        kb["keys"][13]["pressed"] = True
        pressed = B.build(kb, parts=True)
        gltf = glb_json(pressed.glb)
        names = {n.get("name") for n in gltf["nodes"]}
        self.assertNotIn("key-10", names)
        self.assertIn("switch-10", names)
        self.assertFalse({"key-11", "switch-11", "key-12", "switch-12"} & names)
        y = lambda g, name: next(n for n in g["nodes"] if n.get("name") == name)["translation"][1]
        self.assertAlmostEqual((y(plain, "key-13") - y(gltf, "key-13")) * 1000, pressed.parts["travelMm"], places=3)
        animated = {gltf["nodes"][c["target"]["node"]].get("name") for c in gltf["animations"][0]["channels"]}
        self.assertFalse({"key-10", "key-11", "key-12", "switch-11", "switch-12"} & animated)

    def test_colours_follow_the_roles(self):
        """A key with no colour of its own takes its role's group, else the fallback chain."""
        key_colours = lambda kb, key: tuple(B.call({"op": "keyColours", "description": kb, "key": key})["colours"])
        kb = {"keycaps": {"colourway": {"alpha": {"cap": "#ffffff", "legend": "#000000"},
                                        "modifier": {"cap": "#555555", "legend": "#eeeeee"},
                                        "accent": {"cap": "#cc0000"}}}}
        self.assertEqual(key_colours(kb, {"role": "alpha"}), ("#ffffff", "#000000"))
        self.assertEqual(key_colours(kb, {"role": "function"}), ("#555555", "#eeeeee"))
        self.assertEqual(key_colours(kb, {"role": "space"}), ("#555555", "#eeeeee"))
        self.assertEqual(key_colours(kb, {"role": "accent"}), ("#cc0000", "#000000"))
        self.assertEqual(key_colours(kb, {"role": "nav", "colour": {"cap": "#123456"}}), ("#123456", "#eeeeee"))
        self.assertEqual(key_colours(kb, {}), ("#ffffff", "#000000"))


def glb_json(data):
    n = struct.unpack("<I", data[12:16])[0]
    return json.loads(data[20:20 + n])


if __name__ == "__main__":
    unittest.main()
