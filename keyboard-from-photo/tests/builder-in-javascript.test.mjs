// The builder (app/src/building/) still builds every committed model: for each 3D reference, its
// keyboard/1 description alone (reference.json's `keyboard`) gives a GLB with model.glb's node names
// in its order, the same animation channels with keyframe times and values within 1e-4, every
// position (meshes, ink, circuit lines, plan, frames, the light, node translations) within 0.01 mm
// and the same extras (the scene's extras.assembly, every node's). On the desk it is the example
// (app/examples/<id>/model.glb, the monitor's terminal included), and the standard keyboard is
// app/standard/model.glb. The references were made with their photo (decals' pixels); here they are
// built without it, so the pixels of the atlas are not compared, only the texture coordinates.
// Boards whose special caps take the photo's print (skin-key-* nodes, office-black-100 among them)
// are left out here (SKINNED): tests/test_descriptions_build.py rebuilds them with their photo, byte for byte.
// When the builder changes on purpose, rebuild the models (make-reference.py, make-examples.py,
// make-standard.py) and this checks the change stays put.
// The page's copies of the tables and layouts are description/'s own.
//
//   node --test keyboard-from-photo/tests/

import assert from "node:assert/strict";
import { existsSync, readFileSync, readdirSync } from "node:fs";
import { dirname, join } from "node:path";
import { test } from "node:test";
import { fileURLToPath } from "node:url";
import { buildKeyboard, makeKit } from "../app/src/building/build-keyboard.js";
import { readGlb } from "../app/src/building/merge-setting.js";

const PART = join(dirname(fileURLToPath(import.meta.url)), "..");
const BOARDS = join(PART, "eval", "references", "boards");
const json = (path) => JSON.parse(readFileSync(path, "utf8"));
const LAYOUTS = join(PART, "description", "layouts");
const tables = { profiles: json(join(PART, "description", "keycap-profiles.json")), mechanisms: json(join(PART, "description", "mechanisms.json")),
  layouts: json(join(LAYOUTS, "layouts.json")), legends: json(join(LAYOUTS, "legends.json")), products: json(join(LAYOUTS, "products.json")) };
const SKINNED = readdirSync(BOARDS).filter((id) => existsSync(join(BOARDS, id, "model.glb")) && readFileSync(join(BOARDS, id, "model.glb")).includes("skin-key-"));
// Built references only: a board still being read has its layout and no model yet.
const ids = readdirSync(BOARDS).filter((id) => !id.startsWith(".") && !SKINNED.includes(id) && existsSync(join(BOARDS, id, "model.glb"))).sort();
const examples = json(join(PART, "app", "examples", "examples.json")).map((e) => e.id).filter((id) => !SKINNED.includes(id));

const COMPONENTS = { SCALAR: 1, VEC2: 2, VEC3: 3, VEC4: 4 };
const ARRAYS = { 5126: Float32Array, 5125: Uint32Array, 5123: Uint16Array, 5122: Int16Array, 5121: Uint8Array, 5120: Int8Array };
function accessorData(gltf, binary, i) {
  const a = gltf.accessors[i], v = gltf.bufferViews[a.bufferView];
  const Kind = ARRAYS[a.componentType];
  const n = a.count * COMPONENTS[a.type];
  const bytes = binary.slice(v.byteOffset + (a.byteOffset ?? 0), v.byteOffset + (a.byteOffset ?? 0) + n * Kind.BYTES_PER_ELEMENT);
  return Array.from(new Kind(bytes.buffer, bytes.byteOffset, n));
}

function closeTo(actual, expected, tolerance, what) {
  assert.equal(actual.length, expected.length, `${what}: ${actual.length} values, the committed model has ${expected.length}`);
  let worst = 0, at = -1;
  for (let i = 0; i < actual.length; i++) {
    const d = Math.abs(actual[i] - expected[i]);
    if (!(d <= worst)) { worst = d; at = i; }
  }
  assert.ok(worst <= tolerance, `${what}: off by ${worst} at ${at} (${actual[at]} vs ${expected[at]})`);
}

