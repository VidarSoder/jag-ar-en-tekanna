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
  - the words it types, on the monitor: a terminal window opens as the first key goes down, each
    letter appears as its key does (the key nodes' extras typedS), and a cursor blinks after them.
"""

import io
import json
import math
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


# The monitor's screen (make-setting.py MONITOR, in glTF metres): a 1500R curve, its middle at
# z = -0.44, its picture from y 0.15 to 0.485 and x -0.395 to 0.395.
SCREEN_R, SCREEN_Z, SCREEN_MID_Y = 1.5, -0.44, 0.245          # the terminal sits low on the screen, clear of the page's overlays
FONT = Path(__file__).resolve().parent / "fonts" / "NotoSans-SemiBold.ttf"


def _on_screen(x, lift=0.0):
    """A point on the screen's curve at x (m), lift metres toward the viewer, and the yaw (rad)
    that faces it outward."""
    r = SCREEN_R - lift
    a = math.asin(max(-1.0, min(1.0, x / SCREEN_R)))
    centre = SCREEN_Z + SCREEN_R
    return r * math.sin(a), centre - r * math.cos(a), -a


def _quad(w, h, uv=None):
    """A flat rectangle w x h (m) facing +z, centred on its node."""
    pos = np.array([[-w / 2, -h / 2, 0], [w / 2, -h / 2, 0], [w / 2, h / 2, 0], [-w / 2, -h / 2, 0], [w / 2, h / 2, 0], [-w / 2, h / 2, 0]], np.float32)
    if uv is None:
        return pos, None
    u0, v0, u1, v1 = uv
    return pos, np.array([[u0, v1], [u1, v1], [u1, v0], [u0, v1], [u1, v0], [u0, v0]], np.float32)


def _arc(x0, x1, y0, y1, lift, n=16):
    """A strip on the screen's curve from x0 to x1 (m), y0 to y1, relative to its middle's point."""
    mx, mz, _ = _on_screen((x0 + x1) / 2, lift)
    my = (y0 + y1) / 2
    pts = []
    for k in range(n):
        xa, xb = x0 + (x1 - x0) * k / n, x0 + (x1 - x0) * (k + 1) / n
        (ax, az, _), (bx, bz, _) = _on_screen(xa, lift), _on_screen(xb, lift)
        a0, a1, b0, b1 = [ax - mx, y0 - my, az - mz], [ax - mx, y1 - my, az - mz], [bx - mx, y0 - my, bz - mz], [bx - mx, y1 - my, bz - mz]
        pts += [a0, b0, b1, a0, b1, a1]
    return np.array(pts, np.float32), [mx, my, mz]


def _yaw(a):
    return [0.0, math.sin(a / 2), 0.0, math.cos(a / 2)]


def _terminal(typed, end, fps=30):
    """The terminal on the monitor: its parts (window, title bar, prompt, a quad per letter, the
    cursor), each with its tracks, and the letters' atlas (PNG)."""
    from PIL import Image, ImageDraw, ImageFont
    letters = [c for _, c in typed]
    chars = sorted(set(letters + [">"]))
    cell = (96, 128)
    atlas = Image.new("RGBA", (cell[0] * len(chars), cell[1]), (0, 0, 0, 0))
    draw = ImageDraw.Draw(atlas)
    font = ImageFont.truetype(str(FONT), 96)
    for k, c in enumerate(chars):
        draw.text((k * cell[0] + cell[0] / 2, cell[1] / 2), c, font=font, fill=(255, 255, 255, 255), anchor="mm")
    png = io.BytesIO()
    atlas.save(png, "PNG", optimize=True)
    uv_of = {c: (k / len(chars), 0.0, (k + 1) / len(chars), 1.0) for k, c in enumerate(chars)}

    t0 = typed[0][0] - 0.45                                  # the window opens
    adv, size = 0.026, (0.024, 0.032)
    width = adv * (len(letters) + 3) + 0.04
    y, top = SCREEN_MID_Y, SCREEN_MID_Y + 0.05
    span = lambda a, b: [a + i / fps for i in range(int(max(b - a, 0) * fps) + 1)] + [b]
    parts = []
    pos, at = _arc(-width / 2, width / 2, y - 0.045, y + 0.06, 0.002)
    ts = sorted({0.0, end, t0 - 1e-3, *span(t0, t0 + 0.35)})
    def opening(t):
        f = min(max((t - t0) / 0.35, 0.0), 1.0)
        if t < t0:
            return [0.0, 0.0, 0.0]
        return [min(1.0, f * 2.2), max(0.02, (f - 0.35) / 0.65) if f > 0.35 else 0.02, 1.0]   # a line, then the window
    parts.append({"name": "screen-terminal", "material": "screen-panel", "pos": pos, "uv": None, "at": at, "rotation": [0, 0, 0, 1],
                  "tracks": [("scale", ts, [opening(t) for t in ts], "VEC3")]})
    pos, at = _arc(-width / 2, width / 2, top + 0.002, top + 0.009, 0.0025)
    parts.append({"name": "screen-terminal-bar", "material": "screen-bar", "pos": pos, "uv": None, "at": at, "rotation": [0, 0, 0, 1],
                  "tracks": [("scale", ts, [[o[0], 1.0, 1.0] if o[0] else [0.0, 0.0, 0.0] for o in (opening(t) for t in ts)], "VEC3")]})
    x0 = -width / 2 + 0.03
    def glyph(name, c, x, t, mat="screen-text"):
        px, pz, a = _on_screen(x, 0.003)
        pos, uv = _quad(size[0] * 1.15, size[1] * 1.15, uv_of[c])
        ts = sorted({0.0, end, t - 1e-3, *span(t, t + 0.08)})
        pop = lambda tt: 0.0 if tt < t else min(1.0, (tt - t) / 0.06) * (1 + 0.25 * math.sin(min(1.0, (tt - t) / 0.08) * math.pi))
        parts.append({"name": name, "material": mat, "pos": pos, "uv": uv, "at": [px, y, pz], "rotation": _yaw(a),
                      "tracks": [("scale", ts, [[p, p, p] for p in (pop(tt) for tt in ts)], "VEC3")]})
    glyph("screen-prompt", ">", x0, t0 + 0.3)
    for k, (t, c) in enumerate(typed):
        glyph(f"screen-letter-{k}", c, x0 + adv * (k + 2), t)
    # The cursor: after the last letter typed, blinking.
    ts = sorted({0.0, end, *span(t0 + 0.3, end)})
    def cursor_x(t):
        n = sum(1 for tt, _ in typed if tt <= t)
        return x0 + adv * (n + 2)
    pos, _ = _quad(0.014, 0.03)
    placed = [_on_screen(cursor_x(t), 0.003) for t in ts]
    parts.append({"name": "screen-cursor", "material": "screen-cursor", "pos": pos, "uv": None, "at": [0, y, 0], "rotation": [0, 0, 0, 1],
                  "tracks": [("translation", ts, [[px, y, pz] for px, pz, _ in placed], "VEC3"),
                             ("rotation", ts, [_yaw(a) for _, _, a in placed], "VEC4"),
                             ("scale", ts, [[1.0, 1.0, 1.0] if t >= t0 + 0.3 and int((t - t0) / 0.45) % 2 == 0 else [0.0, 0.0, 0.0] for t in ts], "VEC3")]})
    return {"png": png.getvalue(), "parts": parts}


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

    # The words the keyboard types, on the monitor: a terminal window opens as the first key goes
    # down, each letter appears as its key does, a cursor blinks after them.
    typed = sorted((t, (n.get("extras", {}).get("legend") or "").strip().upper())
                   for n in kb["nodes"] for t in (n.get("extras", {}).get("typedS") or []))
    if typed and out.get("animations"):
        end = (kb["scenes"][kb.get("scene", 0)].get("extras", {}).get("assembly", {}) or {}).get("durationS") or typed[-1][0] + 1
        terminal = _terminal(typed, end)
        img = view(terminal["png"])
        out["images"].append({"bufferView": img, "mimeType": "image/png"})
        out["samplers"].append({"magFilter": 9729, "minFilter": 9729, "wrapS": 33071, "wrapT": 33071})
        out["textures"].append({"source": len(out["images"]) - 1, "sampler": len(out["samplers"]) - 1})
        unlit = {"KHR_materials_unlit": {}}
        mats = {}
        # The window and its bar are solid, so they draw before the letters (see-through things are
        # drawn by depth, which would put some letters under the window).
        for name, rgba, textured, mode in (("screen-panel", [0.006, 0.01, 0.02, 1.0], False, "OPAQUE"), ("screen-bar", [0.2, 0.85, 1.0, 1.0], False, "OPAQUE"),
                                           ("screen-text", [0.75, 0.97, 1.0, 1.0], True, "BLEND"), ("screen-cursor", [0.45, 0.95, 1.0, 1.0], False, "OPAQUE")):
            pbr = {"baseColorFactor": rgba, "metallicFactor": 0.0, "roughnessFactor": 1.0}
            if textured:
                pbr["baseColorTexture"] = {"index": len(out["textures"]) - 1}
            out["materials"].append({"name": name, "alphaMode": mode, "doubleSided": True, "pbrMetallicRoughness": pbr, "extensions": unlit})
            mats[name] = len(out["materials"]) - 1
        anim = out["animations"][0]
        def track(node, path, ts, values, kind):
            anim["samplers"].append({"input": accessor(np.array(ts, np.float32).reshape(-1), 5126, "SCALAR", None, minmax=True),
                                     "output": accessor(np.array(values, np.float32), 5126, kind, None), "interpolation": "LINEAR"})
            anim["channels"].append({"sampler": len(anim["samplers"]) - 1, "target": {"node": node, "path": path}})
        for part in terminal["parts"]:
            pos, uv = part["pos"], part["uv"]
            attrs = {"POSITION": accessor(pos, 5126, "VEC3", 34962, minmax=True)}
            if uv is not None:
                attrs["TEXCOORD_0"] = accessor(uv, 5126, "VEC2", 34962)
            out["meshes"].append({"name": part["name"], "primitives": [{"attributes": attrs, "material": mats[part["material"]]}]})
            out["nodes"].append({"name": part["name"], "mesh": len(out["meshes"]) - 1, "translation": part["at"],
                                 "rotation": part["rotation"], "scale": [0, 0, 0]})
            node = len(out["nodes"]) - 1
            setting_roots.append(node)
            for path, ts, values, kind in part["tracks"]:
                track(node, path, ts, values, kind)
        out.setdefault("extensionsUsed", [])
        if "KHR_materials_unlit" not in out["extensionsUsed"]:
            out["extensionsUsed"].append("KHR_materials_unlit")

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
