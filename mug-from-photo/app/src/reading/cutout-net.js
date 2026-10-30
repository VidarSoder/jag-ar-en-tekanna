// The cut-out model, run in plain JavaScript: marks which pixels are mug.
//
// The network (training/model.py) is small and uses only a few operations, so this file
// runs it directly instead of shipping a general model runtime (~10 MB for ~1 MB of
// weights). The layers come from model.json and the weights from model.bin, both written
// by training/export-js.py; tests/cutout-net.test.mjs checks this gives PyTorch's answer.
// Tensors are { c, h, w, data: Float32Array } in channel, row, column order.

// A model's weights as floats, from its .bin: float32 as stored, or float16 (half the download)
// widened here. graph.dtype says which; the reading model uses the same.
export function modelWeights(graph, buffer) {
  if (graph.dtype !== "float16") return new Float32Array(buffer);
  const half = new Uint16Array(buffer), out = new Float32Array(half.length);
  for (let i = 0; i < half.length; i++) {
    const h = half[i], sign = h & 0x8000 ? -1 : 1, e = (h >> 10) & 0x1f, m = h & 0x3ff;
    out[i] = sign * (e === 0 ? m * 2 ** -24 : e === 31 ? (m ? NaN : Infinity) : (1 + m / 1024) * 2 ** (e - 15));
  }
  return out;
}
// The same from a Node Buffer (the harnesses).
export const modelWeightsOf = (graph, bin) => modelWeights(graph, bin.buffer.slice(bin.byteOffset, bin.byteOffset + bin.length));

export function createCutoutNet(graph, weights) {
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

  return {
    input: graph.input,
    // How many outputs: 1, the cup; 2, the cup and its handle (training/model.py parts).
    parts: graph.head.cout,
    // rgb: Float32Array, 3×H×W in 0..1. Returns the logits, H×W per output, the cup's first.
    run(rgb, h, w) {
      const x = { c: 3, h, w, data: new Float32Array(rgb.length) };
      for (let c = 0; c < 3; c++) for (let i = 0; i < h * w; i++) x.data[c * h * w + i] = (rgb[c * h * w + i] - graph.mean[c]) / graph.std[c];
      const e = graph.encoder, d = graph.decoder;
      // RepViT's stem reads the photo itself, beside our stride-2 stem (encoder.s4From "input")
      const f2 = runStage(x, e.s2), f4 = runStage(e.s4From === "input" ? x : f2, e.s4), f8 = runStage(f4, e.s8), f16 = runStage(f8, e.s16);
      let y = runSeparable(f16, d.up16);
      y = runSeparable(concat(resize(y, f8.h, f8.w), f8), d.up8);
      y = runSeparable(concat(resize(y, f4.h, f4.w), f4), d.up4);
      y = runSeparable(concat(resize(y, f2.h, f2.w), f2), d.up2);
      const head = graph.head;
      return resize(conv(y, head, W(head.w), W(head.b)), h, w).data;
    },
  };
}

// The layers, for the reading model (reading-net.js), which is built from the same ones.
export const layers = { conv: (t, l, w, b) => conv(t, l, w, b), squeezeExcite: (t, l, W) => squeezeExcite(t, l, W) };

