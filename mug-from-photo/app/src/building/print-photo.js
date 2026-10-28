// The photo made ready to be the print: everything outside the mug filled with the mug's own
// colours, pushed outwards from its edge. The print is projected through a fitted camera, and
// a sample that lands a pixel or two outside the cup (where the fit is a little wide, or in a
// blurred mip level) would otherwise bring the table or the wall onto the glaze as a fringe.
// The mug is the reading's cut-out, less its outermost pixel (a blend of cup and background),
// plus the middle of the fitted body, where a cut-out can miss print that looks like the
// background (a white figure against a pale wall).
// Plain pixels in and out, so it runs in the worker.

import { drawOutline } from "../reading/body-fit.js";

const CORE = 0.85; // the fitted body's middle, as a share of its half-width per row, is always kept
const MARGIN = 0.06; // how far around the mug the photo is filled, as a share of its height (beyond what any mip level the viewer samples reaches)

// photo: the full-size pixels { width, height, data }; work: the photo at the reading's size
// (camera.width × camera.height), as the reader saw it; reading: { mug, camera, mask } (the mask
// at the reading's size). Returns new pixels { width, height, data }.
export function printPhoto(photo, work, { mug, camera: c, mask }) {
  const W = c.width, H = c.height;
  if (!mask || mask.length !== W * H || work.width !== W || work.height !== H) return photo;
  // The cut-out, shrunk by a pixel (the picture's border counts as mug, so a cup cut by the
  // frame keeps its edge there), with the fitted body's middle added.
  const { width } = drawOutline({ tilt: Math.asin(c.sinTilt), persp: c.persp, near: c.near || 0, baseY: c.baseY, heightPx: c.heightPx, profile: mug.body.profile }, Array.from({ length: H }, (_, y) => y), []);
  const keep = new Float32Array(W * H);
  for (let y = 0; y < H; y++) {
    for (let x = 0; x < W; x++) {
      let all = 1;
      for (let dy = -1; dy <= 1 && all; dy++) for (let dx = -1; dx <= 1; dx++) {
        const yy = Math.min(Math.max(y + dy, 0), H - 1), xx = Math.min(Math.max(x + dx, 0), W - 1);
        if (!mask[yy * W + xx]) { all = 0; break; }
      }
      keep[y * W + x] = all || Math.abs(x - c.axis) < CORE * width[y] ? 1 : 0;
    }
  }
  // The fill is worked out at the reading's size (it is smooth), from the photo as the reader
  // saw it, then laid in at full size outside the mug, as far around it as the print's
  // blurred (mipmapped) samples reach: the rest of the photo is never seen on the cup.
  const fill = pushPull(work.data, Float32Array.from(keep), W, H);
  let left = W, right = -1, top = H, bottom = -1;
  const inner = new Uint8Array(W * H); // kept, and so are its neighbours: nothing to do there
  for (let y = 0; y < H; y++) for (let x = 0; x < W; x++) {
    if (!keep[y * W + x]) continue;
    left = Math.min(left, x); right = Math.max(right, x); top = Math.min(top, y); bottom = Math.max(bottom, y);
    inner[y * W + x] = x > 0 && y > 0 && x < W - 1 && y < H - 1 && keep[y * W + x - 1] && keep[y * W + x + 1] && keep[(y - 1) * W + x] && keep[(y + 1) * W + x] && keep[(y + 1) * W + x + 1] ? 1 : 0;
  }
  if (right < 0) return photo;
  const fw = photo.width, fh = photo.height, k = fw / W, src = photo.data, margin = MARGIN * c.heightPx;
  const x0 = Math.max(Math.floor((left - margin) * k), 0), x1 = Math.min(Math.ceil((right + 1 + margin) * k), fw);
  const y0 = Math.max(Math.floor((top - margin) * k), 0), y1 = Math.min(Math.ceil((bottom + 1 + margin) * k), fh);
  // At full size: the kept share per pixel, from the reading's pixels (bilinear), with a soft
  // edge a pixel or so wide; outside it the fill, bilinear too.
  const out = new Uint8ClampedArray(src), cols = new Int32Array(fw), fxs = new Float32Array(fw);
  for (let x = 0; x < fw; x++) { const u = Math.min(Math.max((x + 0.5) / k - 0.5, 0), W - 1); cols[x] = Math.min(Math.floor(u), W - 2); fxs[x] = u - cols[x]; }
  for (let y = y0; y < y1; y++) {
    const v = Math.min(Math.max((y + 0.5) / k - 0.5, 0), H - 1), ky = Math.min(Math.floor(v), H - 2), fy = v - ky;
    for (let x = x0; x < x1; x++) {
      const i = ky * W + cols[x];
      if (inner[i]) continue;
      const fx = fxs[x], a = (1 - fx) * (1 - fy), b = fx * (1 - fy), d = (1 - fx) * fy, e = fx * fy;
      const s = keep[i] * a + keep[i + 1] * b + keep[i + W] * d + keep[i + W + 1] * e, kept = Math.min(Math.max((s - 0.25) / 0.5, 0), 1);
      if (kept >= 1) continue;
      const o = (y * fw + x) * 4;
      for (let j = 0; j < 3; j++) out[o + j] = src[o + j] * kept + (fill[i * 3 + j] * a + fill[(i + 1) * 3 + j] * b + fill[(i + W) * 3 + j] * d + fill[(i + W + 1) * 3 + j] * e) * (1 - kept);
    }
  }
  return { width: fw, height: fh, data: out };
}

