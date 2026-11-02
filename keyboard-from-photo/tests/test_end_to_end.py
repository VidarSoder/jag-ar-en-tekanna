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


class PseudoLabels(unittest.TestCase):
    def test_a_key_labelled_where_the_layout_and_the_reader_agree(self):
        k = {"i": 3, "u": [1, 1, 1, 1], "main": "Q", "shift": "", "cap": "#e0e0e0",
             "read": {"main": ["Q", 0.4], "shift": ["!", 0.9], "cap": "#e8e8e8"}}
        label = pseudo.key_label(k)
        self.assertEqual(label["shows"], {"main": "Q"})
        self.assertIn("shift", label["unsure"])
        self.assertEqual(label["cap"], "#e4e4e4")
        k["read"]["cap"] = "#202020"                          # too far from step 1's: unknown
        self.assertIn("cap", pseudo.key_label(k)["unsure"])

    def test_the_key_reader_trainer_leaves_unsure_out(self):
        k = pseudo.key_label({"i": 0, "u": [0, 0, 1, 1], "main": "Q", "shift": "", "cap": "#e0e0e0",
                              "read": {"main": ["Q", 0.9], "shift": ["!", 0.9], "cap": "#101010"}})
        legends, classes, marks, colours, weights = train_keys.labels(k)
        self.assertEqual(legends[0], train_keys.LEGEND["Q"])
        self.assertEqual(legends[1:], [-1, -1])              # shift disagreed; AltGr never read
        self.assertEqual(classes[2:], [-1, -1])              # pressed and worn not known
        self.assertEqual(weights, [0.0, 0.0, 0.0])           # marks, cap colour and legend colour not known

    def test_letterboxed_corners(self):
        self.assertEqual(pseudo.letterboxed([[0, 0], [1, 1]], (1600, 800)), [[0.0, 0.25], [1.0, 0.75]])

    def test_shares(self):
        w = train_keys.shared([np.ones(900), np.ones(100)], {1: 0.25})
        self.assertAlmostEqual(w[900:].sum() / w.sum(), 0.25)
        self.assertTrue(np.allclose(train_keys.shared([np.ones(3), np.ones(2)], {}), 1))
        self.assertTrue(np.allclose(train_aligner.shared([np.ones(900), np.ones(100)], {1: 0.1})[900:].sum() / 1000, 0.1))

    def test_sets_from_judged_photos(self):
        """A small real set with two judged photos (one that agrees, one that does not): the reader set keeps
        every photo and labels the one that agrees, the key and aligner sets hold it and the trainers read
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
                    keys.append({"i": i, "u": [i, 0, 1, 1], "main": "QWERTYUIOP[]"[i], "shift": "", "cap": "#e0e0e0",
                                 "top": [[x0, 0.4], [x0 + 0.05, 0.4], [x0 + 0.05, 0.47], [x0, 0.47]], "onMark": True,
                                 "read": {"main": ["QWERTYUIOP[]"[i], 0.8], "shift": ["", 0.9], "state": ["complete", 1.0], "cap": "#e2e2e2"}})
                judged.append({"id": id_, "size": [900, 600], "picked": {"ref": "qmk:60_ansi", "size": "60", "standard": "ansi"},
                               "sure": {"ref": 0.9, "size": 0.95, "standard": 0.99}, "colours": {}, "corners": [[0.08, 0.35], [0.9, 0.35], [0.9, 0.5], [0.08, 0.5]],
                               "caseMm": [250.0, 30.0, 18, 26], "fit": True, "share": agree, "keysOnMarks": agree, "marksOnKeys": agree,
                               "agreement": agree, "marks": 12, "keys": keys})
            (real / "train" / "scenes.jsonl").write_text("".join(json.dumps(r) + "\n" for r in rows))
            out = real / "pseudo-test"
            out.mkdir()
            (out / "judged.jsonl").write_text("".join(json.dumps(j) + "\n" for j in judged))
            pseudo.sets(type("A", (), {"real": str(real), "label": "test"}))
            reader = [json.loads(line) for line in (out / "reader" / "scenes.jsonl").read_text().splitlines()]
            self.assertEqual([r["id"] for r in reader], [r["id"] for r in rows])
            self.assertEqual(reader[0]["labels"], {"ref": pseudo.VOCAB["ref"].index("qmk:60_ansi"), "size": pseudo.VOCAB["size"].index("60"),
                                                   "standard": pseudo.VOCAB["standard"].index("ansi")})
            self.assertEqual(reader[1]["labels"], {})
            review = [json.loads(line) for line in (out / "review.jsonl").read_text().splitlines()]
            self.assertEqual([r["id"] for r in review], [rows[1]["id"]])
            keys_rows = [{**json.loads(line), "folder": out / "keys"} for line in (out / "keys" / "scenes.jsonl").read_text().splitlines()]
            self.assertEqual([r["id"] for r in keys_rows], [rows[0]["id"]])
            x, legends, classes, marks, colours, weights = train_keys.Photos(keys_rows, False, None)[0]
            self.assertEqual(tuple(x.shape), (12, 3, 96, 96))
            self.assertEqual(legends[0, 0].item(), train_keys.LEGEND["Q"])
            align_rows = [{**json.loads(line), "folder": out / "aligner"} for line in (out / "aligner" / "scenes.jsonl").read_text().splitlines()]
            canvas, heat, _ = train_aligner.Boards(align_rows, None, False)[0]
            self.assertEqual(tuple(canvas.shape), (3, 768, 1024))
            self.assertGreater(heat.max().item(), 0.9)          # the keys' centres are marked


if __name__ == "__main__":
    unittest.main()
