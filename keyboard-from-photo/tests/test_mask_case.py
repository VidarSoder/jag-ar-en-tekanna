"""The case shaped by step 1's mask (eval/end-to-end/mask_case.py): the mask laid on the case top's plane through the
camera, the layout frame found from the keys, the raster's outline as keyboard/1's outlineMm, the walls' overshoot
taken off, and the choice (kept only when it agrees better; boards of several bodies left alone). No torch, no
builder: a pinhole looking straight down and a stand-in for the build.

    mug-from-photo/training/.venv/bin/python keyboard-from-photo/tests/test_mask_case.py
"""

import sys
import unittest
from pathlib import Path

import numpy as np

PART = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PART / "eval" / "end-to-end"))
import mask_case  # noqa: E402

PITCH = 19.05


class Down:
    """A pinhole straight above the case at z = 1000 mm, 1 px per mm on the case top (z 20), world y up the photo."""

    def __init__(self, size=(600, 400), shift=(0.0, 0.0, 0.0)):
        self.W, self.H = size
        self.f, self.rotvec, self.k1 = 980.0, np.zeros(3), 0.0
        self.t, self.R = np.asarray(shift, float), np.eye(3)

    def project(self, X):
        X = np.asarray(X, float) - self.t
        z = 1000.0 - X[:, 2]
        return np.c_[50 + X[:, 0] * self.f / z, self.H - 50 - X[:, 1] * self.f / z], z


class Built:
    """What the builder returns that mask_case reads: each key's index, pivot (world mm) and size."""

    def __init__(self, keys):
        self.parts = {"keys": keys}


def board(cols=10, rows=4, x0=10.0, y0=10.0):
    """A full description of a grid of 1 u keys and its built keys, the case's back-left at world (0, D)."""
    keys, parts = [], []
    D = rows * PITCH + 2 * y0
    for r in range(rows):
        for c in range(cols):
            keys.append({"x": c, "y": r, "w": 1, "h": 1})
            parts.append({"index": len(parts), "pivotMm": [x0 + (c + 0.5) * PITCH, D - y0 - (r + 0.5) * PITCH, 20.0],
                          "sizeMm": [18.0, 18.0]})
    return {"keys": keys, "case": {}}, Built(parts), (cols * PITCH + 2 * x0, D, 20.0, 20.0)


