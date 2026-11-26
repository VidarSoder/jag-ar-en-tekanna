"""The end-to-end check (eval/end-to-end) and the real-photo labels made with it (training/real/pseudo-labels.py):
keys matched one to one, made-up keys and invented legends counted, the camera found from four corners, a
reference board's real keys where its hand fit puts them, and the pseudo-label sets read by the trainers.

    mug-from-photo/training/.venv/bin/python keyboard-from-photo/tests/test_end_to_end.py
"""

import importlib.util
import json
import sys
import tempfile
import unittest
from pathlib import Path

import numpy as np
from PIL import Image

PART = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PART / "eval" / "end-to-end"))
import chain  # noqa: E402
import matching  # noqa: E402
from builder import Builder  # noqa: E402
from viewing.camera import Camera  # noqa: E402


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


score = load("score", PART / "eval" / "end-to-end" / "score.py")
pseudo = load("pseudo_labels", PART / "training" / "real" / "pseudo-labels.py")
train_keys = load("train_keys", PART / "training" / "keys" / "train-keys.py")
train_aligner = load("train_aligner", PART / "training" / "keys" / "train-aligner.py")
check_photos = load("check_photos", PART / "eval" / "end-to-end" / "check-photos.py")
claude_reads = load("claude_reads", PART / "training" / "real" / "labelling" / "claude-reads.py")
sys.path.insert(0, str(PART / "training" / "real"))
from labelling import fields  # noqa: E402
from labelling import legends as legend_ladder  # noqa: E402


def grid(n=5, pitch=40.0, origin=(100, 100)):
    """n x 2 keys a pitch apart: centres and axes (px per u)."""
    centres = [[origin[0] + i * pitch, origin[1] + j * pitch] for j in range(2) for i in range(n)]
    return centres, [[[pitch, 0], [0, pitch]]] * len(centres)


def key(main="", shift="", w=1, h=1, cap="#808080", centre=None, extra=()):
    return {"main": main, "shift": shift, "w": w, "h": h, "cap": cap, "centre": centre, "label": main or "?", "extra": list(extra)}


class Matching(unittest.TestCase):
    def test_the_same_keys_match_all(self):
        c, ax = grid()
        pairs = matching.match(c, ax, c)
        self.assertEqual(sorted(pairs), [(i, i) for i in range(10)])

    def test_a_key_too_far_is_made_up_and_its_real_one_missed(self):
        c, ax = grid()
        moved = [list(p) for p in c]
        moved[3] = [moved[3][0] + 0.6 * 40, moved[3][1]]     # 0.6 u off: past the half-key gate
        pairs = matching.match(c, ax, moved)
        self.assertEqual(len(pairs), 9)
        ref = [key("a", centre=p) for p in c]
        out, made_up = matching.compare(ref, [key("a", centre=p) for p in moved], pairs)
        self.assertEqual((out["madeUp"], made_up, out["missedLabels"]), (1, [3], ["a"]))
        self.assertAlmostEqual(out["recall"], 0.9)
        self.assertAlmostEqual(out["precision"], 0.9)

    def test_an_extra_key_is_made_up(self):
        c, ax = grid()
        chain_keys = c + [[500.0, 500.0]]
        pairs = matching.match(c, ax, chain_keys)
        out, made_up = matching.compare([key(centre=p) for p in c], [key(centre=p) for p in chain_keys], pairs)
        self.assertEqual((out["recall"], out["madeUp"], made_up), (1.0, 1, [10]))

    def test_one_to_one(self):
        c, ax = grid(2)
        pairs = matching.match(c, ax, [c[0], c[0]])           # two chain keys on one real key: one of them made up
        self.assertEqual(len(pairs), 1)

    def test_keys_without_a_place_never_match(self):
        c, ax = grid()
        self.assertEqual(matching.match(c, ax, [None] * len(c)), [])

    def test_aligned_undoes_a_shift(self):
        c, ax = grid(8)
        shifted = [[x + 30, y - 25] for x, y in c]           # every key most of a key off
        moved = matching.aligned(c, ax, shifted)
        self.assertEqual(len(matching.match(c, ax, moved)), len(c))
        self.assertLess(np.abs(np.array(moved) - np.array(c)).max(), 1e-6)


