// The reader, run in plain JavaScript: which keyboard a photo shows, in the names of a keyboard/1
// description, its colours and the corners of its case. The network is training/reader/model.py
// (MobileNetV3-Large, a decoder for the corner heat maps, a head per vocab list and one for the
// colours); training/reader/export-js.py writes its layers (model.json, with the vocab lists it was
// trained on) and weights (model.bin). The layers run as the mug part's cut-out does
// (mug-from-photo/app/src/reading/cutout-net.js, whose convolution and squeeze-and-excitation this
// follows), so no general model runtime is shipped. tests/reader-in-javascript.test.mjs checks it
// gives PyTorch's answer. Tensors are { c, h, w, data: Float32Array } in channel, row, column order.
//
//   const net = await createReader(graph, modelWeights(graph, buffer));   // on the GPU where it can
//   const reading = await readPhoto(net, { width, height, data });       // RGBA pixels -> picked, sure, colours, corners

import { pyRound } from "../building/python-numbers.js";
import { createReaderGpu } from "./reader-gpu.js";

// A model's weights as floats, from its .bin: float32 as stored, or float16 widened here.
export function modelWeights(graph, buffer) {
  if (graph.dtype !== "float16") return new Float32Array(buffer);
  const half = new Uint16Array(buffer), out = new Float32Array(half.length);
  for (let i = 0; i < half.length; i++) {
    const h = half[i], sign = h & 0x8000 ? -1 : 1, e = (h >> 10) & 0x1f, m = h & 0x3ff;
    out[i] = sign * (e === 0 ? m * 2 ** -24 : e === 31 ? (m ? NaN : Infinity) : (1 + m / 1024) * 2 ** (e - 15));
  }
  return out;
}

export function createReaderNet(graph, weights) {
  const W = (ref) => weights.subarray(ref[0], ref[0] + ref[1]);
  const runLayer = (t, l) => (l.op === "conv" ? conv(t, l, W(l.w), W(l.b)) : squeezeExcite(t, l, W));
  const runStage = (t, blocks) => {
    for (const b of blocks) {
      let y = t;
      for (const l of b.layers) y = runLayer(y, l);
      if (b.residual) for (let i = 0; i < y.data.length; i++) y.data[i] += t.data[i];
      t = y;
    }
    return t;
  };
  const runSeparable = (t, [dw, pw]) => conv(conv(t, dw, W(dw.w), W(dw.b)), pw, W(pw.w), W(pw.b));
  const linear = (x, l, act = null) => {
    const w = W(l.w), b = W(l.b), out = new Float32Array(l.cout);
    for (let o = 0; o < l.cout; o++) {
      let s = b[o];
      for (let i = 0; i < l.cin; i++) s += w[o * l.cin + i] * x[i];
      out[o] = act === "hardswish" ? (s <= -3 ? 0 : s >= 3 ? s : s * (s + 3) / 6) : s;
    }
    return out;
  };
  return {
    input: graph.input, vocab: graph.vocab, colourNames: graph.colourNames, mechanism: graph.mechanism, refForm: graph.refForm, run: graph.run,
    backend: "javascript",
    // rgb: Float32Array, 3×H×W in 0..1. Returns the last stage's channel means and the pixel maps
    // (the mask, then the corners' heat maps, at a stride of 2).
    features(rgb, h, w) {
      const x = { c: 3, h, w, data: new Float32Array(rgb.length) };
      for (let c = 0; c < 3; c++) for (let i = 0; i < h * w; i++) x.data[c * h * w + i] = (rgb[c * h * w + i] - graph.mean[c]) / graph.std[c];
      const e = graph.encoder, d = graph.decoder;
      const f2 = runStage(x, blocksOf(e.s2)), f4 = runStage(fromInput(e.s4) ? x : f2, blocksOf(e.s4));
      const f8 = runStage(f4, blocksOf(e.s8)), f16 = runStage(f8, blocksOf(e.s16)), f32 = runStage(f16, blocksOf(e.s32));
      let y = runSeparable(f16, d.up16);
      y = runSeparable(concat(resize(y, f8.h, f8.w), f8), d.up8);
      y = runSeparable(concat(resize(y, f4.h, f4.w), f4), d.up4);
      y = runSeparable(concat(resize(y, f2.h, f2.w), f2), d.up2);
      const pix = conv(y, graph.pixels, W(graph.pixels.w), W(graph.pixels.b));
      const pooled = new Float32Array(f32.c), n = f32.h * f32.w;
      for (let c = 0; c < f32.c; c++) { let s = 0; for (let i = c * n; i < (c + 1) * n; i++) s += f32.data[i]; pooled[c] = s / n; }
      return [pooled, pix, f32];
    },
    // The heads, from the pooled features and the pixel maps: the names' logits per head, the
    // colours (sRGB 0..1, one [r, g, b] per colour name) and the four corners (shares of width and height).
    heads(pooled, pix, f32) {
      if (graph.heads === "keyboard") pooled = overKeyboard(pooled, pix, f32);
      const g = linear(pooled, graph.trunk, "hardswish");
      const names = Object.fromEntries(Object.entries(graph.names).map(([k, head]) => [k, linear(g, head)]));
      const raw = linear(g, graph.colours);
      const colours = graph.colourNames.map((_, k) => [0, 1, 2].map((ch) => 1 / (1 + Math.exp(-raw[k * 3 + ch]))));
      return { names, colours, corners: softArgmax(pix, 1), mask: pix };
    },
    forward(rgb, h, w) {
      return this.heads(...this.features(rgb, h, w));
    },
  };
}

