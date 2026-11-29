"""The keyboard builder for Python: the page's own builder (app/src/building/, JavaScript), run in
Node through building/cli.mjs. There is one builder; Python measures, fits cameras, trains and
scores, and asks this for every build.

    sys.path.insert(0, str(PART / "building"))
    from builder import Builder

    with Builder() as b:                              # one Node process for any number of builds
        built = b.build(description, photo=img, camera=cam_json, mesh=True, parts=True)
        built.glb, built.parts, built.ref              # the GLB's bytes, the build's parts, its input
        built.points, built.tris, built.mats, built.uvs, built.groups, built.key_ids, built.atlas
        built.colours                                  # the plain colour (#rrggbb) of each material that has one
        b.ref(description), b.expand(description), b.describe(picked, colours, run), b.merge(glb_bytes)

build() options: desk (on the gaming desk), keep (part-name prefixes: a static GLB of only those),
finish and metal (the case), photo (a PIL image) and camera (viewing/camera.py's JSON) for decals
and special caps from the photo, mesh (the triangles, in mm, z up, three corners each, for the
silhouette renderer), clean_sides (the caps' sides in their plain colour) and parts. A build the builder refuses raises BuilderError with its message.
For many builds at once (the synthetic photos), Builder.pool(n) runs n processes side by side.
"""

import io
import json
import shutil
import subprocess
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from types import SimpleNamespace

import numpy as np

HERE = Path(__file__).resolve().parent
CLI = HERE / "cli.mjs"


class BuilderError(RuntimeError):
    """A job the builder could not do, and its message."""


class Builder:
    def __init__(self, node="node"):
        self.proc = subprocess.Popen([node, str(CLI)], stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True, encoding="utf-8", bufsize=1)
        self.tmp = Path(tempfile.mkdtemp(prefix="keyboard-builder-"))
        self.jobs = 0

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()

    def close(self):
        if self.proc.poll() is None:
            self.proc.stdin.close()
            self.proc.wait(timeout=30)
        shutil.rmtree(self.tmp, ignore_errors=True)

    def call(self, job):
        self.jobs += 1
        self.proc.stdin.write(json.dumps({**job, "id": self.jobs}, ensure_ascii=False) + "\n")
        self.proc.stdin.flush()
        line = self.proc.stdout.readline()
        if not line:
            raise BuilderError("the builder stopped (building/cli.mjs)")
        answer = json.loads(line)
        if not answer.get("ok"):
            raise BuilderError(answer.get("error", "the builder failed"))
        return answer

    def ref(self, description):
        """The builder's input for a description (toRef): the expanded keyboard, the case's extent in
        u and heights, the legend drawing; and the key grid's bounds (u)."""
        answer = self.call({"op": "ref", "description": description})
        return answer["ref"], answer["keyGrid"]

    def expand(self, description):
        """The description with its full key array, and where the keys came from."""
        answer = self.call({"op": "expand", "description": description})
        return answer["description"], answer["origin"]

    def describe(self, picked, colours, run):
        """A reading (the reader's picked names and #rrggbb colours) as a keyboard/1 description."""
        return self.call({"op": "describe", "picked": picked, "colours": colours, "run": run})["description"]

    def merge(self, glb):
        """A built keyboard's GLB put on the gaming desk."""
        src, dst = self.tmp / f"{self.jobs}-in.glb", self.tmp / f"{self.jobs}-out.glb"
        src.write_bytes(glb)
        self.call({"op": "merge", "glbPath": str(src), "glb": str(dst)})
        return dst.read_bytes()

    def build(self, description, desk=False, keep=None, finish=None, metal=False, photo=None, camera=None, mesh=False, parts=False, clean_sides=False):
        n = self.jobs + 1
        glb, mesh_file, atlas = self.tmp / f"{n}.glb", self.tmp / f"{n}.mesh", self.tmp / f"{n}.png"
        job = {"op": "build", "description": description, "glb": str(glb), "desk": desk, "keep": keep, "finish": finish, "metal": metal,
               "parts": parts, "cleanSides": clean_sides}
        if photo is not None:
            rgb = self.tmp / f"{n}.rgb"
            np.asarray(photo.convert("RGB"), np.uint8).tofile(rgb)
            job["photo"] = {"rgb": str(rgb), "width": photo.width, "height": photo.height}
            job["camera"] = camera
        if mesh:
            job.update(mesh=str(mesh_file), atlas=str(atlas))
        answer = self.call(job)
        out = SimpleNamespace(glb=glb.read_bytes(), parts=answer.get("parts"), ref=answer.get("ref"))
        if mesh:
            out.__dict__.update(read_mesh(mesh_file.read_bytes()))
            from PIL import Image
            out.atlas = Image.open(io.BytesIO(atlas.read_bytes()))
            out.atlas.load()
        for f in self.tmp.glob(f"{n}.*"):
            f.unlink()
        return out

    @staticmethod
    def pool(n):
        """n builders side by side: pool.map(fn, items), fn(builder, item), each process taking its turn."""
        return Pool(n)


def read_mesh(data):
    """building/cli.mjs's triangle file -> points (3 per triangle, mm, z up), tris (indices), mats,
    uvs, groups (the part of each triangle) and key_ids (the key of each, -1: none)."""
    size = int.from_bytes(data[:4], "little")
    head = json.loads(data[4:4 + size])
    n, at = head["count"], 4 + size
    take = lambda dtype, count: np.frombuffer(data, dtype, count, at)
    points = take("<f4", n * 9).astype(np.float64).reshape(-1, 3)
    at += n * 36
    uvs = take("<f4", n * 6).astype(np.float64).reshape(-1, 2)
    at += n * 24
    mat = take("<u2", n)
    at += n * 2
    group = take("<u4", n)
    at += n * 4
    keys = take("<i4", n)
    return {"points": points, "tris": np.arange(n * 3).reshape(-1, 3), "mats": [head["materials"][i] for i in mat], "uvs": uvs,
            "groups": [head["groups"][i] for i in group], "key_ids": keys.astype(int), "colours": head["colours"]}


class Pool:
    """Builders in parallel processes for many builds (the synthetic photos)."""

    def __init__(self, n):
        self.builders = [Builder() for _ in range(n)]

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        for b in self.builders:
            b.close()

    def map(self, fn, items):
        items = list(items)
        lanes = [items[i::len(self.builders)] for i in range(len(self.builders))]
        with ThreadPoolExecutor(len(self.builders)) as ex:
            done = list(ex.map(lambda lane_b: [fn(lane_b[1], it) for it in lane_b[0]], zip(lanes, self.builders)))
        out = [None] * len(items)
        for i, lane in enumerate(done):
            for j, result in enumerate(lane):
                out[i + j * len(self.builders)] = result
        return out