class Legends(unittest.TestCase):
    def test_words_without_case_signs_or_spelling(self):
        for a, b in (("Esc", "esc"), ("⇧ Shift", "shift"), ("Ctrl", "control"), ("Enter ↵", "return"), ("Caps Lock", "caps lock")):
            self.assertTrue(matching.same_legend(a, b), (a, b))
        self.assertFalse(matching.same_legend("Home", "page\nup"))
        self.assertFalse(matching.same_legend("q", "Q"))      # one character is compared exactly
        self.assertFalse(matching.same_legend("↵", "Enter"))  # signs alone are not the word
        self.assertTrue(matching.same_legend("⟵", "←"))       # Backspace's arrow, one sign spelled two ways
        self.assertTrue(matching.same_legend("←", "⟵"))
        self.assertFalse(matching.same_legend("⟵", "→"))
        self.assertFalse(matching.same_legend("⟵", ""))
        self.assertTrue(matching.same_legend("−", "-"))       # the minus bar, spelled - / − / –
        self.assertTrue(matching.same_legend("–", "−"))
        self.assertFalse(matching.same_legend("-", "="))

    def test_invented_and_right(self):
        c, ax = grid(2)
        ref = [key("Q", centre=c[0]), key("1", "!", centre=c[1]), key("", centre=c[2]), key("☼", extra=["F1"], centre=c[3])]
        chain_keys = [key("Q", centre=c[0]), key("1", "@", centre=c[1]), key("A", centre=c[2]), key("F1", centre=c[3])]
        pairs = matching.match(c[:4], ax[:4], [k["centre"] for k in chain_keys])
        out, _ = matching.compare(ref, chain_keys, pairs)
        # main: Q right, 1 right, ☼ read F1 (wrong as main); shift: ! read @ (wrong)
        self.assertEqual(out["legends"], {"main characters": [2, 3], "shift characters": [0, 1]})
        # invented: "@" (the cap shows "!") and "A" (the cap is blank); "F1" is printed on its cap (extra)
        self.assertEqual((out["legendsInvented"], out["legendsPrinted"]), (2, 5))


class CameraFromCorners(unittest.TestCase):
    def test_a_known_camera_comes_back(self):
        size = (1600, 1200)
        W, D, fh, bh = 360.0, 130.0, 18.0, 26.0
        corners_3d = np.array([[0, D, bh], [W, D, bh], [W, 0, fh], [0, 0, fh]], float)
        top = np.array([[100, 60, 34.0], [250, 100, 38.0], [30, 20, 30.0]])   # cap tops above the case top
        for rotvec, t, f in (([0.5, 0.1, 0.05], [-180, 40, 700], 1500), ([0.05, -0.02, 0.3], [-170, 70, 900], 1300)):
            true = Camera(f, rotvec, t, 0.0, size)
            px, _ = true.project(corners_3d)
            cam, found = chain.camera_from_corners(px, (W, D, fh, bh), size)
            got, _ = cam.project(top)
            want, _ = true.project(top)
            self.assertLess(np.abs(got - want).max(), 1.0, (rotvec, got, want))
            if rotvec[0] > 0.3:                                # a steep view tells the focal
                self.assertAlmostEqual(found, f, delta=0.02 * f)


