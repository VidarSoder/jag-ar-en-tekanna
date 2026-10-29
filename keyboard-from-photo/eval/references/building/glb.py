"""A reference model as GLB (glTF 2.0, binary), real size in metres, Y up as glTF wants, flat normals
(each triangle its own vertices, for crisp keycap edges). Materials: "case" (the case colour and
finish), "keys" (every keycap, textured with the legend atlas embedded as PNG) and "key:#rrggbb"
(a plain keycap colour).

With the builder's parts (model.build.parts), every part is a node of its own: the case, each of
the mechanism's layers ("layer-pcb"), each key's switch and stabilizer ("switch-12", "stab-12")
and each key ("key-12"). A node sits at its part's pivot (the middle of its footprint, at its
base) and holds its own mesh, with its landing time in the node's extras (and a key's index and
legend). The internals' materials are "int:*" (INTERNALS). The file then carries an animation,
"build" (assembly.py). The scene's extras say how (assembly, duration), so any viewer can play it
or redo it in a shader.
"""

import io
import json
import math
import struct

import numpy as np

from . import assembly

FINISH = {"matte": 0.75, "satin": 0.5, "glossy": 0.2, "anodised": 0.45}

# What the inside is made of, as it usually looks (colour, metallic, roughness, opacity). The stem's
# red (an MX Red) and the domes' grey are assumptions: a photo shows neither.
INTERNALS = {"int:pcb": ("#1d4430", 0.0, 0.55, 1.0), "int:plate": ("#8a9097", 1.0, 0.38, 1.0),
             "int:housing": ("#232428", 0.0, 0.45, 1.0), "int:stem": ("#c42630", 0.0, 0.5, 1.0),
             "int:membrane": ("#dfe8ee", 0.0, 0.3, 0.6), "int:dome": ("#8a939b", 0.0, 0.6, 0.9),
             "int:backplate": ("#9aa1a8", 1.0, 0.42, 1.0), "int:stab": ("#ededed", 0.0, 0.45, 1.0),
             "int:wire": ("#c3c7cc", 1.0, 0.3, 1.0), "int:scissor": ("#f2f2f2", 0.0, 0.5, 1.0)}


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
        if name in INTERNALS:
            colour, metallic, rough, alpha = INTERNALS[name]
            m = {"name": name, "pbrMetallicRoughness": {"baseColorFactor": [*map(srgb_to_linear, hex_rgb(colour)), alpha],
                                                         "metallicFactor": metallic, "roughnessFactor": rough}}
            if alpha < 1:
                m.update(alphaMode="BLEND", doubleSided=True)
            materials.append(m)
            continue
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
        group = np.array(parts["groupOfTriangle"])
        times = assembly.schedule(parts)
        meshes, nodes, children, at = [], [], [], {}
        keys = {k["index"]: k for k in parts["keys"]}
        def part(label, sel, pivot, extras=None):
            meshes.append({"name": label.replace(":", "-"), "primitives": [
                w.primitive(points, tris, sel[mats[sel] == n], uvs, names.index(n), n == "keys" and textured_ok,
                            pivot if pivot is not None else (0, 0, 0))
                for n in sorted(set(mats[sel]))]})
            node = {"name": label.replace(":", "-"), "mesh": len(meshes) - 1}
            if pivot is not None:
                node["translation"] = to_gl(pivot).tolist()
            if extras:
                node["extras"] = extras
            nodes.append(node)
            children.append(len(nodes) - 1)
            at[label] = len(nodes) - 1
        def footing(sel):
            c = points[tris[sel]].reshape(-1, 3)
            lo, hi = c.min(0), c.max(0)
            return [(lo[0] + hi[0]) / 2, (lo[1] + hi[1]) / 2, lo[2]]
        part("case", np.nonzero(group == "case")[0], None)
        for label in parts["layers"]:
            sel = np.nonzero(group == label)[0]
            part(label, sel, footing(sel), {"landS": round(times["layers"][label], 4)})
        for kind in ("stab", "switch"):
            for i in sorted(times["switches" if kind == "switch" else "stabs"]):
                sel = np.nonzero(group == f"{kind}:{i}")[0]
                if len(sel):
                    t = times["switches" if kind == "switch" else "stabs"][i]
                    part(f"{kind}:{i}", sel, footing(sel), {"key": i, "landS": round(t, 4)})
        for i, k in keys.items():
            part(f"key:{i}", np.nonzero(group == f"key:{i}")[0], k["pivotMm"],
                 {"key": i, "legend": k["legend"], "u": k["u"], "landS": round(times["keys"][i], 4),
                  "checkS": round(times["check"][i], 4), "heavy": k["w"] >= 4})
        fx = _effects(w, materials, meshes, nodes, children, parts)
        nodes.append({"name": "keyboard", "children": children})
        gltf["extensionsUsed"] = ["KHR_materials_emissive_strength"]
        gltf.update(scenes=[{"nodes": [len(nodes) - 1], "extras": {"assembly": {
            "version": 3, "order": "teleport-anatomy", "internals": parts.get("internals"),
            "sweepS": [assembly.SWEEP_START, assembly.SWEEP], "flightS": assembly.FLIGHT,
            "durationS": round(assembly.duration(times), 3)}}}], nodes=nodes, meshes=meshes)
        gltf["animations"] = [_animation(w, nodes, parts, times, fx, at)]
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


