// Shrinking a photo to the work size the way the models' training photos were shrunk: PIL's
// bilinear filter (a triangle as wide as the scale), not the canvas's drawImage, which
// samples bilinearly without smoothing first and so turns fine detail into jagged edges the
// models never saw. Plain arithmetic, so node (eval/) gets the very same pixels.
//
// A big photo first goes to at most INTERMEDIATE pixels a side with drawImage (in node,
// ImageMagick's bilinear -interpolative-resize, which matches it): shrinking 12-48 MP photos
// in one pass would need hundreds of MB on a phone, and after at most a halving or so the
// triangle filter evens out what that first step leaves.

export const INTERMEDIATE = 2048;

// The size a photo is drawn at before shrinkRgba (its own size when small enough).
export function intermediateSize(width, height) {
  const s = Math.min(1, INTERMEDIATE / Math.max(width, height));
  return [Math.round(width * s), Math.round(height * s)];
}

// RGBA W0×H0 -> RGBA w×h (alpha set opaque).
export function shrinkRgba(data, W0, H0, w, h) {
  const xs = taps(W0, w), ys = taps(H0, h);
  const rows = new Float32Array(3 * H0 * w); // horizontal pass: H0 rows × w columns
  for (let y = 0; y < H0; y++) for (let x = 0; x < w; x++) {
    const { idx, wts } = xs[x];
    let r = 0, g = 0, b = 0;
    for (let k = 0; k < idx.length; k++) { const i = (y * W0 + idx[k]) * 4; r += wts[k] * data[i]; g += wts[k] * data[i + 1]; b += wts[k] * data[i + 2]; }
    const o = (y * w + x) * 3;
    rows[o] = r; rows[o + 1] = g; rows[o + 2] = b;
  }
  const out = new Uint8ClampedArray(4 * w * h);
  for (let y = 0; y < h; y++) {
    const { idx, wts } = ys[y];
    for (let x = 0; x < w; x++) {
      let r = 0, g = 0, b = 0;
      for (let k = 0; k < idx.length; k++) { const i = (idx[k] * w + x) * 3; r += wts[k] * rows[i]; g += wts[k] * rows[i + 1]; b += wts[k] * rows[i + 2]; }
      const o = (y * w + x) * 4;
      out[o] = Math.round(r); out[o + 1] = Math.round(g); out[o + 2] = Math.round(b); out[o + 3] = 255;
    }
  }
  return out;
}

// For each output position along an axis: the source indices and normalised weights.
function taps(from, to) {
  const scale = from / to, support = Math.max(scale, 1);
  return Array.from({ length: to }, (_, i) => {
    const centre = (i + 0.5) * scale, lo = Math.max(0, Math.floor(centre - support)), hi = Math.min(from - 1, Math.ceil(centre + support));
    const idx = [], wts = [];
    for (let j = lo; j <= hi; j++) { const w = Math.max(0, 1 - Math.abs(j + 0.5 - centre) / support); if (w > 0) { idx.push(j); wts.push(w); } }
    const total = wts.reduce((a, b) => a + b, 0);
    return { idx, wts: wts.map((w) => w / total) };
  });
}