class MaskCase(unittest.TestCase):
    def test_plane_and_frame(self):
        full, built, case = board()
        cam = Down()
        mask = np.zeros((cam.H, cam.W), bool)
        mask[cam.H - 50 - 120:cam.H - 50 + 10, 40:270] = True     # world x -10..220, y -10..120 (px 1 per mm)
        xs, ys = mask_case.grid(case)
        plane = mask_case.on_plane(mask, cam, case, xs, ys)
        on = np.argwhere(plane)
        self.assertAlmostEqual(xs[on[:, 1].min()], -10, delta=1.5)
        self.assertAlmostEqual(xs[on[:, 1].max()], 219, delta=1.5)
        self.assertAlmostEqual(ys[on[:, 0].min()], -10, delta=1.5)
        x0, y0 = mask_case.frame_of(full, built)                   # world x = layout x - x0, world y = y0 - layout y
        self.assertAlmostEqual(x0, -10.0, places=6)
        self.assertAlmostEqual(y0, case[1] - 10.0, places=6)
        outline = mask_case.polygon(mask_case.solid(plane), xs, ys, (x0, y0))
        lx, ly = np.array(outline)[:, 0], np.array(outline)[:, 1]
        self.assertAlmostEqual(lx.min(), -20.0, delta=1.5)          # 10 mm left of the case, 20 left of the keys
        self.assertAlmostEqual(lx.max(), 209.0, delta=1.5)
        self.assertAlmostEqual(ly.max(), case[1] - 10.0 + 10.0, delta=1.5)   # world y -10: the layout's y0 + 10
        self.assertLessEqual(len(outline), mask_case.MAX_POINTS)

    def test_footprints_cover_every_key(self):
        _, built, case = board()
        xs, ys = mask_case.grid(case)
        feet = mask_case.footprints(built, xs, ys)
        for k in built.parts["keys"]:
            col, row = np.searchsorted(xs, k["pivotMm"][0]), np.searchsorted(ys, k["pivotMm"][1])
            self.assertTrue(feet[row, col])

    def test_overshoot_taken_off(self):
        """Drawn 6 mm wider than the mask all round: the corrected raster is the mask less 6 mm."""
        m = np.zeros((100, 160), bool)
        m[20:80, 20:140] = True
        drawn = np.zeros_like(m)
        drawn[14:86, 14:146] = True
        fixed = mask_case.solid((2 * mask_case.signed(m) - mask_case.signed(drawn)) > 0)
        rows, cols = np.argwhere(fixed)[:, 0], np.argwhere(fixed)[:, 1]
        self.assertEqual((rows.min(), rows.max(), cols.min(), cols.max()), (26, 73, 26, 133))

    def test_kept_only_when_better(self):
        full, built, case = board()
        cam = Down()
        mask = np.zeros((cam.H, cam.W), bool)
        mask[cam.H - 50 - 96:cam.H - 50, 60:260] = True
        drawn = lambda b, c: mask.copy()                           # noqa: E731 - the library's case already is the mask
        got = mask_case.shape(full, built, cam, case, mask, lambda kb: built, drawn, lambda *a: Down())
        self.assertFalse(got["how"]["kept"])
        self.assertNotIn("description", got)
        split = {**full, "bodies": [{"id": "left"}, {"id": "right"}]}
        self.assertIsNone(mask_case.shape(split, built, cam, case, mask, lambda kb: built, drawn, lambda *a: Down()))

    def test_rect_and_smooth_take_off_the_teeth(self):
        """A slab whose mask edge has 4 mm teeth and a bite: the rounded rectangle is the slab, the smoothed raster has
        no teeth left, and neither leaves a key off its case."""
        r = np.zeros((120, 260), bool)
        r[20:100, 20:240] = True
        r[96:100, 20:240:6] = False                                 # teeth along the front
        r[96:100, 21:240:6] = False
        r[85:100, 100:140] = False                                  # a bite the mask fell short
        keys = np.zeros_like(r)
        keys[30:90, 30:230] = True
        box = mask_case.rounded_rect(r, keys)
        rows, cols = np.argwhere(box)[:, 0], np.argwhere(box)[:, 1]
        self.assertEqual((rows.min(), cols.min(), cols.max()), (20, 20, 239))
        self.assertIn(rows.max(), (98, 99))                         # the front where the edge is half full, not the bite
        self.assertTrue(box[keys].all())
        sm = mask_case.smooth(r) | keys
        front = [np.flatnonzero(sm[:, c]).max() for c in range(30, 90)]
        self.assertLessEqual(max(front) - min(front), 1)            # teeth gone along the unbitten front

    @unittest.skipUnless("rect" in mask_case.KINDS, "CASE_KINDS without the rectangle")
    def test_simplest_close_try_kept(self):
        """The rectangle, drawn within SIMPLER of the best try's agreement, is kept over the shapes that agree a hair
        better."""
        full, built, case = board()
        cam = Down()
        mask = np.zeros((cam.H, cam.W), bool)
        mask[cam.H - 50 - 100:cam.H - 50 + 5, 45:255] = True
        mask[cam.H - 50 + 2:cam.H - 50 + 5, 45:255:5] = False       # a ragged front edge
        drawn = {"n": 0}

        def draw(b, c):                                             # library: far off; each later try: a little closer
            drawn["n"] += 1
            out = np.zeros_like(mask)
            out[cam.H - 50 - 100:cam.H - 50 + 5, 45:255 - (60 if drawn["n"] == 1 else 2 * (5 - drawn["n"]))] = True
            return out
        got = mask_case.shape(full, built, cam, case, mask, lambda kb: built, draw, lambda *a: Down())
        self.assertTrue(got["how"]["kept"])
        self.assertEqual(got["how"]["kinds"][got["how"]["chosen"]], "rect")
        self.assertEqual(len(got["silhouettes"]), len(got["how"]["iou"]))

    @unittest.skipUnless("rect" in mask_case.KINDS and "smooth" in mask_case.KINDS, "CASE_KINDS without both shapes")
    def test_gate_on_the_best_try(self):
        """Library 0.90, rectangle 0.917, smoothed 0.93: the best clears GAIN, so the mask's shape is kept, and the
        rectangle, within SIMPLER of it, is the one built."""
        full, built, case = board()
        cam = Down()
        mask = np.zeros((cam.H, cam.W), bool)
        mask[:100, :1000 // 1] = True
        agree = iter([0.90, 0.917, 0.93, 0.917, 0.93])
        real_iou = mask_case.iou
        try:
            mask_case.iou = lambda a, b: next(agree) if b is mask else real_iou(a, b)   # noqa: E731 - each drawn try in turn
            got = mask_case.shape(full, built, cam, case, mask, lambda kb: built, lambda b, c: mask.copy(), lambda *a: Down())
        finally:
            mask_case.iou = real_iou
        self.assertTrue(got["how"]["kept"])
        self.assertEqual(got["how"]["kinds"][got["how"]["chosen"]], "rect")
        self.assertEqual(len(got["how"]["outlines"]), len(got["how"]["iou"]))
        self.assertIsNone(got["how"]["outlines"][0])


if __name__ == "__main__":
    unittest.main()