class ReferenceKeys(unittest.TestCase):
    def test_k2_keys_on_its_photo(self):
        folder = PART / "eval" / "references" / "boards" / "keychron-k2-top"
        with Builder() as b:
            ref = score.reference_keys(folder, b)
        self.assertEqual(len(ref), 84)
        w, h = Image.open(PART / "eval" / "gold" / "photos" / "keychron-k2-top.jpg").size
        for k in ref:
            self.assertTrue(0 < k["centre"][0] < w and 0 < k["centre"][1] < h, k["label"])
        esc = ref[0]
        self.assertEqual((esc["label"], esc["main"], esc["w"]), ("Esc", "esc", 1.0))
        pitch = np.linalg.norm(esc["axes"][0])               # the hand fit's px per u
        self.assertAlmostEqual(pitch, 92.9, delta=1.5)
        # the real keys against themselves: every key found, nothing made up, every legend right
        pairs = matching.match([k["centre"] for k in ref], [k["axes"] for k in ref], [k["centre"] for k in ref])
        out, _ = matching.compare(ref, ref, pairs)
        self.assertEqual((out["f1"], out["madeUp"], out["legendRight"], out["legendsInvented"]), (1.0, 0, 1.0, 0))

    @unittest.skipUnless((PART / "training" / "runs" / "r3" / "model.pt").exists(), "r3 not here")
    def test_the_chain_on_a_photo(self):
        photo = Image.open(PART / "eval" / "gold" / "photos" / "keychron-k2-top.jpg").convert("RGB")
        with Builder() as b:
            got = chain.run(photo, chain.Readers("r3"), b, pass2=False)
        self.assertEqual(got["reading"]["picked"]["size"], "75")
        placed = [k for k in got["keys"] if k.get("centre")]
        self.assertGreater(len(placed), 70)
        s = 1024 / max(photo.size)
        self.assertEqual(got["silhouette"].shape, (round(photo.height * s), round(photo.width * s)))


class CheckPhotos(unittest.TestCase):
    def test_folders_give_their_photos(self):
        with tempfile.TemporaryDirectory() as tmp:
            for name in ("a.jpg", "sub/b.PNG", "notes.txt"):
                (Path(tmp) / name).parent.mkdir(exist_ok=True)
                (Path(tmp) / name).write_bytes(b"")
            self.assertEqual([p.name for p in check_photos.photos_in([tmp])], ["a.jpg", "b.PNG"])

    def test_a_sheet_marks_keys_without_a_mark(self):
        quad = lambda x, y: [[x, y], [x + 40, y], [x + 40, y + 40], [x, y + 40]]
        keys = [{"u": [0, 0, 1, 1], "fitQuad": quad(20, 20), "fitCentre": [40, 40], "onMark": True},
                {"u": [1, 0, 1, 1], "fitQuad": quad(70, 20), "fitCentre": [90, 40], "onMark": False}]
        got = {"keys": keys, "secondPass": {}, "marksPx": [[40, 40], [150, 150]], "silhouette": None}
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "sheet.jpg"
            check_photos.sheet(out, Image.new("RGB", (200, 200), (128, 128, 128)), got, width=200)
            px = np.asarray(Image.open(out)).astype(int)
        self.assertGreater(px[40, 90, 0] - px[40, 90, 1], 20)          # the unconfirmed key tinted magenta
        self.assertGreater(px[150, 150, 0] - px[150, 150, 2], 80)      # the mark no key took, an orange dot
        self.assertLess(abs(px[40, 40, 0] - px[40, 40, 1]), 10)        # the confirmed key left clear inside


def step1_row(**diff):
    """A step-1 row from read-step1.py: both readers sure of the same keyboard, unless diff says otherwise
    (reader -> {field: (value, sure)})."""
    base = {"ref": "qmk:60_ansi", "language": "en-US", "standard": "ansi", "size": "60", "profile": "oem", "build": "mx-plate-pcb",
            "exposure": "floating", "split": "unibody", "model": "none"}
    corners = [[0.1, 0.3], [0.9, 0.3], [0.9, 0.6], [0.1, 0.6]]
    readers = {}
    for name in (fields.PRIMARY, fields.SECOND):
        picked, sure = dict(base), {k: 1.0 for k in base}
        for k, (v, p) in diff.get(name, {}).items():
            picked[k], sure[k] = v, p
        readers[name] = {"picked": picked, "sure": sure, "top": {k: [[v, sure[k]]] for k, v in picked.items()},
                         "colours": {"case": "#202020", "alphaCap": "#e0e0e0"}, "corners": corners, "cornersPeak": corners, "peakMass": [0.9] * 4}
    return {"id": "x", "size": [900, 600], "readers": readers}


