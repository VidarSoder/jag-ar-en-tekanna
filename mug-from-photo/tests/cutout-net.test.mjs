import { test } from "node:test";
import assert from "node:assert/strict";
import { existsSync, readFileSync } from "node:fs";
import { createCutoutNet, cutOut } from "../app/src/reading/cutout-net.js";

const model = new URL("../app/models/cutout/", import.meta.url);
const reference = new URL("./fixtures/cutout-reference.json", import.meta.url);
const ready = existsSync(new URL("model.json", model)) && existsSync(reference);

function load() {
  const graph = JSON.parse(readFileSync(new URL("model.json", model), "utf8"));
  const bin = readFileSync(new URL("model.bin", model));
  return createCutoutNet(graph, new Float32Array(bin.buffer, bin.byteOffset, bin.length / 4));
}

const floats = (b64) => { const b = Buffer.from(b64, "base64"); return new Float32Array(b.buffer, b.byteOffset, b.length / 4); };

test("the JavaScript cut-out model gives PyTorch's answer", { skip: !ready && "no exported model yet" }, () => {
  const ref = JSON.parse(readFileSync(reference, "utf8"));
  const [, h, w] = ref.shape;
  const ours = load().run(floats(ref.input), h, w);
  const theirs = floats(ref.logits);
  let worst = 0;
  for (let i = 0; i < theirs.length; i++) worst = Math.max(worst, Math.abs(ours[i] - theirs[i]));
  assert.ok(worst < 1e-3, `largest difference in the logits: ${worst}`);
});

test("cutOut returns a mask the size of the photo", { skip: !ready && "no exported model yet" }, () => {
  const W = 120, H = 90, data = new Uint8ClampedArray(W * H * 4).fill(200);
  const mask = cutOut(load(), { width: W, height: H, data });
  assert.equal(mask.length, W * H);
});
