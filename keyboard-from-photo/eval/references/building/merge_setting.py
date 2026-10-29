"""Put a keyboard into the gaming desk setting (app/scene/setting.glb, made by
publishing/make-setting.py), as one GLB, for a viewer that shows one model (model-viewer).

    merged = merge(keyboard_glb_bytes, "keyboard-from-photo/app/scene/setting.glb")

The keyboard's file is kept whole, its "build" animation and every node's extras included; the
setting's nodes, meshes, materials, textures, images, samplers, accessors and buffer views are
appended after it (their indices offset) and its buffer joined onto the keyboard's. Two things
are added:
  - the keyboard is centred on the mat: its root node is moved so its case's footprint centre is
    at the origin (the setting is built round that point);
  - its soft contact shadow on the mat, sized to the case, in the setting's "setting-shadow"
    material: a child of the keyboard's root beside the case, scaled by the same sampler as the
    case's footprint in "build" (the "case-footprint" node, else the case), so it grows with it.
"""

import json
import struct
from pathlib import Path

import numpy as np

SHADOW_LIFT = 0.0003          # metres over the mat
SHADOWS = [(0.004, 0.010, 0.95), (0.030, 0.012, 0.45)]   # (outside, inside, alpha): contact, then a wide soft one


def read_glb(data):
    magic, version, _ = struct.unpack_from("<III", data, 0)
    if magic != 0x46546C67 or version != 2:
        raise ValueError("not a glTF 2.0 binary")
    pos, js, binary = 12, None, b""
    while pos < len(data):
        n, kind = struct.unpack_from("<II", data, pos)
        chunk = data[pos + 8:pos + 8 + n]
        if kind == 0x4E4F534A:
            js = json.loads(chunk)
        elif kind == 0x004E4942:
            binary = bytes(chunk)
        pos += 8 + n
    return js, binary


def write_glb(js, binary):
    j = json.dumps(js, separators=(",", ":")).encode()
    j += b" " * ((-len(j)) % 4)
    binary += b"\0" * ((-len(binary)) % 4)
    total = 12 + 8 + len(j) + 8 + len(binary)
    return (struct.pack("<III", 0x46546C67, 2, total) + struct.pack("<II", len(j), 0x4E4F534A) + j
            + struct.pack("<II", len(binary), 0x004E4942) + binary)


def _case_bounds(js):
    """The keyboard's footprint in its root's frame (glTF metres): x and z ranges of the "case"
    node's mesh, or of every mesh if there is no case node."""
    nodes = js["nodes"]
    pick = [n for n in nodes if n.get("name") == "case" and "mesh" in n] or [n for n in nodes if "mesh" in n]
    lo, hi = np.full(3, np.inf), np.full(3, -np.inf)
    for n in pick:
        t = np.array(n.get("translation", [0, 0, 0]), float)
        for p in js["meshes"][n["mesh"]]["primitives"]:
            a = js["accessors"][p["attributes"]["POSITION"]]
            lo = np.minimum(lo, np.array(a["min"]) + t)
            hi = np.maximum(hi, np.array(a["max"]) + t)
    return lo, hi


def _shadow_mesh(lo, hi):
    """The case's shadow: per layer a 9-slice grid (4 x 4 points) over the shadow texture, in the
    case's frame (x right, -z back, y up)."""
    pos, uv, col, idx = [], [], [], []
    for out, inn, alpha in SHADOWS:
        xs = [lo[0] - out, lo[0] + inn, hi[0] - inn, hi[0] + out]
        zs = [hi[2] + out, hi[2] - inn, lo[2] + inn, lo[2] - out]
        base = len(pos)
        for j, z in enumerate(zs):
            for i, x in enumerate(xs):
                pos.append([x, SHADOW_LIFT, z]); uv.append([(0, .5, .5, 1)[i], (0, .5, .5, 1)[j]])
                col.append([255, 255, 255, round(alpha * 255)])
        for j in range(3):
            for i in range(3):
                a = base + j * 4 + i
                idx += [a, a + 1, a + 5, a, a + 5, a + 4]                 # counter-clockwise from above
    return (np.array(pos, np.float32), np.array(uv, np.float32), np.array(col, np.uint8), np.array(idx, np.uint16))


