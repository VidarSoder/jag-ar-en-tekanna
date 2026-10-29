"""Serve SeeLab locally (web-shell/serving/dev_server.py).

    python3 landing-page/dev-server.py [port] [--dist]     default port 4820
"""

import sys
from pathlib import Path

PART = Path(__file__).resolve().parent
sys.path.insert(0, str(PART.parent / "web-shell" / "serving"))
from dev_server import serve  # noqa: E402

if __name__ == "__main__":
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    serve(app=PART / "app", dist=PART / "dist", build=PART / "publishing" / "build.mjs",
          watch=[PART / "app", PART / "publishing", PART.parent / "web-shell"], port=int(args[0]) if args else 4820, built="--dist" in sys.argv)
