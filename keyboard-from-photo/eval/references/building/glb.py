"""A reference model as GLB (glTF 2.0, binary), real size in metres, Y up as glTF wants, flat normals
(each triangle its own vertices, for crisp keycap edges). Materials: "case" (the case colour and
finish), "keys" (every keycap, textured with the legend atlas embedded as PNG) and "key:#rrggbb"
(a plain keycap colour).

With the builder's parts (model.build.parts), every part is a node of its own: the case, each of
the mechanism's layers ("layer-pcb"), each key's switch and stabilizer ("switch-12", "stab-12")
and each key ("key-12"). A node sits at its part's pivot (the middle of its footprint, at its
base) and holds its own mesh and its ink outline (a LINES primitive: the edges where its faces
meet sharply), with its growth and landing times in the node's extras (and a key's index, legend
and typing times). The internals' materials are "int:*" (INTERNALS). The file then carries an
animation, "build" (assembly.py), with its plan on the mat and a contact frame per key as line
parts; the scene's extras give the beats and the duration, so a page can narrate it and any
viewer can redo it in a shader.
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
INTERNALS = {"int:copper": ("#c8963e", 1.0, 0.32, 1.0), "int:hole": ("#0b0c0d", 0.0, 0.8, 1.0),
             "int:chip": ("#151517", 0.0, 0.42, 1.0), "int:solder": ("#c2c6cb", 1.0, 0.3, 1.0),
             "int:pin": ("#d8b25c", 1.0, 0.28, 1.0), "int:usb": ("#b9bdc2", 1.0, 0.25, 1.0),
             "int:pet": ("#e6edf2", 0.0, 0.25, 0.55), "int:spacer": ("#d5dce2", 0.0, 0.35, 0.45),
             "int:silver": ("#c9ced4", 1.0, 0.35, 1.0), "int:led": ("#7ee08a", 0.0, 0.3, 1.0),
             "int:pcb": ("#1d4430", 0.0, 0.55, 1.0), "int:plate": ("#8a9097", 1.0, 0.38, 1.0),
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

    def lines(self, segs_mm, origin, material):
        """Line segments (mm, (m, 2, 3), z up) as a LINES primitive, relative to origin."""
        pos = to_gl(np.asarray(segs_mm, float).reshape(-1, 3) - np.asarray(origin, float)).astype(np.float32)
        return {"attributes": {"POSITION": self.accessor(pos, "VEC3", 34962, minmax=True)}, "mode": 1, "material": material}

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
        if name in INTERNALS or name.startswith("int:#"):           # a colour the description gives: plastic
            colour, metallic, rough, alpha = INTERNALS.get(name) or (name[4:], 0.0, 0.45, 1.0)
            m = {"name": name, "pbrMetallicRoughness": {"baseColorFactor": [*map(srgb_to_linear, hex_rgb(colour)), alpha],
                                                         "metallicFactor": metallic, "roughnessFactor": rough}}
            if alpha < 1:
                m.update(alphaMode="BLEND", doubleSided=True)
            materials.append(m)
            continue
        shell = name in ("case", "deck")                      # the deck is the case's top between the keys
        colour = case_colour if shell else (name.split(":", 1)[1] if name.startswith("key:") else "#ffffff")
        rough = FINISH.get(case_finish, 0.6) if shell else 0.55
        pbr = {"baseColorFactor": [*map(srgb_to_linear, hex_rgb(colour)), 1.0],
               "metallicFactor": 1.0 if (metal and shell) else 0.0, "roughnessFactor": rough}
        if name in ("keys", "decal") and textured_ok:
            pbr["baseColorTexture"] = {"index": 0}
        if name == "photo":                                  # the photo laid on: its own light, so unlit (texture 1)
            materials.append({"name": name, "pbrMetallicRoughness": {"baseColorFactor": [1, 1, 1, 1], "metallicFactor": 0.0,
                                                                      "roughnessFactor": 1.0, "baseColorTexture": {"index": 1}},
                              "extensions": {"KHR_materials_unlit": {}}})
            continue
        if name == "photo-case":                             # the photo on the case, clear where a cap hid it (texture 2)
            materials.append({"name": name, "alphaMode": "MASK", "alphaCutoff": 0.5,
                              "pbrMetallicRoughness": {"baseColorFactor": [1, 1, 1, 1], "metallicFactor": 0.0,
                                                       "roughnessFactor": 1.0, "baseColorTexture": {"index": 2}},
                              "extensions": {"KHR_materials_unlit": {}}})
            continue
        if name == "decal":                                  # print on the case, clear round it (decals.py)
            pbr.update(metallicFactor=0.0, roughnessFactor=0.6)
            materials.append({"name": name, "alphaMode": "BLEND", "pbrMetallicRoughness": pbr})
            continue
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
        parts = {**parts, "stabs": parts.get("stabs", [])}
        S = assembly.schedule(parts)
        case = parts["case"]
        W, D = case["widthMm"], case["depthMm"]
        ink = _ink(materials)
        meshes, nodes, children, at, pivots = [], [], [], {}, {}
        keys = {k["index"]: k for k in parts["keys"]}
        def lum(name, sel):
            if name.startswith("key:"):
                return _luminance(keys[int(name[4:])]["cap"])
            counts = {n: int((mats[sel] == n).sum()) for n in sorted(set(mats[sel]))}   # sorted: ties break the same every run
            base = materials[names.index(max(counts, key=counts.get))]["pbrMetallicRoughness"]["baseColorFactor"]
            return 0.2126 * base[0] + 0.7152 * base[1] + 0.0722 * base[2]
        def line_mat(name):
            if name not in [m["name"] for m in materials]:
                materials.append({"name": name, "pbrMetallicRoughness": {"baseColorFactor": [*LINE_RGB[name], 1.0],
                                                                         "metallicFactor": 0.0, "roughnessFactor": 1.0}})
            return [m["name"] for m in materials].index(name)
        def part(label, sel, pivot, extras=None, parent=None):
            prims = [w.primitive(points, tris, sel[mats[sel] == n], uvs, names.index(n), n in ("keys", "decal", "photo", "photo-case") and textured_ok, pivot)
                     for n in sorted(set(mats[sel]))]
            segs = feature_edges(points[tris[sel[(mats[sel] != "deck") & (mats[sel] != "decal")]]])   # the deck's outline: its holes
            extra = (parts.get("ink") or {}).get(label)
            if extra:
                segs = np.concatenate([segs.reshape(-1, 2, 3), np.asarray(extra, float).reshape(-1, 2, 3)])
            for mat_name, wires in (parts.get("lines") or {}).get(label, []):   # traces, printed circuits
                prims.append(w.lines(np.asarray(wires, float), pivot, line_mat(mat_name)))
            if len(segs) and len(sel):                         # its ink outline, light on dark parts
                prims.append(w.lines(segs, pivot, ink["ink-light"] if lum(label, sel) < 0.03 else ink["ink-dark"]))
            meshes.append({"name": label.replace(":", "-"), "primitives": prims})
            node = {"name": label.replace(":", "-"), "mesh": len(meshes) - 1, "translation": to_gl(pivot).tolist()}
            if extras:
                node["extras"] = extras
            nodes.append(node)
            if parent is None:
                children.append(len(nodes) - 1)
            else:                                              # moves with its parent: placed relative to it
                node["translation"] = (to_gl(pivot) - to_gl(pivots[parent])).tolist()
                nodes[at[parent]].setdefault("children", []).append(len(nodes) - 1)
            at[label] = len(nodes) - 1
            pivots[label] = pivot
        def footing(sel):
            c = points[tris[sel]].reshape(-1, 3)
            lo, hi = c.min(0), c.max(0)
            return [(lo[0] + hi[0]) / 2, (lo[1] + hi[1]) / 2, lo[2]]
        part("case", np.nonzero(group == "case")[0], [W / 2, D / 2, 0.0], {"growS": round(S["grow"]["case"], 4)})
        nodes.append({"name": "case-footprint", "translation": to_gl([W / 2, D / 2, 0.0]).tolist()})
        children.append(len(nodes) - 1)
        at["case-footprint"] = len(nodes) - 1
        for label in parts["layers"]:
            sel = np.nonzero(group == label)[0]
            part(label, sel, footing(sel), {"growS": round(S["grow"][label], 4), "landS": round(S["land"][label], 4)})
            for sub in (p for p in parts.get("subs", []) if p["parent"] == label):   # its parts placed on the spot
                sel = np.nonzero(group == sub["label"])[0]
                if len(sel):
                    pivot = footing(sel)
                elif (parts.get("lines") or {}).get(sub["label"]):   # lines only (the traces): from their left end
                    segs = np.concatenate([np.asarray(wires, float).reshape(-1, 3) for _, wires in parts["lines"][sub["label"]]])
                    lo, hi = segs.min(0), segs.max(0)
                    pivot = [lo[0], (lo[1] + hi[1]) / 2, lo[2]]
                else:                                          # nothing to place (a one-key board has no traces)
                    continue
                part(sub["label"], sel, pivot, {"placedS": round(S["subs"][sub["label"]], 4), "kind": sub["kind"]}, parent=label)
        for kind, grow, land in (("stab", S["growSwitch"], S["landStab"]), ("switch", S["growSwitch"], S["landSwitch"])):
            for i in sorted(land):
                sel = np.nonzero(group == f"{kind}:{i}")[0]
                if len(sel):
                    part(f"{kind}:{i}", sel, footing(sel), {"key": i, "growS": round(grow[i], 4), "landS": round(land[i], 4)})
        typed = {}
        for i, t0 in S["typed"]:
            typed.setdefault(i, []).append(t0)
        for i, k in keys.items():
            part(f"key:{i}", np.nonzero(group == f"key:{i}")[0], k["pivotMm"],
                 {"key": i, "legend": k["legend"], "u": k["u"], "growS": round(S["growKey"][i], 4),
                  "landS": round(S["landKey"][i], 4), "typedS": [round(t, 4) for t in typed.get(i, [])], "heavy": k["w"] >= 4})
        for sk in parts.get("skins", []):                    # the photo laid on: each piece riding with its key or the case
            sel = np.nonzero(group == sk["label"])[0]
            if len(sel) and sk["parent"] in at:
                part(sk["label"], sel, pivots[sk["parent"]] if sk["kind"] == "key" else footing(sel), {"laidS": round(S["skin"][sk["label"]], 4)},
                     parent=sk["parent"])
                nodes[at[sk["label"]]]["scale"] = [0, 0, 0]
        fx = _effects(w, materials, meshes, nodes, children, parts)
        nodes.append({"name": "keyboard", "children": children})
        gltf.update(scenes=[{"nodes": [len(nodes) - 1], "extras": {"assembly": {
            "version": 5, "order": "anatomy", "internals": parts.get("internals"),
            "liftMm": {k: round(v, 2) for k, v in S["lift"].items()},
            "footprintMm": {"width": round(W, 1), "depth": round(D, 1)},
            "anatomy": parts.get("anatomy"),
            "beats": [{**b, "at": round(b["at"], 3)} for b in S["beats"]],
            "durationS": round(S["duration"], 3)}}}], nodes=nodes, meshes=meshes)
        gltf["animations"] = [_animation(w, nodes, parts, S, fx, at, typed)]
    gltf["accessors"], gltf["bufferViews"] = w.accessors, w.views
    if textured_ok:
        png = io.BytesIO()
        atlas.save(png, "PNG", optimize=True)
        gltf["images"] = [{"bufferView": w.view(np.frombuffer(png.getvalue(), np.uint8)), "mimeType": "image/png"}]
        gltf["samplers"] = [{"magFilter": 9729, "minFilter": 9987, "wrapS": 33071, "wrapT": 33071}]
        gltf["textures"] = [{"source": 0, "sampler": 0}]
        if parts and parts.get("photoJpeg"):                 # the photo itself, for the skin laid on at the end
            gltf["images"].append({"bufferView": w.view(np.frombuffer(parts["photoJpeg"], np.uint8)), "mimeType": "image/jpeg"})
            gltf["textures"].append({"source": 1, "sampler": 0})
            if parts.get("photoCasePng"):
                gltf["images"].append({"bufferView": w.view(np.frombuffer(parts["photoCasePng"], np.uint8)), "mimeType": "image/png"})
                gltf["textures"].append({"source": 2, "sampler": 0})
            gltf.setdefault("extensionsUsed", [])
            if "KHR_materials_unlit" not in gltf["extensionsUsed"]:
                gltf["extensionsUsed"].append("KHR_materials_unlit")
    gltf["buffers"] = [{"byteLength": w.offset}]
    js = json.dumps(gltf, separators=(",", ":")).encode()
    js += b" " * ((-len(js)) % 4)
    binary = b"".join(w.chunks)
    total = 12 + 8 + len(js) + 8 + len(binary)
    return (struct.pack("<III", 0x46546C67, 2, total) + struct.pack("<II", len(js), 0x4E4F534A) + js
            + struct.pack("<II", len(binary), 0x004E4942) + binary)


INK_RGBA = {"ink-dark": ([0.006, 0.007, 0.009], 0.78), "ink-light": ([0.55, 0.6, 0.68], 0.42)}
LINE_RGB = {"fx-plan": [0.0, 0.55, 1.0], "fx-flash": [0.35, 0.95, 1.0],    # linear
            "line:copper": [0.85, 0.45, 0.12], "line:silver": [0.62, 0.66, 0.7]}


def _luminance(hex_colour):
    r, g, b = (srgb_to_linear(c) for c in hex_rgb(hex_colour))
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def _ink(materials):
    """The ink outlines' two materials (dark on light parts, light on dark ones): translucent, so a
    line reads as drawn rather than built."""
    out = {}
    for name, (rgb, alpha) in INK_RGBA.items():
        materials.append({"name": name, "alphaMode": "BLEND",
                          "pbrMetallicRoughness": {"baseColorFactor": [*rgb, alpha], "metallicFactor": 0.0, "roughnessFactor": 1.0}})
        out[name] = len(materials) - 1
    return out


def feature_edges(tri, angle_deg=38.0):
    """A part's outline: the edges (mm, (m, 2, 3)) where its faces meet at more than angle_deg, and
    its open edges. Corners are welded at 0.01 mm first, since every triangle has its own."""
    tri = np.asarray(tri, float)
    if not len(tri):
        return np.zeros((0, 2, 3))
    keys, inv = np.unique(np.round(tri.reshape(-1, 3) / 0.01).astype(np.int64), axis=0, return_inverse=True)
    inv = inv.reshape(-1, 3)
    nrm = np.cross(tri[:, 1] - tri[:, 0], tri[:, 2] - tri[:, 0])
    size = np.linalg.norm(nrm, axis=1)
    nrm = nrm / np.maximum(size, 1e-12)[:, None]
    faces = {}
    for t, (a, b, c) in enumerate(inv):
        if size[t] < 1e-9:
            continue
        for u, v in ((a, b), (b, c), (c, a)):
            if u != v:
                faces.setdefault((min(u, v), max(u, v)), []).append(t)
    cos = math.cos(math.radians(angle_deg))
    keep = [e for e, ts in faces.items() if len(ts) != 2 or float(nrm[ts[0]] @ nrm[ts[1]]) < cos]
    return (keys[np.array(keep)] * 0.01) if keep else np.zeros((0, 2, 3))


def _line_mesh(w, materials, meshes, name, segs_mm, origin):
    """A mesh of plain lines in one of LINE_RGB's colours (lines are unlit: they read as light)."""
    if name not in [m["name"] for m in materials]:
        materials.append({"name": name, "pbrMetallicRoughness": {"baseColorFactor": [*LINE_RGB[name], 1.0],
                                                                  "metallicFactor": 0.0, "roughnessFactor": 1.0}})
    mat = [m["name"] for m in materials].index(name)
    meshes.append({"name": name, "primitives": [w.lines(np.asarray(segs_mm, float), origin, mat)]})
    return len(meshes) - 1


