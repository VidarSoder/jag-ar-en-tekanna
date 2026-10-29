"""A reference model as GLB (glTF 2.0, binary), real size in metres, Y up as glTF wants, flat normals
(each triangle its own vertices, for crisp keycap edges). Materials: "case" (the case colour and
finish), "keys" (every keycap, textured with the legend atlas embedded as PNG) and "key:#rrggbb"
(a plain keycap colour).

With the builder's parts (model.build.parts), the case and every key are nodes of their own: a key's
node sits at its pivot (the middle of its footprint, at its base) and holds its own mesh, with its
index, legend and start time in the node's extras. The file then carries an animation, "build"
(assembly.py): the case rises out of the table, the keys drop in from the homing keys outward. The
scene's extras say how (assembly, duration), so any viewer can play it or redo it in a shader.
"""

import io
import json
import math
import struct

import numpy as np

from . import assembly

FINISH = {"matte": 0.75, "satin": 0.5, "glossy": 0.2, "anodised": 0.45}


def srgb_to_linear(c):
    return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4


def hex_rgb(h):
    return [int(h[i:i + 2], 16) / 255 for i in (1, 3, 5)]


def to_gl(v):
    """mm, z up -> metres, y up, -z toward the back."""
    v = np.asarray(v, float)
    return v[..., [0, 2, 1]] * [1, 1, -1] / 1000.0


def quat(yaw_deg, tilt_deg):
    """A rotation in glTF's frame: tilt about x (toward the viewer), then yaw about y. (x, y, z, w)."""
    a, b = math.radians(tilt_deg) / 2, math.radians(yaw_deg) / 2
    qx = (math.sin(a), 0.0, 0.0, math.cos(a))
    qy = (0.0, math.sin(b), 0.0, math.cos(b))
    x1, y1, z1, w1 = qy
    x2, y2, z2, w2 = qx
    return (w1 * x2 + x1 * w2 + y1 * z2 - z1 * y2, w1 * y2 - x1 * z2 + y1 * w2 + z1 * x2,
            w1 * z2 + x1 * y2 - y1 * x2 + z1 * w2, w1 * w2 - x1 * x2 - y1 * y2 - z1 * z2)


class Writer:
    def __init__(self):
        self.chunks, self.views, self.accessors = [], [], []
        self.offset = 0

    def view(self, data, target=None):
        b = data.tobytes()
        pad = (-len(b)) % 4
        self.chunks.append(b + b"\0" * pad)
        v = {"buffer": 0, "byteOffset": self.offset, "byteLength": len(b)}
        if target:
            v["target"] = target
        self.views.append(v)
        self.offset += len(b) + pad
        return len(self.views) - 1

    def accessor(self, data, kind, target=None, minmax=False):
        data = np.asarray(data)
        comp = 5125 if data.dtype == np.uint32 else 5126
        a = {"bufferView": self.view(data, target), "componentType": comp,
             "count": len(data), "type": kind}
        if minmax:
            a["min"], a["max"] = data.min(0).tolist(), data.max(0).tolist()
        self.accessors.append(a)
        return len(self.accessors) - 1

    def primitive(self, points, tris, sel, uvs, material, textured, origin=(0, 0, 0)):
        tri = points[tris[sel]] - np.asarray(origin, float)                # (n, 3, 3) mm, z up
        pos = to_gl(tri.reshape(-1, 3)).astype(np.float32)
        nrm = np.cross(tri[:, 1] - tri[:, 0], tri[:, 2] - tri[:, 0])
        nrm /= np.maximum(np.linalg.norm(nrm, axis=1, keepdims=True), 1e-12)
        nrm = np.repeat(nrm[:, [0, 2, 1]] * [1, 1, -1], 3, axis=0).astype(np.float32)
        attrs = {"POSITION": self.accessor(pos, "VEC3", 34962, minmax=True),
                 "NORMAL": self.accessor(nrm, "VEC3", 34962)}
        if textured:
            uv = uvs.reshape(-1, 3, 2)[sel].reshape(-1, 2).astype(np.float32)
            attrs["TEXCOORD_0"] = self.accessor(uv, "VEC2", 34962)
        idx = np.arange(len(pos), dtype=np.uint32)
        return {"attributes": attrs, "indices": self.accessor(idx, "SCALAR", 34963), "material": material}


