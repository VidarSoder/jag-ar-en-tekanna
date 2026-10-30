"""Read one's own photos on this machine, until the builder runs in the browser: a small local
server the page (localhost only) sends a photo to. It reads the photo with a trained reader run,
turns the reading into a keyboard/1 description, builds it with the examples' builder and build
animation, puts it on the desk, and sends the GLB back; what it read goes in the X-Reading header
(JSON: the description, each name and how sure, the outline's corners).

    mug-from-photo/training/.venv/bin/python keyboard-from-photo/training/reader/serve-reading.py [--run r3] [--port 4822]

The page tries it only when served from localhost, and builds the standard keyboard when it is not
running. Each reading is kept in training/runs/<run>/readings/<time>/ (photo, description, reading).
"""

import argparse
import importlib.util
import io
import json
import sys
import time
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from threading import Lock

from PIL import Image, ImageOps

HERE = Path(__file__).resolve().parent
PART = HERE.parents[1]
def module(name, path):
    """A module by its file (the reader's and the builder's both have a model.py, so not by sys.path)."""
    spec = importlib.util.spec_from_file_location(name, path)
    loaded = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(loaded)
    return loaded


read_photo = module("read_photo", HERE / "read-photo.py")
merge = module("merge_setting", PART / "eval" / "references" / "building" / "merge_setting.py").merge

SETTING = PART / "app" / "scene" / "setting.glb"
ALLOWED = ("http://localhost:", "http://127.0.0.1:")          # the page on this machine only


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--run", default="r3")
    ap.add_argument("--port", type=int, default=4822)
    a = ap.parse_args()
    net = read_photo.load_run(HERE.parent / "runs" / a.run)
    lock = Lock()                                        # one reading at a time: the builder is not thread-safe

    class Reading(BaseHTTPRequestHandler):
        def cors(self):
            origin = self.headers.get("Origin", "")
            if origin.startswith(ALLOWED):
                self.send_header("Access-Control-Allow-Origin", origin)
                self.send_header("Access-Control-Expose-Headers", "X-Reading")

        def do_OPTIONS(self):
            self.send_response(204)
            self.cors()
            self.send_header("Access-Control-Allow-Methods", "POST")
            self.send_header("Access-Control-Allow-Headers", "Content-Type")
            self.end_headers()

        def do_POST(self):
            if self.path != "/read":
                self.send_error(404)
                return
            body = self.rfile.read(int(self.headers.get("Content-Length", 0)))
            try:
                photo = ImageOps.exif_transpose(Image.open(io.BytesIO(body))).convert("RGB")
            except Exception as err:                         # noqa: BLE001 - not a photo: the page says so
                print("not a photo:", err, flush=True)
                self.send_response(415)
                self.cors()
                self.end_headers()
                return
            started = time.time()
            with lock:
                picked, sure, colours, corners = read_photo.read(net, photo)
                kb = read_photo.describe(picked, colours, a.run)
                points, tris, mats, uvs, atlas = read_photo.build(read_photo.to_ref(kb))
                glb = merge(read_photo.to_glb(points, tris, mats, kb["case"]["colour"], uvs=uvs, atlas=atlas,
                                              parts=read_photo.build.parts), SETTING)
                keys = len(read_photo.build.parts["keys"])
            reading = {"run": a.run, "picked": picked, "sure": sure, "colours": colours, "corners": corners, "keys": keys,
                       "seconds": round(time.time() - started, 1)}
            kept = HERE.parent / "runs" / a.run / "readings" / time.strftime("%Y%m%d-%H%M%S")
            kept.mkdir(parents=True, exist_ok=True)
            photo.save(kept / "photo.jpg", quality=90)
            (kept / "description.json").write_text(json.dumps(kb, indent=1, ensure_ascii=False) + "\n")
            (kept / "reading.json").write_text(json.dumps(reading, indent=1, ensure_ascii=False) + "\n")
            print(json.dumps({k: reading[k] for k in ("picked", "keys", "seconds")}, ensure_ascii=False), flush=True)
            self.send_response(200)
            self.cors()
            self.send_header("Content-Type", "model/gltf-binary")
            self.send_header("Content-Length", str(len(glb)))
            self.send_header("X-Reading", urllib.parse.quote(json.dumps(reading, ensure_ascii=False)))
            self.end_headers()
            self.wfile.write(glb)

        def log_message(self, *args):
            pass

    with ThreadingHTTPServer(("127.0.0.1", a.port), Reading) as server:
        print(f"reading photos with {a.run} on http://127.0.0.1:{a.port}/read", flush=True)
        server.serve_forever()


if __name__ == "__main__":
    main()