// The reader on the GPU where WebGPU runs (reader-gpu.js), else in JavaScript; forward resolves.
export async function createReader(graph, weights, { gpu = true } = {}) {
  const net = createReaderNet(graph, weights);
  const onGpu = gpu ? await createReaderGpu(graph, weights) : null;
  if (!onGpu) return { ...net, forward: async (rgb, h, w) => net.forward(rgb, h, w) };
  return {
    ...net, backend: "webgpu",
    get lost() { return onGpu.lost; },
    async forward(rgb, h, w) {
      if (h !== onGpu.input || w !== onGpu.input || onGpu.lost) return net.forward(rgb, h, w);
      try {
        const [pooled, pix, last] = await onGpu.run(rgb);
        return net.heads(pooled, { ...onGpu.pixels, data: pix }, last && { ...onGpu.last, data: last });
      } catch (err) {
        console.warn("WebGPU failed for the reader, using JavaScript", err);
        return net.forward(rgb, h, w);
      }
    },
  };
}

// An encoder stage: its blocks, and whether it starts from the photo (RepViT's stride-4 stage) or the stage before.
const blocksOf = (s) => (Array.isArray(s) ? s : s.blocks);
const fromInput = (s) => !Array.isArray(s) && s.from === "input";

// heads "keyboard": the last stage's means over the whole photo, then over the keyboard, each pixel weighted by
// the model's own mask (its sigmoid, area-averaged down to the last stage), as model.py does.
function overKeyboard(pooled, pix, f32) {
  const n = f32.h * f32.w, weight = new Float32Array(n);
  for (let y = 0; y < f32.h; y++) {
    const y0 = Math.floor(y * pix.h / f32.h), y1 = Math.ceil((y + 1) * pix.h / f32.h);
    for (let x = 0; x < f32.w; x++) {
      const x0 = Math.floor(x * pix.w / f32.w), x1 = Math.ceil((x + 1) * pix.w / f32.w);
      let s = 0;
      for (let yy = y0; yy < y1; yy++) for (let xx = x0; xx < x1; xx++) s += 1 / (1 + Math.exp(-pix.data[yy * pix.w + xx]));
      weight[y * f32.w + x] = s / ((y1 - y0) * (x1 - x0));
    }
  }
  let total = 0;
  for (const v of weight) total += v;
  total = Math.max(total, 1e-3);
  const out = new Float32Array(2 * f32.c);
  out.set(pooled);
  for (let c = 0; c < f32.c; c++) { let s = 0; for (let i = 0; i < n; i++) s += f32.data[c * n + i] * weight[i]; out[f32.c + c] = s / total; }
  return out;
}

