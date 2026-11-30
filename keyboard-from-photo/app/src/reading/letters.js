// The legends' language from the letters on the keys: pass 2 of the Python chain (eval/end-to-end/chain.py lay and
// second_pass, training/keys/aligner.py, keycrops.py, training/synth/straighten.py), cut down to what names the
// language. The board is straightened through the reader's corners; the aligner (training/runs/a1) marks every cap
// top's centre on it; the layout's keys are fitted to the marks and each snapped to its own; the keys right of P,
// L and 0 (where Å Ä Ö Ø Æ Ü and ß are on ISO layouts) are cut from the photo and the key reader (training/runs/k7)
// reads their main legends; language_from_letters names the language from them. On the gold photos and the new
// photos this fixed r7-t15's language on 7 boards and broke 1 (docs/handoff.md, 2026-11-28).
//
// The networks are training/keys/export-js.py's (app/models/pass-two/), run by the reader's own engine
// (reader-net.js; the aligner on WebGPU where it runs, reader-gpu.js). Python's numbers are followed step by step
// (the same rounding, the same order of ties) so the page names what Python names: tests/letters-in-javascript.
// test.mjs on fixed inputs, and in a browser on gold photos (tests/fixtures/pass-two-gold.json).
//
//   const nets = await createLetterNets(alignerGraph, alignerWeights, keysGraph, keysWeights);
//   const { language, letters } = await readLetters(nets, image, { corners, keys, caseMm });

import { pyRound, roundHalfEven } from "../building/python-numbers.js";
import { concat, conv, resize, squeezeExcite } from "./reader-net.js";
import { createPlaceGpu } from "./place-gpu.js";
import { createGpuNet } from "./reader-gpu.js";

export const PITCH_MM = 19.05, GAP_U = 0.35, STRIDE = 4, LONG_SIDE = 1024, CANVAS = [1024, 768];
const CROP = 96, CROP_MARGIN = 1.25, LETTER_SURE = 0.5;
const NEAR_TOP = 1e-3;     // scales whose GPU sum is this close to the highest are summed again exactly (place)
const STRAIGHT_MARGIN = [0.1, 0.35, 0.1, 0.1];                 // room round the case top, as shares of its depth
export const LETTER_KEYS = [["P", 2], ["L", 3], ["0", 1]];     // the keys right of these, in their rows

// --- the networks -----------------------------------------------------------------------------

function stages(weights) {
  const W = (ref) => weights.subarray(ref[0], ref[0] + ref[1]);
  const layer = (t, l) => (l.op === "conv" ? conv(t, l, W(l.w), W(l.b)) : squeezeExcite(t, l, W));
  const stage = (t, blocks) => {
    for (const b of blocks) {
      let y = t;
      for (const l of b.layers) y = layer(y, l);
      if (b.residual) for (let i = 0; i < y.data.length; i++) y.data[i] += t.data[i];
      t = y;
    }
    return t;
  };
  return { W, layer, stage };
}
const blocksOf = (s) => (Array.isArray(s) ? s : s.blocks);

function normalised(graph, rgb, h, w) {
  const n = h * w, data = new Float32Array(3 * n);
  for (let c = 0; c < 3; c++) for (let i = 0; i < n; i++) data[c * n + i] = (rgb[c * n + i] - graph.mean[c]) / graph.std[c];
  return { c: 3, h, w, data };
}

// The aligner: 3×H×W in 0..1 (the straightened board) -> its heat map's logits at a stride of 4.
export function alignerNet(graph, weights) {
  const { W, layer, stage } = stages(weights);
  const e = graph.encoder;
  return {
    run: graph.run,
    forward(rgb, h, w) {
      const f4 = stage(normalised(graph, rgb, h, w), blocksOf(e.s4)), f8 = stage(f4, e.s8), f16 = stage(f8, e.s16);
      let y = conv(f16, graph.lateral16, W(graph.lateral16.w), W(graph.lateral16.b));
      y = conv(concat(resize(y, f8.h, f8.w), f8), graph.add8, W(graph.add8.w), W(graph.add8.b));
      y = conv(concat(resize(y, f4.h, f4.w), f4), graph.add4, W(graph.add4.w), W(graph.add4.b));
      return layer(layer(y, graph.head[0]), graph.head[1]);
    },
  };
}

// The same on the GPU (reader-gpu.js), for the one canvas size it sees; null where WebGPU is missing.
async function alignerGpu(graph, weights) {
  const [cw, ch] = graph.canvas;
  return createGpuNet(graph, weights, (net) => {
    const input = net.tensor(3, ch, cw), e = graph.encoder;
    const f4 = net.stage(input, blocksOf(e.s4)), f8 = net.stage(f4, e.s8), f16 = net.stage(f8, e.s16);
    let y = net.conv(f16, graph.lateral16);
    y = net.conv(net.resizeConcat(y, f8, f8.h, f8.w), graph.add8);
    y = net.conv(net.resizeConcat(y, f4, f4.h, f4.w), graph.add4);
    const heat = net.conv(net.conv(y, graph.head[0]), graph.head[1]);
    return { input, outputs: [heat], last: heat };
  });
}

const linear = (layer, weights, x) => {
  const w = weights.subarray(layer.w[0], layer.w[0] + layer.w[1]);
  const b = weights.subarray(layer.b[0], layer.b[0] + layer.b[1]);
  const out = new Float32Array(layer.cout);
  for (let o = 0; o < layer.cout; o++) {
    let s = b[o];
    for (let i = 0; i < layer.cin; i++) s += w[o * layer.cin + i] * x[i];
    out[o] = s;
  }
  return out;
};
const sigmoid = (v) => 1 / (1 + Math.exp(-v));
const hexOf = (r, g, b) => "#" + [r, g, b].map((v) => Math.round(Math.min(Math.max(v, 0), 1) * 255).toString(16).padStart(2, "0")).join("");
const softmaxTop = (logits, names) => {
  let best = 0;
  for (let i = 1; i < logits.length; i++) if (logits[i] > logits[best]) best = i;
  let sum = 0;
  for (const v of logits) sum += Math.exp(v - logits[best]);
  return [names[best], pyRound(1 / sum, 3), best, sum];
};

// The key reader: 3×96×96 in 0..1 (a key's crop) -> main legend logits, cap/legend RGB colours, state,
// marks (sticker, stain, dirt, scratch, shine, discoloration), worn, and kind (key, encoder, button).
export function keysNet(graph, weights) {
  const { stage } = stages(weights);
  const e = graph.encoder;
  return {
    run: graph.run, legend: graph.legend,
    stateNames: graph.stateNames ?? ["complete", "cap-missing", "switch-missing", "empty"],
    marksNames: graph.marksNames ?? ["scratch", "stain", "discoloration", "dirt", "sticker", "shine"],
    kindNames: graph.kindNames ?? ["key", "encoder", "button"],
    // The body's channel means (what the GPU gives back too).
    features(rgb) {
      let t = stage(normalised(graph, rgb, graph.crop, graph.crop), blocksOf(e.s4));
      for (const s of ["s8", "s16", "s32"]) t = stage(t, e[s]);
      const n = t.h * t.w, pooled = new Float32Array(t.c);
      for (let c = 0; c < t.c; c++) { let s = 0; for (let i = c * n; i < (c + 1) * n; i++) s += t.data[i]; pooled[c] = s / n; }
      return pooled;
    },
    head(pooled) { return linear(graph.main, weights, pooled); },
    heads(pooled) {
      const main = linear(graph.main, weights, pooled);
      let cap = null, legendColour = null;
      if (graph.colours?.length === 2) {
        const h = linear(graph.colours[0], weights, pooled);
        for (let i = 0; i < h.length; i++) if (h[i] < 0) h[i] = 0;
        const c = linear(graph.colours[1], weights, h);
        cap = hexOf(sigmoid(c[0]), sigmoid(c[1]), sigmoid(c[2]));
        legendColour = hexOf(sigmoid(c[3]), sigmoid(c[4]), sigmoid(c[5]));
      }
      const state = graph.state ? linear(graph.state, weights, pooled) : null;
      const marks = graph.marks ? Float32Array.from(linear(graph.marks, weights, pooled), sigmoid) : null;
      const worn = graph.worn ? linear(graph.worn, weights, pooled) : null;
      const kind = graph.kindHead ? linear(graph.kindHead, weights, pooled) : null;
      return { main, cap, legendColour, state, marks, worn, kind };
    },
    forward(rgb) { return this.head(this.features(rgb)); },
  };
}

// The key reader's body on the GPU (the main legend's one linear layer stays on the CPU).
async function keysGpu(graph, weights) {
  return createGpuNet(graph, weights, (net) => {
    const e = graph.encoder, input = net.tensor(3, graph.crop, graph.crop);
    let t = net.stage(input, blocksOf(e.s4));
    for (const s of ["s8", "s16", "s32"]) t = net.stage(t, blocksOf(e[s]));
    return { input, outputs: [net.pool(t)], last: t };
  });
}

// A GPU that fails under a photo fails its pass 2 (the networks are made again for the next one): the JavaScript twins
// take minutes for a board, while the page waits seconds and the next photo waits behind them. They are for the tests.
export async function createLetterNets(alignerGraph, alignerWeights, keysGraph, keysWeights, { gpu = true } = {}) {
  const aligner = alignerNet(alignerGraph, alignerWeights), keys = keysNet(keysGraph, keysWeights);
  const [onGpu, keysOnGpu, placeOnGpu] = gpu ? await Promise.all([alignerGpu(alignerGraph, alignerWeights), keysGpu(keysGraph, keysWeights), createPlaceGpu()]) : [];
  const [cw, ch] = alignerGraph.canvas;
  // One run of each on nothing, so the GPU has made its pipelines before the first photo (the worker loads these
  // while the page builds the first reading).
  await Promise.all([onGpu?.run(new Float32Array(3 * ch * cw)), keysOnGpu?.run(new Float32Array(3 * keysGraph.crop * keysGraph.crop)),
    placeOnGpu?.maxima([64, 64], [1], [[0, 0]], [[[0, 0]]])]).catch((err) => console.warn("WebGPU's first run failed", err));
  return {
    keys, backend: onGpu && keysOnGpu ? "webgpu" : "javascript", place: placeOnGpu ?? null,
    get lost() { return Boolean(onGpu?.lost || keysOnGpu?.lost || placeOnGpu?.lost); },
    // A key's crop (3×96×96 in 0..1) -> its main legend's logits.
    async read(rgb) { return (await this.readAll(rgb)).main; },
    async readAll(rgb) {
      if (keysOnGpu) return keys.heads((await keysOnGpu.run(rgb))[0]);
      return keys.heads(keys.features(rgb));
    },
    async heat(rgb) {
      if (onGpu) return { c: 1, h: Math.ceil(ch / STRIDE), w: Math.ceil(cw / STRIDE), data: (await onGpu.run(rgb))[0] };
      return aligner.forward(rgb, ch, cw);
    },
  };
}

// --- small linear algebra (numpy's, as chain.py uses it) --------------------------------------

const mul = (a, b) => a.map((row) => b[0].map((_, j) => row.reduce((s, v, k) => s + v * b[k][j], 0)));
export function apply(h, points) {
  return points.map(([x, y]) => {
    const z = h[2][0] * x + h[2][1] * y + h[2][2];
    return [(h[0][0] * x + h[0][1] * y + h[0][2]) / z, (h[1][0] * x + h[1][1] * y + h[1][2]) / z];
  });
}
export function inverse(m) {
  const [[a, b, c], [d, e, f], [g, h, i]] = m;
  const A = e * i - f * h, B = -(d * i - f * g), C = d * h - e * g, det = a * A + b * B + c * C;
  return [[A / det, -(b * i - c * h) / det, (b * f - c * e) / det],
    [B / det, (a * i - c * g) / det, -(a * f - c * d) / det],
    [C / det, -(a * h - b * g) / det, (a * e - b * d) / det]];
}

// The right singular vector of the smallest singular value (numpy's svd(...)[2][-1], up to its sign), by one-sided
// Jacobi on the columns.
function smallestRightVector(rows) {
  const n = rows[0].length, m = rows.length;
  const A = rows.map((r) => Float64Array.from(r)), V = Array.from({ length: n }, (_, i) => Float64Array.from({ length: n }, (_, j) => +(i === j)));
  for (let sweep = 0; sweep < 60; sweep++) {
    let rotated = false;
    for (let p = 0; p < n - 1; p++) {
      for (let q = p + 1; q < n; q++) {
        let alpha = 0, beta = 0, gamma = 0;
        for (let i = 0; i < m; i++) { alpha += A[i][p] * A[i][p]; beta += A[i][q] * A[i][q]; gamma += A[i][p] * A[i][q]; }
        if (Math.abs(gamma) <= 1e-15 * Math.sqrt(alpha * beta) || gamma === 0) continue;
        rotated = true;
        const zeta = (beta - alpha) / (2 * gamma), t = Math.sign(zeta || 1) / (Math.abs(zeta) + Math.sqrt(1 + zeta * zeta));
        const c = 1 / Math.sqrt(1 + t * t), s = c * t;
        for (let i = 0; i < m; i++) { const ap = A[i][p], aq = A[i][q]; A[i][p] = c * ap - s * aq; A[i][q] = s * ap + c * aq; }
        for (let i = 0; i < n; i++) { const vp = V[i][p], vq = V[i][q]; V[i][p] = c * vp - s * vq; V[i][q] = s * vp + c * vq; }
      }
    }
    if (!rotated) break;
  }
  let best = 0, least = Infinity;
  for (let j = 0; j < n; j++) {
    let s = 0;
    for (let i = 0; i < m; i++) s += A[i][j] * A[i][j];
    if (s < least) { least = s; best = j; }
  }
  return V.map((row) => row[best]);
}

// straighten.homography and aligner._homography: dst ~ H src, by the direct linear transform.
export function homography(src, dst) {
  const rows = [];
  src.forEach(([x, y], i) => {
    const [u, v] = dst[i];
    rows.push([x, y, 1, 0, 0, 0, -u * x, -u * y, -u], [0, 0, 0, x, y, 1, -v * x, -v * y, -v]);
  });
  const h = smallestRightVector(rows);
  return [h.slice(0, 3), h.slice(3, 6), h.slice(6, 9)].map((r) => r.map((v) => v / h[8]));
}

function nearest(a, b) {
  const j = new Int32Array(a.length), d = new Float64Array(a.length);
  a.forEach(([x, y], i) => {
    let best = 0, low = Infinity;
    b.forEach(([u, v], k) => { const e = Math.hypot(x - u, y - v); if (e < low) { low = e; best = k; } });
    j[i] = best;
    d[i] = low;
  });
  return [j, d];
}

// --- the straightened board (straighten.target, chain.board_frame, board_view) -----------------

export function target([w, d], longSide) {
  const [left, back, right, front] = STRAIGHT_MARGIN.map((m) => m * d);
  const s = longSide / Math.max(w + left + right, d + back + front);
  const rect = [[left * s, back * s], [(left + w) * s, back * s], [(left + w) * s, (back + d) * s], [left * s, (back + d) * s]];
  return [[Math.max(1, roundHalfEven((w + left + right) * s)), Math.max(1, roundHalfEven((d + back + front) * s))], rect];
}

export function boardFrame(cornersPx, sizeMm) {
  let [size, rect] = target(sizeMm, LONG_SIDE);
  const shrink = Math.min(1, CANVAS[1] / size[1]);
  if (shrink < 1) [size, rect] = target(sizeMm, LONG_SIDE * shrink);
  return { size, rect, pxPerMm: (rect[1][0] - rect[0][0]) / sizeMm[0], hu: homography(cornersPx, rect) };
}

// Pillow's Image.transform(PERSPECTIVE, BILINEAR) of an RGB picture ({ width, height, data } with `step` bytes a
// pixel): out (w × h, 3 bytes a pixel) at m (out px -> picture px, m[2][2] 1), grey where it falls outside.
export function perspective(picture, w, h, m, fill = 128) {
  const { width: W, height: H, data, step } = picture;
  const out = new Uint8ClampedArray(w * h * 3).fill(fill);
  const [a, b, c] = m[0], [d, e, f] = m[1], [g, hh] = m[2];
  for (let y = 0; y < h; y++) {
    for (let x = 0; x < w; x++) {
      const X = x + 0.5, Y = y + 0.5, z = g * X + hh * Y + 1;
      let xin = (a * X + b * Y + c) / z, yin = (d * X + e * Y + f) / z;
      if (!(xin >= 0 && xin < W && yin >= 0 && yin < H)) continue;
      xin -= 0.5; yin -= 0.5;
      const xi = Math.floor(xin), yi = Math.floor(yin), dx = xin - xi, dy = yin - yi;
      const x0 = Math.min(Math.max(xi, 0), W - 1) * step, x1 = Math.min(Math.max(xi + 1, 0), W - 1) * step;
      const r0 = Math.min(Math.max(yi, 0), H - 1) * W * step, below = yi + 1 >= 0 && yi + 1 < H, r1 = (yi + 1) * W * step;
      for (let ch = 0; ch < 3; ch++) {
        const v1 = data[r0 + x0 + ch] + (data[r0 + x1 + ch] - data[r0 + x0 + ch]) * dx;
        const v2 = below ? data[r1 + x0 + ch] + (data[r1 + x1 + ch] - data[r1 + x0 + ch]) * dx : v1;
        out[(y * w + x) * 3 + ch] = Math.trunc(v1 + (v2 - v1) * dy);
      }
    }
  }
  return out;
}

// Pillow's Image.reduce(2): each 2 × 2 box's mean, rounded (the last row or column of an odd size alone). Made a block
// at a time where a crop needs it (ensure), not for the whole photo: a phone's photo has 12 million pixels.
export function halved({ width: W, height: H, data, step }) {
  const w = Math.ceil(W / 2), h = Math.ceil(H / 2), out = new Uint8ClampedArray(w * h * 3);
  const B = 32, across = Math.ceil(w / B), done = new Uint8Array(across * Math.ceil(h / B));
  const block = (bx, by) => {
    for (let y = by * B; y < Math.min(h, (by + 1) * B); y++) {
      for (let x = bx * B; x < Math.min(w, (bx + 1) * B); x++) {
        for (let ch = 0; ch < 3; ch++) {
          let s = 0, n = 0;
          for (let yy = 2 * y; yy < Math.min(2 * y + 2, H); yy++) for (let xx = 2 * x; xx < Math.min(2 * x + 2, W); xx++) { s += data[(yy * W + xx) * step + ch]; n++; }
          out[(y * w + x) * 3 + ch] = Math.floor((s + n / 2) / n);
        }
      }
    }
  };
  return {
    width: w, height: h, data: out, step: 3,
    // The half-size pixels from (x0, y0) to (x1, y1), each made once.
    ensure(x0, y0, x1, y1) {
      const lo = (v, n) => Math.min(Math.max(Math.floor(v / B), 0), n - 1), rows = Math.ceil(h / B);
      for (let by = lo(y0, rows); by <= lo(y1, rows); by++) {
        for (let bx = lo(x0, across); bx <= lo(x1, across); bx++) if (!done[by * across + bx]++) block(bx, by);
      }
      return this;
    },
    whole() { return this.ensure(0, 0, w, h); },
  };
}

const planes = (rgb, w, h) => {
  const n = w * h, out = new Float32Array(3 * n);
  for (let i = 0; i < n; i++) for (let c = 0; c < 3; c++) out[c * n + i] = rgb[i * 3 + c] / 255;
  return out;
};

// The board straightened onto the aligner's canvas (1024 × 768, grey past the straightened board), as 3×H×W floats.
export function boardCanvas(picture, frame, returnFlat = false) {
  const [w, h] = frame.size, back = inverse(frame.hu), m = back.map((r) => r.map((v) => v / back[2][2]));
  const flat = perspective(picture, w, h, m);
  const [cw, ch] = CANVAS, rgb = new Uint8ClampedArray(cw * ch * 3).fill(128);
  for (let y = 0; y < Math.min(h, ch); y++) rgb.set(flat.subarray(y * w * 3, y * w * 3 + Math.min(w, cw) * 3), y * cw * 3);
  const tensor = planes(rgb, cw, ch);
  return returnFlat ? { tensor, flat, w, h } : tensor;
}

// aligner.peaks on sigmoid(heat): the cells that are their 5 × 5 neighbourhood's highest and above 0.3, in row order.
export function peaks(heat, threshold = 0.3) {
  const { h, w, data } = heat, p = Float32Array.from(data, (v) => 1 / (1 + Math.exp(-v))), out = [];
  for (let y = 0; y < h; y++) {
    for (let x = 0; x < w; x++) {
      const v = p[y * w + x];
      if (!(v > threshold)) continue;
      let top = true;
      for (let yy = Math.max(0, y - 2); yy <= Math.min(h - 1, y + 2) && top; yy++) {
        for (let xx = Math.max(0, x - 2); xx <= Math.min(w - 1, x + 2); xx++) if (p[yy * w + xx] > v) { top = false; break; }
      }
      if (top) out.push([x * STRIDE + STRIDE / 2, y * STRIDE + STRIDE / 2]);
    }
  }
  return out;
}

// --- the layout fitted to the marks (aligner.py _place, fit, snap, cap_boxes) -------------------

const arange = (start, stop, step) => Array.from({ length: Math.ceil((stop - start) / step) }, (_, i) => start + i * step);

