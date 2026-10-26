// Fit a smooth parametric handle to the handle's pixels (analysis by synthesis, like the
// body): draw the handle a guess would make into the image, compare with the pixels seen
// beside the body, adjust. Handles come out clean and smooth whatever the cut-out's
// ragged edges look like.
//
// The handle family, around θ from −90° (top joint) to +90° (bottom joint):
//   height  h(θ)   = middle − halfSpan · sin θ
//   reach   out(θ) = reach · cos(θ)^(1 / (1 + 4·square)) · (1 − lean · sin θ)
// square 0 is a round C, 1 a D with a straight back; lean tips it up or down. Both ends
// leave the body horizontally, as real handles do.

const K = 32;

export function handleCurve({ top, bottom, reach, square, lean }, samples = K) {
  const mid = (top + bottom) / 2, half = (top - bottom) / 2, q = 1 / (1 + 4 * square);
  return Array.from({ length: samples + 1 }, (_, k) => {
    const t = -Math.PI / 2 + (Math.PI * k) / samples, u = Math.sin(t);
    return [reach * Math.max(Math.cos(t), 0) ** q * (1 - lean * u), mid - half * u];
  });
}

// pixels: the handle's pixels (Uint8Array, W wide); toImage([out, h]) -> [x, y] in pixels;
// inBody(x, y): whether a pixel is covered by the body; scale: pixels per unit of height.
export function fitHandle({ pixels, W, H, toImage, inBody, scale, start }) {
  let x0 = W, x1 = 0, y0 = H, y1 = 0, seen = 0;
  for (let i = 0; i < W * H; i++) if (pixels[i]) {
    const x = i % W, y = (i - x) / W;
    x0 = Math.min(x0, x); x1 = Math.max(x1, x); y0 = Math.min(y0, y); y1 = Math.max(y1, y); seen++;
  }
  const pad = Math.round(0.15 * scale);
  const bx0 = Math.max(x0 - pad, 0), by0 = Math.max(y0 - pad, 0), bx1 = Math.min(x1 + pad, W - 1), by1 = Math.min(y1 + pad, H - 1);
  const bw = bx1 - bx0 + 1, bh = by1 - by0 + 1;
  const canvas = new Uint8Array(bw * bh), body = new Uint8Array(bw * bh);
  for (let y = by0; y <= by1; y++) for (let x = bx0; x <= bx1; x++) body[(y - by0) * bw + (x - bx0)] = inBody(x, y) ? 1 : 0;

  const cost = (p) => {
    canvas.fill(0);
    const r = (p.thick * scale) / 2, r2 = r * r;
    // Stamp discs along the curve close enough together that a thin handle stays solid.
    const pts = handleCurve(p).map(toImage);
    const stamp = (cx, cy) => {
      for (let y = Math.max(Math.floor(cy - r), by0); y <= Math.min(Math.ceil(cy + r), by1); y++) {
        const dy = y - cy, row = (y - by0) * bw - bx0;
        for (let x = Math.max(Math.floor(cx - r), bx0); x <= Math.min(Math.ceil(cx + r), bx1); x++) {
          const dx = x - cx;
          if (dx * dx + dy * dy <= r2) canvas[row + x] = 1;
        }
      }
    };
    for (let k = 0; k < pts.length - 1; k++) {
      const [ax, ay] = pts[k], [bx, by] = pts[k + 1], n = Math.max(1, Math.ceil(Math.hypot(bx - ax, by - ay) / Math.max(r * 0.6, 0.7)));
      for (let j = 0; j < n; j++) stamp(ax + ((bx - ax) * j) / n, ay + ((by - ay) * j) / n);
    }
    stamp(...pts[pts.length - 1]);
    let wrong = 0;
    for (let y = by0; y <= by1; y++) for (let x = bx0; x <= bx1; x++) {
      const i = (y - by0) * bw + (x - bx0);
      if (!body[i] && canvas[i] !== pixels[y * W + x]) wrong++;
    }
    return wrong / seen;
  };

  const limits = { top: [0.12, 0.98], bottom: [0.02, 0.88], reach: [0.04, 1], square: [0, 1], lean: [-0.6, 0.6], thick: [0.025, 0.25] };
  const clampAll = (p) => {
    for (const [k, [lo, hi]] of Object.entries(limits)) p[k] = Math.min(Math.max(p[k], lo), hi);
    if (p.top - p.bottom < 0.1) p.top = p.bottom + 0.1;
    return p;
  };
  let best = clampAll({ ...start }), bestCost = cost(best);
  const steps = { top: 0.06, bottom: 0.06, reach: 0.06, square: 0.3, lean: 0.2, thick: 0.02 };
  for (let round = 0; round < 40; round++) {
    let improved = false;
    for (const k of Object.keys(steps)) {
      for (const dir of [1, -1]) {
        const trial = clampAll({ ...best, [k]: best[k] + dir * steps[k] });
        const c = cost(trial);
        if (c < bestCost - 1e-6) { best = trial; bestCost = c; improved = true; break; }
      }
    }
    if (!improved) {
      for (const k of Object.keys(steps)) steps[k] /= 2;
      if (steps.top < 0.002) break;
    }
  }
  return { params: best, mismatch: bestCost };
}