// GELU, exact (PyTorch's default): x Φ(x), the error function by Abramowitz and Stegun 7.1.26 (error under 1.5e-7).
export function gelu(v) {
  const z = Math.abs(v) / Math.SQRT2, t = 1 / (1 + 0.3275911 * z);
  const erf = 1 - (((((1.061405429 * t - 1.453152027) * t) + 1.421413741) * t - 0.284496736) * t + 0.254829592) * t * Math.exp(-z * z);
  return 0.5 * v * (1 + (v < 0 ? -erf : erf));
}

// N heat maps (channels from `first` on) -> a point each (x, y as shares of width and height).
function softArgmax(t, first) {
  const n = t.h * t.w, out = [];
  for (let c = first; c < t.c; c++) {
    const map = t.data.subarray(c * n, (c + 1) * n);
    let top = -Infinity;
    for (const v of map) top = Math.max(top, v);
    let sum = 0, x = 0, y = 0;
    for (let i = 0; i < n; i++) {
      const p = Math.exp(map[i] - top);
      sum += p;
      x += p * ((i % t.w) + 0.5) / t.w;
      y += p * (Math.floor(i / t.w) + 0.5) / t.h;
    }
    out.push([x / sum, y / sum]);
  }
  return out;
}

export function conv(t, l, w, b) {
  const { k, stride: s, pad: p, groups, cout } = l;
  const h = Math.floor((t.h + 2 * p - k) / s) + 1, wd = Math.floor((t.w + 2 * p - k) / s) + 1, n = h * wd;
  const out = new Float32Array(cout * n);
  const cin = t.c, cinPerGroup = cin / groups, coutPerGroup = cout / groups, src = t.data, plane = t.h * t.w;
  if (k === 1 && s === 1 && groups === 1) {
    // 1×1: a matrix product over channels, four output channels per pass over the input
    let o = 0;
    for (; o + 4 <= cout; o += 4) {
      const d0 = o * n, d1 = d0 + n, d2 = d1 + n, d3 = d2 + n;
      out.fill(b[o], d0, d1); out.fill(b[o + 1], d1, d2); out.fill(b[o + 2], d2, d3); out.fill(b[o + 3], d3, d3 + n);
      for (let c = 0; c < cin; c++) {
        const w0 = w[o * cin + c], w1 = w[(o + 1) * cin + c], w2 = w[(o + 2) * cin + c], w3 = w[(o + 3) * cin + c], sp = c * n;
        for (let i = 0; i < n; i++) {
          const v = src[sp + i];
          out[d0 + i] += w0 * v; out[d1 + i] += w1 * v; out[d2 + i] += w2 * v; out[d3 + i] += w3 * v;
        }
      }
    }
    for (; o < cout; o++) {
      const dst = o * n;
      out.fill(b[o], dst, dst + n);
      for (let c = 0; c < cin; c++) { const wv = w[o * cin + c], sp = c * n; for (let i = 0; i < n; i++) out[dst + i] += wv * src[sp + i]; }
    }
  } else {
    // k×k: add each kernel tap's shifted input to the output; the valid columns are worked out
    // once per tap, so the inner loop has no bounds checks
    for (let o = 0; o < cout; o++) {
      const g = Math.floor(o / coutPerGroup), dst = o * n;
      out.fill(b[o], dst, dst + n);
      for (let ci = 0; ci < cinPerGroup; ci++) {
        const sp = (g * cinPerGroup + ci) * plane, wbase = (o * cinPerGroup + ci) * k * k;
        for (let ky = 0; ky < k; ky++) {
          const y0 = Math.max(0, Math.ceil((p - ky) / s)), y1 = Math.min(h - 1, Math.floor((t.h - 1 + p - ky) / s));
          for (let kx = 0; kx < k; kx++) {
            const wv = w[wbase + ky * k + kx], x0 = Math.max(0, Math.ceil((p - kx) / s)), x1 = Math.min(wd - 1, Math.floor((t.w - 1 + p - kx) / s));
            for (let y = y0; y <= y1; y++) {
              const row = dst + y * wd, srow = sp + (y * s - p + ky) * t.w - p + kx;
              if (s === 1) for (let x = x0; x <= x1; x++) out[row + x] += wv * src[srow + x];
              else for (let x = x0; x <= x1; x++) out[row + x] += wv * src[srow + x * s];
            }
          }
        }
      }
    }
  }
  if (l.act === "relu") for (let i = 0; i < out.length; i++) out[i] = out[i] > 0 ? out[i] : 0;
  else if (l.act === "hardswish") for (let i = 0; i < out.length; i++) { const v = out[i]; out[i] = v <= -3 ? 0 : v >= 3 ? v : v * (v + 3) / 6; }
  else if (l.act === "gelu") for (let i = 0; i < out.length; i++) out[i] = gelu(out[i]);
  return { c: cout, h, w: wd, data: out };
}