// Everything the committed file says about each node, mesh and animation, compared.
function compare(js, py) {
  const [a, abin] = readGlb(js), [b, bbin] = readGlb(py);
  assert.deepEqual(a.nodes.map((n) => n.name ?? null), b.nodes.map((n) => n.name ?? null), "node names and order");
  assert.deepEqual(a.scenes, b.scenes, "scenes, their roots and extras.assembly");
  a.nodes.forEach((n, i) => {
    const m = b.nodes[i];
    assert.deepEqual(n.extras, m.extras, `${n.name}: extras`);
    assert.deepEqual(n.children, m.children, `${n.name}: children`);
    assert.deepEqual(n.scale, m.scale, `${n.name}: scale`);
    closeTo(n.translation ?? [], m.translation ?? [], 1e-5, `${n.name}: translation (m)`);   // 0.01 mm
    assert.equal("mesh" in n, "mesh" in m, `${n.name}: has a mesh`);
    if (!("mesh" in n)) return;
    const pa = a.meshes[n.mesh], pb = b.meshes[m.mesh];
    assert.equal(pa.name, pb.name, `${n.name}: mesh name`);
    assert.equal(pa.primitives.length, pb.primitives.length, `${n.name}: primitives`);
    pa.primitives.forEach((p, j) => {
      const q = pb.primitives[j];
      const what = `${n.name} primitive ${j}`;
      assert.equal(p.mode ?? 4, q.mode ?? 4, `${what}: mode`);
      assert.equal(a.materials[p.material].name, b.materials[q.material].name, `${what}: material`);
      assert.deepEqual(Object.keys(p.attributes).sort(), Object.keys(q.attributes).sort(), `${what}: attributes`);
      closeTo(accessorData(a, abin, p.attributes.POSITION), accessorData(b, bbin, q.attributes.POSITION), 1e-5, `${what}: positions (m)`);
      if (p.attributes.NORMAL !== undefined) closeTo(accessorData(a, abin, p.attributes.NORMAL), accessorData(b, bbin, q.attributes.NORMAL), 1e-4, `${what}: normals`);
      if (p.attributes.TEXCOORD_0 !== undefined) closeTo(accessorData(a, abin, p.attributes.TEXCOORD_0), accessorData(b, bbin, q.attributes.TEXCOORD_0), 1e-6, `${what}: texture coordinates`);
    });
  });
  assert.deepEqual(a.materials.map((m) => m.name), b.materials.map((m) => m.name), "materials");
  a.materials.forEach((m, i) => {
    const { pbrMetallicRoughness: pa, ...ra } = m, { pbrMetallicRoughness: pb, ...rb } = b.materials[i];
    assert.deepEqual(ra, rb, `${m.name}: material`);
    closeTo(pa?.baseColorFactor ?? [], pb?.baseColorFactor ?? [], 1e-12, `${m.name}: colour`);
    assert.deepEqual({ ...pa, baseColorFactor: 0 }, { ...pb, baseColorFactor: 0 }, `${m.name}: metal, roughness, texture`);
  });
  assert.equal(a.animations.length, b.animations.length, "animations");
  a.animations.forEach((anim, k) => {
    const other = b.animations[k];
    assert.equal(anim.name, other.name);
    assert.deepEqual(anim.channels.map((c) => [a.nodes[c.target.node].name, c.target.path]),
      other.channels.map((c) => [b.nodes[c.target.node].name, c.target.path]), "animation channels, in order");
    anim.channels.forEach((c, i) => {
      const s = anim.samplers[c.sampler], o = other.samplers[other.channels[i].sampler];
      const what = `${a.nodes[c.target.node].name} ${c.target.path}`;
      assert.equal(s.interpolation, o.interpolation, `${what}: interpolation`);
      closeTo(accessorData(a, abin, s.input), accessorData(b, bbin, o.input), 1e-4, `${what}: keyframe times`);
      closeTo(accessorData(a, abin, s.output), accessorData(b, bbin, o.output), 1e-4, `${what}: keyframe values`);
    });
  });
  assert.equal(a.textures?.length, b.textures?.length, "the legend atlas");
}

const kit = await makeKit(tables);
const desk = await makeKit({ ...tables, setting: new Uint8Array(readFileSync(join(PART, "app", "scene", "setting.glb"))) });

for (const id of ids) {
  test(`${id}: its description alone builds its model.glb`, async () => {
    const kb = json(join(BOARDS, id, "reference.json")).keyboard;
    compare(await buildKeyboard(kb, kit), readFileSync(join(BOARDS, id, "model.glb")));
  });
}
for (const id of examples) {
  test(`${id}: on the desk, as the example`, async () => {
    const kb = json(join(BOARDS, id, "reference.json")).keyboard;
    compare(await buildKeyboard(kb, desk, { cleanSides: true }), readFileSync(join(PART, "app", "examples", id, "model.glb")));
  });
}

test("the standard keyboard, from its description (a layout reference and two patches)", async () => {
  const kb = json(join(PART, "description", "standard", "standard-keyboard.json"));
  compare(await buildKeyboard(kb, desk, { caseFinish: "matte", cleanSides: true }), readFileSync(join(PART, "app", "standard", "model.glb")));   // as make-standard.py
});

test("the page's tables and layouts are description/'s own", () => {
  const data = join(PART, "app", "src", "building", "data");
  for (const name of ["keycap-profiles.json", "mechanisms.json", "layouts/layouts.json", "layouts/legends.json", "layouts/products.json"]) {
    assert.ok(readFileSync(join(data, name)).equals(readFileSync(join(PART, "description", name))), `data/${name} differs from description/${name}`);
  }
});
