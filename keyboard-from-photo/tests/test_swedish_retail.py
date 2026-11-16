"""Every keyboard on sale at Swedish shops builds out of the box (catalog/swedish-retail.json, from Prisjakt's
listings): each layout a Nordic listing is built as (its product layout, or the standard ISO layout of its size),
and every shop product's ISO layout the vocab holds, expands and builds in Swedish, with the Swedish letters where a
Swedish board has them (Å right of P, Ö right of L, Ä right of Ö, the ISO key < left of Z), and in Norwegian and
Danish with theirs. The owner, 2026-11-16: "all keyboard currently sold at all normal swedish retailers should work
out of the box". Through the one builder (building/builder.py), so Node is needed; no torch.

    mug-from-photo/training/.venv/bin/python keyboard-from-photo/tests/test_swedish_retail.py
"""

import json
import sys
import unittest
from pathlib import Path

PART = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PART / "building"))
from builder import Builder  # noqa: E402

RETAIL = json.loads((PART / "catalog" / "swedish-retail.json").read_text())
VOCAB = json.loads((PART / "training" / "reader" / "vocab.json").read_text())["lists"]
LETTERS = {"sv-SE": ("Ö", "Ä", "Å"), "nb-NO": ("Ø", "Æ", "Å"), "da-DK": ("Æ", "Ø", "Å")}   # right of L, right of that, right of P


def layouts():
    nordic = {x["builtAs"] for x in RETAIL["listings"] if x["nordic"] and x["builtAs"]}
    products = {r for r in VOCAB["ref"] if r.startswith("catalog:") and r.endswith("-iso") and "apple" not in r}
    return sorted(nordic | products)


def description(ref, language):
    return {"schema": "keyboard/1", "id": "swedish-retail-check", "layout": {"standard": "iso", "ref": ref},
            "keycaps": {"legends": {"language": language}}}


def by_main(keys):
    out = {}
    for k in keys:
        main = (k.get("legend") or {}).get("main") if isinstance(k.get("legend"), dict) else None
        if main:
            out.setdefault(main, k)
    return out


class SwedishRetail(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.builder = Builder()

    @classmethod
    def tearDownClass(cls):
        cls.builder.close()

    def test_catalogue_is_whole(self):
        about = RETAIL["about"]
        self.assertEqual(about["listings"], len(RETAIL["listings"]))
        self.assertGreater(about["nordic"], 500)
        sized = [x for x in RETAIL["listings"] if x["nordic"] and x["size"] in ("full", "tkl", "96", "75", "65", "60")]
        self.assertTrue(all(x["builtAs"] for x in sized), "a Nordic listing of a standard size with nothing to build it as")

    def test_every_layout_has_its_letters(self):
        for ref in layouts():
            for language, (right_of_l, right_of_that, right_of_p) in LETTERS.items():
                with self.subTest(ref=ref, language=language):
                    full, _ = self.builder.expand(description(ref, language))
                    keys = by_main(full["keys"])
                    for letter in (right_of_l, right_of_that, right_of_p, "<", "P", "L", "Z"):
                        self.assertIn(letter, keys, f"{ref} {language}: no {letter}")
                    p, l, z = keys["P"], keys["L"], keys["Z"]
                    a, b, c, iso = keys[right_of_p], keys[right_of_l], keys[right_of_that], keys["<"]
                    self.assertEqual((c["y"], b["y"], a["y"], iso["y"]), (l["y"], l["y"], p["y"], z["y"]), f"{ref} {language}: rows")
                    self.assertTrue(p["x"] < a["x"] and l["x"] < b["x"] < c["x"] and iso["x"] < z["x"], f"{ref} {language}: order")

    def test_every_layout_builds_in_swedish(self):
        for ref in layouts():
            with self.subTest(ref=ref):
                glb = self.builder.build(description(ref, "sv-SE")).glb
                self.assertGreater(len(glb), 100000)


if __name__ == "__main__":
    unittest.main()
