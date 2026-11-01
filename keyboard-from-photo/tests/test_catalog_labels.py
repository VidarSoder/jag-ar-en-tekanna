import importlib.util
import unittest
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[1] / "training" / "real" / "catalog-labels.py"
SPEC = importlib.util.spec_from_file_location("catalog_labels", SCRIPT)
catalog_labels = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(catalog_labels)


class CatalogLabelsTest(unittest.TestCase):
    def test_unambiguous_form_and_ansi(self):
        labels, source = catalog_labels.labels_for({"form_factor": "75_percent", "layouts": "ANSI", "brand": "Unknown", "model": "Board"})
        vocab = catalog_labels.vocab.VOCAB
        self.assertEqual(vocab["size"][labels["size"]], "75")
        self.assertEqual(vocab["standard"][labels["standard"]], "ansi")
        self.assertEqual(source["size"], "form_factor=75_percent")

    def test_ambiguous_layout_and_unknown_form_are_omitted(self):
        labels, _ = catalog_labels.labels_for({"form_factor": "96_percent", "layouts": "ISO;ANSI", "brand": "Unknown", "model": "Board"})
        self.assertNotIn("size", labels)
        self.assertNotIn("standard", labels)

    def test_known_model_requires_exact_normalized_name(self):
        vocab = catalog_labels.vocab
        name = vocab.VOCAB["model"][1]
        self.assertIn("model", catalog_labels.labels_for({"brand": "Filco", "model": "Majestouch"})[0])
        self.assertNotIn("model", catalog_labels.labels_for({"brand": "Filco", "model": "Majestouch imitation"})[0])


if __name__ == "__main__":
    unittest.main()
