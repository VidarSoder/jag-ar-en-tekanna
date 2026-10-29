"""Every 3D reference's description is a valid keyboard/1 and, alone, rebuilds its model byte for
byte (with the photo and its camera, for the case's decals): the case, every key and legend, the
colours, the decals, the internals and the build animation. So the
reading model only has to output keyboard/1 to get exactly this result. And a description shaped
like a reader's (fields left out, keys missing or held down, colours by role) still builds a whole
keyboard that animates, each key as the description says.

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
from building import internals  # noqa: E402
from building.from_description import key_colours, to_ref  # noqa: E402
from building.glb import to_glb  # noqa: E402
from building.model import build  # noqa: E402
from PIL import Image  # noqa: E402
from viewing.camera import Camera  # noqa: E402

SCHEMA = Draft202012Validator(json.loads((PART / "description" / "keyboard-1.schema.json").read_text()),
                              format_checker=FormatChecker())
BOARDS = sorted((PART / "eval" / "references" / "boards").iterdir())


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
                photo = Image.open(PART / "eval" / "gold" / "photos" / f"{board.name}.jpg").convert("RGB")
                points, tris, mats, uvs, atlas = build(to_ref(kb, photo=photo, camera=Camera.from_json(ref["camera"])))
                glb = to_glb(points, tris, mats, kb["case"]["colour"], kb["case"].get("finish", "matte"),
                             uvs=uvs, atlas=atlas, parts=build.parts)
                self.assertTrue(glb == (board / "model.glb").read_bytes(),
                                "the model built from reference.json's keyboard differs from model.glb")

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
                gltf = glb_json(*built(kb))
                names = {n.get("name") for n in gltf["nodes"]}
                self.assertTrue(all(f"key-{i}" in names and f"switch-{i}" in names for i in range(len(kb["keys"]))))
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
        points, tris, mats, uvs, atlas = build(to_ref(bare))
        data = to_glb(points, tris, mats, "#808080", uvs=uvs, atlas=atlas, parts=build.parts)
        n = struct.unpack("<I", data[12:16])[0]
        gltf = json.loads(data[20:20 + n])
        self.assertEqual(sum(1 for n in gltf["nodes"] if n.get("name", "").startswith("key-")), len(bare["keys"]))
        expected = "scissor-membrane" if bare["form"].get("height") == "chiclet" else "mx-plate-pcb"   # the default chain's form step
        self.assertEqual(gltf["scenes"][0]["extras"]["assembly"]["internals"], expected)

    def test_key_states_are_built_as_described(self):
        """cap-missing shows the switch, switch-missing leaves the hole, empty is nothing, pressed
        sits a key's travel lower; the animation only moves what is there."""
        kb = json.loads((BOARDS[0] / "reference.json").read_text())["keyboard"]
        plain = glb_json(*built(copy.deepcopy(kb)))
        kb["keys"][10]["state"], kb["keys"][11]["state"], kb["keys"][12]["state"] = "cap-missing", "switch-missing", "empty"
        kb["keys"][13]["pressed"] = True
        gltf = glb_json(*built(kb))
        names = {n.get("name") for n in gltf["nodes"]}
        self.assertNotIn("key-10", names)
        self.assertIn("switch-10", names)
        self.assertFalse({"key-11", "switch-11", "key-12", "switch-12"} & names)
        y = lambda g, name: next(n for n in g["nodes"] if n.get("name") == name)["translation"][1]
        build = internals.build_name({"keyboard": kb})
        self.assertAlmostEqual((y(plain, "key-13") - y(gltf, "key-13")) * 1000, internals.TRAVEL[build], places=3)
        animated = {gltf["nodes"][c["target"]["node"]].get("name") for c in gltf["animations"][0]["channels"]}
        self.assertFalse({"key-10", "key-11", "key-12", "switch-11", "switch-12"} & animated)

    def test_colours_follow_the_roles(self):
        """A key with no colour of its own takes its role's group, else the fallback chain."""
        kb = {"keycaps": {"colourway": {"alpha": {"cap": "#ffffff", "legend": "#000000"},
                                        "modifier": {"cap": "#555555", "legend": "#eeeeee"},
                                        "accent": {"cap": "#cc0000"}}}}
        self.assertEqual(key_colours(kb, {"role": "alpha"}), ("#ffffff", "#000000"))
        self.assertEqual(key_colours(kb, {"role": "function"}), ("#555555", "#eeeeee"))
        self.assertEqual(key_colours(kb, {"role": "space"}), ("#555555", "#eeeeee"))
        self.assertEqual(key_colours(kb, {"role": "accent"}), ("#cc0000", "#000000"))
        self.assertEqual(key_colours(kb, {"role": "nav", "colour": {"cap": "#123456"}}), ("#123456", "#eeeeee"))
        self.assertEqual(key_colours(kb, {}), ("#ffffff", "#000000"))


def built(kb):
    points, tris, mats, uvs, atlas = build(to_ref(kb))
    return points, tris, mats, uvs, atlas, build.parts, kb


def glb_json(points, tris, mats, uvs, atlas, parts, kb):
    data = to_glb(points, tris, mats, kb["case"]["colour"], kb["case"].get("finish", "matte"), uvs=uvs, atlas=atlas, parts=parts)
    n = struct.unpack("<I", data[12:16])[0]
    return json.loads(data[20:20 + n])


if __name__ == "__main__":
    unittest.main()