// Squeeze-and-excitation: a per-channel weight from the channel means, applied in place.
export function squeezeExcite(t, l, W) {
  const n = t.h * t.w, w1 = W(l.w1), b1 = W(l.b1), w2 = W(l.w2), b2 = W(l.b2), data = t.data;
  const mean = new Float32Array(t.c);
  for (let c = 0; c < t.c; c++) { let s = 0; for (let i = c * n, e = i + n; i < e; i++) s += data[i]; mean[c] = s / n; }
  const mid = new Float32Array(l.sq);
  for (let j = 0; j < l.sq; j++) { let s = b1[j]; for (let c = 0; c < t.c; c++) s += w1[j * t.c + c] * mean[c]; mid[j] = Math.max(s, 0); }
  for (let c = 0; c < t.c; c++) {
    let s = b2[c];
    for (let j = 0; j < l.sq; j++) s += w2[c * l.sq + j] * mid[j];
    const scale = l.gate === "sigmoid" ? 1 / (1 + Math.exp(-s)) : Math.min(Math.max(s + 3, 0), 6) / 6;
    for (let i = c * n, e = i + n; i < e; i++) data[i] *= scale;
  }
  return t;
}

// Bilinear resize, the same as PyTorch's interpolate(mode="bilinear", align_corners=False).
export function resize(t, h, w) {
  if (t.h === h && t.w === w) return t;
  const out = new Float32Array(t.c * h * w), sy = t.h / h, sx = t.w / w;
  for (let y = 0; y < h; y++) {
    const fy = Math.max((y + 0.5) * sy - 0.5, 0), y0 = Math.min(Math.floor(fy), t.h - 1), y1 = Math.min(y0 + 1, t.h - 1), ay = fy - y0;
    for (let x = 0; x < w; x++) {
      const fx = Math.max((x + 0.5) * sx - 0.5, 0), x0 = Math.min(Math.floor(fx), t.w - 1), x1 = Math.min(x0 + 1, t.w - 1), ax = fx - x0;
      for (let c = 0; c < t.c; c++) {
        const p = c * t.h * t.w;
        const top = t.data[p + y0 * t.w + x0] * (1 - ax) + t.data[p + y0 * t.w + x1] * ax;
        const bottom = t.data[p + y1 * t.w + x0] * (1 - ax) + t.data[p + y1 * t.w + x1] * ax;
        out[(c * h + y) * w + x] = top * (1 - ay) + bottom * ay;
      }
    }
  }
  return { c: t.c, h, w, data: out };
}

export function concat(a, b) {
  const data = new Float32Array(a.data.length + b.data.length);
  data.set(a.data, 0);
  data.set(b.data, a.data.length);
  return { c: a.c + b.c, h: a.h, w: a.w, data };
}

// --- the photo, as the reader sees it (read-photo.py read) ---------------------------------------

// Pillow's resize with BILINEAR (Imaging's resample: a triangle filter as wide as the scale, the
// weights in 22-bit fixed point, rows then columns, each pass rounded to 8 bits), so the reader gets
// the same pixels in the browser as in Python. image: { width, height, data: RGBA bytes }.
const BITS = 22;
function coefficients(inSize, outSize) {
  const scale = inSize / outSize, filterscale = Math.max(scale, 1.0), support = filterscale;
  const ksize = Math.ceil(support) * 2 + 1;
  const bounds = [], kk = new Int32Array(outSize * ksize);
  for (let xx = 0; xx < outSize; xx++) {
    const center = (xx + 0.5) * scale, ss = 1.0 / filterscale;
    const xmin = Math.max(Math.trunc(center - support + 0.5), 0);
    const xmax = Math.min(Math.trunc(center + support + 0.5), inSize) - xmin;
    const k = new Float64Array(xmax);
    let ww = 0.0;
    for (let x = 0; x < xmax; x++) {
      const v = Math.abs((x + xmin - center + 0.5) * ss);
      k[x] = v < 1 ? 1 - v : 0;
      ww += k[x];
    }
    for (let x = 0; x < xmax; x++) {
      const v = ww !== 0 ? k[x] / ww : k[x];
      kk[xx * ksize + x] = v < 0 ? Math.trunc(-0.5 + v * (1 << BITS)) : Math.trunc(0.5 + v * (1 << BITS));
    }
    bounds.push([xmin, xmax]);
  }
  return { ksize, bounds, kk };
}
const clip8 = (v) => (v >= (1 << BITS) * 256 ? 255 : v <= 0 ? 0 : Math.floor(v / (1 << BITS)));

