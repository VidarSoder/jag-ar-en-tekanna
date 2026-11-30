// The reader in the browser (app/src/reading/) reads as PyTorch does: on a fixed input the network's
// names pick the same, its logits within 0.1 (float16 weights), its colours within 0.005 and its
// corners within 0.01 (tests/fixtures/reader-reference.json, written by
// training/reader/export-js.py); the photo is shrunk exactly as Pillow does it; describe() turns
// the gold photos' readings into the descriptions recorded with them (the same describe(), through
// building/cli.mjs, when export-js.py ran); and those descriptions build (tests/fixtures/reader-gold.json). Whether the page's reading of a real
// photo matches Python's is checked in a browser (docs/handoff.md): Node decodes no JPEG.
//
//   node --test keyboard-from-photo/tests/

import assert from "node:assert/strict";
import { createHash } from "node:crypto";
import { readFileSync } from "node:fs";
import { dirname, join } from "node:path";
import { test } from "node:test";
import { fileURLToPath } from "node:url";
import { buildKeyboard, buildStl, makeKit } from "../app/src/building/build-keyboard.js";
import { readGlb } from "../app/src/building/merge-setting.js";
import { accentShown, applyKitConfig, describe, kitConfigOf } from "../app/src/reading/describe.js";
import { createReaderNet, isKeyboardReading, modelWeights, pillowBilinear, readPhoto } from "../app/src/reading/reader-net.js";

const PART = join(dirname(fileURLToPath(import.meta.url)), "..");
const json = (path) => JSON.parse(readFileSync(path, "utf8"));
const PREVIEW = process.env.READER_MODEL;               // e.g. reader-preview: a model exported with --out, its checks inside it
const MODEL = join(PART, "app", "models", PREVIEW ?? "reader");
const graph = json(join(MODEL, "model.json"));
const bin = readFileSync(join(MODEL, "model.bin"));
const net = createReaderNet(graph, modelWeights(graph, bin.buffer.slice(bin.byteOffset, bin.byteOffset + bin.length)));
const reference = json(PREVIEW ? join(MODEL, "reference.json") : join(PART, "tests", "fixtures", "reader-reference.json"));
const gold = json(PREVIEW ? join(MODEL, "gold.json") : join(PART, "tests", "fixtures", "reader-gold.json"));
const floats = (b64) => new Float32Array(Uint8Array.from(Buffer.from(b64, "base64")).buffer);

test("the network gives PyTorch's answer", () => {
  assert.equal(graph.run, reference.run);
  const [c, h, w] = reference.shape;
  const out = net.forward(floats(reference.input), h, w);
  assert.equal(c, 3);
  for (const [head, b64] of Object.entries(reference.names)) {
    const want = floats(b64), got = out.names[head];
    assert.equal(got.length, want.length, `${head}: ${got.length} names, PyTorch ${want.length}`);
    const best = (a) => a.reduce((b, v, i) => (v > a[b] ? i : b), 0);
    assert.equal(best(got), best(want), `${head}: picks another name`);
    const worst = Math.max(...want.map((v, i) => Math.abs(v - got[i])));
    assert.ok(worst < 0.1, `${head}: logits off by ${worst}`);
  }
  const colours = floats(reference.colours), corners = floats(reference.corners);
  out.colours.flat().forEach((v, i) => assert.ok(Math.abs(v - colours[i]) < 0.005, `colour ${i}: ${v} vs ${colours[i]}`));
  out.corners.flat().forEach((v, i) => assert.ok(Math.abs(v - corners[i]) < 0.01, `corner ${i}: ${v} vs ${corners[i]}`));
});

test("the photo is shrunk exactly as Pillow shrinks it", () => {
  const { from: [W, H], to: [w, h], sha256 } = reference.resize;
  const data = new Uint8ClampedArray(W * H * 4);
  for (let y = 0; y < H; y++) {
    for (let x = 0; x < W; x++) {
      for (let c = 0; c < 3; c++) data[(y * W + x) * 4 + c] = (x * 7 + y * 13 + c * 50 + ((x * y) % 31)) % 256;
      data[(y * W + x) * 4 + 3] = 255;
    }
  }
  const small = pillowBilinear({ width: W, height: H, data }, w, h);
  assert.equal(createHash("sha256").update(small).digest("hex"), sha256);
});