class Fields(unittest.TestCase):
    def test_the_layout_needs_both_readers_and_the_marks(self):
        row = step1_row()
        self.assertEqual(fields.settle(row, marks=0.9)["ref"]["status"], "confirmed")
        self.assertEqual(fields.settle(row, marks=0.5)["ref"]["status"], "uncertain")
        self.assertEqual(fields.settle(row)["ref"]["status"], "uncertain")          # before pass 2
        self.assertEqual(fields.settle(step1_row(**{fields.SECOND: {"size": ("65", 1.0)}}), marks=0.9)["size"]["status"], "uncertain")
        self.assertEqual(fields.settle(step1_row(**{fields.SECOND: {"size": ("60", 0.6)}}), marks=0.9)["size"]["status"], "uncertain")

    def test_the_catalogue(self):
        iso = {"standard": ("iso", "layouts=ISO")}
        self.assertEqual(fields.settle(step1_row(), iso, marks=0.9)["standard"]["status"], "rejected")   # two readers against it
        got = fields.settle(step1_row(**{fields.SECOND: {"standard": ("iso", 0.9)}}), iso, marks=0.9)["standard"]
        self.assertEqual((got["value"], got["status"]), ("iso", "confirmed"))
        self.assertEqual(fields.settle(step1_row())["build"]["status"], "uncertain")  # the readers alone: never
        got = fields.settle(step1_row(), {"build": ("scissor-membrane", "switch_type=scissor")})["build"]
        self.assertEqual((got["value"], got["status"]), ("scissor-membrane", "confirmed"))
        self.assertEqual(got["sources"]["catalogue"], ["scissor-membrane", "switch_type=scissor"])

    def test_the_language_from_the_second_reader_and_the_legends(self):
        row = step1_row(**{fields.PRIMARY: {"language": ("en-US", 0.99)}, fields.SECOND: {"language": ("sv-SE", 0.8)}})
        self.assertEqual(fields.chain_reading(row)["picked"]["language"], "sv-SE")
        self.assertEqual(fields.settle(row)["language"]["status"], "uncertain")
        got = fields.settle(row, language={"pick": "sv-SE", "strong": True})["language"]
        self.assertEqual((got["value"], got["status"]), ("sv-SE", "confirmed"))
        got = fields.settle(step1_row(), language={"pick": "de-DE", "strong": True})["language"]
        self.assertEqual(got["status"], "rejected")                                    # both readers say en-US, the caps say otherwise

    def test_colours_and_corners_where_the_readers_agree(self):
        row = step1_row()
        got = fields.settle(row)
        self.assertEqual(got["colours"]["value"], {"case": "#202020", "alphaCap": "#e0e0e0"})
        self.assertEqual(got["corners"]["status"], "confirmed")
        row["readers"][fields.SECOND]["corners"] = [[0.1, 0.3], [0.9, 0.3], [0.9, 0.6], [0.2, 0.7]]
        self.assertEqual(fields.settle(row)["corners"]["status"], "uncertain")
        row["readers"][fields.SECOND]["quadMaskIoU"] = {"soft": 0.5, "peak": 0.9}   # its peak's corners fit its mask better: taken
        self.assertEqual(fields.settle(row)["corners"]["status"], "confirmed")

    def test_a_reading_of_the_letterboxed_copy_back_on_the_photo(self):
        row = step1_row()
        row["size"] = [512, 512]
        for r in row["readers"].values():
            r["corners"] = r["cornersPeak"] = [[0.0, 0.25], [1.0, 0.25], [1.0, 0.75], [0.0, 0.75]]
        back = fields.unletterboxed(row, (1600, 800))
        self.assertEqual(back["readers"][fields.PRIMARY]["corners"], [[0.0, 0.0], [1.0, 0.0], [1.0, 1.0], [0.0, 1.0]])
        self.assertIs(fields.unletterboxed(back, (1600, 800)), back)


