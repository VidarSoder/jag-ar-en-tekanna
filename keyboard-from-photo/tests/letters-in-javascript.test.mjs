// Pass 2's letters in the browser (app/src/reading/letters.js) do what Python's do: the aligner's heat map and the
// key reader's main legend give PyTorch's answer on fixed inputs (tests/fixtures/pass-two-reference.json, written by
// training/keys/export-js.py); and on the gold photos traced there (pass-two-gold.json, from r7-t15's readings) the
// description expands to the same keys and builds the same case, the layout fits the aligner's marks where Python's
// fit put it, the same letter keys are picked and their reads name the same language. Whether the page's marks and
// reads on the photos themselves match Python's is checked in a browser (Node decodes no JPEG; docs/handoff.md).
// The fit's GPU pass (place-gpu.js) is stood in for by the same separable blur in float32 here (Node has no WebGPU):
// the fit it leads to is Python's.
//
//   node --test keyboard-from-photo/tests/

import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { dirname, join } from "node:path";
import { test } from "node:test";
import { fileURLToPath } from "node:url";
import { buildAll, makeKit } from "../app/src/building/build-keyboard.js";
import { expand } from "../app/src/building/from-description.js";
import { alignerNet, apply, boardFrame, capBox, cutKey, fit, halved, inverse, keyEntries, keysNet, languageFromLetters, letterKeys, snap } from "../app/src/reading/letters.js";
import { modelWeights } from "../app/src/reading/reader-net.js";

const PART = join(dirname(fileURLToPath(import.meta.url)), "..");
const json = (path) => JSON.parse(readFileSync(path, "utf8"));
const MODELS = join(PART, "app", "models", "pass-two");
const load = (name) => {
  const graph = json(join(MODELS, `${name}.json`)), bin = readFileSync(join(MODELS, `${name}.bin`));
  return [graph, modelWeights(graph, bin.buffer.slice(bin.byteOffset, bin.byteOffset + bin.length))];
};
const reference = json(join(PART, "tests", "fixtures", "pass-two-reference.json"));
const gold = json(join(PART, "tests", "fixtures", "pass-two-gold.json"));
const floats = (b64) => new Float32Array(Uint8Array.from(Buffer.from(b64, "base64")).buffer);

test("the aligner gives PyTorch's heat map", () => {
  const [graph, weights] = load("aligner");
  assert.equal(graph.run, reference.aligner.run);
  const [, h, w] = reference.aligner.shape;
  const heat = alignerNet(graph, weights).forward(floats(reference.aligner.input), h, w), want = floats(reference.aligner.heat);
  assert.deepEqual([heat.h, heat.w], reference.aligner.heatShape);
  const worst = Math.max(...want.map((v, i) => Math.abs(v - heat.data[i])));
  assert.ok(worst < 0.05, `heat logits off by ${worst}`);
});

test("the key reader gives PyTorch's main legend", () => {
  const [graph, weights] = load("keys");
  assert.equal(graph.run, reference.keys.run);
  const got = keysNet(graph, weights).forward(floats(reference.keys.input)), want = floats(reference.keys.main);
  assert.equal(got.length, want.length);
  const best = (a) => a.reduce((b, v, i) => (v > a[b] ? i : b), 0);
  assert.equal(best(got), best(want));
  const worst = Math.max(...want.map((v, i) => Math.abs(v - got[i])));
  assert.ok(worst < 0.1, `logits off by ${worst}`);
});

test("a key cut from the half-size copy made round it alone is the one cut from the whole copy", () => {
  let seed = 7;
  const W = 1501, H = 1003, data = Uint8ClampedArray.from({ length: W * H * 4 }, () => ((seed = (seed * 1103515245 + 12345) % 2 ** 31) >> 16) & 255);
  const picture = { width: W, height: H, data, step: 4 };
  const back = [[2.6, 0.1, 40], [-0.05, 2.4, 25], [0.0001, 0, 1]];         // board px -> photo px, a little turned
  const lazy = halved(picture), whole = halved(picture).whole();
  for (const box of [[100, 80, 180, 150], [300, 200, 420, 300], [10, 330, 90, 400]]) {
    assert.deepEqual(cutKey(picture, back, box, () => lazy), cutKey(picture, back, box, () => whole));
  }
  assert.ok(lazy.data.some((v, i) => v !== whole.data[i]), "the lazy copy was made whole");
});