test("an accent is drawn only when the photo shows one", () => {
  const caps = { alphaCap: "#4c4e57", modifierCap: "#7a7a86", alphaLegend: "#e1dfde", case: "#403f40" };
  assert.equal(accentShown({ ...caps, accentCap: "#da6b3e" }), "#da6b3e");          // a Keychron's orange Esc
  assert.equal(accentShown({ ...caps, accentCap: "#bd834b" }), null);               // a cream IBM in warm light
  assert.equal(accentShown({ ...caps, accentCap: "#a17a7b" }), null);               // a muddy guess on a plain board
  assert.equal(accentShown({ ...caps, accentCap: "#5f6170" }), null);               // grey, near the caps
  const picked = { ref: "qmk:65_ansi", language: "en-US", split: "unibody", profile: "oem", build: "mx-plate-pcb", exposure: "framed" };
  const kb = describe(picked, { ...caps, accentCap: "#da6b3e" }, graph, graph.run);
  assert.deepEqual(kb.keys, [{ at: [0.5, 0.5], colour: { cap: "#da6b3e" } }]);
  assert.equal(kb.keysMode, "patch");
  assert.equal(describe({ ...picked, ref: "catalog:apple-magic-keyboard-iso" }, { ...caps, accentCap: "#da6b3e" }, graph, graph.run).keys, undefined);
});

test("a reading becomes the description recorded with it", () => {
  for (const r of gold.readings) assert.deepEqual(describe(r.picked, r.colours, graph, gold.run), r.description, r.photo);
});

test("what the reader reads from gold photos builds", async () => {
  const L = join(PART, "description", "layouts");
  const kit = await makeKit({ profiles: json(join(PART, "description", "keycap-profiles.json")), mechanisms: json(join(PART, "description", "mechanisms.json")),
    layouts: json(join(L, "layouts.json")), legends: json(join(L, "legends.json")), products: json(join(L, "products.json")) });
  for (const r of gold.readings) {
    const [gltf] = readGlb(await buildKeyboard(r.description, kit));
    const keys = gltf.nodes.filter((n) => n.name?.startsWith("key-")).length;
    assert.ok(keys > 40, `${r.photo}: ${keys} keys`);
    // the builder draws three kinds of internals (building/internals.js TRAVEL); a build it has none for (topre,
    // buckling-spring, which readers since r7 can name) is drawn as plate-mounted MX switches for now
    const drawn = ["mx-plate-pcb", "rubber-dome-membrane", "scissor-membrane"].includes(r.picked.build) ? r.picked.build : "mx-plate-pcb";
    assert.equal(gltf.scenes[0].extras.assembly.internals, drawn, r.photo);
  }
});

test("non-keyboard readings with collapsed quad or empty mask are rejected", () => {
  assert.equal(isKeyboardReading({ maskShare: 0.25, quadArea: 0.26 }), true);
  assert.equal(isKeyboardReading({ maskShare: 0.082, quadArea: 0.0716 }), true);   // smallest gold keyboard
  assert.equal(isKeyboardReading({ maskShare: 0.10, quadArea: 0.015 }), false);    // glossy mug (collapsed quad)
  assert.equal(isKeyboardReading({ maskShare: 0.005, quadArea: 0.108 }), false);   // stoneware mug (no mask)
  assert.equal(isKeyboardReading(null), false);
});

test("compact browser GLB shares switch meshes, keeps all nodes and animation, and cuts size", async () => {
  const L = join(PART, "description", "layouts");
  const kit = await makeKit({ profiles: json(join(PART, "description", "keycap-profiles.json")), mechanisms: json(join(PART, "description", "mechanisms.json")),
    layouts: json(join(L, "layouts.json")), legends: json(join(L, "legends.json")), products: json(join(L, "products.json")) });
  const desc = describe({ ref: "qmk:fullsize_iso", language: "sv-SE", profile: "oem", build: "mx-plate-pcb", split: "unibody", exposure: "inset" },
    { case: "#2a2c30", alphaCap: "#3a3d42", modifierCap: "#2e3136", alphaLegend: "#f0f0f0", accentCap: "#e05a2b" }, graph, graph.run);
  const full = await buildKeyboard(desc, kit);
  const slim = await buildKeyboard(desc, kit, { compact: true });
  assert.ok(slim.byteLength < full.byteLength * 0.6, `compact GLB (${slim.byteLength}) should be >40% smaller than full (${full.byteLength})`);
  const [gFull] = readGlb(full), [gSlim] = readGlb(slim);
  assert.deepEqual(gSlim.nodes.map((n) => n.name), gFull.nodes.map((n) => n.name));
  assert.deepEqual(gSlim.scenes, gFull.scenes);
  assert.equal(gSlim.animations[0].channels.length, gFull.animations[0].channels.length);
  assert.ok(gSlim.meshes.length < gFull.meshes.length - 80, "identical switches should share one mesh");
});

