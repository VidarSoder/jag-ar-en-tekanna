"""The key finder's targets, decoding and scoring (training/keys/finder.py), and the cap themes it is trained
on (training/synth/finder_variety.py): targets decoded back give every key, a board drawn before the finder's
seeds is unchanged."""

import random
import sys
import unittest
from pathlib import Path

import numpy as np

PART = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PART / "training" / "keys"))
sys.path.insert(0, str(PART / "training" / "synth"))
sys.path.insert(0, str(PART / "training" / "reader"))

try:
    import torch
except ImportError:                                           # the finder needs torch; the variety does not
    torch = None


def grid(n_cols=12, n_rows=4, pitch=40.0, origin=(100.0, 300.0), tilt=0.1):
    """Cap tops of a small slanted board (input px), 0.65 of a pitch wide, corners back-left first."""
    rot = np.array([[np.cos(tilt), -np.sin(tilt)], [np.sin(tilt), np.cos(tilt)]])
    out = []
    for r in range(n_rows):
        for c in range(n_cols):
            x0, y0 = c * pitch + 0.175 * pitch, r * pitch + 0.175 * pitch
            s = 0.65 * pitch
            q = np.array([[x0, y0], [x0 + s, y0], [x0 + s, y0 + s], [x0, y0 + s]]) @ rot.T + origin
            out.append(q)
    return out


