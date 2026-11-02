import importlib.util
import sys
import unittest
from pathlib import Path

import numpy as np

READER = Path(__file__).resolve().parents[1] / "training" / "reader"
sys.path.insert(0, str(READER))
SPEC = importlib.util.spec_from_file_location("train_reader", READER / "train-reader.py")
train_reader = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(train_reader)


def fractions(weight, sizes):
    ends = np.cumsum([0, *sizes])
    return [weight[s:e].sum() / weight.sum() for s, e in zip(ends, ends[1:])]


class SharesTest(unittest.TestCase):
    def test_a_shared_set_gets_its_fraction_and_the_rest_split_by_size(self):
        sizes = [30000, 960, 106500]
        weight = train_reader.shared([np.ones(n) for n in sizes], {1: 0.1})
        got = fractions(weight, sizes)
        self.assertAlmostEqual(got[1], 0.1)
        self.assertAlmostEqual(got[0] / got[2], 30000 / 106500)

    def test_no_shares_leaves_the_weights_as_they_are(self):
        weights = [np.array([1.0, 3.0]), np.ones(4)]
        np.testing.assert_allclose(train_reader.shared(weights, {}), [1, 3, 1, 1, 1, 1])

    def test_balance_inside_a_set_is_kept(self):
        weights = [np.array([1.0, 3.0]), np.array([2.0, 6.0])]
        weight = train_reader.shared(weights, {1: 0.5})
        self.assertAlmostEqual(weight[3] / weight[2], 3)
        self.assertAlmostEqual(fractions(weight, [2, 2])[1], 0.5)

    def test_shares_of_one_or_more_are_refused(self):
        with self.assertRaises(AssertionError):
            train_reader.shared([np.ones(2), np.ones(2)], {1: 1.0})


if __name__ == "__main__":
    unittest.main()
