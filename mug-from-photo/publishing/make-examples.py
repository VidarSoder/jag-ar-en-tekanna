"""Make the example photos small for the page: each JPEG in app/examples/photos becomes a
WebP (same size, quality 82) and a 96 px square thumbnail in app/examples/thumbs (shown at
48 px). The JPEG is then removed. Photos already converted are left alone. Then the page's
row of examples (app/index.html, the "Exempelfoton" group) is written from manifest.json, in
its order, so the two never disagree. Needs ImageMagick.

    python3 mug-from-photo/publishing/make-examples.py

Every example must be a photo the models were never trained on: tests/examples-untrained.test.mjs
checks the manifest against the training data's lists (the page's footer says so).
"""

import json
import re
import subprocess
from html import escape
from pathlib import Path

EXAMPLES = Path(__file__).resolve().parents[1] / "app" / "examples"
PAGE = EXAMPLES.parent / "index.html"


def main():
    thumbs = EXAMPLES / "thumbs"
    thumbs.mkdir(exist_ok=True)
    for jpg in sorted((EXAMPLES / "photos").glob("*.jpg")):
        webp = jpg.with_suffix(".webp")
        subprocess.run(["magick", jpg, "-auto-orient", "-strip", "-quality", "82", webp], check=True)
        subprocess.run(["magick", jpg, "-auto-orient", "-strip", "-resize", "96x96^", "-gravity", "center", "-extent", "96x96",
                        "-quality", "70", thumbs / webp.name], check=True)
        jpg.unlink()
        print(f"{webp.name}: {webp.stat().st_size // 1024} KB, thumb {(thumbs / webp.name).stat().st_size // 1024} KB")
    write_dock()


def write_dock():
    """The page's example buttons, one per manifest entry."""
    examples = json.loads((EXAMPLES / "manifest.json").read_text())
    rows = "".join(f'      <button type="button" class="ex" data-photo="examples/{e["file"]}" aria-label="{escape(e["label"])}">'
                   f'<img src="examples/{e["thumb"]}" alt="" width="48" height="48"></button>\n' for e in examples)
    page = PAGE.read_text()
    page, n = re.subn(r'(<div class="dock" role="group" aria-label="Exempelfoton">\n)(?:\s*<button type="button" class="ex"[^\n]*\n)*',
                      lambda m: m.group(1) + rows, page)
    assert n == 1, "the examples' row was not found in index.html"
    PAGE.write_text(page)
    print(f"index.html: {len(examples)} examples")


if __name__ == "__main__":
    main()