export function pillowBilinear({ width: W, height: H, data }, nw, nh) {
  const horizontal = coefficients(W, nw), vertical = coefficients(H, nh);
  const mid = new Uint8ClampedArray(nw * H * 3);
  for (let y = 0; y < H; y++) {
    for (let x = 0; x < nw; x++) {
      const [xmin, xmax] = horizontal.bounds[x], k = x * horizontal.ksize;
      for (let c = 0; c < 3; c++) {
        let s = 1 << (BITS - 1);
        for (let i = 0; i < xmax; i++) s += data[(y * W + xmin + i) * 4 + c] * horizontal.kk[k + i];
        mid[(y * nw + x) * 3 + c] = clip8(s);
      }
    }
  }
  const out = new Uint8ClampedArray(nw * nh * 3);
  for (let y = 0; y < nh; y++) {
    const [ymin, ymax] = vertical.bounds[y], k = y * vertical.ksize;
    for (let x = 0; x < nw; x++) {
      for (let c = 0; c < 3; c++) {
        let s = 1 << (BITS - 1);
        for (let i = 0; i < ymax; i++) s += mid[((ymin + i) * nw + x) * 3 + c] * vertical.kk[k + i];
        out[(y * nw + x) * 3 + c] = clip8(s);
      }
    }
  }
  return out;
}

// The photo letterboxed onto the reader's square (grey round it), as 3×N×N floats in 0..1, and
// where it went: as read-photo.py's read does.
export function letterbox(N, image) {
  const { width: w, height: h } = image;
  const s = N / Math.max(w, h);
  const nw = pyRound(w * s), nh = pyRound(h * s);
  const ox = Math.floor((N - nw) / 2), oy = Math.floor((N - nh) / 2);
  const small = pillowBilinear(image, nw, nh);
  const rgb = new Float32Array(3 * N * N).fill(128 / 255);
  for (let y = 0; y < nh; y++) {
    for (let x = 0; x < nw; x++) {
      for (let c = 0; c < 3; c++) rgb[c * N * N + (y + oy) * N + x + ox] = small[(y * nw + x) * 3 + c] / 255;
    }
  }
  return { rgb, nw, nh, ox, oy };
}

const hexOf = (c) => `#${c.map((v) => pyRound(v * 255).toString(16).padStart(2, "0")).join("")}`;

// Whether a reading actually found a keyboard in the photo: real keyboards across all 322 gold photos have
// corner quad area >= 0.071 and >= 8% confident mask coverage, whereas non-keyboard photos collapse either
// the mask or the four-corner quad. Conservative thresholds avoid rejecting real keyboards.
const MIN_MASK_SHARE = 0.025, MIN_QUAD_AREA = 0.055;
export function isKeyboardReading(reading) {
  if (!reading) return false;
  if (reading.maskShare == null || reading.quadArea == null) return true;
  return reading.maskShare >= MIN_MASK_SHARE && reading.quadArea >= MIN_QUAD_AREA;
}

function maskCoverage(pix, N, nw, nh, ox, oy) {
  if (!pix?.data) return null;
  const sx = pix.w / N, sy = pix.h / N;
  const x0 = Math.max(0, Math.floor(ox * sx)), x1 = Math.min(pix.w, Math.ceil((ox + nw) * sx));
  const y0 = Math.max(0, Math.floor(oy * sy)), y1 = Math.min(pix.h, Math.ceil((oy + nh) * sy));
  let hit = 0, total = 0;
  for (let y = y0; y < y1; y++) {
    const row = y * pix.w;
    for (let x = x0; x < x1; x++) {
      if (1 / (1 + Math.exp(-pix.data[row + x])) > 0.8) hit++;
      total++;
    }
  }
  return total ? pyRound(hit / total, 4) : 0;
}

