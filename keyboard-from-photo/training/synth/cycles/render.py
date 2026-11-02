"""The path-traced share of the synthetic photos: Blender Cycles draws each built board (describe.py's GLB)
in the scene draw.py chooses for it (scene.js's draws), and writes the linear light it measured for
develop.py, which lays the phone over it (phone-camera.js, ported) and writes photo, mask and labels.

Per view, into <out>/work/: <id>.npz (linear RGB and alpha, depth, object index: 1 the keyboard, 2 what
can stand in front of it; the shadow catcher for a background photo) and then <id>.json (the plan, the
board's facts, the render's times), written last so develop.py takes only finished views.

    blender -b -P keyboard-from-photo/training/synth/cycles/render.py -- --boards <folder> --out <folder>
        [--size 1024] [--views 2] [--samples 128] [--device CUDA|OPTIX|METAL|CPU] [--threads 2] [--purpose keys]
"""

import argparse
import json
import math
import sys
import time
from pathlib import Path

import bpy
import numpy as np
import OpenImageIO as oiio
from mathutils import Matrix, Vector

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import draw  # noqa: E402

SCENERY = HERE.parents[1] / "data" / "scenery"
C = Matrix(((1, 0, 0, 0), (0, 0, -1, 0), (0, 1, 0, 0), (0, 0, 0, 1)))   # three.js (y up) -> Blender (z up)


def to_blender(m):
    return C @ Matrix(np.asarray(m).tolist()) @ C.inverted()


def point(p):
    return (p[0], -p[2], p[1])


def setup(a):
    bpy.ops.wm.read_factory_settings(use_empty=True)
    s = bpy.context.scene
    s.render.engine = "CYCLES"
    if a.device != "CPU":
        prefs = bpy.context.preferences.addons["cycles"].preferences
        prefs.compute_device_type = a.device
        prefs.get_devices()
        for d in prefs.devices:
            d.use = d.type == a.device
        s.cycles.device = "GPU"
    s.render.threads_mode, s.render.threads = "FIXED", a.threads
    c = s.cycles
    c.samples, c.use_adaptive_sampling, c.adaptive_threshold = a.samples, True, 0.02
    c.use_denoising, c.denoiser, c.denoising_use_gpu = True, "OPENIMAGEDENOISE", a.device != "CPU"
    c.max_bounces, c.diffuse_bounces, c.glossy_bounces, c.transmission_bounces, c.transparent_max_bounces = 6, 4, 4, 4, 8
    c.caustics_reflective = c.caustics_refractive = False
    c.sample_clamp_indirect, c.blur_glossy = 10, 0.5
    s.render.use_persistent_data = True
    s.view_settings.view_transform, s.view_settings.look = "Standard", "None"
    vl = s.view_layers[0]
    vl.use_pass_z, vl.use_pass_object_index = True, True
    vl.cycles.use_pass_shadow_catcher = True
    s.render.image_settings.media_type = "MULTI_LAYER_IMAGE"
    s.render.image_settings.file_format, s.render.image_settings.color_depth = "OPEN_EXR_MULTILAYER", "32"
    s.render.image_settings.exr_codec = "NONE"
    s.render.resolution_percentage = 100
    cam = bpy.data.objects.new("camera", bpy.data.cameras.new("camera"))
    s.collection.objects.link(cam)
    s.camera = cam
    s.world = bpy.data.worlds.new("room")
    return s


def image(path):
    return bpy.data.images.load(str(path), check_existing=True)


def principled(m):
    return next(n for n in m.node_tree.nodes if n.type == "BSDF_PRINCIPLED")


def relief(m, scale, stretch=(1, 1, 1)):
    """A fine bump (grain, bead blast, brushed streaks) from object-space noise; its strength set per view."""
    t, b = m.node_tree, principled(m)
    coords, mapping = t.nodes.new("ShaderNodeTexCoord"), t.nodes.new("ShaderNodeMapping")
    mapping.inputs["Scale"].default_value = [scale * s for s in stretch]
    noise, bump = t.nodes.new("ShaderNodeTexNoise"), t.nodes.new("ShaderNodeBump")
    noise.inputs["Detail"].default_value, noise.name, bump.name = 3, "relief-noise", "relief"
    bump.inputs["Distance"].default_value = 0.0001
    t.links.new(coords.outputs["Object"], mapping.inputs["Vector"])
    t.links.new(mapping.outputs["Vector"], noise.inputs["Vector"])
    t.links.new(noise.outputs["Fac"], bump.inputs["Height"])
    t.links.new(bump.outputs["Normal"], b.inputs["Normal"])
    return bump