def _loop(pts):
    return [(pts[i], pts[(i + 1) % len(pts)]) for i in range(len(pts))]


def _plan(parts, z=0.35):
    """The board's plan on the mat (mm): the case's outline, every key's outline, and dimension
    lines along the front and the right side with their ticks and extension lines."""
    from .model import rounded_rect
    c = parts["case"]
    W, D, r = c["widthMm"], c["depthMm"], c.get("cornerMm", 6.0)
    segs = [((a[0], a[1], z), (b[0], b[1], z)) for a, b in _loop(rounded_rect(0, 0, W, D, r, seg=6))]
    for k in parts["keys"]:
        x, y, _ = k["pivotMm"]
        sx, sy = k["sizeMm"]
        ring = rounded_rect(x - sx / 2 + 0.7, y - sy / 2 + 0.7, x + sx / 2 - 0.7, y + sy / 2 - 0.7, 1.2, seg=2)
        segs += [((a[0], a[1], z), (b[0], b[1], z)) for a, b in _loop(ring)]
    off, tick = 16.0, 4.0
    segs += [((0, -off, z), (W, -off, z)), ((0, -3, z), (0, -off - 3, z)), ((W, -3, z), (W, -off - 3, z)),
             ((-tick, -off - tick, z), (tick, -off + tick, z)), ((W - tick, -off - tick, z), (W + tick, -off + tick, z))]
    segs += [((W + off, 0, z), (W + off, D, z)), ((W + 3, 0, z), (W + off + 3, 0, z)), ((W + 3, D, z), (W + off + 3, D, z)),
             ((W + off - tick, -tick, z), (W + off + tick, tick, z)), ((W + off - tick, D - tick, z), (W + off + tick, D + tick, z))]
    return segs