function polygonArea(pts) {
  let s = 0;
  for (let i = 0; i < pts.length; i++) {
    const [ax, ay] = pts[i], [bx, by] = pts[(i + 1) % pts.length];
    s += ax * by - bx * ay;
  }
  return pyRound(Math.abs(s) / 2, 4);
}

const GRID_SURE = 0.93, GRID_OTHER = 0.02;
const NOT_STAGGERED = /numpad|ortho|planck|preonic|split_3x5|alice|maltron|steno|typematrix|dactyl|corne|kyria|lily58|lotus58|sofle|moonlander|voyager|glove80|defy|kinesis|ErgoDox|freestyle|sculpt|960-ergo|x-bows|model-100|tartarus|g13|preh|luminex|blackberry/i;

// The reader's outputs for one photo (RGBA pixels): the names it picks and how sure it is of each,
// the colours (#rrggbb) and the case top's corners (shares of the photo's width and height).
export async function readPhoto(net, image) {
  const N = net.input;
  const { rgb, nw, nh, ox, oy } = letterbox(N, image);
  const out = await net.forward(rgb, N, N);
  const picked = {}, sure = {};
  for (const [k, logits] of Object.entries(out.names)) {
    let best = 0;
    for (let i = 1; i < logits.length; i++) if (logits[i] > logits[best]) best = i;
    let sum = 0;
    for (const v of logits) sum += Math.exp(v - logits[best]);
    picked[k] = net.vocab[k][best];
    sure[k] = pyRound(1 / sum, 3);
  }
  const colours = Object.fromEntries(net.colourNames.map((name, k) => [name, hexOf(out.colours[k])]));
  const corners = out.corners.map(([cx, cy]) => [pyRound((cx * N - ox) / nw, 4), pyRound((cy * N - oy) / nh, 4)]);
  // A numpad is taller than wide. A keyboard read as one where the case lies wide in the photo is another board: the
  // next name the reader had (a numpad seen from low down lies wide too, so a sure reading takes more).
  if (/numpad/.test(picked.ref)) {
    const [p, q, r, s] = corners.map(([x, y]) => [x * image.width, y * image.height]), side = (u, v) => Math.hypot(u[0] - v[0], u[1] - v[1]);
    const wide = (side(p, q) + side(r, s)) / Math.max(1, side(q, r) + side(p, s));
    if (wide >= (sure.ref < 0.55 ? 1.15 : 1.45)) {
      const logits = out.names.ref, names = net.vocab.ref;
      let best = -1;
      for (let i = 0; i < logits.length; i++) if (!/numpad/.test(names[i]) && (best < 0 || logits[i] > logits[best])) best = i;
      let sum = 0;
      for (const v of logits) sum += Math.exp(v - logits[best]);
      picked.ref = names[best];
      sure.ref = pyRound(1 / sum, 3);
    }
  }
  // The 5 x 15 grid is where the reader puts boards it has no name for (laptops, home computers, a part of a board; none of
  // the 15 of 373 test photos it named so is one). Unless it is nearly sure, the likeliest board with staggered rows it
  // also thought of, if it gave that one any weight.
  let guessed = false;                                       // the layout is only near: not to be trusted key by key
  if (picked.ref === "qmk:ortho_5x15" && sure.ref < GRID_SURE) {
    const logits = out.names.ref, names = net.vocab.ref;
    let best = -1, sum = 0;
    for (const v of logits) sum += Math.exp(v);
    for (let i = 0; i < logits.length; i++) if (!NOT_STAGGERED.test(names[i]) && (best < 0 || logits[i] > logits[best])) best = i;
    const share = Math.exp(logits[best]) / sum;
    if (share >= GRID_OTHER) {
      picked.ref = names[best];
      sure.ref = pyRound(share, 3);
      guessed = true;
    }
  }
  const maskShare = maskCoverage(out.mask, N, nw, nh, ox, oy);
  const quadArea = polygonArea(corners);
  return { picked, sure, colours, corners, maskShare, quadArea, ...(guessed ? { guessed } : {}) };
}
