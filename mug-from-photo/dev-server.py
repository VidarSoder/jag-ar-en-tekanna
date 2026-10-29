"""Serve SeeKopp locally with caching off and gzip, with the shared dev server
(web-shell/serving/dev_server.py).

    python3 mug-from-photo/dev-server.py [port] [--dist]
      default port 4817; serves mug-from-photo/app, or with --dist the built site
      (publishing/build.mjs) in mug-from-photo/dist, built again before a page is served
      whenever anything in app/, publishing/ or web-shell/ is newer than the last build
"""

import sys
from pathlib import Path

PART = Path(__file__).resolve().parent
sys.path.insert(0, str(PART.parent / "web-shell" / "serving"))
from dev_server import serve  # noqa: E402

if __name__ == "__main__":
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    serve(app=PART / "app", dist=PART / "dist", build=PART / "publishing" / "build.mjs",
          watch=[PART / "app", PART / "publishing"], port=int(args[0]) if args else 4817, built="--dist" in sys.argv)
