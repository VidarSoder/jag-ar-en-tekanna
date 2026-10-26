"""Make the example photos small for the page: each JPEG in app/examples/photos becomes a
WebP (same size, quality 82) and a 96 px square thumbnail in app/examples/thumbs (shown at
48 px). The JPEG is then removed. Photos already converted are left alone. Needs ImageMagick.

    python3 mug-from-photo/publishing/make-examples.py
"""

import subprocess
from pathlib import Path

EXAMPLES = Path(__file__).resolve().parents[1] / "app" / "examples"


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


if __name__ == "__main__":
    main()