def merge(keyboard_glb_bytes, setting_glb_path):
    kb, kbin = read_glb(keyboard_glb_bytes)
    st, sbin = read_glb(Path(setting_glb_path).read_bytes())
    kbin += b"\0" * ((-len(kbin)) % 4)
    out = json.loads(json.dumps(kb))
    for key in ("accessors", "bufferViews", "images", "textures", "samplers", "materials", "meshes", "nodes"):
        out.setdefault(key, [])
    off = {k: len(out[k]) for k in ("accessors", "bufferViews", "images", "textures", "samplers", "materials", "meshes", "nodes")}

    # The setting's parts, appended with their indices offset.
    for v in st.get("bufferViews", []):
        out["bufferViews"].append({**v, "buffer": 0, "byteOffset": v.get("byteOffset", 0) + len(kbin)})
    for a in st.get("accessors", []):
        out["accessors"].append({**a, "bufferView": a["bufferView"] + off["bufferViews"]})
    for im in st.get("images", []):
        out["images"].append({**im, "bufferView": im["bufferView"] + off["bufferViews"]})
    out["samplers"] += st.get("samplers", [])
    for t in st.get("textures", []):
        t = dict(t)
        t["source"] += off["images"]
        if "sampler" in t:
            t["sampler"] += off["samplers"]
        out["textures"].append(t)

    def retex(m):
        m = json.loads(json.dumps(m))
        slots = [m.get("pbrMetallicRoughness", {}), m]
        for s in slots:
            for k in ("baseColorTexture", "metallicRoughnessTexture", "normalTexture", "occlusionTexture", "emissiveTexture"):
                if k in s:
                    s[k]["index"] += off["textures"]
        return m

    out["materials"] += [retex(m) for m in st.get("materials", [])]
    for mesh in st.get("meshes", []):
        mesh = json.loads(json.dumps(mesh))
        for p in mesh["primitives"]:
            p["attributes"] = {k: v + off["accessors"] for k, v in p["attributes"].items()}
            if "indices" in p:
                p["indices"] += off["accessors"]
            if "material" in p:
                p["material"] += off["materials"]
        out["meshes"].append(mesh)
    for n in st.get("nodes", []):
        n = json.loads(json.dumps(n))
        if "mesh" in n:
            n["mesh"] += off["meshes"]
        if "children" in n:
            n["children"] = [c + off["nodes"] for c in n["children"]]
        out["nodes"].append(n)
    setting_roots = [r + off["nodes"] for r in st["scenes"][st.get("scene", 0)]["nodes"]]
    binary = bytearray(kbin + sbin)
    binary += b"\0" * ((-len(binary)) % 4)

    def view(b, target=None):
        nonlocal binary
        v = {"buffer": 0, "byteOffset": len(binary), "byteLength": len(b)}
        if target:
            v["target"] = target
        binary += b + b"\0" * ((-len(b)) % 4)
        out["bufferViews"].append(v)
        return len(out["bufferViews"]) - 1

    def accessor(a, comp, kind, target, minmax=False, normalized=False):
        acc = {"bufferView": view(a.tobytes(), target), "componentType": comp, "count": len(a), "type": kind}
        if minmax:
            acc["min"], acc["max"] = a.min(0).tolist(), a.max(0).tolist()
        if normalized:
            acc["normalized"] = True
        out["accessors"].append(acc)
        return len(out["accessors"]) - 1

    # Centre the keyboard on the mat.
    scene = out["scenes"][out.get("scene", 0)]
    kb_roots = list(scene["nodes"])
    lo, hi = _case_bounds(kb)
    centre = [-(lo[0] + hi[0]) / 2, 0.0, -(lo[2] + hi[2]) / 2]
    for r in kb_roots:
        n = out["nodes"][r]
        t = n.get("translation", [0, 0, 0])
        n["translation"] = [t[0] + centre[0], t[1] + centre[1], t[2] + centre[2]]

    # The keyboard's shadow, beside the case under the keyboard's root.
    shadow_mat = next((i for i, m in enumerate(out["materials"]) if m.get("name") == "setting-shadow"), None)
    if shadow_mat is not None:
        case_node = next((i for i, n in enumerate(kb["nodes"]) if n.get("name") == "case"), None)
        frame = kb["nodes"][case_node].get("translation", [0, 0, 0]) if case_node is not None else [0, 0, 0]
        pos, uv, col, idx = _shadow_mesh(lo - frame, hi - frame)
        nrm = np.tile(np.array([[0, 1, 0]], np.float32), (len(pos), 1))
        prim = {"attributes": {"POSITION": accessor(pos, 5126, "VEC3", 34962, minmax=True),
                               "NORMAL": accessor(nrm, 5126, "VEC3", 34962),
                               "TEXCOORD_0": accessor(uv, 5126, "VEC2", 34962),
                               "COLOR_0": accessor(col, 5121, "VEC4", 34962, normalized=True)},
                "indices": accessor(idx, 5123, "SCALAR", 34963), "material": shadow_mat}
        out["meshes"].append({"name": "keyboard-shadow", "primitives": [prim]})
        out["nodes"].append({"name": "keyboard-shadow", "mesh": len(out["meshes"]) - 1, "translation": list(frame)})
        shadow_node = len(out["nodes"]) - 1
        parent = kb_roots[0]
        if "mesh" in out["nodes"][parent] and "children" not in out["nodes"][parent]:
            scene["nodes"].append(shadow_node)
            out["nodes"][shadow_node]["translation"] = [frame[i] + centre[i] for i in range(3)]
        else:
            out["nodes"][parent].setdefault("children", []).append(shadow_node)
        # It grows with the case's footprint: the "case-footprint" node's scale where the keyboard
        # has one (the case itself grows upward, which a flat shadow would not show), else the case's.
        footprint = next((i for i, n in enumerate(kb["nodes"]) if n.get("name") == "case-footprint"), case_node)
        for anim in out.get("animations", []):
            for ch in list(anim["channels"]):
                if ch["target"].get("node") == footprint and ch["target"]["path"] == "scale":
                    anim["channels"].append({"sampler": ch["sampler"], "target": {"node": shadow_node, "path": "scale"}})

    scene["nodes"] = scene["nodes"] + setting_roots
    out["buffers"] = [{"byteLength": len(binary)}]
    for k in ("extensionsUsed", "extensionsRequired"):
        names = list(dict.fromkeys(kb.get(k, []) + st.get(k, [])))
        if names:
            out[k] = names
    return write_glb(out, bytes(binary))


if __name__ == "__main__":
    import sys
    if len(sys.argv) != 4:
        sys.exit("usage: merge_setting.py <keyboard.glb> <setting.glb> <out.glb>")
    Path(sys.argv[3]).write_bytes(merge(Path(sys.argv[1]).read_bytes(), sys.argv[2]))
