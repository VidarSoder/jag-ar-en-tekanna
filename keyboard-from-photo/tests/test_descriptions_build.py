"""Every 3D reference's description is a valid keyboard/1 and, alone, rebuilds its model byte for
byte: the case, every key and legend, the colours, the internals and the build animation. So the
reading model only has to output keyboard/1 to get exactly this result.

    mug-from-photo/training/.venv/bin/python keyboard-from-photo/tests/test_descriptions_build.py
"""

import json
import sys
import unittest
from pathlib import Path

from jsonschema import Draft202012Validator, FormatChecker

PART = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PART / "eval" / "references"))
from building.from_description import to_ref  # noqa: E402
from building.glb import to_glb  # noqa: E402
from building.model import build  # noqa: E402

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
        for board in BOARDS:
            with self.subTest(board=board.name):
                kb = json.loads((board / "reference.json").read_text())["keyboard"]
                points, tris, mats, uvs, atlas = build(to_ref(kb))
                glb = to_glb(points, tris, mats, kb["case"]["colour"], kb["case"].get("finish", "matte"),
                             uvs=uvs, atlas=atlas, parts=build.parts)
                self.assertTrue(glb == (board / "model.glb").read_bytes(),
                                "the model built from reference.json's keyboard differs from model.glb")


if __name__ == "__main__":
    unittest.main()