test("a scissor board read as chiclet gets flat caps, a floating one a thin case; the kit takes them away with the profile", () => {
  const vocab = JSON.parse(readFileSync(join(PART, "training", "reader", "vocab.json"), "utf8"));
  const picked = { ref: "catalog:apple-magic-keyboard-iso", language: "sv-SE", profile: "chiclet", build: "scissor-membrane", split: "unibody", exposure: "floating" };
  const colours = { case: "#e0dede", alphaCap: "#eeeced", alphaLegend: "#2f3031", modifierCap: "#f1eff0", accentCap: "#655e6f" };
  const mac = describe(picked, colours, vocab, "test");
  assert.equal(mac.keycaps.profileGeometry.rows.uniform.heightMm, 2.2);
  assert.deepEqual(mac.case.heightMm, { front: 5, back: 11 });
  assert.ok(mac.case.keySinkMm < 2.2, "the caps stand above the case");
  assert.equal(mac.case.bezelMm, undefined);                  // pass 2 straightens the photo by the rim
  const laptop = describe({ ...picked, exposure: "framed" }, colours, vocab, "test");
  assert.deepEqual([laptop.case.heightMm, laptop.case.keySinkMm], [undefined, 1]);
  for (const other of [{ profile: "oem" }, { build: "mx-plate-pcb" }]) {
    const d = describe({ ...picked, ...other }, colours, vocab, "test");
    assert.deepEqual([d.keycaps.profileGeometry, d.case.heightMm, d.case.keySinkMm], [undefined, undefined, undefined]);
  }
  const edited = applyKitConfig(mac, { ...kitConfigOf(mac), profile: "oem" }, vocab.refForm);
  assert.deepEqual([edited.keycaps.profileGeometry, edited.case.heightMm, edited.case.keySinkMm], [undefined, undefined, undefined]);
});

test("3D kit config edits layout, profile, mechanism, finish, colours and builds standalone GLB", async () => {
  const L = join(PART, "description", "layouts");
  const kit = await makeKit({ profiles: json(join(PART, "description", "keycap-profiles.json")), mechanisms: json(join(PART, "description", "mechanisms.json")),
    layouts: json(join(L, "layouts.json")), legends: json(join(L, "legends.json")), products: json(join(L, "products.json")) });
  const base = describe({ ref: "qmk:75_iso", language: "sv-SE", profile: "cherry", build: "mx-plate-pcb", split: "unibody", exposure: "framed" },
    { case: "#2a2d32", alphaCap: "#f0ede6", alphaLegend: "#1c1c1c", modifierCap: "#c5c8ce", accentCap: "#e05a2b" }, graph, graph.run);
  const cfg = kitConfigOf(base);
  assert.equal(cfg.ref, "qmk:75_iso");
  assert.equal(cfg.language, "sv-SE");
  assert.equal(cfg.accentOn, true);
  assert.equal(cfg.accentCap, "#e05a2b");

  const edited = applyKitConfig(base, {
    ...cfg,
    ref: "qmk:65_ansi",
    language: "en-US",
    profile: "sa",
    mechanism: "scissor",
    exposure: "floating",
    finish: "anodised",
    caseColour: "#101820",
    accentOn: false,
  }, graph.refForm);
  assert.equal(edited.layout.ref, "qmk:65_ansi");
  assert.equal(edited.layout.standard, "ansi");
  assert.equal(edited.keycaps.profile, "sa");
  assert.equal(edited.internals.resolution.build, "scissor-membrane");
  assert.equal(edited.case.finish, "anodised");
  assert.equal(edited.keys, undefined);

  const standalone = await buildKeyboard(edited, kit, { desk: false, compact: true, metal: true });
  assert.ok(standalone.byteLength > 10000, "standalone edited GLB builds cleanly");
  const [gltf] = readGlb(standalone);
  assert.equal(gltf.scenes[0].extras.assembly.internals, "scissor-membrane");
  assert.ok(gltf.scenes[0].extras.assembly.beats.some((b) => b.part === "anatomy"), "anatomy beat present for exploded view");

  const stl = await buildStl(edited, kit);
  const triCount = new DataView(stl.buffer, stl.byteOffset, stl.byteLength).getUint32(80, true);
  assert.ok(triCount > 1000, `binary STL should have >1000 triangles (got ${triCount})`);
  assert.equal(stl.byteLength, 84 + triCount * 50, "binary STL exact byte length");
});