// The cells of points (px) on a grid of `cell` px, once each, inside the grid.
function cells(points, [ny, nx], cell) {
  const seen = new Set(), out = [];
  for (const [x, y] of points) {
    const i = roundHalfEven(x / cell), j = roundHalfEven(y / cell);
    if (i < 0 || i >= nx || j < 0 || j >= ny || seen.has(j * nx + i)) continue;
    seen.add(j * nx + i);
    out.push([i, j]);
  }
  return out;
}

// The 0.35T correlation of _place, summed directly: each layout cell's distance to each mark cell, as a Gaussian of the
// same sigma round it (the 0.35T's blur), on the same wrapped grid; the first highest cell, as numpy's argmax finds it.
// With gpu (place-gpu.js), the GPU finds each scale's highest value and only the scales near the top are summed here.
async function place(marks, u, pitch, gpu = null, cell = STRIDE) {
  const span = [0, 1].map((a) => Math.max(...u.map((p) => p[a])) * pitch * 1.2);
  const size = (v) => 2 ** Math.ceil(Math.log2(Math.max(64, v / cell + 8)));
  const shape = [size(Math.max(Math.max(...marks.map((m) => m[1])), span[1]) * 2), size(Math.max(Math.max(...marks.map((m) => m[0])), span[0]) * 2)];
  const [ny, nx] = shape, sigma = 0.15 * pitch / cell, reach = Math.ceil(5 * sigma);
  const kernel = Array.from({ length: 2 * reach + 1 }, (_, i) => Math.exp(-((i - reach) ** 2) / (2 * sigma * sigma)));
  const mc = cells(marks, shape, cell), corr = new Float64Array(ny * nx), count = new Int32Array(ny * nx), at = [];
  // Each mark-key offset at a scale once, with how many pairs have it (a grid of keys on a grid of marks repeats most).
  const keyCells = ([sx, sy]) => cells(u.map(([x, y]) => [x * pitch * sx, y * pitch * sy]), shape, cell);
  const offsets = (scale) => {
    const uc = keyCells(scale);
    at.length = 0;
    for (const [mi, mj] of mc) {
      for (const [ui, uj] of uc) {
        const k = ((((mj - uj) % ny) + ny) % ny) * nx + ((((mi - ui) % nx) + nx) % nx);
        if (!count[k]++) at.push(k);
      }
    }
    const keys = Uint32Array.from(at), n = Float32Array.from(at, (k) => count[k]);
    for (const k of at) count[k] = 0;
    return [keys, n];
  };
  const best = (scales) => {
    let top = -1, found = null;
    for (const [sx, sy] of scales) {
      const [keys, counts] = offsets([sx, sy]);
      corr.fill(0);
      for (let o = 0; o < keys.length; o++) {
        const k = keys[o], n = counts[o], ti = k % nx, tj = (k - ti) / nx, inside = ti - reach >= 0 && ti + reach < nx;
        for (let dy = -reach; dy <= reach; dy++) {
          const row = ((((tj + dy) % ny) + ny) % ny) * nx, ky = n * kernel[dy + reach];
          if (inside) for (let dx = -reach, i = row + ti - reach; dx <= reach; dx++, i++) corr[i] += ky * kernel[dx + reach];
          else for (let dx = -reach; dx <= reach; dx++) corr[row + ((((ti + dx) % nx) + nx) % nx)] += ky * kernel[dx + reach];
        }
      }
      let j = 0;                                           // the first highest cell, as numpy's argmax
      for (let k = 1; k < corr.length; k++) if (corr[k] > corr[j]) j = k;
      const value = corr[j];
      if (value > top) {
        let ty = Math.floor(j / nx), tx = j % nx;
        ty = ty < ny / 2 ? ty : ty - ny;
        tx = tx < nx / 2 ? tx : tx - nx;
        top = value;
        found = [sx, sy, tx * cell, ty * cell];
      }
    }
    return found;
  };
  // The float64 sums at the given cells alone (sorted), bit for bit best's: the same products added in the same order.
  const sumsAt = ([keys, counts], at) => {
    const sums = new Float64Array(at.length), rows = new Map();
    at.forEach((c, slot) => { const r = Math.floor(c / nx); if (!rows.has(r)) rows.set(r, []); rows.get(r).push(slot); });
    for (let o = 0; o < keys.length; o++) {
      const k = keys[o], n = counts[o], ti = k % nx, tj = (k - ti) / nx;
      for (const [r, slots] of rows) {
        let dy = (((r - tj) % ny) + ny) % ny;
        if (dy > ny / 2) dy -= ny;
        if (dy < -reach || dy > reach) continue;
        const ky = n * kernel[dy + reach];
        for (const slot of slots) {
          let dx = (((at[slot] % nx - ti) % nx) + nx) % nx;
          if (dx > nx / 2) dx -= nx;
          if (dx >= -reach && dx <= reach) sums[slot] += ky * kernel[dx + reach];
        }
      }
    }
    return sums;
  };
  // With the GPU's highest value of each block of 256 cells (place-gpu.js): the scales whose value is near the top
  // are summed in float64 at the cells of their blocks near their own top, and the first highest is taken as best
  // takes it. A float32 sum is within far less than NEAR_TOP of the float64 one, so no cell left out could be first.
  const pick = async (scales) => {
    if (gpu && !gpu.lost) {
      try {
        const blocks = await gpu.maxima(shape, kernel, mc, scales.map(keyCells));
        const tops = blocks.map((b) => b.reduce((m, v) => (v > m ? v : m), 0)), high = Math.max(...tops);
        if (high > 0) {
          let top = -1, found = null;
          scales.forEach((scale, s) => {
            if (tops[s] < high * (1 - NEAR_TOP)) return;
            const at = [];
            blocks[s].forEach((v, b) => { if (v >= tops[s] * (1 - NEAR_TOP)) for (let c = b * 256; c < (b + 1) * 256; c++) at.push(c); });
            const sums = sumsAt(offsets(scale), at);
            let j = 0;
            for (let c = 1; c < at.length; c++) if (sums[c] > sums[j]) j = c;
            if (sums[j] > top) {
              let ty = Math.floor(at[j] / nx), tx = at[j] % nx;
              ty = ty < ny / 2 ? ty : ty - ny;
              tx = tx < nx / 2 ? tx : tx - nx;
              top = sums[j];
              found = [scale[0], scale[1], tx * cell, ty * cell];
            }
          });
          return found;
        }
      } catch (err) {
        console.warn("WebGPU failed for the fit, using JavaScript", err);
      }
    }
    return best(scales);
  };
  const coarse = arange(0.8, 1.251, 0.05), fine = arange(-0.025, 0.026, 0.0125);
  let [sx, sy] = await pick(coarse.flatMap((a) => coarse.map((b) => [a, b])));
  let tx, ty;
  [sx, sy, tx, ty] = await pick(fine.flatMap((a) => fine.map((b) => [sx + a, sy + b])));
  return [[pitch * sx, 0, tx], [0, pitch * sy, ty], [0, 0, 1]];
}

// start: a homography (layout units -> board px) to refine too, before the ones the search finds (search false: alone).
export async function fit(marks, centresU, pxPerMm, { tolerance = 0.3, gpu = null, start: seed = null, search = true } = {}) {
  const pitch = PITCH_MM * pxPerMm;
  if (marks.length < 4) return [null, 0];
  const low = [0, 1].map((a) => Math.min(...centresU.map((p) => p[a])));
  const u = centresU.map(([x, y]) => [x - low[0], y - low[1]]);
  const start = search ? await place(marks, u, pitch, gpu) : null;
  let best = [-1, null];
  const grown = [5, 9, 14, 99], starts = [];                 // refined from the middle outwards; a given one also all at once
  if (seed) for (const radii of [[99], grown]) starts.push([mul(seed, [[1, 0, low[0]], [0, 1, low[1]], [0, 0, 1]]), radii]);
  if (start) for (const dx of [-1, 0, 1]) for (const dy of [-1, 0, 1]) starts.push([mul(start, [[1, 0, dx], [0, 1, dy], [0, 0, 1]]), grown]);
  for (let [g, radii] of starts) {
    let [j, d] = nearest(apply(g, u), marks);
    const held = u.filter((_, i) => d[i] < 0.25 * pitch);
    if (held.length < 6) continue;
    const middle = [0, 1].map((a) => held.reduce((s, p) => s + p[a], 0) / held.length);
    for (const radius of radii) {
      for (const reach of [0.4, 0.3]) {
        [j, d] = nearest(apply(g, u), marks);
        const ok = u.map((p, i) => d[i] < reach * pitch && Math.hypot(p[0] - middle[0], p[1] - middle[1]) <= radius);
        if (ok.filter(Boolean).length >= 6) g = homography(u.filter((_, i) => ok[i]), u.map((_, i) => marks[j[i]]).filter((_, i) => ok[i]));
      }
    }
    const q = apply(g, u);
    const both = nearest(q, marks)[1].filter((v) => v < tolerance * pitch).length + nearest(marks, q)[1].filter((v) => v < tolerance * pitch).length;
    if (both > best[0]) best = [both, g];
  }
  const g = best[1];
  if (!g) return [null, 0];
  const [, d] = nearest(apply(g, u), marks);
  return [mul(g, [[1, 0, -low[0]], [0, 1, -low[1]], [0, 0, 1]]), d.filter((v) => v < tolerance * pitch).length / d.length];
}

const median = (v) => { const s = [...v].sort((a, b) => a - b), n = s.length; return n % 2 ? s[(n - 1) / 2] : (s[n / 2 - 1] + s[n / 2]) / 2; };

export function snap(g, centresU, marks, pxPerMm, reach = 0.35, near = 4) {
  const q = apply(g, centresU), [j, d] = nearest(q, marks);
  const ok = Array.from(d, (v) => v < reach * PITCH_MM * pxPerMm);
  const out = q.map((p, i) => (ok[i] ? [marks[j[i]][0] - p[0], marks[j[i]][1] - p[1]] : [0, 0]));
  const held = ok.flatMap((v, i) => (v ? [i] : []));
  if (held.length) {
    ok.forEach((v, i) => {
      if (v) return;
      const by = held.map((k) => [Math.hypot(centresU[k][0] - centresU[i][0], centresU[k][1] - centresU[i][1]), k])
        .sort((a, b) => a[0] - b[0]).slice(0, near).map(([, k]) => out[k]);
      out[i] = [median(by.map((o) => o[0])), median(by.map((o) => o[1]))];
    });
  }
  return out;
}

export function capBox(g, [x, y, w, h], offset = [0, 0]) {
  const q = apply(g, [[x + GAP_U / 2, y + GAP_U / 2], [x + w - GAP_U / 2, y + GAP_U / 2], [x + w - GAP_U / 2, y + h - GAP_U / 2], [x + GAP_U / 2, y + h - GAP_U / 2]])
    .map(([a, b]) => [a + offset[0], b + offset[1]]);
  return [Math.min(...q.map((p) => p[0])), Math.min(...q.map((p) => p[1])), Math.max(...q.map((p) => p[0])), Math.max(...q.map((p) => p[1]))];
}

// keycrops.cut for one key: its box (board px) and a quarter more, cut from the picture through back (board px ->
// picture px) at 96 × 96, from a half-size copy when the key is more than twice the crop there.
export function cutKey(picture, back, [x0, y0, x1, y1], half) {
  const cx = (x0 + x1) / 2, cy = (y0 + y1) / 2, bw = (x1 - x0) * CROP_MARGIN, bh = (y1 - y0) * CROP_MARGIN;
  let m = mul(back, [[bw / CROP, 0, cx - bw / 2], [0, bh / CROP, cy - bh / 2], [0, 0, 1]]);
  const [a, b] = apply(m, [[0, CROP / 2], [CROP, CROP / 2]]);
  let source = picture;
  if (Math.hypot(b[0] - a[0], b[1] - a[1]) > 2 * CROP) {
    m = mul([[0.5, 0, 0], [0, 0.5, 0], [0, 0, 1]], m);
    const q = apply(m, [[0, 0], [CROP, 0], [CROP, CROP], [0, CROP]]), xs = q.map((p) => p[0]), ys = q.map((p) => p[1]);
    source = half().ensure(Math.min(...xs) - 2, Math.min(...ys) - 2, Math.max(...xs) + 2, Math.max(...ys) + 2);
  }
  return planes(perspective(source, CROP, CROP, m.map((r) => r.map((v) => v / m[2][2]))), CROP, CROP);
}

// --- the letters ------------------------------------------------------------------------------

// A layout key's centre in u (chain.turned_centre): the middle of its rectangles' box, turned as the key is.
export function turnedCentre(k) {
  const x = k.x ?? 0, y = k.y ?? 0, w = k.w ?? 1, h = k.h ?? 1, xs = [x, x + w], ys = [y, y + h];
  if ("x2" in k) { xs.push(x + k.x2, x + k.x2 + (k.w2 ?? w)); ys.push(y + k.y2, y + k.y2 + (k.h2 ?? h)); }
  let cx = (Math.min(...xs) + Math.max(...xs)) / 2, cy = (Math.min(...ys) + Math.max(...ys)) / 2;
  const r = ((k.r ?? 0) * Math.PI) / 180;
  if (r) {
    const rx = k.rx ?? 0, ry = k.ry ?? 0;
    [cx, cy] = [rx + (cx - rx) * Math.cos(r) - (cy - ry) * Math.sin(r), ry + (cx - rx) * Math.sin(r) + (cy - ry) * Math.cos(r)];
  }
  return [cx, cy];
}

// An expanded description's keys as chain.key_entries has them (what pass 2 needs of them).
export const keyEntries = (keys) => keys.map((k, index) => ({ index, u: [k.x ?? 0, k.y ?? 0, k.w ?? 1, k.h ?? 1], centreU: turnedCentre(k),
  r: k.r ?? 0, layoutMain: k.legend?.main ?? "", role: k.role ?? "other", state: k.state ?? "complete" }));

// The keys right of P, L and 0 in their rows (LETTER_KEYS).
export function letterKeys(keys) {
  const out = [];
  for (const [name, n] of LETTER_KEYS) {
    const at = keys.find((k) => k.layoutMain.toUpperCase() === name && !k.r);
    if (!at) continue;
    const [x0, y0] = at.u;
    out.push(...keys.filter((k) => !k.r && k.state !== "empty" && Math.abs(k.u[1] - y0) < 0.25 && k.u[0] > x0)
      .sort((a, b) => a.u[0] - b.u[0]).slice(0, n));
  }
  return out;
}

// chain.language_from_letters: Ø left of Æ Norwegian, Æ left of Ø Danish; Å with Ä or Ö Swedish; Ü with Ä or Ö (no
// Å), or ß, German; each letter read at LETTER_SURE or more. Å beside Ü or ß is a misread cap: nothing.
export function languageFromLetters(keys) {
  const seen = new Map();
  for (const k of keys) {
    const [main, p] = k.read?.main ?? [null, 0];
    const up = main?.toUpperCase();
    if (main && p >= LETTER_SURE && ["Å", "Ä", "Ö", "Ø", "Æ", "Ü", "SS"].includes(up) && !seen.has(up)) seen.set(up, k.centreU[0]);
  }
  if (seen.has("Å") && (seen.has("Ü") || seen.has("SS"))) return null;
  if (seen.has("Ø") && seen.has("Æ")) return seen.get("Ø") < seen.get("Æ") ? "nb-NO" : "da-DK";
  if (!seen.has("Å") && ((seen.has("Ü") && (seen.has("Ä") || seen.has("Ö"))) || seen.has("SS"))) return "de-DE";
  if (seen.has("Å") && (seen.has("Ä") || seen.has("Ö"))) return "sv-SE";
  return null;
}

// Pass 2's letters on one photo. image: { width, height, data: RGBA bytes }; corners: the reader's (shares of the
// photo); keys: the expanded description's keys (from-description.js expand); caseMm: the built case's width and
// depth. Resolves to { language (or null), letters: per letter key its layout legend and reading, marks, share }.
export async function readLetters(nets, image, { corners, keys, caseMm }) {
  const times = {}, clock = (name, t) => { times[name] = Math.round(performance.now() - t); return performance.now(); };
  let t = performance.now();
  const picture = { width: image.width, height: image.height, data: image.data, step: 4 };
  const cornersPx = corners.map(([x, y]) => [x * image.width, y * image.height]);
  const frame = boardFrame(cornersPx, caseMm);
  const canvas = boardCanvas(picture, frame);
  t = clock("canvas", t);
  const marks = peaks(await nets.heat(canvas));
  t = clock("aligner", t);
  const entries = keyEntries(keys), placed = entries.filter((k) => k.state !== "empty");
  const [g, share] = await fit(marks, placed.map((k) => k.centreU), frame.pxPerMm, { gpu: nets.place });
  t = clock("fit", t);
  if (!g) return { language: null, letters: [], marks: marks.length, share: 0, times };
  const offsets = snap(g, placed.map((k) => k.centreU), marks, frame.pxPerMm);
  const back = inverse(frame.hu);
  let small = null;
  const half = () => (small ??= halved(picture));
  const letters = [];
  for (const k of letterKeys(entries)) {
    const box = capBox(g, k.u, offsets[placed.indexOf(k)]);
    const logits = await nets.read(cutKey(picture, back, box, half));
    let best = 0;
    for (let i = 1; i < logits.length; i++) if (logits[i] > logits[best]) best = i;
    let sum = 0;
    for (const v of logits) sum += Math.exp(v - logits[best]);
    letters.push({ ...k, box, read: { main: [nets.keys.legend[best], pyRound(1 / sum, 3)] } });
  }
  clock("keys", t);
  return { language: languageFromLetters(letters), letters, marks: marks.length, share, times };
}

// --- full pass 2 in the browser: accents, media row icons, half-height top row, missing caps ---

const HALF_ROW_KEYS = 6, HALF_ROW_REACH = 0.5, HALF_ROW_FOUND = 0.6, HALF_ROW_DEPTH = 5.5, HALF_ROW_SHIFT = 0.115;
export function topRow(g, placed, marks, pitch) {
  const ys = [...new Set(placed.map((k) => +k.u[1].toFixed(3)))].sort((a, b) => a - b);
  if (ys.length < 3 || !marks.length) return null;
  const y0 = ys[0];
  if (Math.max(...placed.map((k) => k.u[1] + k.u[3])) - y0 < HALF_ROW_DEPTH) return null;
  const flat = placed.filter((k) => !k.r);
  const top = flat.filter((k) => +k.u[1].toFixed(3) === y0);
  const below = flat.filter((k) => Math.abs(k.u[1] - (y0 + 1)) < 1e-3 && k.u[3] === 1);
  if (top.length < HALF_ROW_KEYS || below.length < HALF_ROW_KEYS || top.some((k) => k.u[3] !== 1)) return null;
  const offsets = (keys) => {
    const c = keys.map((k) => k.centreU), q = apply(g, c);
    const downA = apply(g, c.map(([x, y]) => [x, y + 0.5])), downB = apply(g, c.map(([x, y]) => [x, y - 0.5]));
    const [j, d] = nearest(q, marks);
    const dy = [];
    for (let i = 0; i < keys.length; i++) {
      if (d[i] >= HALF_ROW_REACH * pitch) continue;
      const dx = downA[i][0] - downB[i][0], dyy = downA[i][1] - downB[i][1], denom = dx * dx + dyy * dyy;
      if (denom > 1e-9) dy.push(((marks[j[i]][0] - q[i][0]) * dx + (marks[j[i]][1] - q[i][1]) * dyy) / denom);
    }
    return [dy, dy.length / keys.length];
  };
  const [dt, found] = offsets(top), [db] = offsets(below);
  if (!dt.length || !db.length) return null;
  const shift = +(median(dt) - median(db)).toFixed(3);
  return { y: y0, keys: top.length, found: +found.toFixed(3), shift, due: found >= HALF_ROW_FOUND && shift >= HALF_ROW_SHIFT };
}

