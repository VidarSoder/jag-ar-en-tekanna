"""Media rows (eval/end-to-end/media_row.py): the icons go in only where the key reader puts some probability on icons
on at least two F-keys; each F-key takes the icon read most, the conventional one where none was read; the F-number
stays as an extra print. No torch.

    python3 keyboard-from-photo/tests/test_media_row.py
"""

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "eval" / "end-to-end"))
import media_row  # noqa: E402


def board():
    return {"keys": [{"legend": {"main": "Esc"}}, *({"legend": {"main": f"F{n}"}} for n in range(1, 13)), {"legend": {"main": "Q"}}]}


class MediaRow(unittest.TestCase):
    def test_no_icons_read_no_change(self):
        kb = board()
        styles = {i: {f"F{i}": 0.97, "☼": 0.02} for i in range(1, 13)}
        self.assertEqual(media_row.with_icons(kb, styles, "t"), {})
        self.assertEqual(kb, board())

    def test_one_key_is_not_a_row(self):
        styles = {1: {"F1": 0.8, "☼": 0.15}}
        self.assertEqual(media_row.icons(board(), styles), {})

    def test_media_row_written_in(self):
        kb = board()
        styles = {7: {"F7": 0.82, "⏪": 0.13}, 10: {"F10": 0.85, "🔈": 0.124}, 11: {"F11": 0.6, "🔉": 0.3, "🔊": 0.05}}
        got = media_row.with_icons(kb, styles, "t")
        self.assertEqual(len(got), 12)
        self.assertEqual(got[1], "☼")                    # nothing read: the conventional icon
        self.assertEqual(got[10], "🔈")                  # read: the reader's icon over the prior's 🔇
        self.assertEqual(kb["keys"][10]["legend"], {"main": "🔈", "extra": ["F10"], "layout": "fkey"})
        self.assertEqual(kb["keys"][0]["legend"], {"main": "Esc"})
        self.assertEqual(kb["keys"][13]["legend"], {"main": "Q"})
        self.assertIn("/keys/10/legend", kb["provenance"])

    def test_icons_already_there_stay(self):
        kb = board()
        kb["keys"][1]["legend"] = {"main": "☼", "extra": ["F1"]}
        styles = {7: {"⏪": 0.5}, 9: {"⏩": 0.5}}
        got = media_row.icons(kb, styles)
        self.assertNotIn(1, got)

    def test_icons_written_in_count_towards_the_row(self):
        kb = board()
        kb["keys"][8]["legend"] = {"main": "⏩"}           # the reader was sure of this one
        self.assertEqual(media_row.icons(kb, {8: {"⏩": 0.95}}), {})                 # one icon is not a row
        got = media_row.icons(kb, {8: {"⏩": 0.95}, 11: {"F11": 0.6, "🔉": 0.25}})
        self.assertEqual(got[11], "🔉")
        self.assertNotIn(8, got)

    def test_layout_icons_alone_are_no_evidence(self):
        kb = board()
        for n, icon in ((1, "☼"), (2, "☀"), (7, "⏪"), (8, "⏯")):
            kb["keys"][n]["legend"] = {"main": icon, "extra": [f"F{n}"]}
        self.assertEqual(media_row.icons(kb, {n: {f"F{n}": 0.5} for n in range(1, 13)}), {})

    def test_off_switch(self):
        media_row.MEDIA_ROW = False
        try:
            self.assertEqual(media_row.icons(board(), {7: {"⏪": 0.5}, 9: {"⏩": 0.5}}), {})
        finally:
            media_row.MEDIA_ROW = True


if __name__ == "__main__":
    unittest.main()
