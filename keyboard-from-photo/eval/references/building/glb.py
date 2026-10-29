"""A reference model as GLB (glTF 2.0, binary): one primitive and PBR material per material name,
flat normals (each triangle its own vertices, for crisp keycap edges), Y up as glTF wants, in
metres. Materials: "case" (the case colour and finish), "keys" (every keycap, textured with the
legend atlas embedded as PNG) and "key:#rrggbb" (a plain keycap colour).
"""

import io
import json
import struct

import numpy as np

FINISH = {"matte": 0.75, "satin": 0.5, "glossy": 0.2, "anodised": 0.45}


def srgb_to_linear(c):
    return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4


def hex_rgb(h):
    return [int(h[i:i + 2], 16) / 255 for i in (1, 3, 5)]


def to_glb(points, tris, mats, case_colour, case_finish="matte", metal=False, uvs=None, atlas=None):
    """points (mm, z up), tris, mats [, uvs per corner, the atlas image] -> GLB bytes."""
    chunks, views, accessors, primitives, materials = [], [], [], [], []
    offset = 0

    def add_view(data, target):
        nonlocal offset
        b = data.tobytes()
        pad = (-len(b)) % 4
        chunks.append(b + b"\0" * pad)
        views.append({"buffer": 0, "byteOffset": offset, "byteLength": len(b), "target": target})
        offset += len(b) + pad
        return len(views) - 1

    names = sorted(set(mats))
    for name in names:
        sel = [i for i, m in enumerate(mats) if m == name]
        tri = points[tris[sel]]                                      # (n, 3, 3) mm, z up
        pos = tri.reshape(-1, 3)[:, [0, 2, 1]] * [1, 1, -1] / 1000.0  # glTF: y up, -z toward the back
        nrm = np.cross(tri[:, 1] - tri[:, 0], tri[:, 2] - tri[:, 0])
        nrm /= np.maximum(np.linalg.norm(nrm, axis=1, keepdims=True), 1e-12)
        nrm = np.repeat(nrm[:, [0, 2, 1]] * [1, 1, -1], 3, axis=0)
        pos, nrm = pos.astype(np.float32), nrm.astype(np.float32)
        idx = np.arange(len(pos), dtype=np.uint32)
        vp, vn, vi = add_view(pos, 34962), add_view(nrm, 34962), add_view(idx, 34963)
        accessors += [
            {"bufferView": vp, "componentType": 5126, "count": len(pos), "type": "VEC3",
             "min": pos.min(0).tolist(), "max": pos.max(0).tolist()},
            {"bufferView": vn, "componentType": 5126, "count": len(nrm), "type": "VEC3"},
            {"bufferView": vi, "componentType": 5125, "count": len(idx), "type": "SCALAR"}]
        a = len(accessors) - 3
        attributes = {"POSITION": a, "NORMAL": a + 1}
        textured = name == "keys" and atlas is not None and uvs is not None
        if textured:
            uv = uvs.reshape(-1, 3, 2)[sel].reshape(-1, 2).astype(np.float32)
            accessors.append({"bufferView": add_view(uv, 34962), "componentType": 5126, "count": len(uv), "type": "VEC2"})
            attributes["TEXCOORD_0"] = len(accessors) - 1
        if name == "case":
            colour = case_colour
        elif name.startswith("key:"):
            colour = name.split(":", 1)[1]
        else:
            colour = "#ffffff"
        rough = FINISH.get(case_finish, 0.6) if name == "case" else 0.55
        pbr = {"baseColorFactor": [*map(srgb_to_linear, hex_rgb(colour)), 1.0],
               "metallicFactor": 1.0 if (metal and name == "case") else 0.0, "roughnessFactor": rough}
        if textured:
            pbr["baseColorTexture"] = {"index": 0}
        materials.append({"name": name, "pbrMetallicRoughness": pbr})
        primitives.append({"attributes": attributes, "indices": a + 2, "material": len(materials) - 1})
    gltf = {"asset": {"version": "2.0", "generator": "keyboard-from-photo reference builder"},
            "scene": 0, "scenes": [{"nodes": [0]}], "nodes": [{"mesh": 0}],
            "meshes": [{"primitives": primitives}], "materials": materials,
            "accessors": accessors, "bufferViews": views}
    if atlas is not None and uvs is not None:
        png = io.BytesIO()
        atlas.save(png, "PNG", optimize=True)
        data = np.frombuffer(png.getvalue(), np.uint8)
        b = data.tobytes()
        pad = (-len(b)) % 4
        chunks.append(b + b"\0" * pad)
        views.append({"buffer": 0, "byteOffset": offset, "byteLength": len(b)})
        offset += len(b) + pad
        gltf["images"] = [{"bufferView": len(views) - 1, "mimeType": "image/png"}]
        gltf["samplers"] = [{"magFilter": 9729, "minFilter": 9987, "wrapS": 33071, "wrapT": 33071}]
        gltf["textures"] = [{"source": 0, "sampler": 0}]
    gltf["buffers"] = [{"byteLength": offset}]
    js = json.dumps(gltf, separators=(",", ":")).encode()
    js += b" " * ((-len(js)) % 4)
    binary = b"".join(chunks)
    total = 12 + 8 + len(js) + 8 + len(binary)
    return (struct.pack("<III", 0x46546C67, 2, total) + struct.pack("<II", len(js), 0x4E4F534A) + js
            + struct.pack("<II", len(binary), 0x004E4942) + binary)