function conv(t, l, w, b) {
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

// GELU as PyTorch's exact one, x·Φ(x), with erf to within 1.2e-7 (Numerical Recipes' erfc).
export function gelu(v) {
  const z = Math.abs(v) / Math.SQRT2, t = 1 / (1 + 0.5 * z);
  const erfc = t * Math.exp(-z * z - 1.26551223 + t * (1.00002368 + t * (0.37409196 + t * (0.09678418 + t * (-0.18628806 + t * (0.27886807 + t * (-1.13520398 + t * (1.48851587 + t * (-0.82215223 + t * 0.17087277)))))))));
  return 0.5 * v * (v >= 0 ? 2 - erfc : erfc);
}

// Squeeze-and-excitation: a per-channel weight from the channel means, applied in place; the
// weight through a hard sigmoid (MobileNetV3), or with gate "sigmoid" a true one (RepViT).
function squeezeExcite(t, l, W) {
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
function resize(t, h, w) {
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

function concat(a, b) {
  const data = new Float32Array(a.data.length + b.data.length);
  data.set(a.data, 0);
  data.set(b.data, a.data.length);
  return { c: a.c + b.c, h: a.h, w: a.w, data };
}

// Cut the mug out of a photo (RGBA pixels, any size): letterbox to the model's input with
// the edge pixels repeated (as in training), run, undo the letterbox. Returns 0/1 per pixel.
// Two passes, coarse to fine: the whole photo first, to find the cup, then a crop round the cup
// at the model's full input, which gives a cup a third of the photo wide two to three times the
// pixels (thin and dark handles, the rim, the base); the crop's answer replaces the first one
// inside it. Skipped when the cup already fills most of the frame. { refine: false }: one pass.
export function cutOut(net, image, options) {
  return cutOutParts(net, image, options).mask;
}

// The cup and, from a model with a handle output, the handle's pixels, and from one with an
// opening output, what is seen through the rim (null where the model has no such output): all
// 0/1 per pixel.
export function cutOutParts(net, image, { refine = true } = {}) {
  const once = (img) => { const box = letterbox(net.input, img); return parts(net, net.run(box.rgb, box.N, box.N), box, img); };
  const first = once(image), area = refine ? cropFor(first.mask, image) : null;
  return area ? merged(first, once(crop(image, area)), area, image) : first;
}

// The same with a model that answers later (cutout-gpu.js), or either kind.
export async function cutOutAsync(net, image, options) {
  return (await cutOutPartsAsync(net, image, options)).mask;
}

export async function cutOutPartsAsync(net, image, { refine = true } = {}) {
  const once = async (img) => { const box = letterbox(net.input, img); return parts(net, await net.run(box.rgb, box.N, box.N), box, img); };
  const first = await once(image), area = refine ? cropFor(first.mask, image) : null;
  return area ? merged(first, await once(crop(image, area)), area, image) : first;
}

function parts(net, logits, box, image) {
  const mask = unletterbox(logits, box, image), handle = net.parts > 1 ? unletterbox(logits, box, image, 1) : null;
  const opening = net.parts > 2 ? unletterbox(logits, box, image, 2) : null;
  // The handle is cup too: where the cup output missed a dark handle, the handle output may not.
  if (handle) for (let i = 0; i < mask.length; i++) mask[i] |= handle[i];
  return { mask, handle, opening };
}

// Where to look closer: the cut-out's bounding box with a margin (a sixth of its size on each
// side, for a handle the first pass lost), or null when there is nothing or it already fills
// most of the frame (a crop would hardly be larger).
const MARGIN = 1 / 6, FILLS = 0.7;
function cropFor(mask, { width: W, height: H }) {
  let x0 = W, y0 = H, x1 = -1, y1 = -1;
  for (let y = 0; y < H; y++) for (let x = 0; x < W; x++) if (mask[y * W + x]) { if (x < x0) x0 = x; if (x > x1) x1 = x; if (y < y0) y0 = y; if (y > y1) y1 = y; }
  if (x1 < 0) return null;
  const mx = Math.ceil(MARGIN * (x1 - x0 + 1)), my = Math.ceil(MARGIN * (y1 - y0 + 1));
  const area = [Math.max(0, x0 - mx), Math.max(0, y0 - my), Math.min(W, x1 + 1 + mx), Math.min(H, y1 + 1 + my)];
  return Math.max(area[2] - area[0], area[3] - area[1]) >= FILLS * Math.max(W, H) ? null : area;
}

function crop({ width: W, data }, [x0, y0, x1, y1]) {
  const w = x1 - x0, h = y1 - y0, out = new Uint8ClampedArray(w * h * 4);
  for (let y = 0; y < h; y++) out.set(data.subarray(((y0 + y) * W + x0) * 4, ((y0 + y) * W + x1) * 4), y * w * 4);
  return { width: w, height: h, data: out };
}

// The close look inside its crop, the first pass outside it.
function merged(first, close, [x0, y0, x1, y1], { width: W }) {
  const w = x1 - x0;
  for (const key of ["mask", "handle", "opening"]) {
    if (!first[key]) continue;
    for (let y = y0; y < y1; y++) first[key].set(close[key].subarray((y - y0) * w, (y - y0 + 1) * w), y * W + x0);
  }
  return first;
}

function letterbox(N, { width: W, height: H, data }) {
  const s = N / Math.max(W, H), nw = Math.max(1, Math.round(W * s)), nh = Math.max(1, Math.round(H * s));
  const px = Math.floor((N - nw) / 2), py = Math.floor((N - nh) / 2);
  const rgb = new Float32Array(3 * N * N);
  for (let y = 0; y < N; y++) for (let x = 0; x < N; x++) {
    // sample the photo at this letterboxed pixel (edge-clamped), bilinear
    const fx = Math.min(Math.max((x - px + 0.5) / s - 0.5, 0), W - 1), fy = Math.min(Math.max((y - py + 0.5) / s - 0.5, 0), H - 1);
    const x0 = Math.floor(fx), y0 = Math.floor(fy), x1 = Math.min(x0 + 1, W - 1), y1 = Math.min(y0 + 1, H - 1), ax = fx - x0, ay = fy - y0;
    for (let c = 0; c < 3; c++) {
      const v = (data[(y0 * W + x0) * 4 + c] * (1 - ax) + data[(y0 * W + x1) * 4 + c] * ax) * (1 - ay) + (data[(y1 * W + x0) * 4 + c] * (1 - ax) + data[(y1 * W + x1) * 4 + c] * ax) * ay;
      rgb[c * N * N + y * N + x] = v / 255;
    }
  }
  return { N, s, px, py, rgb };
}

function unletterbox(logits, { N, s, px, py }, { width: W, height: H }, plane = 0) {
  const mask = new Uint8Array(W * H);
  if (plane) logits = logits.subarray(plane * N * N, (plane + 1) * N * N);
  for (let y = 0; y < H; y++) for (let x = 0; x < W; x++) {
    const lx = Math.min(Math.max((x + 0.5) * s - 0.5 + px, 0), N - 1), ly = Math.min(Math.max((y + 0.5) * s - 0.5 + py, 0), N - 1);
    const x0 = Math.floor(lx), y0 = Math.floor(ly), x1 = Math.min(x0 + 1, N - 1), y1 = Math.min(y0 + 1, N - 1), ax = lx - x0, ay = ly - y0;
    const v = (logits[y0 * N + x0] * (1 - ax) + logits[y0 * N + x1] * ax) * (1 - ay) + (logits[y1 * N + x0] * (1 - ax) + logits[y1 * N + x1] * ax) * ay;
    mask[y * W + x] = v > 0 ? 1 : 0;
  }
  return mask;
}
