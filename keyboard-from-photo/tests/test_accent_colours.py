"""Accent caps from the key reader's per-key colours (eval/end-to-end/accent_colours.py): a group of plainly other-
coloured keys is taken, shading on one colour and a lone misread are not, and the colour is moved by the shading's offset.

    mug-from-photo/training/.venv/bin/python keyboard-from-photo/tests/test_accent_colours.py
"""

import sys
import unittest
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "eval" / "end-to-end"))
import accent_colours as ac  # noqa: E402


class Accents(unittest.TestCase):
    def test_honey_group_on_cream(self):
        reads = {i: "#d2cdc2" for i in range(40)}           # cream caps, read darker than they are
        reads.update({40: "#d3741f", 41: "#d07a25", 42: "#cf7020"})   # honey Esc, Enter, arrows
        got = ac.accents(reads, "#e9e8e8")
        self.assertEqual(sorted(got), [40, 41, 42])
        c = ac.rgb(got[40])
        self.assertGreater(c[0], ac.rgb("#d3741f")[0])        # lifted by the shading's offset
        self.assertGreater(c[0] - c[2], 0.3)                  # still honey

    def test_shading_and_lone_misread_left(self):
        rng = np.random.default_rng(0)
        reads = {i: ac.hexof(np.array([0.85, 0.62, 0.35]) * rng.uniform(0.55, 1.05)) for i in range(60)}   # yellow, shaded
        reads[60] = "#2fc0d0"                                 # one cyan read: a misread, not a group
        self.assertEqual(ac.accents(reads, "#e8b830"), {})

    def test_two_tone_is_not_accents(self):
        reads = {i: "#303030" for i in range(30)}
        reads.update({30 + i: "#2fa0e0" for i in range(30)})  # half the board blue: the board's own colour
        self.assertEqual(ac.accents(reads, "#303030"), {})


if __name__ == "__main__":
    unittest.main()