def _effects(w, materials, meshes, nodes, children, parts):
    """The plan drawn on the mat, and per key a contact frame (its outline, a little larger) that
    flashes out as its cap lands or is typed; all start hidden (scale 0)."""
    c = parts["case"]
    W, D = c["widthMm"], c["depthMm"]
    centre = [W / 2, D / 2, 0.0]
    plan = _line_mesh(w, materials, meshes, "fx-plan", _plan(parts), centre)
    nodes.append({"name": "fx-plan", "mesh": plan, "translation": to_gl(centre).tolist(), "scale": [0, 0, 0]})
    children.append(len(nodes) - 1)
    fx = {"plan": len(nodes) - 1, "frames": {}}
    shapes = {}
    for k in parts["keys"]:
        sx, sy = k["sizeMm"]
        if (sx, sy) not in shapes:
            from .model import rounded_rect
            ring = rounded_rect(-sx / 2 - 0.6, -sy / 2 - 0.6, sx / 2 + 0.6, sy / 2 + 0.6, 1.6, seg=2)
            shapes[(sx, sy)] = _line_mesh(w, materials, meshes, "fx-flash", [((a[0], a[1], 0.4), (b[0], b[1], 0.4)) for a, b in _loop(ring)], (0, 0, 0))
        nodes.append({"name": f"fx-frame-{k['index']}", "mesh": shapes[(sx, sy)], "translation": to_gl(k["pivotMm"]).tolist(), "scale": [0, 0, 0]})
        children.append(len(nodes) - 1)
        fx["frames"][k["index"]] = len(nodes) - 1
    # The power-on light: a bright strip with a soft halo, just over the caps' tops, swept across
    # the board (the keys lift as it passes).
    band = np.array([[-0.5, 0, -0.5], [0.5, 0, -0.5], [0.5, 0, 0.5], [-0.5, 0, -0.5], [0.5, 0, 0.5], [-0.5, 0, 0.5]], np.float32)
    over = float(np.mean([k["pivotMm"][2] for k in parts["keys"]])) + 9.0 if parts["keys"] else 25.0
    fx["scanNodes"] = []
    for name, rgba, strength in (("fx-scan-halo", [0.2, 0.75, 1.0, 0.22], 1.5), ("fx-scan", [0.6, 0.97, 1.0, 0.95], 6.0)):
        materials.append({"name": name, "alphaMode": "BLEND", "doubleSided": True, "emissiveFactor": rgba[:3],
                          "extensions": {"KHR_materials_emissive_strength": {"emissiveStrength": strength}},
                          "pbrMetallicRoughness": {"baseColorFactor": rgba, "metallicFactor": 0.0, "roughnessFactor": 1.0}})
        meshes.append({"name": name, "primitives": [{"attributes": {"POSITION": w.accessor(band, "VEC3", 34962, minmax=True),
                                                                    "NORMAL": w.accessor(np.tile([[0, 1, 0]], (6, 1)).astype(np.float32), "VEC3", 34962)},
                                                     "material": len(materials) - 1}]})
        nodes.append({"name": name, "mesh": len(meshes) - 1, "translation": to_gl([0, D / 2, over]).tolist(), "scale": [0, 0, 0]})
        children.append(len(nodes) - 1)
        fx["scanNodes"].append((len(nodes) - 1, 0.024 if name == "fx-scan-halo" else 0.0035))
    fx["scanZ"] = over
    return fx