@unittest.skipIf(torch is None, "needs torch")
class FinderTest(unittest.TestCase):
    def setUp(self):
        import finder
        self.f = finder

    def test_targets_decode_to_every_key(self):
        keys = grid()
        heat, quad, qw, hw, *_ = self.f.targets(keys, 1024)
        logits = torch.logit(torch.from_numpy(heat).clamp(1e-4, 1 - 1e-4))[None]
        found = self.f.decode(logits, torch.from_numpy(quad))
        row = self.f.score_photo(found, keys)
        self.assertEqual((row["found"], row["madeUp"]), (len(keys), 0))
        self.assertGreater(min(row["ious"]), 0.99)

    def test_hidden_keys_are_not_judged(self):
        keys = grid()
        heat, _, _, hw, *_ = self.f.targets(keys[1:], 1024, ignore=keys[:1])
        c = (keys[0].mean(0) / self.f.STRIDE).astype(int)
        self.assertEqual(hw[c[1], c[0]], 0)
        self.assertEqual(heat[c[1], c[0]], 0)
        row = self.f.score_photo([(keys[0], 0.9)], keys[1:], ignore=keys[:1])
        self.assertEqual((row["found"], row["madeUp"]), (0, 0))

    def test_made_up_and_missed(self):
        keys = grid(3, 1)
        far = keys[0] + [0, 500]
        row = self.f.score_photo([(keys[0], 0.9), (far, 0.9), (keys[1], 0.2)], keys)
        self.assertEqual((row["found"], row["madeUp"]), (1, 1))      # the third is under the threshold
        s = self.f.summary([row])
        self.assertAlmostEqual(s["recall"], 1 / 3, places=3)
        self.assertEqual(s["precision"], 0.5)

    def test_image_order_and_iou(self):
        q = np.array([[10, 10], [30, 10], [30, 20], [10, 20]], float)
        for turn in range(4):
            self.assertTrue(np.allclose(self.f.image_order(np.roll(q, turn, 0)), q))
            self.assertTrue(np.allclose(self.f.image_order(np.roll(q[::-1], turn, 0)), q))
        self.assertAlmostEqual(self.f.quad_iou(q, q + [10, 0]), 100 / 300, places=6)
        self.assertEqual(self.f.quad_iou(q, q + [100, 0]), 0.0)

    def test_net_shapes(self):
        net = self.f.FinderNet("repvit_m0_9", pretrained=False, width=32)
        heat, quad, colour, sticker = net(torch.zeros(1, 3, 128, 128))
        self.assertEqual(tuple(heat.shape), (1, 1, 32, 32))
        self.assertEqual(tuple(quad.shape), (1, 8, 32, 32))
        self.assertEqual(tuple(colour.shape), (1, 6, 32, 32))
        self.assertEqual(tuple(sticker.shape), (1, 8, 32, 32))

    def test_step1_view_moves_with_the_photo(self):
        """A key set's item for the one model: the mask and the case top's corners go through the same letterbox
        and zoom as the photo (a bright box drawn where the mask is lands where the mask's view says)."""
        import json
        import tempfile

        from finder_data import FakeBoards
        from PIL import Image, ImageDraw
        with tempfile.TemporaryDirectory() as folder:
            folder = Path(folder)
            (folder / "photos").mkdir()
            (folder / "masks").mkdir()
            box = (120, 60, 330, 200)
            photo, mask = Image.new("RGB", (400, 300), (20, 20, 20)), Image.new("L", (400, 300), 0)
            ImageDraw.Draw(photo).rectangle(box, fill=(250, 250, 250))
            ImageDraw.Draw(mask).rectangle(box, fill=255)
            photo.save(folder / "photos" / "k1-0.jpg")
            mask.save(folder / "masks" / "k1-0.png")
            corners = [[box[0] / 400, box[1] / 300], [box[2] / 400, box[1] / 300], [box[2] / 400, box[3] / 300], [box[0] / 400, box[3] / 300]]
            top = [[0.4, 0.3], [0.45, 0.3], [0.45, 0.36], [0.4, 0.36]]
            row = {"id": "k1-0", "seed": 1, "corners": corners, "keys": [{"i": 0, "top": top, "seen": 1.0}]}
            data = FakeBoards(folder, [row] * 6, 128, True, step1=lambda r, m, c: (np.asarray(m, np.float32) / 255, c))
            for i in range(6):
                torch.manual_seed(i)
                item = data[i]
                x, m, c = item[0], item[-2], item[-1]
                bright = (x.mean(0).numpy() > 0.75)          # the bars are grey (0.5), the box near white
                self.assertGreater((bright == (m > 0.5)).mean(), 0.97)
                ys, xs = np.nonzero(m > 0.5)
                if len(xs):
                    self.assertLess(abs(xs.min() / 128 - max(0, c[:, 0].min())), 0.03)

    def test_one_model_key_head(self):
        """The reader with keys: the key head's outputs at stride 4, and a run trained without it loads, the key head new."""
        from model import ReaderNet, fit_vocab
        net = ReaderNet(pretrained=False, backbone="repvit_m0_9", input=128, heads="keyboard", keys=True)
        out = net(torch.zeros(1, 3, 128, 128))
        self.assertEqual({k: tuple(v.shape[1:]) for k, v in out["keys"].items()},
                         {"heat": (1, 32, 32), "quad": (8, 32, 32), "colour": (6, 32, 32), "sticker": (8, 32, 32),
                          "anatomy": (self.f.ANATOMY, 32, 32), "grid": (4, 32, 32)})
        old = ReaderNet(pretrained=False, backbone="repvit_m0_9", input=128, heads="keyboard").state_dict()
        state, grown = fit_vocab(net, dict(old))
        net.load_state_dict(state)
        self.assertIn("keys.heat", grown)

    def test_colours_round_trip(self):
        keys = grid(4, 2)
        colours = [([0.9, 0.1, 0.2], [1.0, 1.0, 1.0]), (None, None), ([0.1, 0.2, 0.3], None)] + [([0.5, 0.5, 0.5], [0, 0, 0])] * 5
        heat, quad, _, _, col, cw, _, _ = self.f.targets(keys, 1024, colours=colours)
        self.assertEqual(cw.shape, (2, 256, 256))
        logits = torch.logit(torch.from_numpy(heat).clamp(1e-4, 1 - 1e-4))[None]
        rgb = torch.logit(torch.from_numpy(col).clamp(1e-4, 1 - 1e-4))
        found = self.f.decode(logits, torch.from_numpy(quad), colour=rgb)
        row = self.f.score_photo(found, keys, labels=[{"cap": c, "legend": l, "sticker": None} for c, l in colours])
        self.assertEqual(len(row["capErr"]), 7)                 # the key with no cap colour is not judged on it
        self.assertEqual(len(row["legendErr"]), 6)
        self.assertLess(max(row["capErr"] + row["legendErr"]), 0.5)
        c = (keys[1].mean(0) / self.f.STRIDE).astype(int)
        self.assertEqual(cw[:, c[1], c[0]].tolist(), [0, 0])
        loss = self.f.colour_loss(rgb[None], torch.from_numpy(col)[None], torch.from_numpy(cw)[None])
        self.assertLess(float(loss), 1e-2)

    def test_stickers_round_trip(self):
        keys = grid(3, 2)
        corner = {"on": True, "rgb": [1.0, 1.0, 1.0], "cover": 0.1, "content": "text", "clear": False}
        stickers = [corner, {"on": False}, None, {"on": True, "rgb": [0.9, 0.8, 0.1], "cover": 0.9, "content": "icon", "clear": False},
                    {"on": True, "rgb": [1.0, 1.0, 1.0], "cover": 0.1, "content": "text", "clear": True}, {"on": False}]
        heat, quad, *_, st, sw = self.f.targets(keys, 1024, stickers=stickers)
        c = [(q.mean(0) / self.f.STRIDE).astype(int) for q in keys]
        self.assertEqual([sw[0, y, x] for x, y in c], [1, 1, 0, 1, 1, 1])       # unknown: not judged
        self.assertEqual([sw[1, y, x] for x, y in c], [1, 0, 0, 1, 0, 0])       # details only on paper stickers
        logits = torch.logit(torch.from_numpy(heat).clamp(1e-4, 1 - 1e-4))[None]
        raw = torch.from_numpy(st).clone()
        raw[:5] = torch.logit(raw[:5].clamp(1e-4, 1 - 1e-4))
        raw[5:] = raw[5:] * 20
        found = self.f.decode(logits, torch.from_numpy(quad), sticker=raw)
        self.assertEqual(sorted(e["sticker"]["content"] for _, _, e in found if e["sticker"]["p"] > 0.5), ["icon", "text", "text"])
        row = self.f.score_photo(found, keys, labels=[{"cap": None, "legend": None, "sticker": s} for s in stickers])
        self.assertEqual(row["stickers"], [3, 0, 0])
        self.assertLess(float(self.f.sticker_loss(raw[None], torch.from_numpy(st)[None], torch.from_numpy(sw)[None])), 0.05)

    def test_anatomy_round_trip(self):
        """What each key is and where it sits: the targets decoded back name every key, a knob, a missing cap and a
        case control right, an unknown key is not judged, and the loss is small on the true answer."""
        keys = grid(3, 2)
        f = self.f
        what = [f.anatomy_of({"kind": "key", "state": "complete", "role": "alpha", "u": [0, 0, 1, 1]}),
                f.anatomy_of({"kind": "encoder", "state": "complete", "role": "media", "u": [1, 0, 1, 1]}),
                None,
                f.anatomy_of({"kind": "key", "state": "cap-missing", "role": "modifier", "u": [0, 1, 1.25, 1]}),
                f.anatomy_of({"kind": "control", "control": "button", "state": "complete", "role": None, "u": [1.25, 1, 0.5, 0.33]}),
                f.anatomy_of({"kind": "control", "control": "roller", "state": "complete", "role": None, "u": [2, 1, 1.4, 0.6]})]
        self.assertEqual(what[4][0], [f.KINDS.index("case-button"), 0, -1])
        heat, quad, *_, an, aw, gr, gw = f.targets(keys, 1024, anatomy=what)
        c = [(q.mean(0) / f.STRIDE).astype(int) for q in keys]
        self.assertEqual([aw[y, x] for x, y in c], [1, 1, 0, 1, 1, 1])
        logits = torch.zeros(f.ANATOMY, *an.shape[1:])
        at = 0
        for part, n in enumerate((len(f.KINDS), len(f.STATES), len(f.ROLES))):
            logits[at:at + n] = torch.nn.functional.one_hot(torch.from_numpy(an[part]).clamp(min=0), n).permute(2, 0, 1) * 20
            at += n
        found = f.decode(torch.logit(torch.from_numpy(heat).clamp(1e-4, 1 - 1e-4))[None], torch.from_numpy(quad),
                         anatomy=logits, grid=torch.from_numpy(gr))
        kinds = sorted(e["kind"][0] for _, _, e in found)
        self.assertEqual(kinds.count("encoder") + kinds.count("roller") + kinds.count("case-button") + kinds.count("key"), 6)
        row = f.score_photo(found, keys, labels=[{"cap": None, "legend": None, "sticker": None, "anatomy": w} for w in what])
        summary = f.anatomy_summary([row])
        self.assertEqual((summary["kindAcc"], summary["stateAcc"], summary["roleAcc"], summary["oddAcc"], summary["odd"]), (1.0, 1.0, 1.0, 1.0, 3))
        self.assertEqual(summary["gridErr"], 0.0)
        loss = f.anatomy_loss(logits[None], torch.from_numpy(an)[None], torch.from_numpy(aw)[None],
                              torch.from_numpy(gr)[None], torch.from_numpy(gr)[None], torch.from_numpy(gw)[None])
        self.assertLess(float(loss), 1e-3)

    def test_sticker_cover(self):
        self.assertAlmostEqual(self.f.sticker_cover({"size": 1.0}, [0, 0, 1, 1]), 0.7)
        self.assertAlmostEqual(self.f.sticker_cover({"size": 0.4}, [0, 0, 1, 1]), 0.112)
        self.assertAlmostEqual(self.f.sticker_cover({"size": 1.0}, [0, 0, 2, 1]), 0.35)

    def test_measured_colour_leaves_the_legend_out(self):
        pixels = np.zeros((100, 100, 3), np.uint8)
        pixels[:] = (200, 40, 40)
        pixels[45:55, 30:70] = (250, 250, 250)                  # a legend across the middle
        got = self.f.measured_colour(pixels, np.array([[10, 10], [90, 10], [90, 90], [10, 90]], float))
        self.assertLess(np.abs(got * 255 - [200, 40, 40]).max(), 1)
        self.assertEqual(self.f.rgb_hex(self.f.hex_rgb("#c82828")), "#c82828")