# The effects' glow: translucent, unlit-looking cyan (emissive, blended, both sides).
FX = {"fx-holo": ([0.05, 0.55, 1.0, 0.07], [0.0, 0.45, 1.0], 1.2), "fx-column": ([0.0, 0.62, 1.0, 0.26], [0.0, 0.7, 1.0], 2.5),
      "fx-pad": ([0.0, 0.85, 1.0, 0.95], [0.0, 0.9, 1.0], 4.0), "fx-beam": ([0.2, 0.95, 1.0, 1.0], [0.2, 1.0, 1.0], 8.0)}


def unit_box(w, base=False):
    """A box 1 x 1 x 1 (metres, glTF frame), centred on its node, or standing on it (base)."""
    c = np.array([[x, y, z] for x in (-0.5, 0.5) for y in ((0, 1) if base else (-0.5, 0.5)) for z in (-0.5, 0.5)], float)
    faces = [(0, 1, 3, 2), (4, 6, 7, 5), (0, 4, 5, 1), (2, 3, 7, 6), (0, 2, 6, 4), (1, 5, 7, 3)]
    pos, nrm = [], []
    for f in faces:
        q = c[list(f)]
        n = np.cross(q[1] - q[0], q[2] - q[0])
        n = n / np.linalg.norm(n)
        for i in (0, 1, 2, 0, 2, 3):
            pos.append(q[i]); nrm.append(n)
    pos, nrm = np.array(pos, np.float32), np.array(nrm, np.float32)
    return {"attributes": {"POSITION": w.accessor(pos, "VEC3", 34962, minmax=True), "NORMAL": w.accessor(nrm, "VEC3", 34962)},
            "indices": w.accessor(np.arange(len(pos), dtype=np.uint32), "SCALAR", 34963)}


def _effects(w, materials, meshes, nodes, children, parts):
    """The teleporter's parts: the case's hologram, the scan beam, and per key a landing pad and a
    light column, each a node over a shared unit box; all start hidden (scale 0)."""
    mat = {}
    for name, (base, emissive, strength) in FX.items():
        materials.append({"name": name, "alphaMode": "BLEND", "doubleSided": True, "emissiveFactor": emissive,
                          "extensions": {"KHR_materials_emissive_strength": {"emissiveStrength": strength}},
                          "pbrMetallicRoughness": {"baseColorFactor": base, "metallicFactor": 0.0, "roughnessFactor": 1.0}})
        mat[name] = len(materials) - 1
    centred, standing = unit_box(w), unit_box(w, base=True)
    def mesh(box, material):
        meshes.append({"primitives": [{**box, "material": mat[material]}]})
        return len(meshes) - 1
    holo_m, beam_m, pad_m, col_m = mesh(standing, "fx-holo"), mesh(centred, "fx-beam"), mesh(standing, "fx-pad"), mesh(standing, "fx-column")
    case = parts["case"]
    W, D, H = case["widthMm"], case["depthMm"], max(case["frontMm"], case["backMm"]) + 14
    def node(name, m, at):
        nodes.append({"name": name, "mesh": m, "translation": to_gl(at).tolist(), "scale": [0, 0, 0]})
        children.append(len(nodes) - 1)
        return len(nodes) - 1
    fx = {"holo": node("fx-hologram", holo_m, [W / 2, D / 2, 0]), "beam": node("fx-beam", beam_m, [W / 2, 0, H]),
          "size": (W, D, H), "pads": {}, "columns": {}}
    for k in parts["keys"]:
        x, y, z = k["pivotMm"]
        fx["pads"][k["index"]] = node(f"fx-pad-{k['index']}", pad_m, [x, y, z + 0.3])
        fx["columns"][k["index"]] = node(f"fx-column-{k['index']}", col_m, [x, y, z + 0.3])
    return fx