def _animation(w, nodes, parts, S, fx, at, typed, fps=30, fast=60):
    """The "build" animation: sampled keyframes (linear), dense where something drops, for the
    case, every layer, switch, stabilizer and key, the plan and the contact frames (assembly.py
    says what each does when)."""
    samplers, channels = [], []

    def track(node, path, ts, values, kind):
        samplers.append({"input": w.accessor(np.array(ts, np.float32), "SCALAR", minmax=True),
                         "output": w.accessor(np.array(values, np.float32), kind), "interpolation": "LINEAR"})
        channels.append({"sampler": len(samplers) - 1, "target": {"node": node, "path": path}})

    end = S["duration"]
    span = lambda a, b, rate=fps: [a + i / rate for i in range(int(max(b - a, 0) * rate) + 1)] + [b]
    hold = S["hold"]
    def grown(t, start):
        g = assembly.grow_share(t, start)
        return [1.0, max(g, 1e-4), 1.0] if t >= start else [0.0, 0.0, 0.0]
    def times(start, land, height, extra=()):
        ts = {0.0, end, start - 1e-3, start, land, *span(start, start + assembly.EXTRUDE), *span(*hold)}
        if land is not None:
            fall = assembly.fall_time(height)
            ts |= {land - fall, *span(land - fall, land, fast), *span(land, land + assembly.SETTLE, fast)}
        for t0 in extra:
            ts |= set(span(t0, t0 + assembly.TYPE_DOWN + assembly.TYPE_HOLD + assembly.TYPE_UP, fast))
        return sorted(t for t in ts if t is not None and 0 <= t <= end)
    def animate(node, start, land, height, level, seat, extra=(), scanned=None):
        base = np.array(nodes[node]["translation"])
        ts = times(start, land, height, extra)
        if scanned is not None:
            ts = sorted(set(ts) | set(span(scanned, scanned + 0.22, fast)))
        lift = [(assembly.drop(t, land, height, seat) if land is not None else height) + assembly.breath(t, hold, level)
                + assembly.press(t, extra) + (assembly.bump(t, scanned) if scanned is not None else 0.0) for t in ts]
        track(node, "translation", ts, [(base + [0, h / 1000, 0]).tolist() for h in lift], "VEC3")
        track(node, "scale", ts, [grown(t, start) for t in ts], "VEC3")

    lift = S["lift"]
    g0 = S["grow"]["case"]
    ts = sorted({0.0, end, g0 - 1e-3, *span(g0, g0 + assembly.EXTRUDE)})
    track(at["case"], "scale", ts, [grown(t, g0) for t in ts], "VEC3")
    track(at["case-footprint"], "scale", ts, [[g, 1.0, g] for g in (assembly.grow_share(t, g0) if t >= g0 else 0.0 for t in ts)], "VEC3")
    for n, label in enumerate(parts["layers"]):
        animate(at[label], S["grow"][label], S["land"][label], lift[label], n + 1, assembly.SEAT_MM)
    for sub in parts.get("subs", []):                        # the board's parts, placed on it as it waits
        node, t0 = at.get(sub["label"]), S["subs"].get(sub["label"])
        if node is None or t0 is None:
            continue
        if sub["kind"] == "traces":
            ts = sorted({0.0, end, t0 - 1e-3, *span(t0, t0 + assembly.TRACE_SWEEP)})
            track(node, "scale", ts, [[max(assembly.sweep(t, t0), 1e-4), 1.0, 1.0] if t >= t0 else [0.0, 0.0, 0.0] for t in ts], "VEC3")
        elif sub["kind"] == "row":
            ts = sorted({0.0, end, t0 - 1e-3, *span(t0, t0 + assembly.POP, fast)})
            track(node, "scale", ts, [[p, p, p] for p in (assembly.pop(t, t0) for t in ts)], "VEC3")
        else:
            base = np.array(nodes[node]["translation"])
            ts = sorted({0.0, end, t0 - 1e-3, *span(t0, t0 + assembly.PLACE + assembly.SETTLE, fast)})
            track(node, "translation", ts, [(base + [0, assembly.placed(t, t0) / 1000, 0]).tolist() for t in ts], "VEC3")
            track(node, "scale", ts, [[1.0, 1.0, 1.0] if t >= t0 else [0.0, 0.0, 0.0] for t in ts], "VEC3")
    for label, t0 in S.get("skin", {}).items():              # the photo, piece by piece behind the light
        node = at.get(label)
        if node is None:
            continue
        ts = sorted({0.0, end, t0 - 1e-3, *span(t0, t0 + assembly.POP, fast)})
        track(node, "scale", ts, [[1.0, 1.0, 1.0] if t >= t0 + assembly.POP else ([0.0, 0.0, 0.0] if t < t0 else [p, 1.0, p])
                                  for t in ts for p in [assembly.ease_out((t - t0) / assembly.POP)]], "VEC3")
    W, D = parts["case"]["widthMm"], parts["case"]["depthMm"]
    p0 = S["power"]
    ts = {0.0, end, *span(p0 - 0.1, p0 + assembly.SCAN + 0.1, fast)}
    if S.get("texture") is not None:
        ts |= set(span(S["texture"] - 0.1, S["texture"] + assembly.SKIN_SWEEP + 0.1, fast))
    ts = sorted(ts)
    xs = [assembly.scan_x(t, p0, W, S.get("texture")) for t in ts]
    for node, width in fx["scanNodes"]:
        track(node, "translation", ts, [to_gl([x if x is not None else 0, D / 2, fx["scanZ"]]).tolist() for x in xs], "VEC3")
        track(node, "scale", ts, [[width, 1.0, D * 1.02 / 1000] if x is not None else [0.0, 0.0, 0.0] for x in xs], "VEC3")
    level = len(parts["layers"]) + 1
    for i, t0 in S["landSwitch"].items():
        for kind, land in (("switch", t0), ("stab", S["landStab"].get(i))):
            if f"{kind}:{i}" in at:
                animate(at[f"{kind}:{i}"], S["growSwitch"][i], land, lift["switch"], level, assembly.SEAT_MM)
    for k in parts["keys"]:
        i = k["index"]
        animate(at[f"key:{i}"], S["growKey"][i], S["landKey"][i], lift["key"], level + 1, assembly.TRAVEL_MM, typed.get(i, ()),
                S["scanKey"].get(i))
        moments = [S["landKey"][i], *typed.get(i, ())]
        ts = sorted({0.0, end, *(x for t0 in moments for x in (t0 - 1e-3, *span(t0, t0 + assembly.FLASH, fast), t0 + assembly.FLASH + 1e-3))})
        ts = [t for t in ts if 0 <= t <= end]
        track(fx["frames"][i], "scale", ts, [[f, 1.0, f] for f in (max(assembly.flash(t, t0) for t0 in moments) for t in ts)], "VEC3")
    folded = S["built"]
    ts = sorted(t for t in {0.0, end, *span(*assembly.PLAN), *span(folded, folded + 0.3)} if t <= end)   # a board that types nothing ends sooner
    track(fx["plan"], "scale", ts, [[p, 1.0, p] if p > 0 else [0.0, 0.0, 0.0] for p in (assembly.plan_share(t, folded) for t in ts)], "VEC3")
    return {"name": "build", "samplers": samplers, "channels": channels}
