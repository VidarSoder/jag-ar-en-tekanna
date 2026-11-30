"""Serve a site locally with caching off, so every reload runs the latest code and models.

Python's plain http.server lets the browser cache JavaScript modules, so changes don't
show until a hard reload. This is the same server with `Cache-Control: no-store`, and it
gzips text files the way a real host does, so speed measurements here are fair.

A site calls serve() from its own thin dev-server script:

    serve(app, dist, build, watch, port, built)
      app     the site's source folder, served as it is
      dist    the built site's folder, served instead when built is true
      build   the site's build script (node), run before a page of dist is served whenever
              anything in watch is newer than the last build
      watch   the folders a build depends on (the site's source, its build, web-shell/)

The header's links to the other apps (site/sites.json) point at their live sites; served here they
point at each app's own local server instead (devPort, on the host the page was asked for), so
switching apps stays local.

web-shell/site/ is served under /shell/ when app/ is (the build copies it there in dist/). A page
asking for the shared header or footer (<!--shell:top page-->) is served filled in, as built.
"""

import functools
import gzip
import json
import http.server
import os
import subprocess
import threading
from pathlib import Path

TEXT = (".html", ".js", ".css", ".json", ".svg", ".webmanifest")
SITES = Path(__file__).resolve().parent.parent / "site" / "sites.json"


def local_links(html, host):
    """The header's links to the other apps, to their local servers on this host."""
    name = (host or "127.0.0.1").rsplit(":", 1)[0]
    for app in json.loads(SITES.read_text()):
        if app.get("devPort"):
            html = html.replace(f'href="{app["href"]}"'.encode(), f'href="http://{name}:{app["devPort"]}/"'.encode())
    return html
SHELL = Path(__file__).resolve().parent.parent


def newest(*dirs):
    return max((e.stat().st_mtime for d in dirs for root, _, names in os.walk(d) for e in map(lambda n: Path(root) / n, names)), default=0)


def handler_for(dist, build, watch, built):
    building = threading.Lock()

    def fresh_dist():
        """Build dist again if the site or its build changed since it was last built."""
        with building:
            made = (dist / "index.html").stat().st_mtime if (dist / "index.html").exists() else 0
            if newest(*watch) > made:
                print("site changed: building dist", flush=True)
                subprocess.run(["node", str(build)], cwd=SHELL.parent, check=False, capture_output=True)

    class NoCache(http.server.SimpleHTTPRequestHandler):
        extensions_map = {**http.server.SimpleHTTPRequestHandler.extensions_map, ".wasm": "application/wasm", ".js": "text/javascript",
                          ".mjs": "text/javascript", ".webmanifest": "application/manifest+json", ".webp": "image/webp"}

        def translate_path(self, path):
            if not built and path.startswith("/shell/"):
                return str(SHELL / "site" / path[len("/shell/"):].split("?")[0].split("#")[0])
            found = super().translate_path(path)           # a page's clean address (/delade), as Cloudflare serves it
            return f"{found}.html" if not Path(found).exists() and Path(f"{found}.html").is_file() else found

        def end_headers(self):
            self.send_header("Cache-Control", "no-store")
            super().end_headers()

        def send_head(self):
            path = Path(self.translate_path(self.path))
            if path.is_dir():
                path = path / "index.html"
            if built and path.suffix == ".html":
                fresh_dist()
            if path.suffix == ".html" and path.is_file():
                html = path.read_bytes()
                if not built and b"<!--shell:" in html:
                    # The shared header and footer, filled in as the build does (building/chrome.mjs).
                    html = subprocess.run(["node", str(SHELL / "building" / "chrome.mjs"), str(path.parent), path.name],
                                          capture_output=True, check=True).stdout
                html = local_links(html, self.headers.get("Host", ""))
                body = gzip.compress(html, 6) if "gzip" in self.headers.get("Accept-Encoding", "") else html
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                if body is not html:
                    self.send_header("Content-Encoding", "gzip")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                if self.command != "HEAD":
                    self.wfile.write(body)
                return None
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

    return NoCache


def serve(app, dist, build, watch, port, built):
    root = Path(dist if built else app)
    handler = functools.partial(handler_for(Path(dist), Path(build), [*watch, SHELL], built), directory=str(root))
    with http.server.ThreadingHTTPServer(("127.0.0.1", port), handler) as server:
        print(f"serving {root.relative_to(SHELL.parent)} on http://127.0.0.1:{port} (no caching, gzip)")
        server.serve_forever()
