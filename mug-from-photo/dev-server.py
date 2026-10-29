"""Serve the app locally with caching off, so every reload runs the latest code and model.

Python's plain http.server lets the browser cache JavaScript modules, so changes don't
show until a hard reload. This is the same server with `Cache-Control: no-store`, and it
gzips text files the way a real host does, so speed measurements here are fair.

    python3 mug-from-photo/dev-server.py [port] [--dist]
      default port 8765; serves mug-from-photo/app, or with --dist the built site
      (publishing/build.mjs) in mug-from-photo/dist, built again before a page is served
      whenever anything in app/ or publishing/ is newer than the last build
"""

import functools
import gzip
import http.server
import os
import subprocess
import sys
import threading
from pathlib import Path

TEXT = (".html", ".js", ".css", ".json", ".svg", ".webmanifest")
PART = Path(__file__).resolve().parent
DIST = "--dist" in sys.argv
building = threading.Lock()


def newest(*dirs):
    return max((e.stat().st_mtime for d in dirs for root, _, names in os.walk(d) for e in map(lambda n: Path(root) / n, names)), default=0)


def fresh_dist():
    """Build dist again if the app or the build changed since it was last built."""
    with building:
        built = (PART / "dist" / "index.html").stat().st_mtime if (PART / "dist" / "index.html").exists() else 0
        if newest(PART / "app", PART / "publishing") > built:
            print("app changed: building dist", flush=True)
            subprocess.run(["node", str(PART / "publishing" / "build.mjs")], cwd=PART.parent, check=False, capture_output=True)


class NoCache(http.server.SimpleHTTPRequestHandler):
    extensions_map = {**http.server.SimpleHTTPRequestHandler.extensions_map, ".wasm": "application/wasm", ".js": "text/javascript",
                      ".mjs": "text/javascript", ".webmanifest": "application/manifest+json", ".webp": "image/webp"}

    def end_headers(self):
        self.send_header("Cache-Control", "no-store")
        super().end_headers()

    def send_head(self):
        path = Path(self.translate_path(self.path))
        if path.is_dir():
            path = path / "index.html"
        if DIST and path.suffix == ".html":
            fresh_dist()
        if path.suffix in TEXT and path.is_file() and "gzip" in self.headers.get("Accept-Encoding", ""):
            body = gzip.compress(path.read_bytes(), 6)
            self.send_response(200)
            self.send_header("Content-Type", self.guess_type(str(path)))
            self.send_header("Content-Encoding", "gzip")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            if self.command != "HEAD":
                self.wfile.write(body)
            return None
        return super().send_head()


def main():
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    port = int(args[0]) if args else 8765
    root = PART / ("dist" if DIST else "app")
    handler = functools.partial(NoCache, directory=str(root))
    with http.server.ThreadingHTTPServer(("127.0.0.1", port), handler) as server:
        print(f"serving {root.relative_to(root.parent.parent)} on http://127.0.0.1:{port} (no caching, gzip)")
        server.serve_forever()


if __name__ == "__main__":
    main()
