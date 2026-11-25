"""Split halves placed by their fit (eval/end-to-end/split_place.py): the rigid move found per half lays its points on
their targets through the camera. No torch, no builder.

    python3 keyboard-from-photo/tests/test_split_place.py
"""

import sys
import unittest
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "eval" / "end-to-end"))
import split_place  # noqa: E402


class TopDown:
    """A camera straight above: 2 px per mm, the origin at (100, 50), y down the photo."""
    def project(self, X):
        X = np.asarray(X, float)
        return np.c_[100 + 2 * X[:, 0], 50 - 2 * X[:, 1]], np.ones(len(X))


def grid():
    xs, ys = np.meshgrid(np.arange(6) * 19.05, np.arange(4) * 19.05)
    return np.c_[xs.ravel(), ys.ravel(), np.full(xs.size, 10.0)]


class SplitPlace(unittest.TestCase):
    def test_finds_turn_and_shift(self):
        P, cam = grid(), TopDown()
        t, d = np.radians(-27.0), np.array([40.0, -12.0])
        c = P[:, :2].mean(0)
        moved = np.c_[(split_place._rot(t) @ (P[:, :2] - c).T).T + c + d, P[:, 2]]
        got_t, got_c, got_d, px = split_place.half_move(cam, P, cam.project(moved)[0])
        self.assertAlmostEqual(np.degrees(got_t), -27.0, places=2)
        np.testing.assert_allclose(got_d, d, atol=0.01)
        self.assertLess(px, 0.01)

    def test_straight_half_stays(self):
        P, cam = grid(), TopDown()
        t, _, d, px = split_place.half_move(cam, P, cam.project(P)[0])
        self.assertAlmostEqual(t, 0.0, places=4)
        np.testing.assert_allclose(d, [0, 0], atol=1e-3)


if __name__ == "__main__":
    unittest.main()
