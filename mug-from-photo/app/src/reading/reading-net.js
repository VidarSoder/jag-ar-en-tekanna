// The learned reading model (training/train-reading.py, exported by export-reading.py): the
// photo and its cut-out in, the camera's tilt and the mug's shape out, in one pass. The app
// uses its tilt as the fit's starting point (photo-reader.js, hint), so the fit only polishes
// around it, and a photo it sees from above is turned away. This file has what both ways of
// running it share: the weights (stored at half precision), the input as in training (the
// photo padded to a square with its mean colour, the mask with nothing, both scaled to the
// model's size), and the outputs back in photo coordinates; and the network in plain
// JavaScript, for the tests and the gold harness (the page runs it on the GPU, reading-gpu.js).

import { layers, modelWeights } from "./cutout-net.js";

// model.bin as float32, from float16 if the graph says so.
export const readingWeights = (graph, buffer) => modelWeights(graph, buffer);

// The model's input for an image (RGBA, any size) and its cut-out (0/1 per pixel): 4×S×S
// in 0..1, made as eval-reading.py makes it with PIL: the photo pasted into a square at
// whole-pixel offsets, padded with its mean colour, scaled with PIL's bilinear filter (a
// triangle as wide as the scale when shrinking); the mask padded with 0, scaled nearest.
export function readingInput(S, { width: W, height: H, data }, mask) {
  const side = Math.max(W, H), ox = Math.floor((side - W) / 2), oy = Math.floor((side - H) / 2);
  const mean = [0, 0, 0];
  for (let i = 0; i < W * H; i++) for (let c = 0; c < 3; c++) mean[c] += data[i * 4 + c];
  for (let c = 0; c < 3; c++) mean[c] = Math.trunc(mean[c] / (W * H));
  const scale = side / S, support = Math.max(scale, 1);
  // For each output position along an axis: the source indices and normalised weights.
  const taps = Array.from({ length: S }, (_, i) => {
    const centre = (i + 0.5) * scale, lo = Math.max(0, Math.floor(centre - support)), hi = Math.min(side - 1, Math.ceil(centre + support));
    const idx = [], wts = [];
    for (let j = lo; j <= hi; j++) { const w = Math.max(0, 1 - Math.abs(j + 0.5 - centre) / support); if (w > 0) { idx.push(j); wts.push(w); } }
    const total = wts.reduce((a, b) => a + b, 0);
    return { idx, wts: wts.map((w) => w / total) };
  });
  const at = (x, y, c) => (x < ox || y < oy || x >= ox + W || y >= oy + H ? mean[c] : data[((y - oy) * W + (x - ox)) * 4 + c]);
  const rows = new Float32Array(3 * side * S); // horizontal pass: side rows × S columns
  for (let y = 0; y < side; y++) for (let x = 0; x < S; x++) {
    const { idx, wts } = taps[x];
    for (let c = 0; c < 3; c++) { let v = 0; for (let k = 0; k < idx.length; k++) v += wts[k] * at(idx[k], y, c); rows[(c * side + y) * S + x] = v; }
  }
  const out = new Float32Array(4 * S * S);
  for (let y = 0; y < S; y++) {
    const { idx, wts } = taps[y];
    for (let x = 0; x < S; x++) {
      for (let c = 0; c < 3; c++) { let v = 0; for (let k = 0; k < idx.length; k++) v += wts[k] * rows[(c * side + idx[k]) * S + x]; out[c * S * S + y * S + x] = Math.round(v) / 255; }
      const mx = Math.floor((x + 0.5) * scale) - ox, my = Math.floor((y + 0.5) * scale) - oy;
      out[3 * S * S + y * S + x] = mx >= 0 && my >= 0 && mx < W && my < H && mask[my * W + mx] ? 1 : 0;
    }
  }
  return out;
}

// The outputs read as the fit's hint: the tilt (radians), and the base and rim centres in
// the image's own pixels. From reading-r6 also how sure it is that the photo is taken from above
// (`above`: the share of its tilt bins, 5 degrees each, from FROM_ABOVE_BIN up) and that it shows
// a cup at all (`cup`, 0 to 1). The bins' spread also sets the fit's window around the tilt:
// twice their standard deviation, never under the usual 8 degrees nor over 20 (reading-r7 put a
// handmade mug at 16° with its bins split between 0–5° and higher, and ±8° missed its real tilt).
export const FROM_ABOVE_BIN = 13; // 65 degrees, photo-reader.js FROM_ABOVE
const BIN_DEG = 5, MIN_WINDOW = 8, MAX_WINDOW = 20;
export function readingResult(graph, out, { width: W, height: H }) {
  const at = (name, i = 0) => out[graph.outputs[name][0] + i];
  const side = Math.max(W, H), ox = Math.floor((side - W) / 2), oy = Math.floor((side - H) / 2);
  const point = (i) => [at("points", i) * side - ox, at("points", i + 1) * side - oy];
  const result = { tilt: at("tilt"), base: point(0), rim: point(2) };
  if (graph.outputs.bins) {
    const [from, to] = graph.outputs.bins, top = Math.max(...out.slice(from, to));
    const e = Array.from(out.slice(from, to), (v) => Math.exp(v - top)), total = e.reduce((a, b) => a + b, 0);
    result.above = e.slice(FROM_ABOVE_BIN).reduce((a, b) => a + b, 0) / total;
    const mean = e.reduce((s, w, i) => s + w * (i + 0.5) * BIN_DEG, 0) / total;
    const sd = Math.sqrt(e.reduce((s, w, i) => s + w * ((i + 0.5) * BIN_DEG - mean) ** 2, 0) / total);
    result.window = Math.min(Math.max(2 * sd, MIN_WINDOW), MAX_WINDOW);
  }
  if (graph.outputs.cup) result.cup = 1 / (1 + Math.exp(-at("cup")));
  return result;
}

// The network in plain JavaScript (slow: ~MobileNetV3-Small at full size), for tests and the harness.
export function createReadingNet(graph, weights) {
  const W = (ref) => weights.subarray(ref[0], ref[0] + ref[1]);
  const S = graph.input;
  return {
    input: S,
    run(x) {
      let t = { c: 4, h: S, w: S, data: new Float32Array(x.length) };
      for (let c = 0; c < 4; c++) for (let i = 0; i < S * S; i++) t.data[c * S * S + i] = (x[c * S * S + i] - graph.mean[c]) / graph.std[c];
      for (const block of graph.features) {
        let y = t;
        for (const l of block.layers) y = l.op === "conv" ? layers.conv(y, l, W(l.w), W(l.b)) : layers.squeezeExcite(y, l, W);
        if (block.residual) for (let i = 0; i < y.data.length; i++) y.data[i] += t.data[i];
        t = y;
      }
      let v = new Float32Array(t.c);
      for (let c = 0; c < t.c; c++) { let s = 0; for (let i = c * t.h * t.w, e = i + t.h * t.w; i < e; i++) s += t.data[i]; v[c] = s / (t.h * t.w); }
      for (const l of graph.head) {
        const w = W(l.w), b = W(l.b), out = new Float32Array(l.cout);
        for (let o = 0; o < l.cout; o++) { let s = b[o]; for (let i = 0; i < l.cin; i++) s += w[o * l.cin + i] * v[i]; out[o] = l.act === "hardswish" ? (s <= -3 ? 0 : s >= 3 ? s : (s * (s + 3)) / 6) : s; }
        v = out;
      }
      return v;
    },
  };
}