def load_board(glb, finish):
    before = set(bpy.data.objects)
    bpy.ops.import_scene.gltf(filepath=str(glb))
    parts = [o for o in bpy.data.objects if o not in before]
    holder = bpy.data.objects.new("board", None)
    bpy.context.scene.collection.objects.link(holder)
    for o in parts:
        if o.parent is None:
            o.parent = holder
        o.pass_index = 1
    mats = {m.name.split(".")[0]: m for o in parts if o.type == "MESH" for m in o.data.materials if m}
    bumps = {}
    if "keys" in mats:
        bumps["keys"] = relief(mats["keys"], 3000)
    for name in ("case", "deck"):
        if name in mats:
            bumps[name] = relief(mats[name], 600, (1, 60, 60) if finish == "brushed" else (1, 1, 1))
    return holder, parts, mats, bumps


def dress(mats, bumps, surface):
    if "keys" in mats:
        b = principled(mats["keys"])
        b.inputs["Roughness"].default_value = surface["capRough"]
        b.inputs["Subsurface Weight"].default_value = surface["capGlow"]
        b.inputs["Subsurface Scale"].default_value = surface["capGlowMm"] / 1000
        bumps["keys"].inputs["Strength"].default_value = min(1, surface["capRelief"] * 6)
    for name in ("case", "deck"):
        if name in mats:
            b = principled(mats[name])
            b.inputs["Roughness"].default_value = surface["caseRough"]
            b.inputs["Metallic"].default_value = surface["metalness"]
            b.inputs["Coat Weight"].default_value = surface["coat"]
            b.inputs["Coat Roughness"].default_value = surface["coatRough"]
            bumps[name].inputs["Strength"].default_value = min(1, surface["caseRelief"] * 4)


def world(s, p):
    """The room lights the scene at its intensity; the camera sees the room as it is, a plain colour, or
    nothing (a background photo goes in behind, in develop.py)."""
    w = s.world
    w.use_nodes = True
    t = w.node_tree
    t.nodes.clear()
    coords, mapping, env = t.nodes.new("ShaderNodeTexCoord"), t.nodes.new("ShaderNodeMapping"), t.nodes.new("ShaderNodeTexEnvironment")
    env.image = image(SCENERY / "rooms" / p["room"])
    mapping.inputs["Rotation"].default_value[2] = math.pi - p["envTurn"]
    light, seen = t.nodes.new("ShaderNodeBackground"), t.nodes.new("ShaderNodeBackground")
    light.inputs["Strength"].default_value = p["envIntensity"]
    path, mix, out = t.nodes.new("ShaderNodeLightPath"), t.nodes.new("ShaderNodeMixShader"), t.nodes.new("ShaderNodeOutputWorld")
    t.links.new(coords.outputs["Generated"], mapping.inputs["Vector"])
    t.links.new(mapping.outputs["Vector"], env.inputs["Vector"])
    t.links.new(env.outputs["Color"], light.inputs["Color"])
    background = p["desk"].get("background")
    if background == "room":
        t.links.new(env.outputs["Color"], seen.inputs["Color"])
    elif background:
        seen.inputs["Color"].default_value = (*background, 1)
    t.links.new(path.outputs["Is Camera Ray"], mix.inputs["Fac"])
    t.links.new(light.outputs["Background"], mix.inputs[1])
    t.links.new(seen.outputs["Background"], mix.inputs[2])
    t.links.new(mix.outputs["Shader"], out.inputs["Surface"])
    s.render.film_transparent = p["desk"]["kind"] == "photo"


def material(name, colour, roughness):
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    b = principled(m)
    b.inputs["Base Color"].default_value = (*colour, 1)
    b.inputs["Roughness"].default_value = roughness
    return m


def add(s, made, obj, index=0):
    s.collection.objects.link(obj)
    obj.pass_index = index
    made.append(obj)
    return obj


