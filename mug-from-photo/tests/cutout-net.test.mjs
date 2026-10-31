import { test } from "node:test";
import assert from "node:assert/strict";
import { existsSync, readFileSync } from "node:fs";
import { createCutoutNet, cutOut, gelu, modelWeightsOf } from "../app/src/reading/cutout-net.js";

const model = new URL("../app/models/cutout/", import.meta.url);
const reference = new URL("./fixtures/cutout-reference.json", import.meta.url);
const ready = existsSync(new URL("model.json", model)) && existsSync(reference);

function load() {
  const graph = JSON.parse(readFileSync(new URL("model.json", model), "utf8"));
  const bin = readFileSync(new URL("model.bin", model));
  return createCutoutNet(graph, modelWeightsOf(graph, bin));
}

const floats = (b64) => { const b = Buffer.from(b64, "base64"); return new Float32Array(b.buffer, b.byteOffset, b.length / 4); };

test("the JavaScript cut-out model gives PyTorch's answer", { skip: !ready && "no exported model yet" }, () => {
  const ref = JSON.parse(readFileSync(reference, "utf8"));
  const [, h, w] = ref.shape;
  const ours = load().run(floats(ref.input), h, w);
  const theirs = floats(ref.logits);
  let worst = 0, flipped = 0;
  for (let i = 0; i < theirs.length; i++) {
    worst = Math.max(worst, Math.abs(ours[i] - theirs[i]));
    if (ours[i] > 0 !== theirs[i] > 0) flipped++;
  }
  // Half-precision weights (graph.dtype float16) round to about 1e-3 each. Through MobileNetV3's
  // few layers the logits then agree to about 0.05; through RepViT's deeper stack the rounding adds
  // up to about 0.1 (Koppsax-26: 0.11), far from any pixel's side: none may change side.
  const graph = JSON.parse(readFileSync(new URL("model.json", model), "utf8"));
  assert.ok(worst < (graph.dtype === "float16" ? 0.15 : 1e-3), `largest difference in the logits: ${worst}`);
  assert.equal(flipped, 0, "pixels on the other side of the cut than in PyTorch");
});

test("cutOut returns a mask the size of the photo", { skip: !ready && "no exported model yet" }, () => {
  const W = 120, H = 90, data = new Uint8ClampedArray(W * H * 4).fill(200);
  const mask = cutOut(load(), { width: W, height: H, data });
  assert.equal(mask.length, W * H);
});

test("GELU is PyTorch's exact one (RepViT's activation)", () => {
  // torch.nn.functional.gelu in float64 at these points
  const xs = [-4, -1.5, -1, -0.3, 0, 0.3, 1, 1.5, 4];
  const ys = [-0.000126685, -0.100210802, -0.158655254, -0.114626573, 0, 0.185373427, 0.841344746, 1.399789198, 3.999873315];
  xs.forEach((x, i) => assert.ok(Math.abs(gelu(x) - ys[i]) < 1e-6, `gelu(${x}) = ${gelu(x)}, PyTorch ${ys[i]}`));
});