// Port of eval/end-to-end/accent_colours.py: multi-key accent cap groups from per-key read RGB.
const AC_CHROMA = 0.15, AC_FAR = 0.15, AC_HUE = 0.06, AC_NEAR = 0.10, AC_MIN_KEYS = 8, AC_MAX_SHARE = 0.4;
const parseRgb01 = (h) => [1, 3, 5].map((i) => parseInt(h.slice(i, i + 2), 16) / 255);
export function accentColours(reads, alphaCap) {
  const idx = Object.keys(reads).map(Number);
  if (idx.length < AC_MIN_KEYS || !alphaCap || !/^#[0-9a-f]{6}$/i.test(alphaCap)) return {};
  const c = idx.map((i) => parseRgb01(reads[i]));
  const base = [0, 1, 2].map((ch) => median(c.map((v) => v[ch])));
  const chromaVec = (v) => { const s = Math.max(v[0] + v[1] + v[2], 1e-6); return [v[0] / s, v[1] / s, v[2] / s]; };
  const baseCh = chromaVec(base);
  const meanAbs = (a, b) => (Math.abs(a[0] - b[0]) + Math.abs(a[1] - b[1]) + Math.abs(a[2] - b[2])) / 3;
  const cand = [];
  for (let n = 0; n < idx.length; n++) {
    const ch = Math.max(...c[n]) - Math.min(...c[n]);
    if (ch >= AC_CHROMA && meanAbs(c[n], base) >= AC_FAR && meanAbs(chromaVec(c[n]), baseCh) >= AC_HUE) cand.push(n);
  }
  const left = new Set(cand), groups = [];
  while (left.size) {
    const seed = left.values().next().value;
    left.delete(seed);
    const group = new Set([seed]);
    for (let grew = true; grew;) {
      grew = false;
      for (const n of [...left]) {
        let near = false;
        for (const g of group) if (meanAbs(c[n], c[g]) < AC_NEAR) { near = true; break; }
        if (near) { group.add(n); left.delete(n); grew = true; }
      }
    }
    if (group.size >= 2) groups.push([...group].sort((a, b) => a - b));
  }
  if (groups.reduce((s, g) => s + g.length, 0) > AC_MAX_SHARE * idx.length) return {};
  const alpha = parseRgb01(alphaCap), shift = [alpha[0] - base[0], alpha[1] - base[1], alpha[2] - base[2]];
  const out = {};
  for (const g of groups) {
    const colour = hexOf(median(g.map((n) => c[n][0])) + shift[0], median(g.map((n) => c[n][1])) + shift[1], median(g.map((n) => c[n][2])) + shift[2]);
    for (const n of g) out[idx[n]] = colour;
  }
  return out;
}

// Which of the job's other layouts (build-keyboard.js planPassTwo) the photo's caps say the board is, with where it lies
// in the photo (placedInPhoto), or null. The reader has no name for Apple's full-size boards and reads them as the PC
// one, whose bottom row, function row and numpad lie elsewhere, so their caps fit Apple's layouts far better. Those that
// fit nearly (better than the layout the reader named) are tried on the board straightened as each: nearly every key
// must have a cap there, nearly every cap a key, and the numpad its own minus and plus, where a PC board has one tall
// plus (Logitech's MX Keys are Apple's all but there). The best of them. On the 417 gold, private and fresh photos
// (2026-11-30) only Macs' boards are.
const ALT_NEAR = 0.8, ALT_SHARE = 0.9, ALT_GAIN = 0.05, ALT_MARKS = 60;
function stands(marks, g, entries, pxPerMm, share, least) {
  if (!g || share < least) return 0;
  const reach = 0.3 * PITCH_MM * pxPerMm, pad = entries.filter((k) => k.role === "numpad" && /^[-+]$/.test(k.layoutMain));
  if (pad.length !== 2 || nearest(apply(g, pad.map((k) => k.centreU)), marks)[1].some((d) => d >= reach)) return 0;
  const keyed = Array.from(nearest(marks, apply(g, entries.map((k) => k.centreU)))[1]).filter((d) => d < reach).length / marks.length;
  return keyed < least ? 0 : share + keyed;
}
export async function macLayout(nets, picture, cornersPx, frame, marks, alternatives, placed, g, share) {
  if (marks.length < ALT_MARKS || !alternatives.length) return null;
  const letter = (entries) => entries.find((k) => k.layoutMain === "G")?.centreU;
  const over = (h, from, to) => (h && letter(from) && letter(to)      // h moved so that the letters of the one lie on the other's
    ? mul(h, [[1, 0, letter(from)[0] - letter(to)[0]], [0, 1, letter(from)[1] - letter(to)[1]], [0, 0, 1]]) : null);
  const tries = [];
  for (const alt of alternatives) {
    const entries = keyEntries(alt.keys), centres = entries.map((k) => k.centreU);
    const [h, found] = await fit(marks, centres, frame.pxPerMm, { gpu: nets.place, start: over(g, placed, entries) });
    tries.push({ alt, entries, centres, h, found });
  }
  const first = tries.reduce((a, b) => (b.found > a.found ? b : a));
  let best = null, high = 0;
  for (const t of tries) {
    if (t !== first) {                                       // where the best of them lies, this one may too
      const [h, found] = await fit(marks, t.centres, frame.pxPerMm, { start: over(first.h, first.entries, t.entries), search: false });
      if (found > t.found) Object.assign(t, { h, found });
    }
    if (t.found < share + ALT_GAIN || !stands(marks, t.h, t.entries, frame.pxPerMm, t.found, ALT_NEAR)) continue;
    const own = boardFrame(cornersPx, t.alt.caseMm), there = peaks(await nets.heat(boardCanvas(picture, own)));
    const [h, found] = await fit(there, t.centres, own.pxPerMm, { gpu: nets.place, start: mul(own.hu, mul(inverse(frame.hu), t.h)) });
    const value = stands(there, h, t.entries, own.pxPerMm, found, ALT_SHARE);
    if (value > high) {
      best = { ...t.alt, placedInPhoto: mul(inverse(own.hu), h) };
      high = value;
    }
  }
  return best;
}

// Port of eval/end-to-end/media_row.py: Apple / Keychron / Logitech media icons on F1-F12.
const MEDIA_ICONS = ["☼", "☀", "⧉", "▦", "◡", "◠", "⏪", "⏯", "⏩", "🔇", "🔈", "🔉", "🔊", "▭", "◷", "▷", "◁", "⏏"];
const MEDIA_STANDARD = { 1: "☼", 2: "☀", 3: "⧉", 4: "▦", 5: "◡", 6: "◠", 7: "⏪", 8: "⏯", 9: "⏩", 10: "🔇", 11: "🔉", 12: "🔊" };
const MEDIA_ICON_P = 0.1, MEDIA_MIN_KEYS = 2, MEDIA_PRIOR = 0.1;
export function mediaRowIcons(entries, styles) {
  const fkeys = new Map();
  for (const k of entries) {
    const m = /^F([1-9]|1[0-2])$/.exec(k.layoutMain);
    if (m) fkeys.set(k.index, Number(m[1]));
  }
  let shown = 0;
  for (const k of entries) {
    if (!fkeys.has(k.index) && !MEDIA_ICONS.includes(k.layoutMain)) continue;
    const st = styles[k.index];
    if (st && Math.max(0, ...MEDIA_ICONS.map((ic) => st[ic] ?? 0)) >= MEDIA_ICON_P) shown++;
  }
  if (shown < MEDIA_MIN_KEYS) return {};
  const out = {};
  for (const [i, n] of fkeys) {
    const st = styles[i] ?? {};
    let best = MEDIA_ICONS[0], high = -1;
    for (const ic of MEDIA_ICONS) {
      const score = (st[ic] ?? 0) + (MEDIA_STANDARD[n] === ic ? MEDIA_PRIOR : 0);
      if (score > high) { high = score; best = ic; }
    }
    out[i] = best;
  }
  return out;
}

// Per-key personal colours + base colourway refinement: uses k-soup3's per-key lighting-corrected
// cap RGBs to refine muted Pass-1 alpha/modifier colourways (e.g. Miami teal+pink, Red Samurai
// burgundy+black), detects single custom/accent caps, role-swapped clusters (e.g. teal F1-F4 &
// Spacebar on Miami, cream numpad digits on Carbon), AND custom per-key legend ink colours.
const ALPHA_ROLES = new Set(["alpha", "digit", "punctuation"]);
const PURE_MOD_ROLES = new Set(["modifier", "nav"]);
const chromaOf = (v) => Math.max(v[0], v[1], v[2]) - Math.min(v[0], v[1], v[2]);
const satOf = (v) => { const hi = Math.max(v[0], v[1], v[2]); return hi > 1e-4 ? (hi - Math.min(v[0], v[1], v[2])) / hi : 0; };
const lumOf = (v) => 0.2126 * v[0] + 0.7152 * v[1] + 0.0722 * v[2];
const chromaVec = (v) => { const s = Math.max(v[0] + v[1] + v[2], 1e-6); return [v[0] / s, v[1] / s, v[2] / s]; };
const meanAbs3 = (a, b) => (Math.abs(a[0] - b[0]) + Math.abs(a[1] - b[1]) + Math.abs(a[2] - b[2])) / 3;

const hueDeg = ([r, g, b]) => {
  const hi = Math.max(r, g, b), lo = Math.min(r, g, b), d = hi - lo;
  if (d < 1e-4) return -1;
  const s = hi === r ? ((g - b) / d) % 6 : hi === g ? (b - r) / d + 2 : (r - g) / d + 4;
  return (s * 60 + 360) % 360;
};
const hueDist = (a, b) => {
  const ha = hueDeg(a), hb = hueDeg(b);
  if (ha < 0 || hb < 0) return 180;
  const d = Math.abs(ha - hb);
  return Math.min(d, 360 - d);
};
// Preserve bright pastel Pass-1 colourways (e.g. mint green, lilac, baby blue) when Pass 1 already
// captured the hue and Pass 2's key-crop average would crush its brightness into a darker/oversaturated tint.
const keepPastel = (pass1, pass2) => chromaOf(pass1) >= 0.12 && lumOf(pass1) >= 0.58
  && lumOf(pass2) <= lumOf(pass1) + 0.02 && hueDist(pass1, pass2) < 50;
// When Pass 2 supplies a richer hue for a washed-out light/pastel Pass-1 colourway, lift Pass 2's
// slightly shadow-darkened key-crop average back toward Pass 1's true brightness (e.g. cherry-blossom
// pink, NASA coral-orange, baby-blue) without touching dark boards (lum < 0.48).
const liftToPass1Lum = (p2, p1) => {
  const l1 = lumOf(p1), l2 = lumOf(p2);
  if (l1 < 0.48 || l1 <= l2 + 0.08 || l2 < 0.05) return p2;
  const target = l2 + 0.60 * (l1 - l2);
  const gain = Math.min(1.55, target / l2);
  return [Math.min(1, p2[0] * gain), Math.min(1, p2[1] * gain), Math.min(1, p2[2] * gain)];
};

// The keys that go together by the board's making: F1 to F4, F5 to F8, F9 to F12 (a gap apart), the three right of them,
// the arrows, the block above those, the numpad's digits, the space bar.
function keyBlocks(entries) {
  const all = entries.filter((k) => k.u), blocks = [];
  const row = all.filter((k) => k.role === "function").sort((a, b) => a.u[1] - b.u[1] || a.u[0] - b.u[0]);
  for (let i = 0, run = []; i < row.length; i++) {
    run.push(row[i]);
    const next = row[i + 1];
    if (next && Math.abs(next.u[1] - row[i].u[1]) < 0.1 && next.u[0] - row[i].u[0] - row[i].u[2] < 0.2) continue;
    if (run.length >= 3 && run.length <= 6) blocks.push(run);
    run = [];
  }
  const arrow = (k) => /^[\u2190-\u2193]$/.test(k.layoutMain ?? "");
  const nav = all.filter((k) => k.role === "nav"), pad = all.filter((k) => k.role === "numpad" && /^[0-9.,]$/.test(k.layoutMain ?? ""));
  const low = nav.filter(arrow), high = nav.filter((k) => !arrow(k) && low.length && k.u[1] > Math.min(...all.map((o) => o.u[1])) + 0.6);
  const top = nav.filter((k) => !arrow(k) && !high.includes(k));
  for (const b of [low, high, top.length === 3 ? top : [], pad]) if (b.length >= 3) blocks.push(b);
  for (const k of all) if (k.role === "space" && k.u[2] >= 3) blocks.push([k]);
  return blocks;
}

// Letters of one tone and the rest of another: a key's tone is told by its face against the letters' round it (so a shadow
// or a lamp over one side of the board is no colour), and the keys that go together have one tone unless their own
// faces say otherwise (an F-row in two colours by turns). Caps of other colours than the two groups' are left.
function twoTones(caps, idx, c, entries, faces, alphaTarget, modTarget, alphaIdxs, [baseAlpha, modRef]) {
  if (meanAbs3(alphaTarget, modTarget) < 0.05) return;
  const alphaHex = hexOf(...alphaTarget), modHex = hexOf(...modTarget), at = new Map(idx.map((ki, n) => [ki, n])), by = new Map(entries.map((k) => [k.index, k]));
  const ownColour = (ki) => caps[ki] && caps[ki] !== alphaHex && caps[ki] !== modHex;
  const letters = alphaIdxs.map((n) => idx[n]).filter((ki) => faces[ki] && !caps[ki] && by.get(ki)?.u);
  const mods = idx.filter((ki) => faces[ki] && !caps[ki] && by.get(ki)?.u && by.get(ki).role === "modifier");
  if (letters.length < 12) return;
  const med3 = (ks) => [0, 1, 2].map((ch) => median(ks.map((ki) => faces[ki][ch])));
  const faceA = med3(letters);
  // Letters in the modifiers' tone beside letters three times as light or dark (an HHKB's black number row under white
  // letters): no light does that.
  if (mods.length >= 4) {
    const faceM = med3(mods), gap = meanAbs3(faceA, faceM);
    if (gap >= 0.35 && meanAbs3(alphaTarget, modTarget) >= 0.25 && median(mods.map((ki) => meanAbs3(faces[ki], faceM))) < 0.15 * gap && median(letters.map((ki) => meanAbs3(faces[ki], faceA))) < 0.15 * gap) {
      for (const ki of letters) {
        if (meanAbs3(faces[ki], faceM) < 0.2 * meanAbs3(faces[ki], faceA)) caps[ki] = modHex;
      }
    }
  }
  // The space bar (or a key of another role) given a colour of its own though its face is the letters' own.
  for (const ki of idx) {
    if (!ownColour(ki) || !faces[ki] || by.get(ki)?.role === "modifier" || ALPHA_ROLES.has(by.get(ki)?.role)) continue;
    if (meanAbs3(faces[ki], faceA) < 0.06 && meanAbs3(parseRgb01(caps[ki]), alphaTarget) >= 0.15 && meanAbs3(alphaTarget, modTarget) >= 0.15) caps[ki] = alphaHex;
  }
  const lum = (ki) => Math.log(Math.max(lumOf(faces[ki]), 0.02)), light = letters.filter((ki) => !caps[ki]);
  const round = (ki) => {                                  // the letters' lightness about a key, its own left out
    const [x, y, w, h] = by.get(ki).u, near = light.filter((o) => o !== ki).map((o) => { const u = by.get(o).u; return [(u[0] + u[2] / 2 - x - w / 2) ** 2 + (u[1] + u[3] / 2 - y - h / 2) ** 2, lum(o)]; });
    const least = Math.min(...near.map((v) => v[0]));
    let sum = 0, weight = 0;
    for (const [d, l] of near) { const k = Math.exp((least - d) / 8); sum += k * l; weight += k; }
    return sum / weight;
  };
  let toneOf = null;                                       // 0 the letters' tone, 1 the modifiers'
  if (light.length >= 20 && mods.length >= 5) {
    const apart = mods.map((ki) => lum(ki) - round(ki)), gap = median(apart);
    if (Math.abs(gap) >= 0.18 && median(apart.map((v) => Math.abs(v - gap))) < 0.4 * Math.abs(gap) && median(light.map((ki) => Math.abs(lum(ki) - round(ki)))) < 0.25 * Math.abs(gap)) toneOf = (ki) => (lum(ki) - round(ki)) / gap;
  }
  const plain = chromaOf(alphaTarget) < 0.2 && chromaOf(modTarget) < 0.2;
  for (const block of keyBlocks(entries)) {
    const keys = block.map((k) => k.index).filter((ki) => at.has(ki) && !ownColour(ki));
    if (keys.length <= block.length / 2) continue;         // the others have a colour of their own: so may these
    const set = (ki, alpha) => { if (alpha) caps[ki] = alphaHex; else delete caps[ki]; };
    const seen = keys.filter((ki) => faces[ki]);
    if (toneOf && seen.length >= 0.6 * keys.length) {
      const tones = seen.map(toneOf), mid = median(tones);
      const even = median(tones.map((t) => Math.abs(t - mid))) < 0.2 && tones.filter((t) => Math.abs(t - mid) > 0.45).length <= seen.length / 5;
      const reads = median(keys.map((ki) => meanAbs3(c[at.get(ki)], baseAlpha) - meanAbs3(c[at.get(ki)], modRef)));
      if (!even) continue;
      if (mid < 0.4 && reads < (mid < 0.25 ? 0.2 : 0.06)) { for (const ki of keys) set(ki, true); continue; }
      if (mid > 0.7) { for (const ki of keys) set(ki, false); continue; }
    }
    if (!plain || keys.length < 3) continue;
    // Their faces do not tell: the most of them, when they are of one tone and the rest of nearly that.
    const alpha = keys.filter((ki) => caps[ki] === alphaHex).length / keys.length;
    const faceSpread = seen.length >= 3 ? Math.max(...seen.map((ki) => lumOf(faces[ki]))) - Math.min(...seen.map((ki) => lumOf(faces[ki]))) : 0;
    if (faceSpread >= 0.5 * meanAbs3(alphaTarget, modTarget) + 0.1) continue;
    if (alpha >= 0.6) for (const ki of keys) set(ki, true);
    else if (alpha <= 0.5) for (const ki of keys) set(ki, false);
  }
}

// Caps of their own in nearly one colour are one colour, the one most keys have (a space bar and arrows of one cyan).
function samePalette(caps) {
  const count = new Map();
  for (const hex of Object.values(caps)) count.set(hex, (count.get(hex) ?? 0) + 1);
  const kept = [], to = new Map();
  for (const [hex] of [...count].sort((a, b) => b[1] - a[1])) {
    const v = parseRgb01(hex);
    const like = kept.find((k) => { const o = parseRgb01(k); return meanAbs3(v, o) < 0.06 || (Math.min(chromaOf(v), chromaOf(o)) >= 0.2 && hueDist(v, o) < 12 && meanAbs3(v, o) < 0.13); });
    if (like) to.set(hex, like); else kept.push(hex);
  }
  for (const ki of Object.keys(caps)) if (to.has(caps[ki])) caps[ki] = to.get(caps[ki]);
}

// faces (a key's face in the photo, faceColour): a group's colour is also refined where the key reader and the photo tell
// one same strong colour, whatever else lies in the group.
export function personalColours(capReads, legendReads, entries, alphaCap, modCap = null, alphaLegend = null, faces = null) {
  const idx = Object.keys(capReads).map(Number);
  if (idx.length < AC_MIN_KEYS || !alphaCap || !/^#[0-9a-f]{6}$/i.test(alphaCap)) {
    return { caps: {}, legends: {}, refinedAlpha: null, refinedMod: null };
  }
  const roleByIdx = new Map(entries.map((k) => [k.index, k.role ?? "other"]));
  const c = idx.map((i) => parseRgb01(capReads[i]));
  const alphaIdxs = [], pureModIdxs = [], modIdxs = [];
  idx.forEach((ki, n) => {
    const r = roleByIdx.get(ki);
    if (ALPHA_ROLES.has(r)) alphaIdxs.push(n);
    else {
      modIdxs.push(n);
      if (PURE_MOD_ROLES.has(r)) pureModIdxs.push(n);
    }
  });
  const medRgb = (ns) => [0, 1, 2].map((ch) => median(ns.map((n) => c[n][ch])));
  const baseAll = medRgb(idx.map((_, n) => n));
  const baseAlpha = alphaIdxs.length >= 6 ? medRgb(alphaIdxs) : baseAll;
  // The modifier row's own keys when they are one hue and a nav block of another colour (Q6's black Ins..PgDn by teal
  // modifiers) blurs the two together.
  const strictIdxs = pureModIdxs.filter((n) => roleByIdx.get(idx[n]) === "modifier");
  const spreadOf = (ns) => { const m = medRgb(ns); return median(ns.map((n) => meanAbs3(c[n], m))); };
  const strict = strictIdxs.length >= 6 && pureModIdxs.length > strictIdxs.length && spreadOf(strictIdxs) < Math.min(0.06, 0.7 * spreadOf(pureModIdxs))
    && chromaOf(medRgb(strictIdxs)) >= 0.10
    && meanAbs3(medRgb(strictIdxs), medRgb(pureModIdxs)) >= 0.04;
  const modPool = strict ? strictIdxs : pureModIdxs.length >= 4 ? pureModIdxs : modIdxs;
  const baseMod = modPool.length >= 4 ? medRgb(modPool) : baseAlpha;
  // Measure how cohesive the modifier keys are (median distance to baseMod): a single-colour vivid
  // modifier set (e.g. Keychron Q6 teal, Miami pink) has low spread (< 0.13), whereas a multicolour
  // patchwork (blue + green + brown + yellow modifiers) has wide spread and should NOT be collapsed
  // into a bogus median modifier hue.
  const modSpread = modPool.length >= 4 ? median(modPool.map((n) => meanAbs3(c[n], baseMod))) : 0;
  const baseAlphaCh = chromaVec(baseAlpha), baseModCh = chromaVec(baseMod);

  let alphaTarget = parseRgb01(alphaCap);
  let modTarget = modCap && /^#[0-9a-f]{6}$/i.test(modCap) ? parseRgb01(modCap) : alphaTarget;
  let refinedAlpha = null, refinedMod = null;

  // Refine washed-out Pass-1 global colourways when Pass 2's per-key medians clearly show either:
  // (a) a vivid custom keycap set (e.g. Miami teal+pink, GMK Red Samurai, taxi-yellow), OR
  // (b) a clear black-vs-grey / light-vs-dark brightness miss (e.g. matte-black caps misread as light grey).
  const strongDarkMiss = (p2, p1) => lumOf(p2) < 0.28 && lumOf(p1) >= 0.45 && (lumOf(p1) - lumOf(p2)) >= 0.22;
  const strongLightMiss = (p2, p1) => lumOf(p2) >= 0.68 && lumOf(p1) < 0.38 && (lumOf(p2) - lumOf(p1)) >= 0.30;
  if (alphaIdxs.length >= 8 && !keepPastel(alphaTarget, baseAlpha)
      && ((chromaOf(baseAlpha) >= 0.20 && (chromaOf(alphaTarget) < 0.08 || meanAbs3(baseAlpha, alphaTarget) >= 0.14
            || (chromaOf(baseAlpha) >= 0.22 && chromaOf(baseAlpha) - chromaOf(alphaTarget) >= 0.10)))
        || strongDarkMiss(baseAlpha, alphaTarget) || strongLightMiss(baseAlpha, alphaTarget))) {
    const lifted = liftToPass1Lum(baseAlpha, alphaTarget);
    refinedAlpha = hexOf(lifted[0], lifted[1], lifted[2]);
    alphaTarget = parseRgb01(refinedAlpha);
  }
  if (modPool.length >= 4 && modSpread < 0.13 && !keepPastel(modTarget, baseMod)
      && ((chromaOf(baseMod) >= 0.12 && (refinedAlpha || meanAbs3(baseModCh, baseAlphaCh) >= 0.06 || (chromaOf(alphaTarget) >= 0.14 && chromaOf(baseMod) >= 0.20)) && (chromaOf(modTarget) < 0.08 || meanAbs3(baseMod, modTarget) >= 0.14
            || (chromaOf(baseMod) >= 0.22 && chromaOf(baseMod) - chromaOf(modTarget) >= 0.10)))
        || (refinedAlpha && meanAbs3(baseMod, modTarget) >= 0.18)
        || strongDarkMiss(baseMod, modTarget) || strongLightMiss(baseMod, modTarget))) {
    const lifted = liftToPass1Lum(baseMod, modTarget);
    refinedMod = hexOf(lifted[0], lifted[1], lifted[2]);
    modTarget = parseRgb01(refinedMod);
  }

  if (faces) {
    const faceOf = (ns) => { const f = ns.map((n) => faces[idx[n]]).filter(Boolean); return f.length >= 4 ? [0, 1, 2].map((ch) => median(f.map((v) => v[ch]))) : null; };
    const faceA = faceOf(alphaIdxs), faceM = faceOf(modPool);
    const white = (f) => f && chromaOf(f) < 0.06 && lumOf(f) > 0.5;
    const told = (p2, f, p1, other) => f && (!keepPastel(p1, p2) || chromaOf(f) - chromaOf(p1) >= 0.25) && chromaOf(p2) >= 0.12 && chromaOf(f) >= 0.12 && hueDist(p2, f) < 20
      && ((white(other) && chromaOf(f) >= 0.12 && (hueDist(p1, f) >= 25 || chromaOf(p2) - chromaOf(p1) >= 0.10))
        || (chromaOf(p2) >= 0.30 && chromaOf(f) >= 0.30 && chromaOf(p2) - chromaOf(p1) >= 0.10));
    if (!refinedAlpha && alphaIdxs.length >= 8 && told(baseAlpha, faceA, alphaTarget, faceM)) {
      refinedAlpha = hexOf(...baseAlpha);
      alphaTarget = parseRgb01(refinedAlpha);
    }
    // Cream letters read white beside modifiers of a cold colour: the photo's light is not what tints them.
    const creamHue = (v) => hueDeg(v) >= 35 && hueDeg(v) <= 62;
    if (!refinedAlpha && alphaIdxs.length >= 20 && faceA && faceM && chromaOf(alphaTarget) < 0.06 && lumOf(alphaTarget) > 0.7
        && chromaOf(faceA) >= 0.14 && creamHue(faceA) && lumOf(faceA) > 0.6 && chromaOf(faceM) >= 0.10 && hueDist(faceA, faceM) >= 110) {
      const gain = Math.min(1.15, lumOf(alphaTarget) / lumOf(faceA));
      refinedAlpha = hexOf(...faceA.map((v) => Math.min(1, v * gain)));
      alphaTarget = parseRgb01(refinedAlpha);
    }
    if (!refinedMod && modPool.length >= 4 && told(baseMod, faceM, modTarget, faceA)) {
      refinedMod = hexOf(...baseMod);
      modTarget = parseRgb01(refinedMod);
    }
  }

  const shiftA = [0, 1, 2].map((ch) => Math.min(Math.max(alphaTarget[ch] - baseAlpha[ch], -0.20), 0.20));

  // Compare each key against its OWN builder-assigned colourway group (alpha vs modifier) so both
  // custom/swapped single accent keys AND role-swapped keys (white Spacebar on pink-mod boards,
  // teal F1-F4/Spacebar on Miami, cream numpad on Carbon, multicolour modifier patchworks) land cleanly.
  const multiMod = modSpread >= 0.13;
  const modRef = multiMod ? modTarget : baseMod;
  const modRefCh = chromaVec(modRef);
  const twoToneGap = meanAbs3(baseAlpha, baseMod);
  const clusterCand = [], singleStrong = new Set(), swaps = [];
  for (let n = 0; n < idx.length; n++) {
    const ki = idx[n], role = roleByIdx.get(ki), isAlpha = ALPHA_ROLES.has(role);
    const rgb = c[n], ch = chromaOf(rgb);
    const ownBase = isAlpha ? baseAlpha : modRef;
    const ownBaseCh = isAlpha ? baseAlphaCh : modRefCh;
    const dOwn = meanAbs3(rgb, ownBase);
    const dAlpha = meanAbs3(rgb, baseAlpha);
    const dCh = meanAbs3(chromaVec(rgb), ownBaseCh);
    const isVivid = ch >= 0.14 && ((dOwn >= 0.12 && dCh >= 0.05) || (ch >= 0.22 && dCh >= 0.085 && dOwn >= 0.095));
    // Single bright pastel swapped caps (e.g. pink Spacebar on grey HHKB, mint/lilac/baby-blue cap
    // on white/beige boards) have high brightness (r+g+b > 2) which compresses normalized chromaVec dCh.
    const isPastelSwap = ch >= 0.16 && (ch - chromaOf(ownBase)) >= 0.11 && dOwn >= 0.13;
    const isTwoToneSwap = !isAlpha && role !== "modifier" && twoToneGap >= 0.09
      && dAlpha < 0.09 && dOwn >= 0.085 && dAlpha <= dOwn * 0.65;
    const isNearSwap = !isAlpha && role !== "modifier" && twoToneGap >= 0.09
      && dAlpha < 0.13 && dOwn >= 0.085 && dAlpha <= dOwn * 0.72;
    // Modifiers with a hue of their own (Q6's teal): a key of another role whose read has the letters' hue
    // and not theirs is not one of them.
    const isNotMod = !isAlpha && role !== "modifier" && !multiMod && meanAbs3(baseModCh, baseAlphaCh) >= 0.05 && dOwn >= 0.06
      && meanAbs3(chromaVec(rgb), baseAlphaCh) < 0.75 * meanAbs3(chromaVec(rgb), baseModCh);
    const isStrongContrast = (ch >= 0.10 && dCh >= 0.045) ? dOwn >= 0.24 : dOwn >= 0.30;
    if (isVivid || isPastelSwap || isTwoToneSwap || ((ch >= 0.09 && dCh >= 0.045) ? dOwn >= 0.17 : dOwn >= 0.25)) clusterCand.push(n);
    if ((ch >= 0.17 && dOwn >= 0.15 && dCh >= 0.065) || (ch >= 0.24 && dCh >= 0.095 && dOwn >= 0.10) || isPastelSwap || isTwoToneSwap || isStrongContrast) singleStrong.add(n);
    if ((isNearSwap || isNotMod) && clusterCand[clusterCand.length - 1] !== n) swaps.push(n);
  }
  const left = new Set(clusterCand), groups = [];
  while (left.size) {
    const seed = left.values().next().value;
    left.delete(seed);
    const group = new Set([seed]);
    for (let grew = true; grew;) {
      grew = false;
      for (const n of [...left]) {
        let near = false;
        for (const g of group) if (meanAbs3(c[n], c[g]) < 0.095) { near = true; break; }
        if (near) { group.add(n); left.delete(n); grew = true; }
      }
    }
    // Colours can chain from one to the next (021's green, brown and tan modifiers): a hue apart from its group's is a
    // group of its own (a neutral key alone stays with the first).
    let firstOwn = null;
    for (let rest = [...group].sort((a, b) => a - b); rest.length;) {
      const mid = [0, 1, 2].map((ch) => median(rest.map((n) => c[n][ch])));
      let own = rest.filter((n) => meanAbs3(c[n], mid) <= 0.10 && meanAbs3(chromaVec(c[n]), chromaVec(mid)) <= 0.06);
      if (!own.length || chromaOf(mid) < 0.06) own = rest;
      if (own.length >= 2) groups.push(own);
      else if (group.size >= 2 && firstOwn && chromaOf(c[own[0]]) < 0.12) firstOwn.push(own[0]);
      else if (group.size >= 2 || singleStrong.has(own[0])) groups.push(own);
      firstOwn ??= own;
      rest = rest.filter((n) => !own.includes(n));
    }
  }
  const caps = {};
  for (const g of groups) {
    const rawMed = [0, 1, 2].map((ch) => median(g.map((n) => c[n][ch])));
    // If a cluster matches the other base colour closely (e.g. white Spacebar/F-row/arrows or teal
    // F1-F4 matching alphaTarget), snap straight to that exact colour for a cohesive keyset look!
    const nearAlpha = meanAbs3(rawMed, baseAlpha) < 0.095 && meanAbs3(rawMed, baseAlpha) < meanAbs3(rawMed, baseMod) * 0.75;
    const nearMod = modSpread < 0.13 && meanAbs3(rawMed, baseMod) < 0.08;
    // Always apply the homogeneous alpha white-balance shift (shiftA) to distinct accent clusters so
    // an averaged modifier hue error never corrupts brown/green/yellow/blue accent keys.
    const sCap = chromaOf(rawMed) >= 0.14 ? shiftA.map((v) => Math.min(Math.max(v, -0.08), 0.08)) : shiftA;
    for (const n of g) {
      const ki = idx[n], isAlpha = ALPHA_ROLES.has(roleByIdx.get(ki));
      const ownTarget = isAlpha ? alphaTarget : modTarget;
      const hex = (!isAlpha && nearAlpha) ? hexOf(alphaTarget[0], alphaTarget[1], alphaTarget[2])
        : (isAlpha && nearMod) ? hexOf(modTarget[0], modTarget[1], modTarget[2])
        : hexOf(rawMed[0] + sCap[0], rawMed[1] + sCap[1], rawMed[2] + sCap[2]);
      if (meanAbs3(parseRgb01(hex), ownTarget) < 0.09) continue;
      caps[ki] = hex;
    }
  }

  // Glare on dark caps: letters read lighter without a hue of their own, with the other letters' lightness running up to
  // theirs. A lighter cap stands apart from the rest.
  const paleAlphas = alphaIdxs.filter((n) => caps[idx[n]] && chromaOf(c[n]) < 0.12 && lumOf(c[n]) > lumOf(baseAlpha));
  const plainAlphas = alphaIdxs.filter((n) => !caps[idx[n]]);
  if (paleAlphas.length && plainAlphas.length >= 12 && lumOf(baseAlpha) < 0.5
      && Math.min(...paleAlphas.map((n) => lumOf(c[n]))) - Math.max(...plainAlphas.map((n) => lumOf(c[n]))) < 0.10) {
    for (const n of paleAlphas) delete caps[idx[n]];
  }

  // The keys in the letters' colour beside the clusters (apart from them, so none is drawn into one).
  for (const n of swaps) if (meanAbs3(c[n], baseAlpha) < 0.72 * meanAbs3(c[n], modRef) && meanAbs3(c[n], baseAlpha) < 0.13 && meanAbs3(alphaTarget, modTarget) >= 0.05) caps[idx[n]] = hexOf(alphaTarget[0], alphaTarget[1], alphaTarget[2]);

  // Strong colours the key reader takes for print (022's orange caps under clear shells): three keys or more whose faces
  // are one strong colour in a photo whose other letters are neutral.
  if (faces) {
    const face = (n) => faces[idx[n]], alphaFaces = alphaIdxs.map(face).filter(Boolean);
    if (alphaFaces.length >= 12 && chromaOf([0, 1, 2].map((ch) => median(alphaFaces.map((v) => v[ch])))) < 0.06) {
      const strong = new Set(idx.map((_, n) => n).filter((n) => face(n) && !caps[idx[n]] && chromaOf(face(n)) >= 0.35 && chromaOf(c[n]) < 0.25
        && meanAbs3(face(n), ALPHA_ROLES.has(roleByIdx.get(idx[n])) ? alphaTarget : modTarget) >= 0.15));
      while (strong.size) {
        const group = [strong.values().next().value];
        strong.delete(group[0]);
        for (let i = 0; i < group.length; i++) for (const n of [...strong]) if (meanAbs3(face(n), face(group[i])) < 0.05) { group.push(n); strong.delete(n); }
        if (group.length < 3) continue;
        const hex = hexOf(...[0, 1, 2].map((ch) => median(group.map((n) => face(n)[ch]))));
        for (const n of group) caps[idx[n]] = hex;
      }
    }
  }

  // What the photo's faces say of the two groups' keys, where the key reader says no other.
  if (faces) {
    const face = (n) => faces[idx[n]], med3 = (ns) => [0, 1, 2].map((ch) => median(ns.map((n) => face(n)[ch])));
    const letters = alphaIdxs.filter((n) => face(n) && !caps[idx[n]]);
    const mods = idx.map((_, n) => n).filter((n) => face(n) && roleByIdx.get(idx[n]) === "modifier" && !caps[idx[n]]);
    if (letters.length >= 12 && mods.length >= 4) {
      const faceA = med3(letters), faceM = med3(mods), alphaHex = hexOf(alphaTarget[0], alphaTarget[1], alphaTarget[2]), modHex = hexOf(modTarget[0], modTarget[1], modTarget[2]);
      // A key read nearer the other group whose face is clearly that group's is its (Q6's navy space bar, an HHKB's dark
      // digits under white letters).
      if (meanAbs3(faceA, faceM) >= 0.10 && meanAbs3(alphaTarget, modTarget) >= 0.05) {
        const apart = meanAbs3(faceA, faceM) >= 0.25 && meanAbs3(alphaTarget, modTarget) >= 0.25;   // the letters only where uneven light cannot take one group for the other
        for (let n = 0; n < idx.length; n++) {
          const role = roleByIdx.get(idx[n]);
          if (!face(n) || caps[idx[n]] || role === "modifier") continue;
          const toA = meanAbs3(c[n], baseAlpha), toM = meanAbs3(c[n], modRef), faceToA = meanAbs3(face(n), faceA), faceToM = meanAbs3(face(n), faceM);
          if (ALPHA_ROLES.has(role)) { if (apart && toM < 0.8 * toA && faceToM < 0.35 * faceToA) caps[idx[n]] = modHex; }
          else if (toA < 0.8 * toM && faceToA < 0.35 * faceToM) caps[idx[n]] = alphaHex;
        }
      }
      // A third colour the key reader takes for the letters' (Q6's blue numpad and F-keys, read dark grey): six keys or
      // more whose faces share a hue apart from both groups'.
      const other = new Set(idx.map((_, n) => n).filter((n) => face(n) && !ALPHA_ROLES.has(roleByIdx.get(idx[n])) && roleByIdx.get(idx[n]) !== "modifier"
        && (!caps[idx[n]] || caps[idx[n]] === alphaHex) && chromaOf(face(n)) >= 0.14 && chromaOf(face(n)) - chromaOf(faceA) >= 0.06
        && meanAbs3(face(n), faceA) >= 0.10 && meanAbs3(face(n), faceM) >= 0.08));
      while (other.size) {
        const group = [other.values().next().value];
        other.delete(group[0]);
        for (let i = 0; i < group.length; i++) for (const n of [...other]) if (meanAbs3(face(n), face(group[i])) < 0.05) { group.push(n); other.delete(n); }
        if (group.length < 6 || group.filter((n) => caps[idx[n]]).length < group.length / 2) continue;
        const hex = hexOf(...med3(group));
        for (const n of group) caps[idx[n]] = hex;
      }
    }
  }

  // A cap of its own that the photo contradicts (a white space bar read black, glare on a black cap): its face lies with
  // its group's. Keys in the other group's colour stay: two groups can lie too near in a photo to tell (IBM's F1 to F4).
  if (faces) {
    for (const alpha of [true, false]) {
      const ns = idx.map((_, n) => n).filter((n) => faces[idx[n]] && ALPHA_ROLES.has(roleByIdx.get(idx[n])) === alpha);
      const plain = ns.filter((n) => !caps[idx[n]]);
      if (plain.length < 6 || plain.length < ns.length * 0.6) continue;
      const faceG = [0, 1, 2].map((ch) => median(plain.map((n) => faces[idx[n]][ch]))), own = alpha ? alphaTarget : modTarget, other = alpha ? modTarget : alphaTarget;
      for (const n of ns) {
        if (!caps[idx[n]] || meanAbs3(faces[idx[n]], faceG) >= 0.06) continue;
        const cap = parseRgb01(caps[idx[n]]);
        if (meanAbs3(cap, other) >= 0.03) delete caps[idx[n]];
      }
    }
  }

  if (faces) twoTones(caps, idx, c, entries, faces, alphaTarget, modTarget, alphaIdxs, [baseAlpha, modRef]);
  samePalette(caps);

  // Per-key custom legend ink colours + global vivid backlit/chromatic legend colour (e.g. Razer
  // green RGB or coral-red legends on baby-blue keycaps).
  const legends = {};
  let refinedLegend = null;
  let isBacklit = false;
  const legIdx = Object.keys(legendReads ?? {}).map(Number);
  if (legIdx.length >= AC_MIN_KEYS) {
    const lc = legIdx.map((i) => parseRgb01(legendReads[i]));
    const baseLeg = [0, 1, 2].map((ch) => median(lc.map((v) => v[ch])));
    const baseLegCh = chromaVec(baseLeg);
    if (chromaOf(baseLeg) >= 0.16 && (Math.abs(lumOf(baseLeg) - lumOf(alphaTarget)) >= 0.18
        || (meanAbs3(baseLeg, alphaTarget) >= 0.22 && hueDist(baseLeg, alphaTarget) >= 45))) {
      refinedLegend = hexOf(baseLeg[0], baseLeg[1], baseLeg[2]);
    } else if (alphaLegend && /^#[0-9a-f]{6}$/i.test(alphaLegend)) {
      const p1Leg = parseRgb01(alphaLegend);
      const p1Contrast = Math.abs(lumOf(alphaTarget) - lumOf(p1Leg));
      const p2Contrast = Math.abs(lumOf(alphaTarget) - lumOf(baseLeg));
      if (p1Contrast < 0.30 && p2Contrast >= 0.32 && p2Contrast >= p1Contrast + 0.12) {
        refinedLegend = hexOf(baseLeg[0], baseLeg[1], baseLeg[2]);
      }
    }
    isBacklit = lumOf(baseAlpha) < 0.28 && chromaOf(baseLeg) >= 0.14;
    for (let n = 0; n < legIdx.length; n++) {
      const ki = legIdx[n], rgb = lc[n];
      const ch = chromaOf(rgb);
      if (ch < 0.22) continue;
      if (meanAbs3(rgb, baseLeg) < 0.20 || meanAbs3(chromaVec(rgb), baseLegCh) < 0.075) continue;
      const capRgb = caps[ki] ? parseRgb01(caps[ki]) : (ALPHA_ROLES.has(roleByIdx.get(ki)) ? alphaTarget : modTarget);
      if (Math.abs(lumOf(rgb) - lumOf(capRgb)) < 0.12 && chromaOf(rgb) < 0.35) continue;
      legends[ki] = hexOf(rgb[0], rgb[1], rgb[2]);
    }
  }
  return { caps, legends, refinedAlpha, refinedMod, refinedLegend, isBacklit, baseAlphaHex: hexOf(baseAlpha[0], baseAlpha[1], baseAlpha[2]) };
}

// Sample bright saturated LED pixels from a dark backlit key crop (capturing both shine-through
// legends and the keycap's LED halo/underglow rim, since cameras often clip bright legend cores
// to white while the chromatic halo stays saturated). Requires the inner cap top to be dark
// (>= 55% dark pixels) so solid colourful caps (like a red Esc) are excluded.
function sampleBrightLegend(crop) {
  const N = CROP;
  const in0 = Math.floor(N * 0.24), in1 = Math.ceil(N * 0.76);
  let darkN = 0, innerTotal = 0;
  for (let y = in0; y < in1; y++) {
    for (let x = in0; x < in1; x++) {
      const i = y * N + x, r = crop[i], g = crop[N * N + i], b = crop[2 * N * N + i];
      innerTotal++;
      if (0.2126 * r + 0.7152 * g + 0.0722 * b < 0.34) darkN++;
    }
  }
  if (darkN < innerTotal * 0.55) return null;
  const p0 = Math.floor(N * 0.05), p1 = Math.ceil(N * 0.95);
  let sr = 0, sg = 0, sb = 0, n = 0, total = 0;
  for (let y = p0; y < p1; y++) {
    for (let x = p0; x < p1; x++) {
      const i = y * N + x, r = crop[i], g = crop[N * N + i], b = crop[2 * N * N + i];
      const hi = Math.max(r, g, b), lo = Math.min(r, g, b), ch = hi - lo;
      total++;
      if (hi >= 0.30 && ch >= 0.14 && ch / hi >= 0.30) { sr += r; sg += g; sb += b; n++; }
    }
  }
  return n >= 16 && n <= total * 0.60 ? [sr / n, sg / n, sb / n] : null;
}

// The colour of a key's face in the photo, whatever is printed on it: the commonest colour on the middle of the cap's top
// (a 96x96 key crop), [r, g, b] 0..1.
function faceColour(crop) {
  const N = CROP, bins = new Map(), at = [];
  for (let y = Math.floor(N * 0.18); y < Math.floor(N * 0.70); y++) {
    for (let x = Math.floor(N * 0.26); x < Math.floor(N * 0.74); x++) {
      const i = y * N + x, v = [crop[i], crop[N * N + i], crop[2 * N * N + i]];
      at.push(v);
      const key = (Math.round(v[0] * 12) << 8) | (Math.round(v[1] * 12) << 4) | Math.round(v[2] * 12);
      bins.set(key, (bins.get(key) ?? 0) + 1);
    }
  }
  let top = 0, most = 0;
  for (const [key, n] of bins) if (n > most) { most = n; top = key; }
  const m = [(top >> 8) / 12, ((top >> 4) & 15) / 12, (top & 15) / 12];
  const near = at.filter((v) => Math.abs(v[0] - m[0]) + Math.abs(v[1] - m[1]) + Math.abs(v[2] - m[2]) < 0.25);
  return near.length ? [0, 1, 2].map((c) => near.reduce((t, v) => t + v[c], 0) / near.length) : m;
}

// The two groups' colours and the case's beside the photo's own (docs/colours.md): the reader answers the colour without the
// light, and draws it towards grey (yellowed and cream boards) and towards the middle (dark modifiers and cases too light).
// The photo's brightest part that is not burnt out tells its light.
export function photoWhite(picture) {
  const { width, height, data, step } = picture, k = Math.max(1, Math.floor(Math.sqrt((width * height) / 40000))), at = [];
  for (let y = k >> 1; y < height; y += k) {
    for (let x = k >> 1; x < width; x += k) {
      const i = (y * width + x) * step, v = [data[i] / 255, data[i + 1] / 255, data[i + 2] / 255];
      if (Math.max(...v) < 0.985) at.push(v);
    }
  }
  if (at.length < 400) return null;
  at.sort((a, b) => lumOf(b) - lumOf(a));
  const top = at.slice(0, Math.max(12, Math.floor(at.length * 0.03)));
  return [0, 1, 2].map((c) => median(top.map((v) => v[c])));
}
const toLab = (v) => {
  const l = v.map((x) => (x > 0.04045 ? ((x + 0.055) / 1.055) ** 2.4 : x / 12.92));
  const [x, y, z] = [(0.4124 * l[0] + 0.3576 * l[1] + 0.1805 * l[2]) / 0.95047, 0.2126 * l[0] + 0.7152 * l[1] + 0.0722 * l[2], (0.0193 * l[0] + 0.1192 * l[1] + 0.9505 * l[2]) / 1.08883]
    .map((t) => (t > 0.008856 ? Math.cbrt(t) : 7.787 * t + 16 / 116));
  return [116 * y - 16, 500 * (x - y), 200 * (y - z)];
};
const fromLab = ([L, a, b]) => {
  const fy = (L + 16) / 116, [x, y, z] = [fy + a / 500, fy, fy - b / 200].map((t) => (t > 0.2069 ? t ** 3 : (t - 16 / 116) / 7.787));
  const X = x * 0.95047, Z = z * 1.08883;
  return [3.2406 * X - 1.5372 * y - 0.4986 * Z, -0.9689 * X + 1.8758 * y + 0.0415 * Z, 0.0557 * X - 0.204 * y + 1.057 * Z]
    .map((l) => Math.min(1, Math.max(0, l > 0.0031308 ? 1.055 * Math.max(l, 0) ** (1 / 2.4) - 0.055 : 12.92 * l)));
};
// Strongly coloured caps throw their colour on the rim round them (a white case under green caps).
export function capsOnRim(med, seen) {
  const [, a, b] = toLab(med);
  return seen.some((f) => {
    if (!f) return false;
    const [, fa, fb] = toLab(f);
    return Math.hypot(fa, fb) >= 20 && Math.abs((((Math.atan2(fb, fa) - Math.atan2(b, a)) * 180) / Math.PI + 540) % 360 - 180) < 40;
  });
}
const TINT_KEPT = 0.85, DARKER = 0.75, DARKER_MOST = 20, LIGHTER = 0.6, LIGHTER_MOST = 10, RIM_EVEN = 0.085;   // Lab; lightness 0..1
// The colour hex as the photo tells it (seen, 0..1, the group's median face or the case's rim), or null: the hue and
// saturation where the photo's white is near neutral, and its shade where it is well lit: a light colour's lighter,
// any colour's darker. A dark colour is never lighter and keeps its hue (glare, the room's colours).
export function asInPhoto(hex, seen, white) {
  if (!/^#[0-9a-f]{6}$/i.test(hex ?? "") || !seen || !white) return null;
  const lit = lumOf(white), cast = chromaOf(white) / Math.max(...white);
  if (lit < 0.6 || cast > 0.15) return null;
  const even = seen.map((v, c) => Math.min(1, (v * lit) / white[c]));
  const [L, a, b] = toLab(parseRgb01(hex)), [rl, fa, fb] = toLab(even), [fl] = toLab(even.map((v) => Math.min(1, v / lit)));
  const C = Math.hypot(a, b), F = Math.hypot(fa, fb), hue = ((Math.atan2(fb, fa) * 180) / Math.PI + 360) % 360;
  const apart = Math.abs((((Math.atan2(fb, fa) - Math.atan2(b, a)) * 180) / Math.PI + 540) % 360 - 180);
  let next = [L, a, b];
  if (L >= 35 && fl >= 25) {
    const need = (4 + 50 * cast) * (hue >= 60 && hue <= 115 ? 1 : 2);           // cream to yellow, as plastic yellows; else light more often than plastic
    if (F - C >= need && (C < 6 || apart < 40)) next = [L, a + TINT_KEPT * (fa - a), b + TINT_KEPT * (fb - b)];
    else if (cast < 0.08 && C < 10 && F < 4 && C - F >= 2) next = [L, fa, fb];   // a tint the photo does not have
  }
  if (L >= 25 && lit >= (L >= 80 ? 0.85 : 0.75) && L - fl >= 8) next[0] = L - Math.min(DARKER * (L - fl), DARKER_MOST);
  else if (lit >= 0.85 && cast < 0.1 && L >= 55 && C < 15 && rl - L >= 8) next[0] = Math.min(96, L + Math.min(LIGHTER * (rl - L), LIGHTER_MOST));
  const out = hexOf(...fromLab(next));
  return next[0] === L && next[1] === a && next[2] === b ? null : out;
}

// The colour a key's own print glows in (a 96x96 key crop, the cap's top): its brightest pixels, white ones too (the
// glow round the cap, sampleBrightLegend, mixes its neighbours' in). Null when nothing on the cap stands out.
function sampleLitPrint(crop) {
  const N = CROP, his = [], at = [];
  for (let y = Math.floor(N / 12); y < Math.floor(N * 7 / 12); y++) {
    for (let x = Math.floor(N / 6); x < Math.floor(N * 5 / 6); x++) {
      const i = y * N + x;
      at.push(i);
      his.push(Math.max(crop[i], crop[N * N + i], crop[2 * N * N + i]));
    }
  }
  const sorted = [...his].sort((a, b) => a - b), high = sorted[Math.floor(sorted.length * 0.97)];
  if (high < 0.35 || high - sorted[sorted.length >> 1] < 0.25) return null;
  const t = Math.max(0.35, high * 0.75), lit = at.filter((_, j) => his[j] >= t);
  return lit.length >= 12 ? [0, 1, 2].map((c) => lit.reduce((sum, i) => sum + crop[c * N * N + i], 0) / lit.length) : null;
}

// Visual texture/chroma complexity of a 96x96 key crop's inner 56% cap top (for spotting sculpted
// 3D artisans like Darth Vader, crystal resin, or cat caps when the legend classifier is unsure).
function cropComplexity(crop, boardBaseChroma = 0) {
  const N = CROP, p0 = Math.floor(N * 0.22), p1 = Math.ceil(N * 0.78);
  let sr = 0, sg = 0, sb = 0, n = 0, chSum = 0;
  for (let y = p0; y < p1; y += 2) {
    for (let x = p0; x < p1; x += 2) {
      const i = y * N + x, r = crop[i], g = crop[N * N + i], b = crop[2 * N * N + i];
      sr += r; sg += g; sb += b; chSum += Math.max(r, g, b) - Math.min(r, g, b); n++;
    }
  }
  const mr = sr / n, mg = sg / n, mb = sb / n;
  let v = 0;
  for (let y = p0; y < p1; y += 2) {
    for (let x = p0; x < p1; x += 2) {
      const i = y * N + x;
      const dr = crop[i] - mr, dg = crop[N * N + i] - mg, db = crop[2 * N * N + i] - mb;
      v += (dr * dr + dg * dg + db * db) / 3;
    }
  }
  return { rgbStd: Math.sqrt(v / n), chJump: chSum / n - boardBaseChroma };
}

// Sample real MX switch stem colour from the middle of a missing-keycap crop (3×96×96 floats in 0..1).
const MX_STEMS = [
  ["#c42630", [0.77, 0.15, 0.19]], ["#2574c4", [0.15, 0.45, 0.77]], ["#7a4b2a", [0.48, 0.29, 0.16]],
  ["#e0b828", [0.88, 0.72, 0.16]], ["#28964b", [0.16, 0.59, 0.29]], ["#9a48c8", [0.60, 0.28, 0.78]],
  ["#1c1d20", [0.11, 0.11, 0.13]],
];
export function sampleStemColour(crop) {
  const N = CROP, x0 = Math.floor(N * 0.32), x1 = Math.ceil(N * 0.68), bestPx = [];
  for (let y = x0; y < x1; y++) {
    for (let x = x0; x < x1; x++) {
      const i = y * N + x, r = crop[i], g = crop[N * N + i], b = crop[2 * N * N + i];
      const ch = Math.max(r, g, b) - Math.min(r, g, b);
      if (ch >= 0.18) bestPx.push([r, g, b]);
    }
  }
  if (bestPx.length < 18) return null;
  const med = [0, 1, 2].map((ch) => median(bestPx.map((p) => p[ch])));
  let pick = MX_STEMS[0][0], low = Infinity;
  for (const [hex, ref] of MX_STEMS) {
    const d = Math.hypot(med[0] - ref[0], med[1] - ref[1], med[2] - ref[2]);
    if (d < low) { low = d; pick = hex; }
  }
  return low < 0.48 ? pick : null;
}

// The case's rim in the straightened photo: the pixels within the outline and off the keys (burnt-out and black ones left out).
function caseRim(flatRgb, w, h, rect, pxPerMm, keyBoxes) {
  if (!flatRgb || !rect || !pxPerMm || !keyBoxes?.length) return null;
  const rx0 = rect[0][0], ry0 = rect[0][1], rx1 = rect[2][0], ry1 = rect[2][1];
  const gx0 = Math.min(...keyBoxes.map((b) => b[0])), gy0 = Math.min(...keyBoxes.map((b) => b[1]));
  const gx1 = Math.max(...keyBoxes.map((b) => b[2])), gy1 = Math.max(...keyBoxes.map((b) => b[3]));
  const maxBezelMm = Math.max(gx0 - rx0, rx1 - gx1, gy0 - ry0, ry1 - gy1) / pxPerMm;
  if (maxBezelMm < 4.5) return null;                                // razor-thin bezel: too close to keycap skirts
  const pad = Math.max(1, Math.round(0.6 * pxPerMm));
  const bx0 = Math.max(0, Math.ceil(rx0 + pad)), by0 = Math.max(0, Math.ceil(ry0 + pad));
  const bx1 = Math.min(w, Math.floor(rx1 - pad)), by1 = Math.min(h, Math.floor(ry1 - pad));
  const bw = bx1 - bx0, bh = by1 - by0;
  if (bw < 20 || bh < 12) return null;
  const keyPad = 2.8 * pxPerMm;                                     // mask full keycap skirt (cap top + ~2.4 mm walls)
  const allowed = new Uint8Array(bw * bh).fill(1);
  for (const [x0, y0, x1, y1] of keyBoxes) {
    const kx0 = Math.max(bx0, Math.floor(x0 - keyPad)), ky0 = Math.max(by0, Math.floor(y0 - keyPad));
    const kx1 = Math.min(bx1, Math.ceil(x1 + keyPad)), ky1 = Math.min(by1, Math.ceil(y1 + keyPad));
    for (let y = ky0; y < ky1; y++) {
      const row = (y - by0) * bw;
      for (let x = kx0; x < kx1; x++) allowed[row + (x - bx0)] = 0;
    }
  }
  const rs = [], gs = [], bs = [], lums = [];
  for (let y = 0; y < bh; y++) {
    for (let x = 0; x < bw; x++) {
      if (!allowed[y * bw + x]) continue;
      const p = ((by0 + y) * w + (bx0 + x)) * 3;
      const r = flatRgb[p] / 255, g = flatRgb[p + 1] / 255, b = flatRgb[p + 2] / 255;
      if (Math.max(r, g, b) < 0.94 && Math.max(r, g, b) > 0.03) {
        rs.push(r); gs.push(g); bs.push(b);
        lums.push(0.2126 * r + 0.7152 * g + 0.0722 * b);
      }
    }
  }
  if (rs.length < 120) return null;
  return { med: [median(rs), median(gs), median(bs)], lums, maxBezelMm };
}

// Refine a washed-out pass-1 case colour using true median rim pixels from the straightened photo:
// (a) vivid colourful case rims distinct from the keycap colours, or
// (b) genuinely matte-black / charcoal case rims that Pass 1 misread as medium/light grey.
export function refineCaseColour(rim, caseColour, alphaCap = null, modCap = null) {
  if (!rim || !caseColour || !/^#[0-9a-f]{6}$/i.test(caseColour)) return null;
  const orig = parseRgb01(caseColour), { med, lums, maxBezelMm } = rim;
  if (chromaOf(orig) >= 0.12) return null;                          // pass 1 already captured a vivid case hue
  if (chromaOf(med) >= 0.16 && lumOf(orig) < 0.55) {
    if (alphaCap && /^#[0-9a-f]{6}$/i.test(alphaCap) && meanAbs3(med, parseRgb01(alphaCap)) < 0.18) return null;
    if (modCap && /^#[0-9a-f]{6}$/i.test(modCap) && meanAbs3(med, parseRgb01(modCap)) < 0.18) return null;
    return hexOf(med[0], med[1], med[2]);
  }
  // Catch matte-black / dark anodized cases misread as medium/light grey by Pass 1 (requires >= 75%
  // of rim pixels to be genuinely dark and a >= 6 mm bezel so bright silver rims never darken).
  if (lums.length >= 200 && maxBezelMm >= 6.0 && lumOf(orig) >= 0.42 && lumOf(med) <= 0.32 && (lumOf(orig) - lumOf(med)) >= 0.28 && chromaOf(med) < 0.10) {
    lums.sort((a, b) => a - b);
    if (lums[Math.floor(lums.length * 0.75)] <= 0.38) return hexOf(med[0], med[1], med[2]);
  }
  return null;
}

// Where the photo's own top row of keys begins in a strip of case above the layout's (units, v downwards), or null when the
// strip is case all the way: rows of the strip where most of the keys' columns (spans, [u0, u1] each) show edges, up from
// the strip's lower side. lumAt(u, v) is the photo's lightness there (0..1, or null outside it).
export function keysInStrip(lumAt, spans, v0, v1) {
  const STEP = 0.04, rows = [];
  for (let v = v1; v >= v0; v -= STEP) {
    rows.push({ v, ranges: spans.map(([a, b]) => {
      let lo = 1, hi = 0, n = 0;
      for (let u = a - 0.08; u <= b + 0.08; u += 0.06) { const l = lumAt(u, v); if (l == null) continue; n++; if (l < lo) lo = l; if (l > hi) hi = l; }
      return n >= 8 ? hi - lo : 0;
    }) });
  }
  if (rows.length < 8 || spans.length < 8) return null;
  const plain = rows.slice(Math.floor(rows.length * 0.6)).flatMap((r) => r.ranges), thresh = Math.max(0.07, 2 * median(plain));
  const isKeys = (r) => r.ranges.filter((x) => x >= thresh).length >= spans.length * 0.6;
  let top = null, n = 0;
  for (const r of rows) {
    if (v1 - r.v > 1.6 || (top ?? v1 + 0.2) - r.v > 0.45) break;
    if (isKeys(r)) { top = r.v; n++; }
  }
  return n >= 3 ? top : null;
}

// Detect high-contrast stickers, logos or badges on the keyboard's case bezel (outside all keys)
// from the straightened board RGB, returning case.decals rectangles in mm. Only scans bezel strips
// at least 9 mm deep so slim-bezel frames never false-trigger on rim shadows or glare.
// toUnits (board px -> u, the fitted grid): the decals' places on the built case, whose edges need not be the photo's.
export function detectCaseDecals(flatRgb, w, h, rect, pxPerMm, caseMm, keyBoxes, extentU = null, placed = null, toUnits = null) {
  if (!flatRgb || !rect || !pxPerMm || !caseMm || !keyBoxes?.length) return [];
  const rx0 = rect[0][0], ry0 = rect[0][1], rx1 = rect[2][0], ry1 = rect[2][1];
  const rimPad = Math.max(3, Math.round(3.0 * pxPerMm));
  const bx0 = Math.max(0, Math.ceil(rx0 + rimPad)), by0 = Math.max(0, Math.ceil(ry0 + rimPad));
  const bx1 = Math.min(w, Math.floor(rx1 - rimPad)), by1 = Math.min(h, Math.floor(ry1 - rimPad));
  if (bx1 - bx0 < 20 || by1 - by0 < 12) return [];

  // Require at least one bezel border >= 9 mm outside the key grid.
  const gx0 = Math.min(...keyBoxes.map((b) => b[0])), gy0 = Math.min(...keyBoxes.map((b) => b[1]));
  const gx1 = Math.max(...keyBoxes.map((b) => b[2])), gy1 = Math.max(...keyBoxes.map((b) => b[3]));
  const topMm = (gy0 - ry0) / pxPerMm, botMm = (ry1 - gy1) / pxPerMm;
  const leftMm = (gx0 - rx0) / pxPerMm, rightMm = (rx1 - gx1) / pxPerMm;
  if (Math.max(topMm, botMm, leftMm, rightMm) < 9.0) return [];

  // Precompute built 3D keycap footprints in case mm (origin at left/back) so decals that would
  // land under built keycaps or outside the built 3D case bezel are never emitted as ghost labels.
  const builtKeysMm = extentU && placed?.length ? (() => {
    const [el, eb] = extentU;
    return placed.map((k) => [
      (k.u[0] - el) * PITCH_MM - 1.0, (k.u[1] - eb) * PITCH_MM - 1.0,
      (k.u[0] + k.u[2] - el) * PITCH_MM + 1.0, (k.u[1] + k.u[3] - eb) * PITCH_MM + 1.0,
    ]);
  })() : null;

  // Mask out all keycap footprints (+3 mm margin) and any thin bezel strip < 9 mm.
  const keyPad = 3.0 * pxPerMm;
  const bw = bx1 - bx0, bh = by1 - by0;
  const allowed = new Uint8Array(bw * bh);
  for (let y = 0; y < bh; y++) {
    const py = by0 + y;
    const inTop = topMm >= 9.0 && py < gy0 - keyPad;
    const inBot = botMm >= 9.0 && py > gy1 + keyPad;
    for (let x = 0; x < bw; x++) {
      const px = bx0 + x;
      const inLeft = leftMm >= 9.0 && px < gx0 - keyPad;
      const inRight = rightMm >= 9.0 && px > gx1 + keyPad;
      if (inTop || inBot || inLeft || inRight) allowed[y * bw + x] = 1;
    }
  }
  const rs = [], gs = [], bs = [];
  for (let y = 0; y < bh; y += 2) {
    for (let x = 0; x < bw; x += 2) {
      if (!allowed[y * bw + x]) continue;
      const p = ((by0 + y) * w + (bx0 + x)) * 3;
      rs.push(flatRgb[p]); gs.push(flatRgb[p + 1]); bs.push(flatRgb[p + 2]);
    }
  }
  if (rs.length < 80) return [];
  const base = [median(rs), median(gs), median(bs)];
  const diff = new Uint8Array(bw * bh), dists = new Float32Array(bw * bh);
  for (let y = 0; y < bh; y++) {
    for (let x = 0; x < bw; x++) {
      const i = y * bw + x;
      if (!allowed[i]) continue;
      const p = ((by0 + y) * w + (bx0 + x)) * 3;
      const d = Math.hypot(flatRgb[p] - base[0], flatRgb[p + 1] - base[1], flatRgb[p + 2] - base[2]);
      dists[i] = d;
      if (d >= 56) diff[i] = 1;
    }
  }
  // Connected components on the bezel mask.
  const seen = new Uint8Array(bw * bh), decals = [];
  const pxPerMm2 = pxPerMm * pxPerMm;
  for (let i = 0; i < bw * bh; i++) {
    if (!diff[i] || seen[i]) continue;
    const stack = [i];
    seen[i] = 1;
    let x0 = bw, y0 = bh, x1 = 0, y1 = 0, count = 0, sumD = 0, touchesRim = false;
    while (stack.length) {
      const p = stack.pop(), y = Math.floor(p / bw), x = p % bw;
      if (x <= 1 || x >= bw - 2 || y <= 1 || y >= bh - 2) touchesRim = true;
      if (x < x0) x0 = x; if (x > x1) x1 = x;
      if (y < y0) y0 = y; if (y > y1) y1 = y;
      count++;
      sumD += dists[p];
      for (const q of [p - 1, p + 1, p - bw, p + bw]) {
        if (q < 0 || q >= bw * bh || seen[q] || !diff[q]) continue;
        const qx = q % bw;
        if (Math.abs(qx - x) > 1) continue;
        seen[q] = 1;
        stack.push(q);
      }
    }
    if (touchesRim) continue;
    const areaMm2 = count / pxPerMm2;
    const wMm = (x1 - x0 + 1) / pxPerMm + 2.0, hMm = (y1 - y0 + 1) / pxPerMm + 2.0;
    const meanD = sumD / count;
    if (areaMm2 < 20 || areaMm2 > 750 || wMm < 6 || hMm < 5 || wMm > 52 || hMm > 28 || meanD < 70) continue;
    const at = [bx0 + (x0 + x1) / 2, by0 + (y0 + y1) / 2], u = toUnits && extentU ? toUnits(at) : null;
    const cxMm = +(u ? (u[0] - extentU[0]) * PITCH_MM : (at[0] - rx0) / pxPerMm).toFixed(2);
    const cyBackMm = u ? (u[1] - extentU[1]) * PITCH_MM : (at[1] - ry0) / pxPerMm;
    const cyMm = +(caseMm[1] - cyBackMm).toFixed(2);
    if (builtKeysMm) {
      const dx0 = cxMm - wMm / 2, dx1 = cxMm + wMm / 2, dy0 = cyBackMm - hMm / 2, dy1 = cyBackMm + hMm / 2;
      if (dx0 < 1.0 || dx1 > caseMm[0] - 1.0 || dy0 < 1.0 || dy1 > caseMm[1] - 1.0) continue;
      if (builtKeysMm.some(([kx0, ky0, kx1, ky1]) => dx0 < kx1 && dx1 > kx0 && dy0 < ky1 && dy1 > ky0)) continue;
    }
    decals.push({ kind: "sticker", atMm: [cxMm, cyMm], sizeMm: [+wMm.toFixed(2), +hMm.toFixed(2)], score: meanD * Math.sqrt(areaMm2) });
  }
  return decals.sort((a, b) => b.score - a.score).slice(0, 3).map(({ score: _, ...d }) => d);
}

// Logos and lettering on the case's own surface between and beside the keys (HHKB's corner, over a TKL's arrows, over
// the numpad), which detectCaseDecals' strips leave out: ink on an even patch, letters nearer than 2.5 mm taken as one
// print, with even case all round it. Shadows and glare run into the keys or the rim, and are none of it.
export function detectGapDecals(flatRgb, w, h, rect, pxPerMm, caseMm, keyBoxes, extentU, placed, toUnits, taken = []) {
  if (!flatRgb || !rect || !pxPerMm || !extentU || !placed?.length || !toUnits) return [];
  const step = Math.max(1, Math.round(pxPerMm / 2)), mm = pxPerMm / step;                   // about 2 px per mm
  const x0 = Math.ceil(rect[0][0]), y0 = Math.ceil(rect[0][1]), x1 = Math.floor(rect[2][0]), y1 = Math.floor(rect[2][1]);
  const W = Math.floor((Math.min(w, x1) - Math.max(0, x0)) / step), H = Math.floor((Math.min(h, y1) - Math.max(0, y0)) / step);
  if (W < 40 || H < 20) return [];
  const ox = Math.max(0, x0), oy = Math.max(0, y0), rgb = new Float32Array(W * H * 3), open = new Uint8Array(W * H).fill(1);
  for (let y = 0; y < H; y++) for (let x = 0; x < W; x++) {
    for (let c = 0; c < 3; c++) {
      let t = 0;
      for (let j = 0; j < step; j++) for (let i = 0; i < step; i++) t += flatRgb[((oy + y * step + j) * w + ox + x * step + i) * 3 + c];
      rgb[(y * W + x) * 3 + c] = t / (step * step);
    }
    if (x < 3 * mm || y < 3 * mm || x >= W - 3 * mm || y >= H - 3 * mm) open[y * W + x] = 0;
  }
  for (const [kx0, ky0, kx1, ky1] of keyBoxes) {
    const a = Math.max(0, Math.floor((kx0 - ox) / step - 2 * mm)), b = Math.min(W, Math.ceil((kx1 - ox) / step + 2 * mm));
    const c = Math.max(0, Math.floor((ky0 - oy) / step - 2 * mm)), d = Math.min(H, Math.ceil((ky1 - oy) / step + 2 * mm));
    for (let y = c; y < d; y++) open.fill(0, y * W + a, y * W + Math.max(a, b));
  }
  const label = (mask, reach) => {                           // the mask's blobs: pixels within reach of each other
    const seen = new Uint8Array(W * H), out = [], r = Math.max(1, Math.round(reach));
    for (let i = 0; i < W * H; i++) {
      if (!mask[i] || seen[i]) continue;
      const list = [i];
      seen[i] = 1;
      for (let n = 0; n < list.length; n++) {
        const px = list[n] % W, py = (list[n] - px) / W;
        for (let dy = -r; dy <= r; dy++) for (let dx = -r; dx <= r; dx++) {
          const qx = px + dx, qy = py + dy, q = qy * W + qx;
          if (qx >= 0 && qy >= 0 && qx < W && qy < H && mask[q] && !seen[q]) { seen[q] = 1; list.push(q); }
        }
      }
      out.push(list);
    }
    return out;
  };
  const found = [], ink = new Uint8Array(W * H);
  for (const patch of label(open, 1)) {
    if (patch.length < 10 * 9 * mm * mm) continue;
    // The case round it as it lies there: each pixel against its own surroundings' median (a coarse grid, 6 mm cells).
    const cell = Math.max(4, Math.round(6 * mm)), cells = new Map();
    for (const i of patch) { const key = Math.floor(Math.floor(i / W) / cell) * 4096 + Math.floor((i % W) / cell); if (!cells.has(key)) cells.set(key, []); cells.get(key).push(i); }
    const meds = new Map();
    for (const key of cells.keys()) {
      const near = [];
      for (let dy = -2; dy <= 2; dy++) for (let dx = -2; dx <= 2; dx++) near.push(...(cells.get(key + dy * 4096 + dx) ?? []));
      meds.set(key, [0, 1, 2].map((c) => median(near.map((i) => rgb[i * 3 + c]))));
    }
    for (const [key, list] of cells) {
      const m = meds.get(key);
      for (const i of list) if (Math.hypot(rgb[i * 3] - m[0], rgb[i * 3 + 1] - m[1], rgb[i * 3 + 2] - m[2]) >= 38) ink[i] = 1;
    }
  }
  for (const blob of label(ink, 2.5 * mm)) {
    let a = W, b = 0, c = H, d = 0;
    for (const i of blob) { const x = i % W, y = (i - x) / W; a = Math.min(a, x); b = Math.max(b, x); c = Math.min(c, y); d = Math.max(d, y); }
    const bw = (b - a + 1) / mm, bh = (d - c + 1) / mm, fill = blob.length / ((b - a + 1) * (d - c + 1));
    if (bw < 7 || bw > 80 || bh < 2.5 || bh > 32 || blob.length < 8 * mm * mm || fill < 0.08 || fill > 0.75 || bh > 2.2 * bw) continue;
    // The ring round it (1 mm off, all open) is case of one colour, nothing of the print in it.
    const m = Math.max(1, Math.round(mm)), ring = [];
    let closed = 0, all = 0;
    for (let y = c - m; y <= d + m; y++) for (let x = a - m; x <= b + m; x++) {
      if (x > a - m && x < b + m && y > c - m && y < d + m) continue;
      all++;
      const i = y * W + x;
      if (x < 0 || y < 0 || x >= W || y >= H || !open[i]) closed++;
      else ring.push([rgb[i * 3], rgb[i * 3 + 1], rgb[i * 3 + 2]]);
    }
    if (closed > 0.04 * all) continue;
    const base = [0, 1, 2].map((k) => median(ring.map((p) => p[k]))), far = (p) => Math.hypot(p[0] - base[0], p[1] - base[1], p[2] - base[2]);
    if (ring.filter((p) => far(p) > 34).length > 0.06 * ring.length) continue;
    const strong = median(blob.map((i) => far([rgb[i * 3], rgb[i * 3 + 1], rgb[i * 3 + 2]])));
    if (strong < 50) continue;
    const u = toUnits([ox + (a + b + 1) / 2 * step, oy + (c + d + 1) / 2 * step]);
    const cx = (u[0] - extentU[0]) * PITCH_MM, cy = (u[1] - extentU[1]) * PITCH_MM, ww = bw + 2, hh = bh + 2;
    if (cx - ww / 2 < 1 || cx + ww / 2 > caseMm[0] - 1 || cy - hh / 2 < 1 || cy + hh / 2 > caseMm[1] - 1) continue;
    if (placed.some((k) => cx - ww / 2 < (k.u[0] + k.u[2] - extentU[0]) * PITCH_MM && cx + ww / 2 > (k.u[0] - extentU[0]) * PITCH_MM
        && cy - hh / 2 < (k.u[1] + k.u[3] - extentU[1]) * PITCH_MM && cy + hh / 2 > (k.u[1] - extentU[1]) * PITCH_MM)) continue;
    const at = [+cx.toFixed(2), +(caseMm[1] - cy).toFixed(2)];
    if (taken.some((t) => Math.abs(t.atMm[0] - at[0]) < (t.sizeMm[0] + ww) / 2 && Math.abs(t.atMm[1] - at[1]) < (t.sizeMm[1] + hh) / 2)) continue;
    found.push({ kind: "logo", atMm: at, sizeMm: [+ww.toFixed(2), +hh.toFixed(2)], score: strong * Math.sqrt(blob.length) });
  }
  return found.sort((p, q) => q.score - p.score).slice(0, 3).map(({ score: _, ...d }) => d);
}

// Full browser pass 2: aligner + fit + snap + per-key reads -> language, personal per-key cap & legend
// colours, stickers/novelties/artisans (photo-printed), wear/marks, rotary encoders, missing keycaps
// (+ real MX switch stem colour), media row icons, half-height top row, vivid case hue & case decals.
const MISSING_SURE = 0.80, FIT_TRUST = 0.45, PHOTO_TRUST = 0.55;
const STICKER_SURE = 0.68, CUSTOM_SURE = 0.62, REGULAR_CUSTOM_SURE = 0.78, WORN_SURE = 0.86, MARK_SURE = 0.68, ENCODER_SURE = 0.55, CORNER_ENCODER_SURE = 0.35, MAX_WORN_KEYS = 8;
const PRIME_ARTISAN_SLOTS = /^(ESC|F13)$/i;
const NAV_ARTISAN_SLOTS = /^(PRTSC|SCRLK|PAUSE|INS|DEL|DELETE|HOME|END|PGUP|PGDN|UP|DOWN|LEFT|RIGHT|ENTER|RETURN)$/i;
export async function readPassTwo(nets, image, job) {
  const { corners, keys, caseMm, extentU = null, caseColour = null, alphaCap = null, modCap = null, alphaLegend = null, iso = false, alternatives = [], placedInPhoto = null } = job;
  const times = {}, clock = (name, t) => { times[name] = Math.round(performance.now() - t); return performance.now(); };
  let t = performance.now();
  const picture = { width: image.width, height: image.height, data: image.data, step: 4 };
  const cornersPx = corners.map(([x, y]) => [x * image.width, y * image.height]);
  const frame = boardFrame(cornersPx, caseMm);
  const { tensor: canvas, flat, w: flatW, h: flatH } = boardCanvas(picture, frame, true);
  t = clock("canvas", t);
  const marks = peaks(await nets.heat(canvas));
  t = clock("aligner", t);
  const entries = keyEntries(keys), placed = entries.filter((k) => k.state !== "empty");
  const [g, share] = await fit(marks, placed.map((k) => k.centreU), frame.pxPerMm, { gpu: nets.place, start: placedInPhoto && mul(frame.hu, placedInPhoto) });
  t = clock("fit", t);
  const mac = await macLayout(nets, picture, cornersPx, frame, marks, alternatives, placed, g, share);
  t = clock("alternatives", t);
  if (mac) {                                                 // the whole pass again as that board
    const { ref, ...as } = mac;
    return { ...await readPassTwo(nets, image, { ...job, ...as, alternatives: [] }), layoutRef: ref };
  }
  if (!g) return { language: null, letters: [], accents: {}, legendColours: {}, isRainbowRgb: false, personal: {}, controls: [], mediaIcons: {}, missing: {}, stemColour: null, caseColour: null, extraBezelMm: null, caseDecals: [], halfRow: null, camera: null, marks: marks.length, share: 0, times };
  const offsets = snap(g, placed.map((k) => k.centreU), marks, frame.pxPerMm);
  const [, snapDist] = marks.length ? nearest(apply(g, placed.map((k) => k.centreU)), marks) : [[], placed.map(() => Infinity)];
  const keySnapped = Array.from(snapDist, (v) => v < 0.35 * PITCH_MM * frame.pxPerMm);
  // A row none of whose keys lies on one found in the photo, on a board that otherwise does (the F-row of another make's
  // case, a half key off): its crops are of the gaps and the case between, and their colours no cap's.
  const rowOf = (k) => Math.round(k.u[1] * 2), rowKeys = new Map();
  placed.forEach((k, i) => { const r = rowKeys.get(rowOf(k)) ?? [0, 0]; rowKeys.set(rowOf(k), [r[0] + (keySnapped[i] ? 1 : 0), r[1] + 1]); });
  const offRows = new Set(share >= 0.7 ? [...rowKeys].filter(([, [on, n]]) => n >= 6 && on <= n * 0.1).map(([r]) => r) : []);
  const halfRow = share >= FIT_TRUST ? topRow(g, placed, marks, PITCH_MM * frame.pxPerMm) : null;
  const back = inverse(frame.hu);
  let small = null;
  const half = () => (small ??= halved(picture));
  const isoSet = new Set(iso ? letterKeys(entries).map((k) => k.index) : []);
  const fSet = new Set(entries.filter((k) => /^F([1-9]|1[0-2])$/.test(k.layoutMain) || MEDIA_ICONS.includes(k.layoutMain)).map((k) => k.index));
  const iconIdx = MEDIA_ICONS.map((ic) => [ic, nets.keys.legend.indexOf(ic)]).filter(([, idx]) => idx >= 0);
  // Estimate 1u key size in original photo pixels: per-key cap colour / media icons work cleanly
  // down to 12 px (500-640 px web photos), while photo-printed stickers/custom/wear need >= 16 px.
  const midBox = placed.length ? capBox(g, placed[Math.floor(placed.length / 2)].u, offsets[Math.floor(placed.length / 2)]) : null;
  const keyPxInPhoto = midBox ? (() => {
    const q = apply(back, [[midBox[0], midBox[1]], [midBox[2], midBox[1]], [midBox[2], midBox[3]], [midBox[0], midBox[3]]]);
    return Math.min(Math.hypot(q[1][0] - q[0][0], q[1][1] - q[0][1]), Math.hypot(q[3][0] - q[0][0], q[3][1] - q[0][1]));
  })() : 0;
  // Detect Alice / split-unibody layouts with a wide center gap or rotated keys: require a tighter
  // aligner fit (>= 0.72) before overriding per-key colours, so mismatched curved boards don't pick
  // up dark shadow gaps as fake accent keys.
  const hasErgoGap = placed.some((k) => k.r) || (() => {
    const alphas = placed.filter((k) => ALPHA_ROLES.has(k.role));
    const byRow = new Map();
    for (const k of alphas) {
      const ry = Math.round(k.u[1] * 2);
      if (!byRow.has(ry)) byRow.set(ry, []);
      byRow.get(ry).push(k);
    }
    for (const row of byRow.values()) {
      row.sort((a, b) => a.u[0] - b.u[0]);
      for (let i = 1; i < row.length; i++) if (row[i].u[0] - (row[i - 1].u[0] + row[i - 1].u[2]) >= 1.6) return true;
    }
    return false;
  })();
  const scanAll = nets.backend === "webgpu" && share >= (hasErgoGap ? 0.72 : FIT_TRUST) && placed.length <= 125 && keyPxInPhoto >= 12;
  const photoPrintOk = share >= PHOTO_TRUST && keyPxInPhoto >= 16;
  const priority = (k) => (isoSet.has(k.index) ? 0 : fSet.has(k.index) ? 1 : /^(ESC|ENTER|RETURN|SPACE|BACKSPACE|TAB|UP|DOWN|LEFT|RIGHT|W|A|S|D|DEL|DELETE|INS|HOME|END|PGUP|PGDN)$/i.test(k.layoutMain) ? 2 : 3);
  const targets = (scanAll ? [...placed].sort((a, b) => priority(a) - priority(b)) : placed.filter((k) => isoSet.has(k.index)));
  const keyBudget = performance.now() + 8000;
  const letters = [], capReads = {}, faces = {}, legendReads = {}, mainReads = {}, fStyles = {}, missing = {}, personal = {}, keyOffsets = {}, backlitByKey = new Map(), litPrint = new Map();
  const allBoxes = [];
  placed.forEach((k, pi) => {
    keyOffsets[k.index] = [offsets[pi][0], offsets[pi][1]];
    allBoxes.push(capBox(g, k.u, offsets[pi]));
  });
  const markNames = nets.keys.marksNames ?? ["scratch", "stain", "discoloration", "dirt", "sticker", "shine"];
  const stickerIdx = markNames.indexOf("sticker");
  const baseAlphaChroma = alphaCap && /^#[0-9a-f]{6}$/i.test(alphaCap) ? chromaOf(parseRgb01(alphaCap)) : 0;
  // Identify top-right corner 1u key (frequent artisan slot on 65%/75% boards like FC660M/Keychron).
  const minY = Math.min(...placed.map((k) => k.u[1]));
  const topRowKeys = placed.filter((k) => k.u[1] <= minY + 0.6 && k.u[2] <= 1.25);
  const topRightIdx = topRowKeys.length ? topRowKeys.reduce((best, k) => (k.u[0] > best.u[0] ? k : best), topRowKeys[0]).index : -1;
  let stemColour = null;
  for (const k of targets) {
    if (!isoSet.has(k.index) && !fSet.has(k.index) && performance.now() > keyBudget) break;
    const pi = placed.indexOf(k);
    const box = allBoxes[pi];
    const crop = cutKey(picture, back, box, half);
    const res = await nets.readAll(crop);
    const [mainName, mainP, bestIdx, sumExp] = softmaxTop(res.main, nets.keys.legend);
    mainReads[k.index] = [mainName, mainP];
    if (isoSet.has(k.index)) letters.push({ ...k, box, read: { main: [mainName, mainP] } });
    // When global alignment is partial (share < 0.78, e.g. cropped/angled shots), only trust
    // per-key colour/state/personal crops that actually snapped to a detected keycap peak.
    const trustKey = share >= 0.78 || keySnapped[pi];
    if (scanAll && trustKey && res.cap) {
      capReads[k.index] = res.cap;
      if (!offRows.has(rowOf(k))) faces[k.index] = faceColour(crop);
      if (k.u[2] < 4.0 && k.u[3] <= 2.25 && lumOf(parseRgb01(res.cap)) < 0.40) {
        const led = sampleBrightLegend(crop);
        if (led) backlitByKey.set(k.index, led);
        const own = sampleLitPrint(crop);
        if (own) litPrint.set(k.index, own);
      }
    }
    if (scanAll && trustKey && res.legendColour) legendReads[k.index] = res.legendColour;
    if (scanAll && fSet.has(k.index)) {
      const st = {};
      const maxL = res.main[bestIdx];
      for (const [ic, idx] of iconIdx) st[ic] = Math.exp(res.main[idx] - maxL) / sumExp;
      fStyles[k.index] = st;
    }
    let isMissing = false;
    if (scanAll && trustKey && res.state) {
      const [stName, stP] = softmaxTop(res.state, nets.keys.stateNames);
      if ((stName === "cap-missing" || stName === "switch-missing") && stP >= MISSING_SURE) {
        missing[k.index] = stName;
        isMissing = true;
        if (stName === "cap-missing" && !stemColour) stemColour = sampleStemColour(crop);
      }
    }
    if (scanAll && trustKey && !isMissing) {
      const is1u = k.u[2] <= 1.25 && k.u[3] <= 1.25;
      const isSpace = k.u[2] >= 4.0 && k.u[3] <= 1.25;
      const isPrimeArtisan = is1u && (PRIME_ARTISAN_SLOTS.test(k.layoutMain) || k.index === topRightIdx || (k.u[0] <= 0.1 && k.u[1] <= minY + 0.1));
      const isNavArtisan = is1u && NAV_ARTISAN_SLOTS.test(k.layoutMain);
      const kindTop = res.kind ? softmaxTop(res.kind, nets.keys.kindNames) : null;
      const wornTop = res.worn ? softmaxTop(res.worn, [false, true]) : null;
      const stickerP = res.marks && stickerIdx >= 0 ? res.marks[stickerIdx] : 0;
      const activeMarks = [];
      if (res.marks) {
        for (let mi = 0; mi < markNames.length; mi++) {
          if (markNames[mi] !== "sticker" && markNames[mi] !== "shine" && res.marks[mi] >= MARK_SURE) activeMarks.push(markNames[mi]);
        }
      }
      const artisanVisual = (isPrimeArtisan || isNavArtisan) && !offRows.has(rowOf(k)) && (mainP < 0.44 || mainName === "?" || mainName === "")
        ? cropComplexity(crop, baseAlphaChroma) : null;
      const spaceVisual = isSpace && mainName === "<custom>" && mainP >= 0.45 && mainP < CUSTOM_SURE
        ? cropComplexity(crop, baseAlphaChroma).chJump >= 0.14 : false;
      const encProb = res.kind ? (() => {
        const idx = nets.keys.kindNames.indexOf("encoder");
        if (idx < 0) return 0;
        let m = -Infinity, s = 0;
        for (const v of res.kind) if (v > m) m = v;
        for (const v of res.kind) s += Math.exp(v - m);
        return Math.exp(res.kind[idx] - m) / s;
      })() : 0;
      const encThresh = k.index === topRightIdx ? CORNER_ENCODER_SURE : ENCODER_SURE;
      const capDistinct = res.cap && alphaCap && /^#[0-9a-f]{6}$/i.test(alphaCap)
        ? meanAbs3(parseRgb01(res.cap), parseRgb01(alphaCap)) >= 0.16 : false;
      const customThresh = (isPrimeArtisan || isNavArtisan || isSpace || capDistinct) ? CUSTOM_SURE : REGULAR_CUSTOM_SURE;
      if (is1u && encProb >= encThresh) {
        personal[k.index] = { kind: "encoder", p: pyRound(encProb, 3) };
      } else if (photoPrintOk && stickerP >= STICKER_SURE) {
        personal[k.index] = { kind: "sticker", p: pyRound(stickerP, 3), photoPrint: "full" };
      } else if (photoPrintOk && mainName === "<custom>" && mainP >= customThresh) {
        personal[k.index] = { kind: "custom", p: mainP, photoPrint: "full" };
      } else if (photoPrintOk && spaceVisual) {
        personal[k.index] = { kind: "custom", p: mainP, photoPrint: "full" };
      } else if (photoPrintOk && artisanVisual && (artisanVisual.chJump >= 0.16 || (isPrimeArtisan && artisanVisual.rgbStd >= 0.21))) {
        personal[k.index] = { kind: "custom", p: pyRound(1 - mainP, 3), photoPrint: "full" };
      } else if (photoPrintOk && wornTop && wornTop[0] === true && wornTop[1] >= WORN_SURE) {
        personal[k.index] = { kind: "worn", p: wornTop[1], photoPrint: "wear" };
      } else if (photoPrintOk && activeMarks.length) {
        personal[k.index] = { kind: "mark", marks: activeMarks, photoPrint: "wear" };
      }
    }
  }
  clock("keys", t);
  // If > MAX_WORN_KEYS keys look "worn", the board is almost certainly blank or side-printed (stealth), not worn.
  const wornIds = Object.entries(personal).filter(([, p]) => p.kind === "worn").map(([i]) => i);
  if (wornIds.length > MAX_WORN_KEYS) for (const i of wornIds) delete personal[i];
  // If >= 40% of alphanumeric keys have custom non-Latin/alien/icon graphics (e.g. DSA Drifter, Aurebesh,
  // pixel glyphs), promote remaining non-blank keys without strong Latin certainty so the whole set is cohesive.
  if (scanAll && photoPrintOk) {
    const alphaKeys = placed.filter((k) => ALPHA_ROLES.has(k.role) && k.u[2] <= 1.25 && k.u[3] <= 1.25 && !missing[k.index]);
    const customAlphas = alphaKeys.filter((k) => personal[k.index]?.photoPrint === "full").length;
    if (alphaKeys.length >= 20 && customAlphas / alphaKeys.length >= 0.40) {
      for (const k of placed) {
        if (missing[k.index] || personal[k.index] || k.u[2] >= 4.0) continue;
        const [, p] = mainReads[k.index] ?? ["", 0];
        if (p < 0.90) personal[k.index] = { kind: "custom", p: 0.75, photoPrint: "full" };
      }
    }
  }
  const colourResult = scanAll
    ? personalColours(capReads, legendReads, entries, alphaCap, modCap, alphaLegend, faces)
    : { caps: {}, legends: {}, refinedAlpha: null, refinedMod: null, refinedLegend: null, isBacklit: false, baseAlphaHex: null };
  let { caps: accents, legends: legendColours, refinedAlpha, refinedMod, refinedLegend, isBacklit, baseAlphaHex } = colourResult;
  if (offRows.size) {
    const groups = [refinedAlpha ?? alphaCap, refinedMod ?? modCap].filter((h) => /^#[0-9a-f]{6}$/i.test(h ?? "")).map(parseRgb01);
    for (const k of placed) {
      if (!accents[k.index] || !offRows.has(rowOf(k))) continue;
      const cap = parseRgb01(accents[k.index]);
      if (chromaOf(cap) < 0.25 && groups.every((v) => meanAbs3(v, cap) >= 0.03)) delete accents[k.index];
    }
  }
  // On low-resolution web photos (12-16 px per key), specular glare can mimic achromatic grey caps;
  // keep vivid chromatic accents (e.g. orange/red Esc) and drop low-chroma glare false positives.
  if (keyPxInPhoto < 16) {
    for (const [ki, hex] of Object.entries(accents)) {
      if (chromaOf(parseRgb01(hex)) < 0.14) delete accents[ki];
    }
  }
  // Detect monochrome AND rainbow / multi-zone RGB backlit dark keyboards directly from bright
  // chromatic LED pixels on dark keycaps (Razer green, ASUS ROG red, Ornata purple, or rainbow
  // waves like Ornata Chroma / Corsair K65 / SteelSeries Apex 7).
  let isRainbowRgb = false;
  const boostLed = (rgb) => {
    const peak = Math.max(rgb[0], rgb[1], rgb[2], 1e-4);
    const gain = peak < 0.92 ? Math.min(1.8, 0.92 / peak) : 1.0;
    return [Math.min(1, rgb[0] * gain), Math.min(1, rgb[1] * gain), Math.min(1, rgb[2] * gain)];
  };
  if (scanAll && backlitByKey.size >= 15 && baseAlphaHex && lumOf(parseRgb01(baseAlphaHex)) < 0.38) {
    const byIdx = new Map(placed.map((k) => [k.index, k]));
    const ledEntries = [...backlitByKey.entries()].map(([ki, rgb]) => [ki, rgb, byIdx.get(ki)?.centreU ?? [0, 0]]);
    const medLed = [0, 1, 2].map((ch) => median(ledEntries.map(([, p]) => p[ch])));
    const cvs = ledEntries.map(([, p]) => chromaVec(p));
    const medCh = [0, 1, 2].map((ch) => median(cvs.map((v) => v[ch])));
    const hueSpread = cvs.reduce((s, v) => s + meanAbs3(v, medCh), 0) / cvs.length;
    if (hueSpread >= 0.045) {
      const bMed = boostLed(medLed);
      refinedLegend = hexOf(bMed[0], bMed[1], bMed[2]);
      isBacklit = true;
      isRainbowRgb = true;
      // A key whose print is not seen: as the prints round it, where most keys' are seen, else as the glow round it.
      const around = litPrint.size >= 0.6 * placed.length ? [...litPrint].map(([ki, rgb]) => [ki, rgb, byIdx.get(ki)?.centreU ?? [0, 0]]) : ledEntries;
      for (const k of placed) {
        if (missing[k.index]) continue;
        if (litPrint.has(k.index)) {                         // its own print is seen: that, not its neighbourhood's
          const own = boostLed(litPrint.get(k.index));
          legendColours[k.index] = hexOf(own[0], own[1], own[2]);
          continue;
        }
        const [kx, ky] = k.centreU;
        let sr = 0, sg = 0, sb = 0, sw = 0;
        for (const [, rgb, [lx, ly]] of around) {
          const d2 = (kx - lx) * (kx - lx) + (ky - ly) * (ky - ly);
          if (d2 > 12.25) continue; // 3.5u radius
          const w = Math.exp(-d2 / (2 * 1.25 * 1.25));
          sr += rgb[0] * w; sg += rgb[1] * w; sb += rgb[2] * w; sw += w;
        }
        if (sw < 1e-4) {
          const near = around
            .map(([, rgb, [lx, ly]]) => [Math.hypot(kx - lx, ky - ly), rgb])
            .sort((a, b) => a[0] - b[0]).slice(0, 3);
          for (const [, rgb] of near) { sr += rgb[0]; sg += rgb[1]; sb += rgb[2]; sw += 1; }
        }
        const b = boostLed([sr / sw, sg / sw, sb / sw]);
        legendColours[k.index] = hexOf(b[0], b[1], b[2]);
      }
    } else if (chromaOf(medLed) >= 0.18) {
      const b = boostLed(medLed);
      refinedLegend = hexOf(b[0], b[1], b[2]);
      isBacklit = true;
    }
  }
  if (isBacklit && baseAlphaHex) {
    const baseRgb = parseRgb01(baseAlphaHex);
    const byIdx = new Map(placed.map((k) => [k.index, k]));
    for (const [idxStr, item] of Object.entries(personal)) {
      if (item.photoPrint !== "full") continue;
      const k = byIdx.get(Number(idxStr));
      if (!k || k.u[2] >= 4.0) continue; // keep branded backlit spacebars like "QUICK FIRE"
      const capHex = capReads[k.index];
      const sameDarkCap = capHex && meanAbs3(parseRgb01(capHex), baseRgb) < 0.16;
      if (sameDarkCap && (item.p ?? 0) < 0.94) delete personal[idxStr];
    }
    // Strip RGB underglow colour bleed & low-chroma glossy sheen falsely flagged as cap accents on
    // dark backlit boards, while preserving solid vivid accent caps (e.g. solid red Esc on blue RGB).
    for (const [idxStr, hex] of Object.entries(accents)) {
      const accRgb = parseRgb01(hex);
      const ch = chromaOf(accRgb);
      if (ch < 0.14 && lumOf(accRgb) < 0.65) { delete accents[idxStr]; continue; }
      if (lumOf(accRgb) >= 0.42) continue;
      const legHex = legendColours[Number(idxStr)] ?? refinedLegend;
      if (!legHex) continue;
      if (meanAbs3(chromaVec(accRgb), chromaVec(parseRgb01(legHex))) < 0.11) delete accents[idxStr];
    }
  }
  // Probe empty top-right & top-left corner slots (e.g. GMMK Pro 75% above Home, Keychron Q-series,
  // or left-side knob boards) for off-grid rotary knobs, built as 3D knurled encoders via features.controls.
  const controls = [];
  const probeEncoder = async (cx, cy) => {
    const encIdx = nets.keys.kindNames.indexOf("encoder");
    if (encIdx < 0) return 0;
    const crop = cutKey(picture, back, capBox(g, [cx, cy, 1, 1], [0, 0]), half);
    const res = await nets.readAll(crop);
    if (!res.kind) return 0;
    let m = -Infinity, s = 0;
    for (const v of res.kind) if (v > m) m = v;
    for (const v of res.kind) s += Math.exp(v - m);
    return Math.exp(res.kind[encIdx] - m) / s;
  };
  if (scanAll && share >= PHOTO_TRUST && !placed.some((k) => k.r)) {
    const gx0U = Math.min(...placed.map((k) => k.u[0]));
    const gx1U = Math.max(...placed.map((k) => k.u[0] + k.u[2]));
    const topOcc = placed.filter((k) => k.u[1] <= minY + 0.6);
    const topMinX = topOcc.length ? Math.min(...topOcc.map((k) => k.u[0])) : gx0U;
    const topMaxX = topOcc.length ? Math.max(...topOcc.map((k) => k.u[0] + k.u[2])) : gx1U;
    if (gx1U - topMaxX >= 0.8) {
      const xs = [];
      for (let x = topMaxX; x <= gx1U - 0.8; x += 1.0) xs.push(Math.min(x, gx1U - 1.0));
      let bestKnob = null;
      for (const cx of xs) {
        const ep = await probeEncoder(cx, minY);
        if (ep >= CORNER_ENCODER_SURE && (!bestKnob || ep > bestKnob.p)) {
          bestKnob = { kind: "knob", x: +(cx + 0.5).toFixed(3), y: +(minY + 0.5).toFixed(3), diameterMm: 17.5, p: pyRound(ep, 3) };
        }
      }
      if (bestKnob) {
        const { p: _, ...ctl } = bestKnob;
        controls.push(ctl);
      }
    }
    if (topMinX - gx0U >= 0.8) {
      const ep = await probeEncoder(gx0U, minY);
      if (ep >= CORNER_ENCODER_SURE) {
        controls.push({ kind: "knob", x: +(gx0U + 0.5).toFixed(3), y: +(minY + 0.5).toFixed(3), diameterMm: 17.5 });
      }
    }
    // Also probe empty >= 0.75u internal gaps on the right half of the top row (e.g. F12–PrtSc knob
    // slot on Keychron Q3 / Q6 / V3 / Ajazz TKL & fullsize boards) with the strict ENCODER_SURE bar.
    const sortedTop = [...topOcc].sort((a, b) => a.u[0] - b.u[0]);
    const midBoardX = gx0U + (gx1U - gx0U) * 0.45;
    for (let i = 1; i < sortedTop.length; i++) {
      const gapStart = sortedTop[i - 1].u[0] + sortedTop[i - 1].u[2];
      const gapEnd = sortedTop[i].u[0];
      if (gapStart >= midBoardX && gapEnd - gapStart >= 0.75) {
        const cx = (gapStart + gapEnd) / 2 - 0.5;
        const ep = await probeEncoder(cx, minY);
        if (ep >= ENCODER_SURE) {
          controls.push({ kind: "knob", x: +(cx + 0.5).toFixed(3), y: +(minY + 0.5).toFixed(3), diameterMm: 17.5 });
          break;
        }
      }
    }
  }
  const mediaIcons = scanAll ? mediaRowIcons(entries, fStyles) : {};
  const rim = share >= PHOTO_TRUST ? caseRim(flat, flatW, flatH, frame.rect, frame.pxPerMm, allBoxes) : null;
  const refinedCase = refineCaseColour(rim, caseColour, refinedAlpha ?? alphaCap, refinedMod ?? modCap);
  let caseSeen = null;                                       // what is told against the case (decals, below) keeps the reader's
  // The groups and the case beside the photo (asInPhoto), last: the caps' own colours above are told against the reader's.
  if (scanAll && share >= PHOTO_TRUST) {
    const white = photoWhite(picture), roleOf = new Map(entries.map((k) => [k.index, k.role ?? "other"]));
    const seen = (is) => {
      const f = Object.keys(faces).filter((i) => !accents[i] && !missing[i] && is(roleOf.get(Number(i)))).map((i) => faces[i]);
      return f.length >= 4 ? [0, 1, 2].map((c) => median(f.map((v) => v[c]))) : null;
    };
    const alphaNow = refinedAlpha ?? alphaCap, modNow = refinedMod ?? modCap;
    const faceA = seen((r) => ALPHA_ROLES.has(r)), faceM = seen((r) => r === "modifier") ?? seen((r) => PURE_MOD_ROLES.has(r));
    const alphaSeen = asInPhoto(alphaNow, faceA, white), modSeen = asInPhoto(modNow, faceM, white);
    for (const [i, hex] of Object.entries(accents)) {        // caps drawn in the other group's colour follow it
      if (alphaSeen && hex === alphaNow) accents[i] = alphaSeen;
      else if (modSeen && hex === modNow) accents[i] = modSeen;
    }
    refinedAlpha = alphaSeen ?? refinedAlpha;
    refinedMod = modSeen ?? refinedMod;
    if (rim && rim.maxBezelMm >= 4.5 && rim.lums.length >= 200 && !capsOnRim(rim.med, [faceA, faceM])) {
      const mid = median(rim.lums);
      if (median(rim.lums.map((l) => Math.abs(l - mid))) <= RIM_EVEN) caseSeen = asInPhoto(refinedCase ?? caseColour, rim.med, white);
      // A case a little tinted round caps of no tint is a lamp's or the desk's colour on its rim (ducky-one-2-sf-white-desk).
      if (caseSeen) {
        const ab = (hex) => toLab(parseRgb01(hex)).slice(1), [ca, cb] = ab(refinedCase ?? caseColour), [sa, sb] = ab(caseSeen);
        const gain = Math.hypot(sa, sb) - Math.hypot(ca, cb), caps = refinedAlpha ?? alphaCap;
        if (gain >= 6 && gain < 30 && /^#[0-9a-f]{6}$/i.test(caps ?? "") && Math.hypot(...ab(caps)) < 8) caseSeen = null;
      }
    }
  }
  // Detect genuine wide asymmetric case features (e.g. top LCD/equalizer forehead, right trackball
  // bay, left macro wing, or built-in chin >= 22 mm) by comparing the reader's photo corners against
  // the aligner-fitted keycap grid in layout units, then expand bezelMm and photo-print any rich
  // hardware features sitting on that expanded surface.
  let extraBezelMm = null;
  let activeExtentU = extentU;
  let activeCaseMm = caseMm;
  const wideDecals = [];
  if (share >= PHOTO_TRUST && extentU && placed.length >= 20 && !placed.some((k) => k.r)) {
    const gx0U = Math.min(...placed.map((k) => k.u[0]));
    const gy0U = Math.min(...placed.map((k) => k.u[1]));
    const gx1U = Math.max(...placed.map((k) => k.u[0] + k.u[2]));
    const gy1U = Math.max(...placed.map((k) => k.u[1] + k.u[3]));
    const cur = {
      left: (gx0U - extentU[0]) * PITCH_MM,
      top: (gy0U - extentU[1]) * PITCH_MM,
      right: (extentU[2] - gx1U) * PITCH_MM,
      bottom: (extentU[3] - gy1U) * PITCH_MM,
    };
    const ru = apply(inverse(g), frame.rect);
    const photoBezel = {
      left: (gx0U - Math.max(ru[0][0], ru[3][0])) * PITCH_MM,
      top: (gy0U - Math.max(ru[0][1], ru[1][1])) * PITCH_MM,
      right: (Math.min(ru[1][0], ru[2][0]) - gx1U) * PITCH_MM,
      bottom: (Math.min(ru[2][1], ru[3][1]) - gy1U) * PITCH_MM,
    };
    const refCaseHex = refinedCase ?? caseColour;
    const refCaseRgb = refCaseHex && /^#[0-9a-f]{6}$/i.test(refCaseHex)
      ? parseRgb01(refCaseHex).map((v) => v * 255)
      : null;
    // Sample a candidate expanded strip in flattened board coordinates: verify its border actually
    // matches the keyboard's case colour (rejecting desk/display-box/neighboring-board overhang)
    // and measure high-contrast hardware features (equalizer bars, clocks, screens, trackballs).
    const lumAt = (u, v) => {
      const [sx, sy] = apply(g, [[u, v]])[0], px = Math.round(sx), py = Math.round(sy);
      if (px < 0 || px >= flatW || py < 0 || py >= flatH) return null;
      const o = (py * flatW + px) * 3;
      return (0.2126 * flat[o] + 0.7152 * flat[o + 1] + 0.0722 * flat[o + 2]) / 255;
    };
    const inspectStrip = (u0, v0, u1, v1) => {
      const samples = [], border = [];
      const stepsX = 24, stepsY = 12;
      for (let iy = 0; iy <= stepsY; iy++) {
        const v = v0 + (v1 - v0) * (iy / stepsY);
        for (let ix = 0; ix <= stepsX; ix++) {
          const u = u0 + (u1 - u0) * (ix / stepsX);
          const [sx, sy] = apply(g, [[u, v]])[0];
          const px = Math.round(sx), py = Math.round(sy);
          if (px < 0 || px >= flatW || py < 0 || py >= flatH) continue;
          const o = (py * flatW + px) * 3;
          const rgb = [flat[o], flat[o + 1], flat[o + 2]];
          samples.push(rgb);
          if (ix === 0 || ix === stepsX || iy === 0 || iy === stepsY) border.push(rgb);
        }
      }
      if (samples.length < 40 || border.length < 12) return { matchesCase: false, contrast: 0 };
      const base = [0, 1, 2].map((c) => median(border.map((p) => p[c])));
      const matchesCase = !refCaseRgb || Math.hypot(base[0] - refCaseRgb[0], base[1] - refCaseRgb[1], base[2] - refCaseRgb[2]) <= 75;
      if (!matchesCase) return { matchesCase: false, contrast: 0 };
      let hi = 0;
      for (const p of samples) if (Math.hypot(p[0] - base[0], p[1] - base[1], p[2] - base[2]) >= 42) hi++;
      return { matchesCase: true, contrast: hi / samples.length };
    };
    const nextB = { ...cur };
    const expandedSides = [];
    const stripMeta = {};
    for (const side of ["left", "top", "right", "bottom"]) {
      const wideCand = photoBezel[side] >= cur[side] + 14 && photoBezel[side] >= 22 && photoBezel[side] <= 90;
      const topLogoCand = side === "top" && photoBezel.top >= cur.top + 5 && photoBezel.top >= 12 && photoBezel.top < 22;
      if (wideCand || topLogoCand) {
        const candMm = Math.min(68, Math.round(photoBezel[side]));
        const pad = 2 / PITCH_MM;
        const [u0, v0, u1, v1] = side === "top"
          ? [gx0U, gy0U - candMm / PITCH_MM + pad, gx1U, gy0U - pad]
          : side === "bottom"
            ? [gx0U, gy1U + pad, gx1U, gy1U + candMm / PITCH_MM - pad]
            : side === "right"
              ? [gx1U + pad, gy0U, gx1U + candMm / PITCH_MM - pad, gy1U]
              : [gx0U - candMm / PITCH_MM + pad, gy0U, gx0U - pad, gy1U];
        const info = inspectStrip(u0, v0, u1, v1);
        // A moderate 12-22 mm top forehead only expands when it genuinely carries a logo/badge/port bar.
        if (topLogoCand && (!info.matchesCase || info.contrast < 0.03)) continue;
        // Reject overhang that doesn't match the case colour, and reject huge blank asymmetric
        // left/right wings (e.g. desk/tray/adjacent keyboard) with zero hardware contrast.
        const oppSide = side === "left" ? "right" : side === "right" ? "left" : null;
        const blankSideWing = oppSide && candMm >= 28 && photoBezel[oppSide] < 18 && info.contrast < 0.05;
        if (!info.matchesCase || blankSideWing) continue;
        nextB[side] = candMm;
        expandedSides.push(side);
        stripMeta[side] = info;
      }
    }
    if (expandedSides.length) {
      extraBezelMm = { left: +nextB.left.toFixed(1), top: +nextB.top.toFixed(1), right: +nextB.right.toFixed(1), bottom: +nextB.bottom.toFixed(1) };
      activeExtentU = [gx0U - nextB.left / PITCH_MM, gy0U - nextB.top / PITCH_MM, gx1U + nextB.right / PITCH_MM, gy1U + nextB.bottom / PITCH_MM];
      activeCaseMm = [(activeExtentU[2] - activeExtentU[0]) * PITCH_MM, (activeExtentU[3] - activeExtentU[1]) * PITCH_MM];
      // Probe an expanded top forehead for rotary knobs (e.g. dual volume/EQ knobs on top-right bezel),
      // adjusting extraBezelMm.top so toRef() does not double-count the knob's top overhang.
      if (scanAll && expandedSides.includes("top") && nextB.top >= 22) {
        const topU = nextB.top / PITCH_MM;
        const cy = gy0U - Math.min(topU * 0.55, topU - 0.52);
        const foundKnobs = [];
        for (let cx = gx1U - 0.95; cx >= Math.max(gx0U, gx1U - 4.2); cx -= 0.75) {
          const ep = await probeEncoder(cx, cy - 0.5);
          if (ep >= ENCODER_SURE) foundKnobs.push({ x: cx + 0.5, y: cy, p: ep });
        }
        foundKnobs.sort((a, b) => b.p - a.p);
        const pickedKnobs = [];
        for (const cand of foundKnobs) {
          if (pickedKnobs.length >= 2) break;
          if (pickedKnobs.every((k) => Math.abs(k.x - cand.x) >= 1.1)) pickedKnobs.push(cand);
        }
        if (pickedKnobs.length) {
          const dMm = 17.5, ry = (dMm / PITCH_MM) / 2;
          let minKnobTop = gy0U;
          for (const k of pickedKnobs) {
            controls.push({ kind: "knob", x: +k.x.toFixed(3), y: +k.y.toFixed(3), diameterMm: dMm });
            minKnobTop = Math.min(minKnobTop, k.y - ry);
          }
          const knobExtraMm = Math.max(0, (gy0U - minKnobTop) * PITCH_MM);
          extraBezelMm.top = +Math.max(4, nextB.top - knobExtraMm).toFixed(1);
        }
      }
      const [Wmm, Dmm] = activeCaseMm;
      for (const side of expandedSides) {
        let cxMm, cyMm, wMm, hMm, u0, v0, u1, v1;
        if (side === "top") {
          wMm = Math.max(10, Wmm - 6); hMm = Math.max(8, nextB.top - 4);
          cxMm = Wmm / 2; cyMm = Dmm - nextB.top / 2;
          u0 = activeExtentU[0] + 3 / PITCH_MM; u1 = activeExtentU[2] - 3 / PITCH_MM;
          v0 = activeExtentU[1] + 2 / PITCH_MM; v1 = gy0U - 2 / PITCH_MM;
        } else if (side === "bottom") {
          wMm = Math.max(10, Wmm - 6); hMm = Math.max(8, nextB.bottom - 4);
          cxMm = Wmm / 2; cyMm = nextB.bottom / 2;
          u0 = activeExtentU[0] + 3 / PITCH_MM; u1 = activeExtentU[2] - 3 / PITCH_MM;
          v0 = gy1U + 2 / PITCH_MM; v1 = activeExtentU[3] - 2 / PITCH_MM;
        } else if (side === "right") {
          wMm = Math.max(8, nextB.right - 4); hMm = Math.max(10, Dmm - 6);
          cxMm = Wmm - nextB.right / 2; cyMm = Dmm / 2;
          u0 = gx1U + 2 / PITCH_MM; u1 = activeExtentU[2] - 2 / PITCH_MM;
          v0 = activeExtentU[1] + 3 / PITCH_MM; v1 = activeExtentU[3] - 3 / PITCH_MM;
        } else {
          wMm = Math.max(8, nextB.left - 4); hMm = Math.max(10, Dmm - 6);
          cxMm = nextB.left / 2; cyMm = Dmm / 2;
          u0 = activeExtentU[0] + 2 / PITCH_MM; u1 = gx0U - 2 / PITCH_MM;
          v0 = activeExtentU[1] + 3 / PITCH_MM; v1 = activeExtentU[3] - 3 / PITCH_MM;
        }
        const minContrast = (side === "top" && nextB.top < 22) ? 0.03 : 0.05;
        if (inspectStrip(u0, v0, u1, v1).contrast >= minContrast) {
          // The photo's F-row can lie a little above the layout's: its tops would be printed on the case as ghost legends. The
          // strip then ends above them, and right of the row (a logo, lamps) it is kept whole.
          if (side === "top") {
            const first = placed.filter((k) => k.u[1] < gy0U + 0.5), fRow = first.filter((k) => k.role === "function");
            const keysTop = fRow.length >= 8 ? keysInStrip(lumAt, first.map((k) => [k.u[0], k.u[0] + k.u[2]]), v0, v1) : null;
            if (keysTop != null && v1 - keysTop <= 0.9) {
              const above = (keysTop - v0) * PITCH_MM - 1.5, split = Math.max(...first.map((k) => k.u[0] + k.u[2])) + 0.2, beside = (u1 - split) * PITCH_MM;
              if (above >= 6 || beside >= 2 * PITCH_MM) {
                const at = (a, b, h) => ({ kind: "sticker", atMm: [+(((a + b) / 2 - activeExtentU[0]) * PITCH_MM).toFixed(2), +(cyMm + hMm / 2 - h / 2).toFixed(2)], sizeMm: [+((b - a) * PITCH_MM).toFixed(2), +h.toFixed(2)] });
                if (above >= 6) wideDecals.push(at(u0, beside >= 2 * PITCH_MM ? split : u1, above));
                if (beside >= 2 * PITCH_MM) wideDecals.push(at(split, u1, hMm));
                continue;
              }
            }
          }
          wideDecals.push({ kind: "sticker", atMm: [+cxMm.toFixed(2), +cyMm.toFixed(2)], sizeMm: [+wMm.toFixed(2), +hMm.toFixed(2)] });
        }
      }
    }
  }
  const unitsBack = inverse(g), toUnits = (p) => apply(unitsBack, [p])[0];
  const caseDecals = wideDecals.length
    ? wideDecals
    : (share >= PHOTO_TRUST ? detectCaseDecals(flat, flatW, flatH, frame.rect, frame.pxPerMm, activeCaseMm, allBoxes, activeExtentU, placed, toUnits) : []);
  if (share >= 0.78 && activeExtentU && !placed.some((k) => k.r)) caseDecals.push(...detectGapDecals(flat, flatW, flatH, frame.rect, frame.pxPerMm, activeCaseMm, allBoxes, activeExtentU, placed, toUnits, caseDecals));
  const camera = share >= PHOTO_TRUST && activeExtentU
    ? { type: "homography", g, back, extentU: activeExtentU, pitchMm: PITCH_MM, imagePx: [image.width, image.height], keyOffsets }
    : null;
  return {
    language: iso ? languageFromLetters(letters) : null,
    letters, accents, legendColours, isRainbowRgb, refinedAlpha, refinedMod, refinedLegend, personal, controls, mediaIcons, missing, stemColour, caseColour: caseSeen ?? refinedCase, extraBezelMm, caseDecals, halfRow, camera,
    marks: marks.length, share, times,
  };
}

export function applyPassTwo(description, passTwo, expandFn, library) {
  const accents = passTwo.accents ?? {};
  const legendColours = passTwo.legendColours ?? {};
  const personal = passTwo.personal ?? {};
  const controls = passTwo.controls ?? [];
  const mediaIcons = passTwo.mediaIcons ?? {};
  const missing = passTwo.missing ?? {};
  const caseDecals = passTwo.caseDecals ?? [];
  const hasAccents = Object.keys(accents).length > 0;
  const hasLegCol = Object.keys(legendColours).length > 0;
  const hasPersonal = Object.keys(personal).length > 0;
  const hasControls = controls.length > 0;
  const hasMedia = Object.keys(mediaIcons).length > 0;
  const hasMissing = Object.keys(missing).length > 0;
  const hasDecals = caseDecals.length > 0;
  const hasBezel = Boolean(passTwo.extraBezelMm);
  const hasCaseCol = Boolean(passTwo.caseColour);
  const hasWayCol = Boolean(passTwo.refinedAlpha || passTwo.refinedMod || passTwo.refinedLegend);
  const hasHalf = Boolean(passTwo.halfRow?.due);
  if (passTwo.layoutRef) description = { ...description, layout: { ...description.layout, ref: passTwo.layoutRef } };
  const [expanded] = expandFn(description, library);
  const hasBadSpace = expanded.keys.some((k) => (k.w ?? 1) >= 4 && k.legend?.main === "Alt Gr");
  // Layouts like catalog:commodore-64 hardcode per-key colour.cap on every key (e.g. brown C64 caps),
  // which would clobber photos of light-keycap variants (Commodore SX-64, C64C) and leave unreadable
  // dark-on-dark legends. When the library hardcodes >= 85% of keys and clearly disagrees with the
  // photo's alphaCap, replace the majority hardcoded cap with the photo's alpha colour and let the
  // minority hardcoded group (e.g. C64/SX-64 F1-F8) inherit the photo's modifier colour.
  const photoAlphaHex = passTwo.refinedAlpha ?? description.keycaps?.colourway?.alpha?.cap ?? null;
  let libMajCap = null;
  if ((!description.keys?.length || description.keysMode === "patch")
      && photoAlphaHex && /^#[0-9a-f]{6}$/i.test(photoAlphaHex) && expanded.keys.length >= 20) {
    const capCounts = new Map();
    let withCap = 0;
    for (const k of expanded.keys) {
      const c = k.colour?.cap;
      if (typeof c === "string" && /^#[0-9a-f]{6}$/i.test(c)) {
        const lc = c.toLowerCase();
        capCounts.set(lc, (capCounts.get(lc) ?? 0) + 1);
        withCap++;
      }
    }
    if (withCap >= expanded.keys.length * 0.85 && capCounts.size) {
      let bestHex = null, bestN = 0;
      for (const [h, n] of capCounts) if (n > bestN) { bestN = n; bestHex = h; }
      if (bestHex && meanAbs3(parseRgb01(bestHex), parseRgb01(photoAlphaHex)) >= 0.22) libMajCap = bestHex;
    }
  }
  const hasLibCapOverride = Boolean(libMajCap);
  const checkLowContrast = (capHex, legHex, thresh = 0.20) => {
    if (!capHex || !legHex || !/^#[0-9a-f]{6}$/i.test(capHex) || !/^#[0-9a-f]{6}$/i.test(legHex)) return null;
    const capRgb = parseRgb01(capHex), legRgb = parseRgb01(legHex);
    if (chromaOf(legRgb) >= 0.20) return null; // preserve chromatic backlit legends
    const capLum = lumOf(capRgb), legLum = lumOf(legRgb);
    if (Math.abs(capLum - legLum) >= thresh) return null;
    return capLum >= 0.48 ? "#1e2022" : "#f2f2f0";
  };
  const baseWay = expanded.keycaps?.colourway ?? {};
  const hasLowContrast = Boolean(
    checkLowContrast(passTwo.refinedAlpha ?? baseWay.alpha?.cap, passTwo.refinedLegend ?? baseWay.alpha?.legend)
    || checkLowContrast(passTwo.refinedMod ?? baseWay.modifier?.cap, passTwo.refinedLegend ?? baseWay.modifier?.legend ?? baseWay.alpha?.legend),
  );
  if (!hasAccents && !hasLegCol && !hasPersonal && !hasControls && !hasMedia && !hasMissing && !hasDecals && !hasBezel && !hasCaseCol && !hasWayCol && !hasHalf && !hasBadSpace && !hasLibCapOverride && !hasLowContrast) {
    return { description, changed: Boolean(passTwo.layoutRef), needsPhoto: false, summary: "" };
  }
  const next = JSON.parse(JSON.stringify(expanded));
  // Fix 96% layout spacebars mis-tagged as "Alt Gr" in layouts.json.
  for (const k of next.keys) {
    if ((k.w ?? 1) >= 4 && k.legend?.main === "Alt Gr") {
      k.legend = { ...(k.legend ?? {}), main: "" };
      k.role = "space";
    }
  }
  if (hasCaseCol) next.case = { ...(next.case ?? {}), colour: passTwo.caseColour };
  if (hasBezel) next.case = { ...(next.case ?? {}), bezelMm: { ...(next.case?.bezelMm ?? {}), ...passTwo.extraBezelMm } };
  if (hasWayCol) {
    const way = { ...(next.keycaps?.colourway ?? {}) };
    if (passTwo.refinedAlpha) way.alpha = { ...(way.alpha ?? {}), cap: passTwo.refinedAlpha };
    if (passTwo.refinedMod) way.modifier = { ...(way.modifier ?? {}), cap: passTwo.refinedMod };
    if (passTwo.refinedLegend) {
      way.alpha = { ...(way.alpha ?? {}), legend: passTwo.refinedLegend };
      way.modifier = { ...(way.modifier ?? {}), legend: passTwo.refinedLegend };
    }
    next.keycaps = { ...(next.keycaps ?? {}), colourway: way };
  }
  if (hasLibCapOverride) {
    const activeAlpha = next.keycaps?.colourway?.alpha?.cap ?? photoAlphaHex;
    for (const k of next.keys) {
      const c = k.colour?.cap;
      if (typeof c !== "string") continue;
      if (c.toLowerCase() === libMajCap) {
        if (ALPHA_ROLES.has(k.role ?? "other") || k.role === "space") {
          delete k.colour.cap;
          if (!Object.keys(k.colour).length) delete k.colour;
        } else {
          k.colour = { ...k.colour, cap: activeAlpha };
        }
      } else {
        delete k.colour.cap;
        if (!Object.keys(k.colour).length) delete k.colour;
      }
    }
  }
  {
    const way = next.keycaps?.colourway ?? {};
    const fixAlphaLeg = checkLowContrast(way.alpha?.cap, way.alpha?.legend);
    if (fixAlphaLeg) {
      next.keycaps = { ...(next.keycaps ?? {}), colourway: { ...way, alpha: { ...way.alpha, legend: fixAlphaLeg } } };
    }
    const w2 = next.keycaps?.colourway ?? {};
    const fixModLeg = checkLowContrast(w2.modifier?.cap, w2.modifier?.legend ?? w2.alpha?.legend);
    if (fixModLeg) {
      next.keycaps = { ...(next.keycaps ?? {}), colourway: { ...w2, modifier: { ...w2.modifier, legend: fixModLeg } } };
    }
  }
  if (hasHalf && !next.keys.some((k) => k.r)) {
    const y0 = passTwo.halfRow.y;
    for (const k of next.keys) {
      const y = k.y ?? 0;
      if (Math.abs(y - y0) < 1e-3 && (k.h ?? 1) === 1) k.h = 0.5;
      else if (y >= y0 + 1 - 1e-3) k.y = +(y - 0.5).toFixed(4);
    }
  }
  if (hasAccents) {
    const way = next.keycaps?.colourway ?? {};
    for (const [idx, colour] of Object.entries(accents)) {
      const k = next.keys[Number(idx)];
      if (!k) continue;
      k.colour = { ...(k.colour ?? {}), cap: colour };
      // Ensure readable legend contrast when a bright accent (e.g. yellow Esc/Enter) sits on a dark board
      // or a dark accent sits on a light board, unless the key already has an explicit per-key legend colour.
      if (!legendColours[idx] && /^#[0-9a-f]{6}$/i.test(colour)) {
        const isAlpha = ALPHA_ROLES.has(k.role ?? "other");
        const inhLeg = k.colour.legend ?? (isAlpha ? way.alpha?.legend : (way.modifier?.legend ?? way.alpha?.legend));
        if (inhLeg && /^#[0-9a-f]{6}$/i.test(inhLeg)) {
          const capLum = lumOf(parseRgb01(colour)), legLum = lumOf(parseRgb01(inhLeg));
          if (Math.abs(capLum - legLum) < 0.28) {
            k.colour.legend = capLum >= 0.50 ? "#1e2022" : "#f2f2f0";
          }
        }
      }
    }
  }
  if (hasLegCol) {
    for (const [idx, colour] of Object.entries(legendColours)) {
      const k = next.keys[Number(idx)];
      if (k) k.colour = { ...(k.colour ?? {}), legend: colour };
    }
  }
  if (hasMedia) {
    for (const [idx, icon] of Object.entries(mediaIcons)) {
      const k = next.keys[Number(idx)];
      if (!k) continue;
      const leg = { ...(k.legend ?? {}) };
      if (leg.main) leg.extra = [leg.main, ...(leg.extra ?? []).filter((e) => e !== leg.main)].slice(0, 8);
      leg.main = icon;
      leg.layout = "fkey";
      k.legend = leg;
    }
  }
  if (hasMissing) {
    for (const [idx, st] of Object.entries(missing)) {
      const k = next.keys[Number(idx)];
      if (k) k.state = st;
    }
    if (passTwo.stemColour) next.switches = { ...(next.switches ?? {}), stemColour: passTwo.stemColour };
  }
  let nStickers = 0, nCustom = 0, nWorn = 0, nEncoders = 0, needsPhoto = false;
  if (hasPersonal) {
    for (const [idx, item] of Object.entries(personal)) {
      const k = next.keys[Number(idx)];
      if (!k || k.state === "cap-missing" || k.state === "switch-missing") continue;
      if (item.kind === "encoder") {
        k.kind = "encoder";
        nEncoders++;
      } else if (item.kind === "sticker") {
        k.marks = [...(k.marks ?? []), { kind: "sticker" }];
        k.photoPrint = "full";
        nStickers++;
        needsPhoto = true;
      } else if (item.kind === "custom") {
        k.capSwap = { ...(k.capSwap ?? {}), kind: "other-set" };
        k.photoPrint = "full";
        nCustom++;
        needsPhoto = true;
      } else if (item.kind === "worn") {
        k.legend = { ...(k.legend ?? {}), worn: true };
        k.photoPrint = "wear";
        nWorn++;
        needsPhoto = true;
      } else if (item.kind === "mark" && item.marks?.length) {
        k.marks = [...(k.marks ?? []), ...item.marks.map((kind) => ({ kind }))];
        k.photoPrint = "wear";
        nWorn++;
        needsPhoto = true;
      }
    }
  }
  if (hasControls) {
    next.features = { ...(next.features ?? {}), controls: [...(next.features?.controls ?? []), ...controls] };
    nEncoders += controls.length;
  }
  if (hasDecals && passTwo.camera) {
    next.case = { ...(next.case ?? {}), decals: [...(next.case?.decals ?? []), ...caseDecals] };
    needsPhoto = true;
  }
  // Concise Swedish summary of personal details spotted automatically on the user's keyboard.
  const bits = [];
  const nAcc = Object.keys(accents).length;
  const nLeg = Object.keys(legendColours).length;
  const nMiss = Object.keys(missing).length;
  if (nMiss) bits.push(nMiss === 1 ? "1 saknad tangent" : `${nMiss} saknade tangenter`);
  if (nEncoders) bits.push(nEncoders === 1 ? "1 vred" : `${nEncoders} vred`);
  if (nStickers) bits.push(nStickers === 1 ? "1 klistermärke" : `${nStickers} klistermärken`);
  if (caseDecals.length) bits.push(caseDecals.length === 1 ? "1 tryck på höljet" : `${caseDecals.length} tryck på höljet`);
  if (nCustom) bits.push(nCustom === 1 ? "1 specialtangent" : `${nCustom} specialtangenter`);
  if (passTwo.isRainbowRgb) bits.push("RGB-belysning");
  if (nAcc) bits.push(nAcc === 1 ? "1 egen färg" : `${nAcc} egna färger`);
  else if (!passTwo.isRainbowRgb && nLeg) bits.push(nLeg === 1 ? "1 färgat tryck" : `${nLeg} färgade tryck`);
  if (nWorn) bits.push(nWorn === 1 ? "1 sliten tangent" : `${nWorn} slitna tangenter`);
  return { description: next, changed: true, needsPhoto, summary: bits.slice(0, 3).join(" · ") };
}