def stage(s, p):
    """The desk, the cable, the sun and the things: everything but the board, made new for each view."""
    made, d = [], p["desk"]
    mesh = bpy.data.meshes.new("desk")
    mesh.from_pydata([(-6, -6, 0), (6, -6, 0), (6, 6, 0), (-6, 6, 0)], [], [(0, 1, 2, 3)])
    mesh.uv_layers.new().data.foreach_set("uv", [0, 0, 1, 0, 1, 1, 0, 1])
    desk = add(s, made, bpy.data.objects.new("desk", mesh))
    if d["kind"] == "photo":
        desk.is_shadow_catcher = True
        mesh.materials.append(material("desk", (0.8, 0.8, 0.8), 0.9))
    else:
        m = material("desk", d["colour"], d["roughness"])
        t, b = m.node_tree, principled(m)
        if d["kind"] == "table":
            uv, mapping, tex, tint = t.nodes.new("ShaderNodeTexCoord"), t.nodes.new("ShaderNodeMapping"), t.nodes.new("ShaderNodeTexImage"), t.nodes.new("ShaderNodeMix")
            tex.image = image(SCENERY / "tables" / d["texture"])
            mapping.inputs["Scale"].default_value = (12 / d["tile"][0], 12 / d["tile"][1], 1)
            mapping.inputs["Rotation"].default_value[2] = d["turn"]
            tint.data_type, tint.blend_type = "RGBA", "MULTIPLY"
            tint.inputs["Factor"].default_value = 1
            tint.inputs["B"].default_value = (*d["colour"], 1)
            t.links.new(uv.outputs["UV"], mapping.inputs["Vector"])
            t.links.new(mapping.outputs["Vector"], tex.inputs["Vector"])
            t.links.new(tex.outputs["Color"], tint.inputs["A"])
            t.links.new(tint.outputs["Result"], b.inputs["Base Color"])
        else:
            relief(m, d["reliefRepeat"] * 4).inputs["Strength"].default_value = d["relief"]
        mesh.materials.append(m)

    turn = to_blender(draw.rotation_y(p["yaw"]))
    if p["cable"]:
        c = p["cable"]
        curve = bpy.data.curves.new("cable", "CURVE")
        curve.dimensions, curve.bevel_depth, curve.bevel_resolution = "3D", c["radius"], 3
        spline = curve.splines.new("POLY")
        spline.points.add(len(c["points"]) - 1)
        for sp, q in zip(spline.points, c["points"]):
            sp.co = (*(turn @ Matrix.Translation(point(q))).to_translation(), 1)
        curve.materials.append(material("cable", c["colour"], c["roughness"]))
        add(s, made, bpy.data.objects.new("cable", curve), 2)

    sun = bpy.data.lights.new("sun", "SUN")
    sun.energy, sun.color = p["sun"]["strength"], p["sun"]["colour"]
    sun.angle = math.radians(1.4 * p["sun"]["softness"])
    light = add(s, made, bpy.data.objects.new("sun", sun))
    light.rotation_mode = "QUATERNION"
    light.rotation_quaternion = Vector(point(p["sun"]["towards"])).to_track_quat("Z", "Y")   # it shines down its -z

    for i, th in enumerate(p["things"]):
        if th["kind"] == "mug":
            bpy.ops.mesh.primitive_cylinder_add(radius=th["radius"], depth=th["height"], vertices=32)
        elif th["kind"] == "slab":
            bpy.ops.mesh.primitive_cube_add(size=1)
        else:
            bpy.ops.mesh.primitive_uv_sphere_add(radius=th["radius"], segments=24, ring_count=16)
        o = bpy.context.active_object
        if th["kind"] != "slab":
            bpy.ops.object.shade_smooth()
        if th["kind"] == "slab":
            x, y, z = th["size"]
            o.scale = (x, z, y)
        o.matrix_world = to_blender(draw.translation(*th["position"]) @ draw.rotation_y(th["turn"])) @ Matrix.Diagonal((*o.scale, 1))
        o.data.materials.append(material(f"thing{i}", th["colour"], th["roughness"]))
        o.pass_index = 2
        made.append(o)
    return made


def clear(made):
    for o in made:
        data = o.data
        bpy.data.objects.remove(o)
        if isinstance(data, bpy.types.Mesh):
            bpy.data.meshes.remove(data)
        elif isinstance(data, bpy.types.Curve):
            bpy.data.curves.remove(data)
        elif isinstance(data, bpy.types.Light):
            bpy.data.lights.remove(data)
    for m in [m for m in bpy.data.materials if m.users == 0]:
        bpy.data.materials.remove(m)


def aim(s, p):
    cam, k = s.camera, p["camera"]
    cam.data.sensor_fit, cam.data.angle_y = "VERTICAL", math.radians(k["fov"])
    cam.data.shift_x, cam.data.shift_y = k["shift"]
    cam.data.clip_start, cam.data.clip_end = draw.NEAR, draw.FAR
    cam.matrix_world = C @ Matrix(k["world"])
    s.render.resolution_x, s.render.resolution_y = k["W"], k["H"]


def check(s, p, corners):
    """The camera Blender has against the plan's projection: the case top's corners, in pixels."""
    from bpy_extras.object_utils import world_to_camera_view
    k = p["camera"]
    ours = draw.project(corners, np.array(p["model"]), np.array(k["view"]), np.array(k["projection"]))
    worst = 0.0
    for q, o in zip(corners, ours):
        world = C @ Matrix(p["model"]) @ Vector((*q, 1))
        v = world_to_camera_view(s, s.camera, world.to_3d())
        worst = max(worst, abs((v.x - (o[0] + 1) / 2) * k["W"]), abs((v.y - (o[1] + 1) / 2) * k["H"]))
    return worst


