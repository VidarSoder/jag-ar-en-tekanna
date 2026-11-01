// The learned reading model in JavaScript (app/src/reading/reading-net.js) against PyTorch: the
// reference input and outputs written by training/export-reading.py. The weights ship at half
// precision, so the outputs agree to about 1e-2 (relative, for the logits of r6's bins, cup check
// and kinds, which reach 20), far below what the fit needs (the tilt to a fraction of a degree).
import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { createReadingNet, readingWeights } from "../app/src/reading/reading-net.js";

const here = (p) => new URL(p, import.meta.url);
const graph = JSON.parse(readFileSync(here("../app/models/reading/model.json"), "utf8"));
const bin = readFileSync(here("../app/models/reading/model.bin"));
const ref = JSON.parse(readFileSync(here("fixtures/reading-reference.json"), "utf8"));
const floats = (b64) => { const b = Buffer.from(b64, "base64"); return new Float32Array(b.buffer, b.byteOffset, b.length / 4); };

test("the JavaScript reading model gives PyTorch's outputs", () => {
  const weights = readingWeights(graph, bin.buffer.slice(bin.byteOffset, bin.byteOffset + bin.length));
  const net = createReadingNet({ ...graph, input: ref.shape[1] }, weights);
  const out = net.run(floats(ref.input)), want = floats(ref.outputs);
  assert.equal(out.length, want.length);
  // The kinds' logits (from r6) only teach the network in training; the page never reads them.
  for (const [name, [from, to]] of Object.entries(graph.outputs)) {
    let worst = 0;
    for (let i = from; i < to; i++) worst = Math.max(worst, Math.abs(out[i] - want[i]) / Math.max(1, Math.abs(want[i])));
    assert.ok(worst < (name === "kind" ? 0.1 : 0.02), `${name}: largest difference ${worst}`);
  }
  const tilt = graph.outputs.tilt[0];
  assert.ok(Math.abs(out[tilt] - want[tilt]) < 0.005, "tilt within 0.3°");
});
