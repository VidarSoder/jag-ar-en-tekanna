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
import { buildKeyboard, makeKit } from "../app/src/building/build-keyboard.js";
import { readGlb } from "../app/src/building/merge-setting.js";
import { accentShown, describe } from "../app/src/reading/describe.js";
import { createReaderNet, modelWeights, pillowBilinear } from "../app/src/reading/reader-net.js";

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