def to_glb(points, tris, mats, case_colour, case_finish="matte", metal=False, uvs=None, atlas=None, parts=None):
    """points (mm, z up), tris, mats [, uvs per corner, the atlas image, the builder's parts] -> GLB bytes."""
    w = Writer()
    names = sorted(set(mats))
    textured_ok = atlas is not None and uvs is not None
    materials = []
    for name in names:
        colour = case_colour if name == "case" else (name.split(":", 1)[1] if name.startswith("key:") else "#ffffff")
        rough = FINISH.get(case_finish, 0.6) if name == "case" else 0.55
        pbr = {"baseColorFactor": [*map(srgb_to_linear, hex_rgb(colour)), 1.0],
               "metallicFactor": 1.0 if (metal and name == "case") else 0.0, "roughnessFactor": rough}
        if name == "keys" and textured_ok:
            pbr["baseColorTexture"] = {"index": 0}
        materials.append({"name": name, "pbrMetallicRoughness": pbr})
    mats = np.array(mats)
    gltf = {"asset": {"version": "2.0", "generator": "keyboard-from-photo reference builder"},
            "scene": 0, "materials": materials}
    if parts is None:
        prims = [w.primitive(points, tris, np.nonzero(mats == n)[0], uvs, i, n == "keys" and textured_ok)
                 for i, n in enumerate(names)]
        gltf.update(scenes=[{"nodes": [0]}], nodes=[{"mesh": 0}], meshes=[{"primitives": prims}])
    else:
        key_of = parts["keyOfTriangle"]
        meshes, nodes, children = [], [], []
        case_sel = np.nonzero(key_of < 0)[0]
        meshes.append({"name": "case", "primitives": [
            w.primitive(points, tris, case_sel[mats[case_sel] == n], uvs, names.index(n), False)
            for n in sorted(set(mats[case_sel]))]})
        nodes.append({"name": "case", "mesh": 0})
        children.append(0)
        times = assembly.schedule(parts["keys"])
        for k in parts["keys"]:
            sel = np.nonzero(key_of == k["index"])[0]
            n = mats[sel][0]
            meshes.append({"name": f"key-{k['index']}", "primitives": [
                w.primitive(points, tris, sel, uvs, names.index(n), n == "keys" and textured_ok, k["pivotMm"])]})
            nodes.append({"name": f"key-{k['index']}", "mesh": len(meshes) - 1,
                          "translation": to_gl(k["pivotMm"]).tolist(),
                          "extras": {"key": k["index"], "legend": k["legend"], "u": k["u"],
                                     "startS": round(times[k["index"]], 4), "heavy": k["w"] >= 4}})
            children.append(len(nodes) - 1)
        nodes.append({"name": "keyboard", "children": children})
        gltf.update(scenes=[{"nodes": [len(nodes) - 1], "extras": {"assembly": {
            "version": 1, "order": "homing-ripple", "caseRiseS": assembly.CASE_RISE,
            "keyTimeS": assembly.KEY_TIME, "durationS": round(assembly.duration(times), 3)}}}],
            nodes=nodes, meshes=meshes)
        gltf["animations"] = [_animation(w, nodes, parts["keys"], times)]
    gltf["accessors"], gltf["bufferViews"] = w.accessors, w.views
    if textured_ok:
        png = io.BytesIO()
        atlas.save(png, "PNG", optimize=True)
        gltf["images"] = [{"bufferView": w.view(np.frombuffer(png.getvalue(), np.uint8)), "mimeType": "image/png"}]
        gltf["samplers"] = [{"magFilter": 9729, "minFilter": 9987, "wrapS": 33071, "wrapT": 33071}]
        gltf["textures"] = [{"source": 0, "sampler": 0}]
    gltf["buffers"] = [{"byteLength": w.offset}]
    js = json.dumps(gltf, separators=(",", ":")).encode()
    js += b" " * ((-len(js)) % 4)
    binary = b"".join(w.chunks)
    total = 12 + 8 + len(js) + 8 + len(binary)
    return (struct.pack("<III", 0x46546C67, 2, total) + struct.pack("<II", len(js), 0x4E4F534A) + js
            + struct.pack("<II", len(binary), 0x004E4942) + binary)


def _animation(w, nodes, keys, times, fps=30):
    """The "build" animation: sampled keyframes (linear), the case's scale and each key's
    translation, rotation and scale over its own motion; a key is held invisible (scale 0) until
    its start, and at rest after."""
    samplers, channels = [], []

    def track(node, path, ts, values, kind):
        samplers.append({"input": w.accessor(np.array(ts, np.float32), "SCALAR", minmax=True),
                         "output": w.accessor(np.array(values, np.float32), kind), "interpolation": "LINEAR"})
        channels.append({"sampler": len(samplers) - 1, "target": {"node": node, "path": path}})

    end = assembly.duration(times)
    ts = [i / fps for i in range(int(assembly.CASE_RISE * fps) + 1)] + [end]
    track(0, "scale", ts, [[1, max(assembly.case_motion(t), 1e-3), 1] for t in ts], "VEC3")
    for k in keys:
        node = 1 + keys.index(k)
        start, heavy = times[k["index"]], k["w"] >= 4
        base = to_gl(k["pivotMm"])
        steps = [start + i / fps for i in range(int(assembly.KEY_TIME * fps) + 1)]
        ts = [0.0, max(start - 1e-3, 1e-4)] + steps + [end]
        moves = [assembly.key_motion(-1, heavy)] * 2 + [assembly.key_motion(t - start, heavy) for t in steps] \
            + [assembly.key_motion(assembly.KEY_TIME * 2, heavy)]
        track(node, "translation", ts, [(base + [0, lift / 1000, 0]).tolist() for lift, _, _, _ in moves], "VEC3")
        track(node, "rotation", ts, [quat(yaw, tilt) for _, yaw, tilt, _ in moves], "VEC4")
        track(node, "scale", ts, [[sx, sz, sy] for _, _, _, (sx, sy, sz) in moves], "VEC3")
    return {"name": "build", "samplers": samplers, "channels": channels}