class LegendLadder(unittest.TestCase):
    def key(self, main="Q", read=("Q", 0.9), shift="", read_shift=("", 0.9)):
        return {"i": 0, "main": main, "shift": shift, "read": {"main": list(read), "shift": list(read_shift)}}

    def test_the_ladder(self):
        self.assertEqual(legend_ladder.ladder(self.key())["main"]["status"], "confirmed")
        self.assertEqual(legend_ladder.ladder(self.key(read=("W", 0.99)))["main"]["status"], "disputed")
        self.assertEqual(legend_ladder.ladder(self.key(read=("Q", 0.3)))["main"]["status"], "disputed")
        self.assertEqual(legend_ladder.ladder(self.key(), layout_ok=False)["main"]["status"], "disputed")

    def test_the_independent_reader_decides(self):
        k = self.key(read=("", 0.99))                                  # the key reader calls a printed cap blank
        got = legend_ladder.ladder(k, True, {"main": "Q", "shift": ""})["main"]
        self.assertEqual((got["value"], got["status"]), ("Q", "confirmed"))
        k = self.key(read=("W", 0.7))                                  # a cap moved here: both readers see a W
        got = legend_ladder.ladder(k, True, {"main": "W", "shift": ""})["main"]
        self.assertEqual((got["value"], got["status"]), ("W", "confirmed"))
        got = legend_ladder.ladder(k, True, {"main": "E", "shift": ""})["main"]
        self.assertEqual((got["value"], got["status"]), (None, "uncertain"))   # never the layout's when the check failed
        k = self.key(read=("", 0.95))                                  # both readers see nothing: they miss small legends
        self.assertEqual(legend_ladder.ladder(k, True, {"main": "", "shift": ""})["main"]["status"], "uncertain")
        k = self.key(read=("W", 0.95), read_shift=("", 0.9))           # a moved number cap whose small shift nobody saw
        got = legend_ladder.ladder(k, True, {"main": "W", "shift": ""})
        self.assertEqual((got["main"]["value"], got["shift"]["status"]), ("W", "uncertain"))
        k = self.key(read=("Q", 0.3))                                  # the layout's cap, read so: its empty shift holds
        got = legend_ladder.ladder(k, True, {"main": "Q", "shift": ""})["shift"]
        self.assertEqual((got["value"], got["status"]), ("", "confirmed"))

    def test_the_language_from_the_caps(self):
        keys = [{"i": i, "onMark": True, "read": {"main": [m, 0.95]}} for i, m in enumerate("ÅÄÖQWE")]
        alts = {"en-US": {0: ["[", ""], 1: ["'", ""], 2: [";", ""], 3: ["Q", ""], 4: ["W", ""], 5: ["E", ""]},
                "sv-SE": {0: ["Å", ""], 1: ["Ä", ""], 2: ["Ö", ""], 3: ["Q", ""], 4: ["W", ""], 5: ["E", ""]}}
        got = legend_ladder.language_evidence(keys, alts)
        self.assertEqual((got["pick"], got["telling"], got["strong"]), ("sv-SE", 3, False))   # three keys: not enough
        keys += [{"i": 6, "onMark": True, "read": {"main": ["Ü", 0.95]}}]
        alts["en-US"][6], alts["sv-SE"][6] = ["]", ""], ["Ü", ""]
        alts["en-US"][7], alts["sv-SE"][7] = ["\\", ""], ["'", ""]
        keys += [{"i": 7, "onMark": True, "read": {"main": ["'", 0.95]}}]
        got = legend_ladder.language_evidence(keys, alts)
        self.assertEqual((got["pick"], got["telling"], got["strong"]), ("sv-SE", 5, True))
        self.assertIsNone(legend_ladder.language_evidence(keys, {"en-US": alts["en-US"]}))


