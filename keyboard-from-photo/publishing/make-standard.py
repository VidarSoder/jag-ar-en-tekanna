"""SeeTangent's standard keyboard: what the page builds for a photo of a keyboard it cannot read yet
(and, later, what fills every field a reading leaves out). It is a keyboard/1 description like any
other (description/standard/standard-keyboard.json: a Swedish ISO TKL, MX internals, dark caps with
the brand's red on Esc and Enter, the name printed on the case), built by the same builder and the
same build animation, on the gaming desk:

    app/standard/model.glb          the standard keyboard on the desk, still building itself
    app/standard/description.json   its keyboard/1 description, layout and legends filled in

    mug-from-photo/training/.venv/bin/python keyboard-from-photo/publishing/make-standard.py
"""

import json
import sys
from pathlib import Path

PART = Path(__file__).resolve().parent.parent
OUT = PART / "app" / "standard"
sys.path.insert(0, str(PART / "building"))
from builder import Builder  # noqa: E402

SOURCE = PART / "description" / "standard" / "standard-keyboard.json"


def main():
    kb = json.loads(SOURCE.read_text())
    with Builder() as builder:
        glb = builder.build(kb, desk=True, finish="matte", clean_sides=True).glb       # its case drawn matte, as it always was
        full, origin = builder.expand(kb)
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "model.glb").write_bytes(glb)
    (OUT / "description.json").write_text(json.dumps(full, indent=1, ensure_ascii=False) + "\n")
    print("standard", origin, len(full["keys"]), "keys", (OUT / "model.glb").stat().st_size // 1024, "KB")


if __name__ == "__main__":
    main()
