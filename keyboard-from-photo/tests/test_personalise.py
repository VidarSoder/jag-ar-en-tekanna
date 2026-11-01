"""The personalise step (training/synth/personalise.py) on pass 2's boards: nothing before its first seed
(every board drawn before redraws as it was), the same things for the same seed, valid keyboard/1 with
no key changed twice, and the key reader's labels say what a personal cap shows (keycrops.legend_of:
the custom class for a cap with its own print, custom_of its text in reading order).

    mug-from-photo/training/.venv/bin/python keyboard-from-photo/tests/test_personalise.py
"""

import importlib.util
import sys
import unittest
from pathlib import Path

PART = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PART / "training" / "synth"))
import describe  # noqa: E402
from personalise import FIRST_SEED, personalise  # noqa: E402

spec = importlib.util.spec_from_file_location("keycrops", PART / "training" / "keys" / "keycrops.py")
keycrops = importlib.util.module_from_spec(spec)
spec.loader.exec_module(keycrops)

SEEDS = range(FIRST_SEED, FIRST_SEED + 30)


class Personalise(unittest.TestCase):
    def test_nothing_before_its_first_seed(self):
        kb, _ = describe.describe(FIRST_SEED - 1, "keys")
        keys = describe.builder().expand(kb)[0]["keys"]
        self.assertEqual(personalise(FIRST_SEED - 1, kb, keys, set()), ([], []))

    def test_boards_valid_and_each_key_changed_once(self):
        found = set()
        for seed in SEEDS:
            kb, _ = describe.describe(seed, "keys")          # raises when not keyboard/1
            self.assertEqual(kb, describe.describe(seed, "keys")[0], f"seed {seed} draws the same twice")
            for k in kb.get("keys", []):
                lg = k.get("legend") or {}
                found.update(f for f in ("artisan", "profile", "marks") if f in k)
                found.update(f for f in ("glyphs", "font") if f in lg)
                found.update("font" for g in lg.get("glyphs", []) if g.get("font", "sans") != "sans")
                if k.get("state") in ("cap-missing", "switch-missing", "empty"):
                    self.assertNotIn("glyphs", lg, f"seed {seed}: a pulled cap with a print")
            found.update(["decals"] if kb["case"].get("decals") else [])
        self.assertEqual(found, {"artisan", "profile", "marks", "glyphs", "font", "decals"}, "30 boards show every kind")

    def test_labels_say_what_the_cap_shows(self):
        own = {"legend": {"main": "", "layout": "center"}, "custom": [{"text": "GG"}, {"icon": "cat", "pos": "top-left"}]}
        self.assertEqual(keycrops.legend_of(own, "main"), keycrops.CUSTOM)
        self.assertEqual(keycrops.custom_of(own), ":cat: GG")
        beside = {"legend": {"main": "Q"}, "custom": [{"icon": "heart", "pos": "bottom-right"}]}
        self.assertEqual(keycrops.legend_of(beside, "main"), "Q")
        worn = {"legend": {"main": "", "worn": "all"}, "custom": [{"text": "GG"}]}
        self.assertEqual((keycrops.legend_of(worn, "main"), keycrops.custom_of(worn)), ("", ""))
        self.assertEqual(keycrops.legend_of({"legend": {"main": ""}}, "main"), "", "a blank cap stays blank")
        covered = {"legend": {"main": "U", "shift": "u", "layout": "stack"}, "stickers": [{"icon": "ubuntu-logo"}]}
        self.assertEqual((keycrops.legend_of(covered, "main"), keycrops.legend_of(covered, "shift"), keycrops.custom_of(covered)),
                         (keycrops.CUSTOM, "", ":ubuntu-logo:"), "a sticker over the legend hides it")


if __name__ == "__main__":
    unittest.main()
