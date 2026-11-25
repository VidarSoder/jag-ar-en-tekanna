"""When the key reader's main legend replaces the layout's (eval/end-to-end/legend_rules.py): the same key in the cap's
own style goes in at low certainty, look-alike characters and the numpad's second prints keep the layout's legend,
and a sure reading of another legend (a moved or personalised cap) still goes in. No torch.

    python3 keyboard-from-photo/tests/test_legend_rules.py
"""

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "eval" / "end-to-end"))
import legend_rules as rules  # noqa: E402


class LegendRules(unittest.TestCase):
    def test_same_key_other_style(self):
        for read, have in [("⇧", "⇧ Shift"), ("↵", "Enter ↵"), ("⟵", "Backspace"), ("option", "Alt"), ("⌘", "Cmd"),
                           ("▲", "↑"), ("⇪", "Caps Lock"), ("Strg", "Ctrl")]:
            self.assertTrue(rules.take_main(read, 0.3, have), (read, have))
        self.assertFalse(rules.take_main("⇧", 0.1, "⇧ Shift"))        # below ROLE_SURE
        self.assertFalse(rules.take_main("⌘", 0.5, "Alt"))            # another key, not sure enough

    def test_look_alikes_keep_the_layout(self):
        for read, have in [("O", "0"), ("0", "O"), ("I", "1"), ("/", "I"), ("8", "B")]:
            self.assertFalse(rules.take_main(read, 0.95, have), (read, have))
            self.assertTrue(rules.take_main(read, 0.999, have), (read, have))

    def test_numpad_second_prints_never_replace_the_digit(self):
        for read in ("End", "PgUp", "←", "Ins", "Del"):
            self.assertFalse(rules.take_main(read, 0.999, "1"), read)
        self.assertFalse(rules.take_main("Del", 0.999, "."))           # the numpad's point and its Del
        self.assertFalse(rules.take_main("Del", 0.999, ","))

    def test_sure_readings_still_go_in(self):
        self.assertTrue(rules.take_main("Q", 0.95, "A"))              # a moved cap
        self.assertTrue(rules.take_main("Ä", 0.95, ""))               # a key the layout has no legend for
        self.assertFalse(rules.take_main("?", 0.99, "A"))             # outside the vocabulary
        self.assertFalse(rules.take_main("<custom>", 0.99, "A"))      # a person's own print stays the layout's


if __name__ == "__main__":
    unittest.main()
