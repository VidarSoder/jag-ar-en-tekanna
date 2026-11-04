"""train-reader.py on several GPUs (torchrun): what can be checked without one.

    mug-from-photo/training/.venv/bin/python keyboard-from-photo/tests/test_reader_ddp.py
"""

import importlib.util
import os
import sys
import unittest
from pathlib import Path
from unittest import mock

import numpy as np
import torch

READER = Path(__file__).resolve().parents[1] / "training" / "reader"
sys.path.insert(0, str(READER))
SPEC = importlib.util.spec_from_file_location("train_reader", READER / "train-reader.py")
train_reader = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(train_reader)

from model import ReaderNet  # noqa: E402
from vocab import COLOURS, VOCAB  # noqa: E402


def draws(weights, n, world, seed=0, epoch=0):
    out = []
    for rank in range(world):
        sampler = train_reader.DistributedWeightedSampler(weights, n, rank, world, seed=seed)
        sampler.set_epoch(epoch)
        out.append(list(sampler))
    return out


class DistributedWeightedSamplerTest(unittest.TestCase):
    def test_the_ranks_split_one_draw_between_them(self):
        weights = np.random.default_rng(0).random(500)
        parts = draws(weights, 1000, 4)
        self.assertEqual({len(p) for p in parts}, {250})
        whole = train_reader.DistributedWeightedSampler(weights, 1000, 0, 1)
        interleaved = [parts[i % 4][i // 4] for i in range(1000)]
        self.assertEqual(interleaved, list(whole))   # every draw goes to exactly one rank, none twice

    def test_every_rank_gets_the_same_count_when_the_draws_do_not_divide(self):
        parts = draws(np.ones(10), 1001, 4)
        self.assertEqual({len(p) for p in parts}, {251})

    def test_the_weights_proportions_hold_on_every_rank(self):
        sizes = [3000, 100, 2000]                      # a small set shared 0.2, as --share does
        weight = train_reader.shared([np.ones(n) for n in sizes], {1: 0.2})
        ends = np.cumsum([0, *sizes])
        want = [weight[s:e].sum() / weight.sum() for s, e in zip(ends, ends[1:])]
        for part in draws(weight, 200000, 4):
            got = np.histogram(part, bins=ends)[0] / len(part)
            np.testing.assert_allclose(got, want, atol=0.01)

    def test_a_new_epoch_draws_anew_and_the_same_epoch_again(self):
        weights = np.ones(1000)
        self.assertNotEqual(draws(weights, 400, 2, epoch=0), draws(weights, 400, 2, epoch=1))
        self.assertEqual(draws(weights, 400, 2, epoch=3), draws(weights, 400, 2, epoch=3))
        self.assertNotEqual(draws(weights, 400, 2, seed=1), draws(weights, 400, 2, seed=2))


class DistributedTest(unittest.TestCase):
    def test_torchrun_is_told_by_its_environment(self):
        with mock.patch.dict(os.environ, {}, clear=True):
            self.assertIsNone(train_reader.distributed())
        with mock.patch.dict(os.environ, {"LOCAL_RANK": "1", "RANK": "3", "WORLD_SIZE": "4"}):
            self.assertEqual(train_reader.distributed(), (3, 1, 4))

    def test_lr_scales(self):
        self.assertEqual([train_reader.LR_SCALES[k](4) for k in ("none", "linear", "sqrt")], [1.0, 4.0, 2.0])


class EveryHeadLearnsTest(unittest.TestCase):
    """DDP (without find_unused_parameters) needs every parameter to get a gradient at every step,
    even from a batch where nothing is known: no names (-1), no colours, no corners."""

    def check(self, backbone, heads):
        torch.manual_seed(0)
        net = ReaderNet(pretrained=False, backbone=backbone, input=64, heads=heads)
        teacher = ReaderNet(pretrained=False, backbone="mnv3s", input=64, heads="mean").eval()
        n = 2
        x, m = torch.rand(n, 3, 64, 64), torch.zeros(n, 1, 64, 64)
        corners, inside = torch.rand(n, 4, 2), torch.zeros(n)
        names = torch.full((n, len(VOCAB)), -1, dtype=torch.long)
        colours, weight = torch.zeros(n, len(COLOURS), 3), torch.zeros(n, len(COLOURS))
        out = net(x)
        parts = train_reader.losses(out, m, corners, inside, names, colours, weight)
        with torch.no_grad():
            parts.update(train_reader.teaching(out, teacher(x)))
        sum(parts.values()).backward()
        missing = [k for k, p in net.named_parameters() if p.requires_grad and p.grad is None]
        self.assertEqual(missing, [], f"{backbone}/{heads}, taught: no gradient for {missing[:5]}")
        net.zero_grad(set_to_none=True)                # and without a teacher
        sum(train_reader.losses(net(x), m, corners, inside, names, colours, weight).values()).backward()
        missing = [k for k, p in net.named_parameters() if p.requires_grad and p.grad is None]
        self.assertEqual(missing, [], f"{backbone}/{heads}: no gradient for {missing[:5]}")

    def test_mobilenet(self):
        for heads in ("mean", "keyboard"):
            self.check("mnv3s", heads)

    def test_convnext(self):                           # the teachers' family (small has large's depths, 3-3-27-3)
        self.check("convnext_small", "keyboard")

    def test_one_model_both_kinds_of_batch(self):
        """With the key head (--keys): a scene batch (the key head's zero term, as the trainer adds it) and a key
        batch with nothing known (a real photo's: no mask, no keys) both reach every parameter."""
        torch.manual_seed(0)
        net = ReaderNet(pretrained=False, backbone="repvit_m0_9", input=64, heads="keyboard", keys=True)
        a = mock.Mock(key_weight=1.0, quad_weight=1.0, key_colour_weight=0.5, sticker_weight=0.5, anatomy_weight=1.0)
        n, x = 2, torch.rand(2, 3, 64, 64)
        m, corners, inside = torch.zeros(n, 1, 64, 64), torch.rand(n, 4, 2), torch.zeros(n)
        names = torch.full((n, len(VOCAB)), -1, dtype=torch.long)
        colours, weight = torch.zeros(n, len(COLOURS), 3), torch.zeros(n, len(COLOURS))
        out = net(x)
        loss = sum(train_reader.losses(out, m, corners, inside, names, colours, weight).values()) + 0 * sum(v.sum() for v in out["keys"].values())
        loss.backward()
        self.assertEqual([k for k, p in net.named_parameters() if p.grad is None], [])
        net.zero_grad(set_to_none=True)
        out = net(x)
        h = 16
        zeros = lambda c: torch.zeros(n, c, h, h)        # noqa: E731
        parts = train_reader.losses(out, m, corners, inside, names, colours, weight, has_mask=torch.zeros(n))
        parts.update(train_reader.key_losses(out["keys"], zeros(1), zeros(8), zeros(1), torch.ones(n, 1, h, h), zeros(6), zeros(2), zeros(8), zeros(2),
                                                torch.full((n, 3, h, h), -1, dtype=torch.long), zeros(1), zeros(4), zeros(1), a))
        sum(parts.values()).backward()
        self.assertEqual([k for k, p in net.named_parameters() if p.grad is None], [])


if __name__ == "__main__":
    unittest.main()