// Fill the unknown pixels (weight 0) smoothly from the known ones: halve the picture again
// and again, averaging only what is known, then fill each level's gaps from the level below.
// Returns RGB, 3 floats per pixel.
function pushPull(src, known, w, h) {
  const c0 = new Float32Array(w * h * 3);
  for (let i = 0, j = 0; i < w * h; i++, j += 3) { const k = known[i]; c0[j] = src[i * 4] * k; c0[j + 1] = src[i * 4 + 1] * k; c0[j + 2] = src[i * 4 + 2] * k; }
  const levels = [{ c: c0, wt: known, w, h }];
  for (let l = levels[0]; l.w > 1 || l.h > 1; l = levels[levels.length - 1]) {
    const nw = Math.ceil(l.w / 2), nh = Math.ceil(l.h / 2), c = new Float32Array(nw * nh * 3), wt = new Float32Array(nw * nh);
    for (let y = 0; y < nh; y++) {
      const ya = 2 * y, yb = Math.min(ya + 1, l.h - 1);
      for (let x = 0; x < nw; x++) {
        const xa = 2 * x, xb = Math.min(xa + 1, l.w - 1), q0 = ya * l.w + xa, q1 = ya * l.w + xb, q2 = yb * l.w + xa, q3 = yb * l.w + xb;
        const sw = l.wt[q0] + l.wt[q1] + l.wt[q2] + l.wt[q3], o = y * nw + x;
        if (sw <= 0) continue;
        const t = Math.min(sw, 1), f = t / sw;
        wt[o] = t;
        for (let ch = 0; ch < 3; ch++) c[o * 3 + ch] = (l.c[q0 * 3 + ch] + l.c[q1 * 3 + ch] + l.c[q2 * 3 + ch] + l.c[q3 * 3 + ch]) * f;
      }
    }
    levels.push({ c, wt, w: nw, h: nh });
  }
  // The coarsest level is one pixel, the average of everything known (or black if nothing is).
  const top = levels[levels.length - 1];
  if (top.wt[0] > 0) for (let ch = 0; ch < 3; ch++) top.c[ch] /= top.wt[0];
  top.wt[0] = 1;
  for (let l = levels.length - 2; l >= 0; l--) {
    const fine = levels[l], coarse = levels[l + 1], cw = coarse.w, cc = coarse.c;
    for (let y = 0; y < fine.h; y++) {
      const v = Math.min(Math.max((y + 0.5) / 2 - 0.5, 0), coarse.h - 1), y0 = Math.floor(v), y1 = Math.min(y0 + 1, coarse.h - 1), fy = v - y0;
      for (let x = 0; x < fine.w; x++) {
        const i = y * fine.w + x, missing = 1 - fine.wt[i];
        if (missing <= 0) continue;
        const u = Math.min(Math.max((x + 0.5) / 2 - 0.5, 0), cw - 1), x0 = Math.floor(u), x1 = Math.min(x0 + 1, cw - 1), fx = u - x0;
        const a = (y0 * cw + x0) * 3, b = (y0 * cw + x1) * 3, d = (y1 * cw + x0) * 3, e = (y1 * cw + x1) * 3;
        const wa = (1 - fx) * (1 - fy), wb = fx * (1 - fy), wd = (1 - fx) * fy, we = fx * fy;
        for (let ch = 0; ch < 3; ch++) fine.c[i * 3 + ch] += missing * (cc[a + ch] * wa + cc[b + ch] * wb + cc[d + ch] * wd + cc[e + ch] * we);
        fine.wt[i] = 1;
      }
    }
  }
  return levels[0].c;
}
