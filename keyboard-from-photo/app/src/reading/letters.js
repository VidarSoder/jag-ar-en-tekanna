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

// The key reader's main legend: 3×96×96 in 0..1 (a key's crop) -> the legend's logits.
export function keysNet(graph, weights) {
  const { W, stage } = stages(weights);
  const e = graph.encoder;
  return {
    run: graph.run, legend: graph.legend,
    // The body's channel means (what the GPU gives back too).
    features(rgb) {
      let t = stage(normalised(graph, rgb, graph.crop, graph.crop), blocksOf(e.s4));
      for (const s of ["s8", "s16", "s32"]) t = stage(t, e[s]);
      const n = t.h * t.w, pooled = new Float32Array(t.c);
      for (let c = 0; c < t.c; c++) { let s = 0; for (let i = c * n; i < (c + 1) * n; i++) s += t.data[i]; pooled[c] = s / n; }
      return pooled;
    },
    head(pooled) {
      const m = graph.main, w = W(m.w), b = W(m.b), out = new Float32Array(m.cout);
      for (let o = 0; o < m.cout; o++) { let s = b[o]; for (let i = 0; i < m.cin; i++) s += w[o * m.cin + i] * pooled[i]; out[o] = s; }
      return out;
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

export async function createLetterNets(alignerGraph, alignerWeights, keysGraph, keysWeights, { gpu = true } = {}) {
  const aligner = alignerNet(alignerGraph, alignerWeights), keys = keysNet(keysGraph, keysWeights);
  const [onGpu, keysOnGpu, placeOnGpu] = gpu ? await Promise.all([alignerGpu(alignerGraph, alignerWeights), keysGpu(keysGraph, keysWeights), createPlaceGpu()]) : [];
  const [cw, ch] = alignerGraph.canvas;
  // One run of each on nothing, so the GPU has made its pipelines before the first photo (the worker loads these
  // while the page builds the first reading).
  await Promise.all([onGpu?.run(new Float32Array(3 * ch * cw)), keysOnGpu?.run(new Float32Array(3 * keysGraph.crop * keysGraph.crop)),
    placeOnGpu?.maxima([64, 64], [1], [[0, 0]], [[[0, 0]]])]).catch((err) => console.warn("WebGPU's first run failed", err));
  return {
    keys, backend: onGpu ? "webgpu" : "javascript", place: placeOnGpu ?? null,
    // A key's crop (3×96×96 in 0..1) -> its main legend's logits.
    async read(rgb) {
      if (keysOnGpu && !keysOnGpu.lost) {
        try {
          const [pooled] = await keysOnGpu.run(rgb);
          return keys.head(pooled);
        } catch (err) {
          console.warn("WebGPU failed for the key reader, using JavaScript", err);
        }
      }
      return keys.forward(rgb);
    },
    async heat(rgb) {
      if (onGpu && !onGpu.lost) {
        const [data] = await onGpu.run(rgb);
        return { c: 1, h: Math.ceil(ch / STRIDE), w: Math.ceil(cw / STRIDE), data };
      }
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
export function boardCanvas(picture, frame) {
  const [w, h] = frame.size, back = inverse(frame.hu), m = back.map((r) => r.map((v) => v / back[2][2]));
  const flat = perspective(picture, w, h, m);
  const [cw, ch] = CANVAS, rgb = new Uint8ClampedArray(cw * ch * 3).fill(128);
  for (let y = 0; y < Math.min(h, ch); y++) rgb.set(flat.subarray(y * w * 3, y * w * 3 + Math.min(w, cw) * 3), y * cw * 3);
  return planes(rgb, cw, ch);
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

// The FFT correlation of _place, summed directly: each layout cell's distance to each mark cell, as a Gaussian of the
// same sigma round it (the FFT's blur), on the same wrapped grid; the first highest cell, as numpy's argmax finds it.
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

export async function fit(marks, centresU, pxPerMm, { tolerance = 0.3, gpu = null } = {}) {
  const pitch = PITCH_MM * pxPerMm;
  if (marks.length < 4) return [null, 0];
  const low = [0, 1].map((a) => Math.min(...centresU.map((p) => p[a])));
  const u = centresU.map(([x, y]) => [x - low[0], y - low[1]]);
  const start = await place(marks, u, pitch, gpu);
  let best = [-1, null];
  for (const dx of [-1, 0, 1]) {
    for (const dy of [-1, 0, 1]) {
      let g = mul(start, [[1, 0, dx], [0, 1, dy], [0, 0, 1]]);
      let [j, d] = nearest(apply(g, u), marks);
      const held = u.filter((_, i) => d[i] < 0.25 * pitch);
      if (held.length < 6) continue;
      const middle = [0, 1].map((a) => held.reduce((s, p) => s + p[a], 0) / held.length);
      for (const radius of [5, 9, 14, 99]) {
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
  r: k.r ?? 0, layoutMain: k.legend?.main ?? "", state: k.state ?? "complete" }));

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