test("all 29 SweClockers popular & split 3D kit templates build valid GLB and binary STL", async () => {
  const L = join(PART, "description", "layouts");
  const kit = await makeKit({ profiles: json(join(PART, "description", "keycap-profiles.json")), mechanisms: json(join(PART, "description", "mechanisms.json")),
    layouts: json(join(L, "layouts.json")), legends: json(join(L, "legends.json")), products: json(join(L, "products.json")) });
  const refs = [
    "catalog:keychron-q1-max-iso", "catalog:keychron-q1-max", "catalog:keychron-k2-max-iso",
    "catalog:keychron-q6-max-iso", "catalog:keychron-q5-max-iso", "catalog:glorious-gmmk-pro-iso",
    "catalog:glorious-gmmk-pro", "catalog:glorious-gmmk-3-pro-75-iso", "catalog:asus-rog-azoth-iso",
    "catalog:wooting-80he-iso", "catalog:wooting-two-he-iso", "catalog:logitech-g915-iso",
    "catalog:logitech-mx-keys-s-iso", "catalog:lofree-flow84", "catalog:nuphy-air75-v2",
    "catalog:monsgeek-m1", "catalog:meletrix-zoom75", "catalog:wobkey-crush80",
    "catalog:apple-magic-keyboard-iso", "catalog:ibm-model-m-101", "qmk:60_hhkb",
    "qmk:alice", "catalog:corne", "catalog:lily58", "catalog:sofle",
    "kle:preset/ErgoDox", "catalog:zsa-moonlander", "catalog:zsa-voyager", "catalog:kinesis-advantage-360",
  ];
  const base = describe({ ref: "qmk:75_iso", language: "sv-SE", profile: "cherry", build: "mx-plate-pcb", split: "unibody", exposure: "framed" },
    { case: "#2a2d32", alphaCap: "#f0ede6", alphaLegend: "#1c1c1c", modifierCap: "#c5c8ce", accentCap: "#e05a2b" }, graph, graph.run);
  for (const ref of refs) {
    const desc = applyKitConfig(base, { ...kitConfigOf(base), ref, finish: "copper", switchStem: "#7a4b2a" }, graph.refForm);
    const glb = await buildKeyboard(desc, kit, { desk: false, compact: true, metal: true });
    assert.ok(glb.byteLength > 10000, `${ref} GLB builds`);
    const stl = await buildStl(desc, kit);
    const n = new DataView(stl.buffer, stl.byteOffset, stl.byteLength).getUint32(80, true);
    assert.ok(n > 500 && stl.byteLength === 84 + n * 50, `${ref} binary STL valid (${n} tris)`);
  }
});

// A stand-in network: these shares for the layouts, everything else plain.
const standIn = (shares) => {
  const names = Object.keys(shares);
  return { input: 8, vocab: { ref: names }, colourNames: ["case"], forward: async () => ({ names: { ref: names.map((n) => Math.log(shares[n])) }, colours: [[0, 0, 0]],
    corners: [[0.1, 0.1], [0.9, 0.1], [0.9, 0.9], [0.1, 0.9]], mask: null }) };
};
const blank = { width: 16, height: 8, data: new Uint8ClampedArray(16 * 8 * 4).fill(255) };

test("a board without a name of its own is the staggered layout it looks like, and a grid board stays a grid", async () => {
  const laptop = await readPhoto(standIn({ "qmk:ortho_5x15": 0.6, "qmk:numpad_6x4": 0.3, "qmk:75_iso": 0.1 }), blank);
  assert.equal(laptop.picked.ref, "qmk:75_iso");
  assert.equal(laptop.guessed, true);
  for (const shares of [{ "qmk:ortho_5x15": 0.58, "qmk:planck_mit": 0.34, "qmk:numpad_6x4": 0.075, "qmk:64_ansi": 0.005 }, { "qmk:ortho_5x15": 0.95, "qmk:75_iso": 0.05 }]) {
    const grid = await readPhoto(standIn(shares), blank);
    assert.equal(grid.picked.ref, "qmk:ortho_5x15");
    assert.equal(grid.guessed, undefined);
  }
});