class ClaudeRung(unittest.TestCase):
    def read(self, main="Q", shift="", altgr="", extra=(), sure=True):
        return {"main": main, "shift": shift, "altgr": altgr, "extra": list(extra), "sure": sure}

    def test_legends_compared_as_sets_in_one_spelling(self):
        same = claude_reads.same_reading
        self.assertTrue(same(self.read("← Backspace"), self.read("Backspace")))       # a sign beside a word
        self.assertTrue(same(self.read("-", "_"), self.read("–", "_")))                # dash variants
        self.assertTrue(same(self.read("▲"), self.read("↑")))
        self.assertTrue(same(self.read("q"), self.read("Q")))
        self.assertTrue(same(self.read("F9", extra=["[mute]"]), self.read("F9", altgr="[speaker-off]")))
        self.assertFalse(same(self.read("F9", extra=["[mute]"]), self.read("F9")))     # a missing icon is a difference
        self.assertTrue(same(self.read("☼", extra=["F1"]), self.read("F1", extra=["[brightness-down]"])))   # places are conventions
        self.assertTrue(same(self.read("M4\nDEL"), self.read("M4", extra=["DEL"])))
        self.assertTrue(same(self.read("Page\nUp"), self.read("Page Up")))
        self.assertFalse(same(self.read("⌘"), self.read("⌥")))                          # the keys' own signs stay apart
        self.assertFalse(same(self.read("Bild ↑"), self.read("Bild ↓")))                # an arrow beside a word is part of it
        self.assertTrue(same(self.read("⇧ Shift"), self.read("Shift")))                 # ... but for decoration
        self.assertTrue(same(self.read("<onigiri artisan>"), self.read("[artisan]")))
        self.assertFalse(same(self.read("I"), self.read("/")))

    def test_the_rule(self):
        rule, r = claude_reads.rule, self.read
        both = lambda a, b: {"claude-sonnet": a, "claude-opus": b}
        expected = {"main": "Q", "shift": ""}
        self.assertEqual(rule(both(r(), r()), expected)["status"], "confirmed")
        self.assertEqual(rule(both(r(), r(sure=False)), expected)["status"], "uncertain")
        self.assertEqual(rule(both(r(), r("O")), expected)["status"], "uncertain")
        self.assertEqual(rule({"claude-sonnet": r()}, expected)["status"], "waiting")
        changed = both(r("W"), r("W"))                                   # not what the layout expects: the board view decides
        self.assertEqual(rule(changed, expected)["status"], "waiting")
        self.assertEqual(rule(changed, None)["status"], "waiting")      # the layout expects nothing here
        got = rule(changed, expected, r("W"))
        self.assertEqual((got["status"], got["value"]["main"]), ("confirmed", "W"))
        self.assertEqual(rule(changed, expected, r("W", sure=False))["status"], "uncertain")
        self.assertEqual(rule(changed, expected, r("Q"))["status"], "uncertain")


