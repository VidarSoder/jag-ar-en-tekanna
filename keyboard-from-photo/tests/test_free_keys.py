"""The free key array's geometry (eval/end-to-end/free_keys.py): cap tops laid on the board and back, sizes snapped
as keys are made, rows, the pitch measured on the keys (turned or not), twisted corners told apart, and a frame made
from the keys alone.

    mug-from-photo/training/.venv/bin/python keyboard-from-photo/tests/test_free_keys.py
"""

import math
import sys
import unittest
from pathlib import Path

import numpy as np

PART = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PART / "eval" / "end-to-end"))
import chain  # noqa: E402
import free_keys  # noqa: E402
from aligner import GAP_U, PITCH_MM  # noqa: E402


def grid(cols=10, rows=4, pitch=PITCH_MM, turn=0.0, origin=(30.0, 20.0)):
    """Laid keys (as lay() leaves them) of a straight grid of 1 u keys: centre (mm), top width and depth, turn."""
    t = math.radians(turn)
    rot = np.array([[math.cos(t), -math.sin(t)], [math.sin(t), math.cos(t)]])
    top = (1 - GAP_U) * pitch
    return [{"centre": np.asarray(origin) + rot @ [c * pitch, -r * pitch], "w": top, "d": top, "turn": turn, "sure": 0.9}
            for r in range(rows) for c in range(cols)]


class Geometry(unittest.TestCase):
    def test_snapped(self):
        self.assertEqual(free_keys.snapped(1.04, free_keys.SIZES_U), 1)
        self.assertEqual(free_keys.snapped(2.2, free_keys.SIZES_U), 2.25)
        self.assertEqual(free_keys.snapped(6.2, free_keys.SIZES_U), 6.25)
        self.assertEqual(free_keys.snapped(4.1, free_keys.SIZES_U), 4.0)      # no key size near: the nearest quarter
        self.assertEqual(free_keys.snapped(1.9, free_keys.HEIGHTS_U), 2)

    def test_rows(self):
        keys = [{"cy": v} for v in (0.0, 0.08, 0.12, 1.0, 1.05)]
        free_keys.rows(keys)
        self.assertEqual({k["cy"] for k in keys[:3]}, {0.08})
        self.assertEqual({k["cy"] for k in keys[3:]}, {1.025})
        staggered = [{"cy": v} for v in (0.0, 0.09, 0.18, 0.27, 0.36)]      # a column stagger, taller than a row's line
        free_keys.rows(staggered)
        self.assertEqual([k["cy"] for k in staggered], [0.0, 0.09, 0.18, 0.27, 0.36])
        turned = [{"cy": 0.0, "r": 10}, {"cy": 0.05}]
        free_keys.rows(turned)
        self.assertEqual(turned[0]["cy"], 0.0)

    def test_pitch(self):
        for pitch, turn in ((PITCH_MM, 0.0), (15.0, 0.0), (PITCH_MM, 12.0)):
            px, py = free_keys.pitch_of(grid(pitch=pitch, turn=turn))
            self.assertAlmostEqual(px, pitch, delta=0.01)
            self.assertAlmostEqual(py, pitch, delta=0.01)
        column = grid()                                       # every other column 0.4 u lower: a column stagger
        for k in column:
            if round((k["centre"][0] - 30) / PITCH_MM) % 2:
                k["centre"] = k["centre"] - [0, 0.4 * PITCH_MM]
        self.assertAlmostEqual(free_keys.pitch_of(column)[0], PITCH_MM, delta=0.01)

    def test_footprint(self):
        for turn in (0.0, 8.0, -20.0):
            t = math.radians(turn)
            rot = np.array([[math.cos(t), -math.sin(t)], [math.sin(t), math.cos(t)]])
            corners = np.array([[-15, 6], [15, 6], [15, -6], [-15, -6]], float) @ rot.T + [100, 50]
            centre, w, d, got = free_keys.footprint(np.c_[corners, np.zeros(4)])
            np.testing.assert_allclose(centre, [100, 50], atol=1e-9)
            self.assertAlmostEqual(w, 30, places=6)
            self.assertAlmostEqual(d, 12, places=6)
            self.assertAlmostEqual(got, turn, places=6)

    def test_on_plane(self):
        corners = [[200, 150], [1100, 180], [1150, 700], [150, 650]]
        case = (360.0, 140.0, 18.0, 26.0)
        cam, _ = chain.camera_from_corners(corners, case, (1300, 900))
        plane = (0.0, (case[3] - case[2]) / case[1], case[2] + 8.0)
        world = np.array([[50.0, 30.0], [300.0, 120.0], [180.0, 70.0]])
        world = np.c_[world, plane[1] * world[:, 1] + plane[2]]
        px, _ = cam.project(world)
        np.testing.assert_allclose(free_keys.on_plane(cam, px, plane), world, atol=1e-6)

    def test_convex(self):
        self.assertTrue(free_keys.convex([[0, 0], [10, 0], [10, 5], [0, 5]]))
        self.assertFalse(free_keys.convex([[0, 0], [10, 5], [10, 0], [0, 5]]))   # twisted

    def test_corners_from_keys(self):
        t = math.radians(15)                                  # photo px per u: 40 across, 30 down, turned 15 degrees
        A = np.array([[math.cos(t), -math.sin(t)], [math.sin(t), math.cos(t)]]) @ np.diag([40.0, 30.0])
        o = np.array([500.0, 400.0])
        found = []
        for r in range(4):
            for c in range(12):
                lo, hi = GAP_U / 2, 1 - GAP_U / 2
                quad = [o + A @ [c + x, r + y] for x, y in ((lo, lo), (hi, lo), (hi, hi), (lo, hi))]
                found.append({"quad": np.array(quad)})
        corners, (W, D) = free_keys.corners_from_keys(found)
        b = free_keys.BORDER_U
        want = [o + A @ [u, v] for u, v in ((-b, -b), (12 + b, -b), (12 + b, 4 + b), (-b, 4 + b))]
        np.testing.assert_allclose(corners, want, atol=1e-6)
        self.assertAlmostEqual(W, (12 + 2 * b) * PITCH_MM, places=6)
        self.assertAlmostEqual(D, (4 + 2 * b) * PITCH_MM, places=6)

    def test_dedupe(self):
        keys = grid(cols=3, rows=1)
        second = {**keys[1], "centre": keys[1]["centre"] + [2.0, 0.0], "sure": 0.5}   # a second peak on one cap
        self.assertEqual(len(free_keys.dedupe(keys + [second])), 3)


if __name__ == "__main__":
    unittest.main()