def passes(exr):
    """The rendered EXR's passes as arrays (rows from the top). Each pass is a part of its own."""
    f, data, i = oiio.ImageInput.open(str(exr)), {}, 0
    while f.seek_subimage(i, 0):
        spec = f.spec()
        a = f.read_image(oiio.FLOAT).reshape(spec.height, spec.width, spec.nchannels)
        for k, n in enumerate(spec.channelnames):
            data[n.split(".", 1)[1]] = a[..., k]
        i += 1
    f.close()
    out = {"rgb": np.stack([data["Combined.R"], data["Combined.G"], data["Combined.B"]], -1).astype(np.float16),
           "alpha": data["Combined.A"].astype(np.float16), "depth": data["Depth.Z"].astype(np.float32),
           "index": np.rint(data["Object Index.X"]).astype(np.uint8)}
    if "Shadow Catcher.G" in data:
        out["catcher"] = data["Shadow Catcher.G"].astype(np.float16)
    return out


def main():
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    ap = argparse.ArgumentParser()
    ap.add_argument("--boards", type=Path, required=True)
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--size", type=int, default=1024)
    ap.add_argument("--views", type=int, default=2)
    ap.add_argument("--samples", type=int, default=128)
    ap.add_argument("--device", default="CUDA")
    ap.add_argument("--threads", type=int, default=2)
    ap.add_argument("--purpose", default="keys")
    a = ap.parse_args(argv)
    work = a.out / "work"
    work.mkdir(parents=True, exist_ok=True)
    (work / "render.done").unlink(missing_ok=True)
    s = setup(a)
    scenery = {k: sorted(f.name for f in (SCENERY / k).iterdir() if f.suffix == ".jpg") for k in ("tables", "rooms", "backgrounds")}
    seeds = sorted(int(f.stem) for f in (a.boards / "boards").glob("*.json"))
    name = lambda seed, v: f"k{seed:06d}-{v}"   # noqa: E731
    for seed in seeds:
        glb = a.boards / "glb" / f"{seed}.glb"
        todo = [v for v in range(a.views) if not (a.out / "photos" / f"{name(seed, v)}.jpg").exists() and not (work / f"{name(seed, v)}.json").exists()]
        if not todo or not glb.exists():
            continue
        board = json.loads((a.boards / "boards" / f"{seed}.json").read_text())
        facts = {"seed": seed, "finish": board["keyboard"].get("case", {}).get("finish"), "split": bool(board.get("labels", {}).get("split")), "purpose": a.purpose}
        t0 = time.time()
        holder, parts, mats, bumps = load_board(glb, facts["finish"])
        imported = time.time() - t0
        info = draw.glb_facts(glb)
        for v in todo:
            t1 = time.time()
            p = draw.plan(facts, v, a.size, scenery, info)
            p["id"] = name(seed, v)
            holder.matrix_world = to_blender(p["model"])
            dress(mats, bumps, p["surface"])
            world(s, p)
            made = stage(s, p)
            aim(s, p)
            s.cycles.seed = p["fx"]["seed"]
            p["cameraCheckPx"] = round(check(s, p, board["cornersGl"]), 3)
            exr = work / f"{p['id']}.exr"
            s.render.filepath = str(exr)
            t2 = time.time()
            bpy.ops.render.render(write_still=True)
            t3 = time.time()
            np.savez(work / f"{p['id']}.part.npz", **passes(exr))
            exr.unlink()
            (work / f"{p['id']}.part.npz").rename(work / f"{p['id']}.npz")
            clear(made)
            p["times"] = {"import": round(imported / len(todo), 3), "setup": round(t2 - t1, 3), "render": round(t3 - t2, 3), "save": round(time.time() - t3, 3)}
            p["render"] = {"engine": "cycles", "device": a.device, "samples": a.samples, "blender": bpy.app.version_string}
            (work / f"{p['id']}.json.part").write_text(json.dumps({"plan": p, "board": {"seed": seed, "cornersGl": board["cornersGl"],
                "labels": board.get("labels"), "keyTops": [[k["index"], k["top"]] for k in board.get("keys") or [] if k.get("top")]}}))
            (work / f"{p['id']}.json.part").rename(work / f"{p['id']}.json")
            print(f"{p['id']} import {imported:.2f}s setup {t2 - t1:.2f}s render {t3 - t2:.2f}s camera {p['cameraCheckPx']}px", flush=True)
        for o in parts + [holder]:
            bpy.data.objects.remove(o)
        for coll in (bpy.data.meshes, bpy.data.materials, bpy.data.images):
            for x in [x for x in coll if x.users == 0]:
                coll.remove(x)
    (work / "render.done").write_text("")


main()