class PseudoLabels(unittest.TestCase):
    def test_a_key_labelled_with_what_the_ladder_confirmed(self):
        k = {"i": 3, "u": [1, 1, 1, 1], "main": "Q", "shift": "", "cap": "#e0e0e0",
             "read": {"main": ["W", 0.7], "shift": ["!", 0.9], "cap": "#e8e8e8"}}
        ladder = legend_ladder.ladder(k, True, {"main": "W", "shift": "?"})
        label = pseudo.key_label(k, ladder)
        self.assertEqual(label["shows"], {"main": "W"})                 # the changed cap, as it is
        self.assertIn("shift", label["unsure"])
        self.assertEqual(label["cap"], "#e4e4e4")
        legends, classes, marks, colours, weights = train_keys.labels(label)
        self.assertEqual(legends[0], train_keys.LEGEND["W"])
        self.assertEqual(legends[1:], [-1, -1])
        self.assertEqual(classes[2:], [-1, -1])                         # pressed and worn not known
        k["read"]["cap"] = "#202020"                                    # too far from step 1's: unknown
        self.assertIn("cap", pseudo.key_label(k, ladder)["unsure"])

    def test_a_disputed_key_cut_at_its_own_shape(self):
        photo = Image.new("RGB", (800, 600), (200, 200, 200))
        crop = pseudo.cut_key(photo, [[100, 100], [300, 100], [300, 150], [100, 150]])
        self.assertEqual(crop.size, (512, 128))                         # 4:1, at most
        self.assertEqual(pseudo.cut_key(photo, [[10, 10], [60, 10], [60, 60], [10, 60]]).size, (128, 128))

    def test_letterboxed_corners(self):
        self.assertEqual(pseudo.letterboxed([[0, 0], [1, 1]], (1600, 800)), [[0.0, 0.25], [1.0, 0.75]])

    def test_shares(self):
        w = train_keys.shared([np.ones(900), np.ones(100)], {1: 0.25})
        self.assertAlmostEqual(w[900:].sum() / w.sum(), 0.25)
        self.assertTrue(np.allclose(train_keys.shared([np.ones(3), np.ones(2)], {}), 1))
        self.assertTrue(np.allclose(train_aligner.shared([np.ones(900), np.ones(100)], {1: 0.1})[900:].sum() / 1000, 0.1))

    def test_sets_from_judged_photos(self):
        """A small real set with two judged photos (one that agrees, one that does not, with a field the
        catalogue rejects): the reader set keeps every photo with its confirmed fields, the key and aligner sets
        hold the one that agrees (its disputed key settled by the independent reader) and the trainers read
        them, and the other goes to review."""
        with tempfile.TemporaryDirectory() as tmp:
            real = Path(tmp)
            for d in ("photos", "train/photos", "train/masks"):
                (real / d).mkdir(parents=True)
            rng = np.random.default_rng(0)
            rows, judged = [], []
            for n, agree in ((0, 0.95), (1, 0.3)):
                id_ = f"test-{n:012x}"
                Image.fromarray(rng.integers(0, 255, (600, 900, 3), np.uint8)).save(real / "photos" / f"{id_}.jpg")
                Image.new("RGB", (512, 512)).save(real / "train" / "photos" / f"{id_}.jpg")
                Image.new("L", (512, 512)).save(real / "train" / "masks" / f"{id_}.png")
                rows.append({"id": id_, "seed": 20 * n + 1, "labels": {}, "area": 0.4, "corners": None})
                keys = []
                for i in range(12):                           # one row of 12 keys across the photo's middle
                    x0 = 0.1 + i * 0.065
                    letter = "QWERTYUIOP[]"[i]
                    k = {"i": i, "u": [i, 0, 1, 1], "main": letter, "shift": "", "cap": "#e0e0e0",
                         "top": [[x0, 0.4], [x0 + 0.05, 0.4], [x0 + 0.05, 0.47], [x0, 0.47]], "onMark": True, "layoutOk": True,
                         "read": {"main": ["Z" if i == 0 else letter, 0.8], "shift": ["", 0.9], "state": ["complete", 1.0], "cap": "#e2e2e2"}}
                    k["legends"] = legend_ladder.ladder(k)
                    keys.append(k)
                settled = fields.settle(step1_row(), {"standard": ("iso", "layouts=ISO")} if n else None, marks=agree)
                judged.append({"id": id_, "size": [900, 600], "fields": settled, "picked": {"ref": "qmk:60_ansi"}, "colours": {},
                               "corners": [[0.08, 0.35], [0.9, 0.35], [0.9, 0.5], [0.08, 0.5]], "caseMm": [250.0, 30.0, 18, 26],
                               "languageEvidence": None, "fit": True, "share": agree, "keysOnMarks": agree, "marksOnKeys": agree,
                               "agreement": agree, "marks": 12, "keys": keys})
            (real / "train" / "scenes.jsonl").write_text("".join(json.dumps(r) + "\n" for r in rows))
            out = real / "pseudo-test"
            (out / "disputes").mkdir(parents=True)
            (out / "judged.jsonl").write_text("".join(json.dumps(j, ensure_ascii=False) + "\n" for j in judged))
            (out / "disputes" / "read-vlm.jsonl").write_text(json.dumps({"board": rows[0]["id"], "key": 0, "main": "Z", "shift": ""}) + "\n")
            pseudo.sets(type("A", (), {"real": str(real), "label": "test", "independent": "vlm"}))
            reader = [json.loads(line) for line in (out / "reader" / "scenes.jsonl").read_text().splitlines()]
            self.assertEqual([r["id"] for r in reader], [r["id"] for r in rows])
            V = pseudo.VOCAB
            self.assertEqual({k: v for k, v in reader[0]["labels"].items() if k != "colours"},
                             {"ref": V["ref"].index("qmk:60_ansi"), "size": V["size"].index("60"), "standard": V["standard"].index("ansi"),
                              "language": V["language"].index("en-US"), "split": V["split"].index("unibody")})
            self.assertEqual(reader[0]["corners"], pseudo.letterboxed(step1_row()["readers"][fields.PRIMARY]["corners"], (900, 600)))
            self.assertNotIn("ref", reader[1]["labels"])                # the marks do not fit: no layout
            self.assertNotIn("standard", reader[1]["labels"])           # rejected by the catalogue
            self.assertEqual(json.loads((out / "sets.json").read_text())["fieldsRejected"], {"standard": 1})
            review = [json.loads(line) for line in (out / "review.jsonl").read_text().splitlines()]
            self.assertEqual([r["id"] for r in review], [rows[1]["id"]])
            sets = json.loads((out / "sets.json").read_text())
            self.assertEqual(sets["legends"]["changed"], 1)             # the Z where the layout has a Q
            keys_rows = [{**json.loads(line), "folder": out / "keys"} for line in (out / "keys" / "scenes.jsonl").read_text().splitlines()]
            self.assertEqual([r["id"] for r in keys_rows], [rows[0]["id"]])
            x, legends, classes, marks, colours, weights = train_keys.Photos(keys_rows, False, None)[0]
            self.assertEqual(tuple(x.shape), (12, 3, 96, 96))
            self.assertEqual(legends[0, 0].item(), train_keys.LEGEND["Z"])
            self.assertEqual(legends[1, 0].item(), train_keys.LEGEND["W"])
            align_rows = [{**json.loads(line), "folder": out / "aligner"} for line in (out / "aligner" / "scenes.jsonl").read_text().splitlines()]
            canvas, heat, _ = train_aligner.Boards(align_rows, None, False)[0]
            self.assertEqual(tuple(canvas.shape), (3, 768, 1024))
            # what is settled is kept; photo 0 is nearly complete (the changed Z cap's shift was never read: open),
            # photo 1's Z (no independent reading) stays open too
            args = type("A", (), {"real": str(real), "label": "test", "independent": "vlm"})
            pseudo.keep_settled(args)
            kept = [json.loads(line) for line in (out / "labels-settled.jsonl").read_text().splitlines()]
            self.assertEqual((kept[0]["boardFinal"], kept[0]["keysSettled"]), (True, round(11 / 12, 4)))
            self.assertEqual(kept[0]["keys"][0]["legends"]["shift"]["status"], "open")
            self.assertEqual((out / "complete.jsonl").read_text(), "")
            self.assertEqual(kept[1]["keys"][0]["legends"]["main"], {"value": None, "status": "open", "sources": kept[1]["keys"][0]["legends"]["main"]["sources"]})
            self.assertEqual(kept[0]["keys"][0]["legends"]["main"]["value"], "Z")
            judged[0]["fields"]["ref"]["status"] = "uncertain"             # a later run that no longer confirms it
            (out / "judged.jsonl").write_text("".join(json.dumps(j, ensure_ascii=False) + "\n" for j in judged))
            pseudo.keep_settled(args)
            again = json.loads((out / "labels-settled.jsonl").read_text().splitlines()[0])
            self.assertEqual((again["fields"]["ref"]["status"], again["fields"]["ref"]["value"]), ("final", "qmk:60_ansi"))
            self.assertGreater(heat.max().item(), 0.9)          # the keys' centres are marked


if __name__ == "__main__":
    unittest.main()