class FinderVarietyTest(unittest.TestCase):
    def setUp(self):
        import finder_variety
        self.v = finder_variety
        keys = [{"iso": f"E{c:02d}", "x": c, "y": 0, "w": 1, "h": 1, "legend": {"main": str(c)}} for c in range(13)]
        keys += [{"id": "caps", "x": 0, "y": 1, "w": 1.75, "h": 1, "legend": {"main": "Caps"}, "role": "modifier"},
                 {"id": "space", "x": 3.75, "y": 2, "w": 6.25, "h": 1, "role": "space"},
                 {"x": 12, "y": 2, "w": 1, "h": 1, "legend": {"main": "Fn"}}]
        self.keys = keys

    def test_earlier_seeds_unchanged(self):
        self.assertEqual(self.v.finder_variety(self.v.FIRST_SEED - 1, {}, self.keys, set()), [])

    def test_patches_are_well_formed(self):
        kinds = set()
        for seed in range(self.v.FIRST_SEED, self.v.FIRST_SEED + 300):
            for e in self.v.finder_variety(seed, {}, self.keys, {"E05"}):
                self.assertTrue({"iso", "id", "at"} & set(e), e)
                self.assertNotEqual(e.get("iso"), "E05")      # a key another patch changed is left alone
                kinds |= {f for f in ("glyphs", "stepped", "remove", "kind", "artisan", "marks", "colour") if f in e or f in e.get("legend", {})}
        self.assertTrue({"glyphs", "stepped", "remove", "kind", "artisan", "marks", "colour"} <= kinds, kinds)

    def test_split_space_spans_the_bar(self):
        for seed in range(self.v.FIRST_SEED, self.v.FIRST_SEED + 400):
            parts = [e for e in self.v.finder_variety(seed, {}, self.keys, set()) if str(e.get("id", "")).startswith("space-")]
            if parts:
                self.assertAlmostEqual(sum(p["w"] for p in parts), 6.25)
                self.assertAlmostEqual(parts[0]["x"], 3.75)
                return
        self.fail("no split space bar in 400 seeds")

    def test_own_stream(self):
        random.seed(1)
        a = self.v.finder_variety(self.v.FIRST_SEED + 7, {}, self.keys, set())
        random.seed(2)
        self.assertEqual(a, self.v.finder_variety(self.v.FIRST_SEED + 7, {}, self.keys, set()))



class LayoutMixTest(unittest.TestCase):
    """layout_mix.py: from its first seed a share of boards is drawn on a layout of an even kind; earlier seeds
    keep the layout describe.py drew."""

    def setUp(self):
        import layout_mix
        self.m = layout_mix
        self.pools = {"60": ["a60"], "65": ["a65"], "75": ["a75"], "tkl": ["atkl"], "100": ["a100"], "split": ["asplit"], "ortho": ["aortho"], "apple": ["aapple"]}

    def test_earlier_seeds_unchanged(self):
        for seed in range(self.m.FIRST_SEED - 200, self.m.FIRST_SEED):
            self.assertEqual(self.m.mixed_ref(seed, "drawn", self.pools), "drawn")

    def test_every_kind_and_the_share(self):
        got = [self.m.mixed_ref(s, "drawn", self.pools) for s in range(self.m.FIRST_SEED, self.m.FIRST_SEED + 2000)]
        self.assertAlmostEqual(sum(g != "drawn" for g in got) / len(got), self.m.SHARE, delta=0.04)
        self.assertEqual({g for g in got if g != "drawn"}, {v[0] for v in self.pools.values()})


if __name__ == "__main__":
    unittest.main()