// place-gpu.js's shaders in float32: each scale's mark-key pairs counted on its wrapped grid, blurred along the
// rows, then the columns (wrapping), and each block of 256 cells' highest value.
const gpuInFloat32 = {
  calls: 0,
  async maxima([ny, nx], kernel, marks, scales) {
    this.calls++;
    const k = Float32Array.from(kernel), r = (k.length - 1) / 2, n = nx * ny;
    return scales.map((keys) => {
      const a = new Float32Array(n), b = new Float32Array(n);
      for (const [mx, my] of marks) for (const [kx, ky] of keys) a[(((my - ky) % ny + ny) % ny) * nx + (((mx - kx) % nx + nx) % nx)]++;
      for (let i = 0; i < n; i++) {
        const x = i % nx;
        let s = 0;
        for (let d = 0; d <= 2 * r; d++) s = Math.fround(s + Math.fround(a[i - x + ((x + nx + d - r) % nx)] * k[d]));
        b[i] = s;
      }
      const blocks = new Float32Array(n / 256);
      for (let i = 0; i < n; i++) {
        const y = Math.floor(i / nx), x = i % nx;
        let s = 0;
        for (let d = 0; d <= 2 * r; d++) s = Math.fround(s + Math.fround(b[((y + ny + d - r) % ny) * nx + x] * k[d]));
        if (s > blocks[i >> 8]) blocks[i >> 8] = s;
      }
      return blocks;
    });
  },
};

test("on the traced gold photos: the same keys, case, fit, letter keys and language", async () => {
  const L = join(PART, "description", "layouts");
  const kit = await makeKit({ profiles: json(join(PART, "description", "keycap-profiles.json")), mechanisms: json(join(PART, "description", "mechanisms.json")),
    layouts: json(join(L, "layouts.json")), legends: json(join(L, "legends.json")), products: json(join(L, "products.json")) });
  for (const p of gold.photos) {
    const [full] = expand(p.description, kit.library);
    const keys = keyEntries(full.keys);
    assert.deepEqual(keys.map((k) => [k.index, k.u, k.layoutMain, k.state]), p.keys.map((k) => [k.index, k.u, k.layoutMain, k.state]), p.photo);
    keys.forEach((k, i) => k.centreU.forEach((v, a) => assert.ok(Math.abs(v - p.keys[i].centreU[a]) < 1e-3, p.photo)));
    const { built } = await buildAll(p.description, kit, { desk: false });
    assert.deepEqual([built.parts.case.widthMm, built.parts.case.depthMm].map((v) => +v.toFixed(3)), p.case, p.photo);

    const cornersPx = p.corners.map(([x, y]) => [x * p.size[0], y * p.size[1]]);
    const frame = boardFrame(cornersPx, p.case), placed = keys.filter((k) => k.state !== "empty");
    const [g, share] = await fit(p.marks, placed.map((k) => k.centreU), frame.pxPerMm);
    assert.ok(g && p.fit, p.photo);
    const [onGpu, gpuShare] = await fit(p.marks, placed.map((k) => k.centreU), frame.pxPerMm, { gpu: gpuInFloat32 });
    assert.deepEqual([onGpu, gpuShare], [g, share], `${p.photo}: the fit through the GPU's pass`);
    const off = Math.max(...apply(g, placed.map((k) => k.centreU)).map((q, i) => Math.hypot(q[0] - apply(p.fit, [placed[i].centreU])[0][0], q[1] - apply(p.fit, [placed[i].centreU])[0][1])));
    assert.ok(off < 1, `${p.photo}: the fit is ${off.toFixed(2)} px from Python's`);
    assert.ok(Math.abs(share - p.share) < 1e-9, p.photo);

    const letters = letterKeys(keys), offsets = snap(g, placed.map((k) => k.centreU), p.marks, frame.pxPerMm), back = inverse(frame.hu);
    assert.deepEqual(letters.map((k) => k.index), p.letters.map((k) => k.index), p.photo);
    letters.forEach((k, n) => {
      const [x0, y0, x1, y1] = capBox(g, k.u, offsets[placed.indexOf(k)]);
      const quad = apply(back, [[x0, y0], [x1, y0], [x1, y1], [x0, y1]]);
      quad.forEach((q, c) => assert.ok(Math.hypot(q[0] - p.letters[n].fitQuad[c][0], q[1] - p.letters[n].fitQuad[c][1]) < 1, `${p.photo}: key ${k.layoutMain}`));
    });
    const read = letters.map((k, n) => ({ ...k, read: { main: p.letters[n].main } }));
    assert.equal(languageFromLetters(read), p.lettersSay, p.photo);
  }
  assert.equal(gpuInFloat32.calls, 2 * gold.photos.length);
});