def _animation(w, nodes, parts, times, fx, at, fps=30):
    """The "build" animation: sampled keyframes (linear) for the case, every layer, switch,
    stabilizer and key, and every effect part (assembly.py says what each does when)."""
    samplers, channels = [], []

    def track(node, path, ts, values, kind):
        samplers.append({"input": w.accessor(np.array(ts, np.float32), "SCALAR", minmax=True),
                         "output": w.accessor(np.array(values, np.float32), kind), "interpolation": "LINEAR"})
        channels.append({"sampler": len(samplers) - 1, "target": {"node": node, "path": path}})

    end = assembly.duration(times)
    frames = lambda a, b: [a + i / fps for i in range(int((b - a) * fps) + 1)]
    W, D, H = fx["size"]
    land, check = times["keys"], times["check"]
    # the case, printed behind the beam: grows from its front edge back
    ts = [0.0] + frames(assembly.SWEEP_START, assembly.printed()) + [end]
    track(at["case"], "scale", ts, [[1, 1, max(assembly.case_depth(t), 1e-3)] for t in ts], "VEC3")
    ts = frames(0.0, assembly.printed() + 0.3) + [end]
    track(fx["holo"], "scale", ts, [[W / 1000 * 1.03 * (h := assembly.hologram_scale(t)), H / 1000 * h, D / 1000 * 1.03 * h] for t in ts], "VEC3")
    ts = [0.0] + frames(assembly.SWEEP_START - 0.04, assembly.printed() + 0.04) + [end]
    beam = [assembly.beam_position(t) for t in ts]
    track(fx["beam"], "translation", ts, [to_gl([W / 2, (f or 0) * D, H]).tolist() for f in beam], "VEC3")
    track(fx["beam"], "scale", ts, [[W / 1000 * 1.08, 0.0012, 0.003] if f is not None else [0, 0, 0] for f in beam], "VEC3")
    # the layers drop into the tray
    for label, t0 in times["layers"].items():
        node = at[label]
        base = np.array(nodes[node]["translation"])
        ts = sorted({0.0, *frames(t0 - assembly.LAYER_FALL - 0.02, t0 + 0.2), end})
        moves = [assembly.layer_motion(t, t0) for t in ts]
        track(node, "translation", ts, [(base + [0, lift / 1000, 0]).tolist() for lift, _ in moves], "VEC3")
        track(node, "scale", ts, [[g, g, g] for _, g in moves], "VEC3")
    # the switches and stabilizers land
    for kind, table in (("switch", times["switches"]), ("stab", times["stabs"])):
        for i, t0 in table.items():
            node = at.get(f"{kind}:{i}")
            if node is None:
                continue
            base = np.array(nodes[node]["translation"])
            ts = sorted({0.0, *frames(t0 - assembly.SWITCH_FALL - 0.02, t0 + 0.16), end})
            moves = [assembly.switch_motion(t, t0) for t in ts]
            track(node, "translation", ts, [(base + [0, lift / 1000, 0]).tolist() for lift, _, _ in moves], "VEC3")
            track(node, "rotation", ts, [quat(yaw, 0) for _, yaw, _ in moves], "VEC4")
            track(node, "scale", ts, [[g, g, g] for _, _, g in moves], "VEC3")
    # the caps teleport onto their switches
    for k in parts["keys"]:
        i, heavy = k["index"], k["w"] >= 4
        node = at[f"key:{i}"]
        sx, sy = k["sizeMm"]
        base = to_gl(k["pivotMm"])
        t0, dip = land[i], check[i]
        ts = sorted({0.0, *frames(t0 - assembly.FLIGHT - 0.02, t0 + assembly.SETTLE), *frames(dip, dip + assembly.CHECK_TIME), end})
        moves = [assembly.key_motion(t, t0, dip, heavy) for t in ts]
        track(node, "translation", ts, [(base + [0, lift / 1000, 0]).tolist() for lift, _, _, _ in moves], "VEC3")
        track(node, "rotation", ts, [quat(yaw, tilt) for _, yaw, tilt, _ in moves], "VEC4")
        track(node, "scale", ts, [[a, c, b] for _, _, _, (a, b, c) in moves], "VEC3")
        ts = sorted({0.0, *frames(t0 - assembly.FLIGHT - 0.14, t0 + 0.2), end})
        col = assembly.SPACE_COLUMN_MM if heavy else assembly.COLUMN_MM
        track(fx["columns"][i], "scale", ts, [[sx / 1000 * 0.92 * (c := assembly.column_height(t, t0, heavy)) ** 0.3,
                                               col / 1000 * c, sy / 1000 * 0.92 * c ** 0.3] for t in ts], "VEC3")
        ts = sorted({0.0, *frames(t0 - assembly.FLIGHT - 0.12, t0 + 0.34), end})
        track(fx["pads"][i], "scale", ts, [[sx / 1000 * 1.06 * (p := assembly.pad_scale(t, t0)), 0.0007 * p, sy / 1000 * 1.06 * p]
                                            for t in ts], "VEC3")
    return {"name": "build", "samplers": samplers, "channels": channels}
