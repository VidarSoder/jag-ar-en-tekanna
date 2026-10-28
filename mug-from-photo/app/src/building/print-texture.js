// The photo projected back onto the mug's outside, through the fitted camera: a texture
// for the viewer (u = angle around the mug, 0 at the handle; v = height). The back is the
// front turned half round, as a print on both sides of a mug is (words read the right way).
// Near the outline the photo sees the wall too slanted to trust, and just beyond the fitted
// edge it shows the handle's joints: there the print fades (FADE) into its edge colour
// (edgeColours: the print's own colour by the edge of what the photo shows well, per height,
// or the glaze colour where that is unsure), so stripes and a background carry on round the
// sides and nothing is smeared on. The photo comes in with its background already filled
// from the mug's edge (print-photo.js). Display only: print files carry the region colours.
// Plain pixels in and out, so it runs in the worker. viewer.js projects the same per pixel.

import { radiusAt } from "../description/mug.js";
import { drawOutline, nearScale, riseAt, tiltAt } from "../reading/body-fit.js";

const TEX_W = 1024, TEX_H = 512;
const SAFE = 0.3; // how near the outline the photo is sampled at all, as |sin| of the angle from the handle's plane
const FADE = [0.3, 0.55]; // over this |sin| the print fades into its edge colour (viewer.js does the same)
export const EDGE_ROWS = 256; // the edge colours' heights, from the rim down
const EDGE_MEAN = [0.35, 0.45, 0.55]; // where an edge colour is taken, as |sin|
const EDGE_SPREAD = [0.2, 0.28, 0.36, 0.45, 0.55, 0.65]; // where it is checked for agreement, out to the slanted wall
const EDGE_BLUR = [0.03, 0.05]; // how wide the photo is blurred for them and for the checks, as a share of the mug's height
const EDGE_DOUBT = [16, 40]; // spread (0-255, the largest difference between the checks) from sure to unsure
const smooth = (a, b, x) => { const t = Math.min(Math.max((x - a) / (b - a), 0), 1); return t * t * (3 - 2 * t); };

// Where the photo shows the handle, in the reading's pixels: its centre line from the top
// joint to the bottom one (closed back along the wall, so the gap inside the loop is in it
// too) and how wide a band around it. Turned towards the camera, a handle stands in front of
// the body: what the photo shows there is handle and its shade, not the body's print, so the
// print takes the other side of the mug there, mirrored.
export function handleZone({ mug, camera: c }) {
  if (!mug.handle) return null;
  const rimY = c.baseY - c.heightPx * c.cosTilt;
  const ys = mug.handle.path.map(([, h]) => c.baseY - h * (c.baseY - rimY));
  const { width } = drawOutline({ tilt: Math.asin(c.sinTilt), persp: c.persp, near: c.near || 0, baseY: c.baseY, heightPx: c.heightPx, profile: mug.body.profile }, ys, []);
  const points = mug.handle.path.map(([out], i) => [c.axis + c.handleSide * (width[i] + out * c.heightPx), ys[i]]);
  return { points, width: mug.handle.thickness * c.heightPx * 1.7 };
}

// Is (x, y) in the zone: inside the closed centre line, or within half its width of it?
export function inZone(zone, x, y) {
  const p = zone.points;
  let inside = false;
  for (let i = 0, j = p.length - 1; i < p.length; j = i++) {
    if ((p[i][1] > y) !== (p[j][1] > y) && x < ((p[j][0] - p[i][0]) * (y - p[i][1])) / (p[j][1] - p[i][1]) + p[i][0]) inside = !inside;
  }
  if (inside) return true;
  for (let i = 1; i < p.length; i++) {
    const [ax, ay] = p[i - 1], [bx, by] = p[i], dx = bx - ax, dy = by - ay;
    const t = Math.min(Math.max(((x - ax) * dx + (y - ay) * dy) / (dx * dx + dy * dy || 1), 0), 1);
    if (Math.hypot(x - ax - t * dx, y - ay - t * dy) < zone.width / 2) return true;
  }
  return false;
}

// Where the photo sees the wall at height z, in the reading's pixels: (s, c) => [x, y], with s
// the sine of the angle from the handle's plane towards the camera, c its cosine towards the handle.
function rowProjection({ mug, camera }, z) {
  const { axis, baseY, heightPx, sinTilt, handleSide } = camera, tilt = Math.asin(sinTilt), near = camera.near || 0;
  const r = radiusAt(mug.body.profile, z) * heightPx * nearScale(tilt, near, z); // as seen: nearer the lens, bigger
  const rise = riseAt(tilt, near, heightPx, z);
  const sinHere = Math.sin(tiltAt(tilt, camera.persp, z)); // perspective: steeper at the base
  return (s, c) => [axis + (handleSide || 1) * r * c, baseY - rise + r * s * sinHere];
}

// The print's colour by the edge of what the photo shows well, per height: what carries on
// round the sides to the back. It is the blurred photo a little inside the slanted part of
// the wall away from the handle (the handle's side has the handle, its joints and their shade
// in front of it); where the photo there changes across the wall (a figure, a panel's edge, a
// hard shadow) it is unsure, and the glaze colour stands in. Both are smoothed up and down
// the mug, so nothing streaks.
// Returns { width: 1, height: EDGE_ROWS, data } (RGBA, sRGB), row 0 at the rim.
export function edgeColours(photo, reading) {
  const { mug, camera } = reading, k = photo.width / camera.width;
  const blur = EDGE_BLUR.map((b) => b * camera.heightPx * k), glaze = hexToRgb(mug.surface.outside);
  const mean = [], doubt = [];
  for (let row = 0; row < EDGE_ROWS; row++) {
    const at = rowProjection(reading, 1 - (row + 0.5) / EDGE_ROWS);
    const take = (size) => (s) => {
      const [x, y] = at(s, -Math.sqrt(1 - s * s));
      return blurred(photo.data, photo.width, photo.height, x * k, y * k, size);
    };
    const m = [0, 0, 0];
    for (const s of EDGE_MEAN) take(blur[0])(s).forEach((v, i) => (m[i] += v / EDGE_MEAN.length));
    const checks = EDGE_SPREAD.map(take(blur[1]));
    let spread = 0;
    for (const a of checks) for (const b of checks) spread = Math.max(spread, Math.hypot(a[0] - b[0], a[1] - b[1], a[2] - b[2]));
    mean.push(m);
    doubt.push(smooth(EDGE_DOUBT[0], EDGE_DOUBT[1], spread));
  }
  const d = gaussian(doubt.map((v) => [v]), 0.03 * EDGE_ROWS).map(([v]) => v), m = gaussian(mean, 0.025 * EDGE_ROWS);
  const out = { width: 1, height: EDGE_ROWS, data: new Uint8Array(EDGE_ROWS * 4) };
  for (let row = 0; row < EDGE_ROWS; row++) {
    for (let ch = 0; ch < 3; ch++) out.data[row * 4 + ch] = Math.round(m[row][ch] + (glaze[ch] - m[row][ch]) * d[row]);
    out.data[row * 4 + 3] = 255;
  }
  return out;
}

// photo: the full-size pixels { width, height, data }, edges: edgeColours' (made here if not
// given). Returns { width, height, data } (RGBA).
export function projectPrint(photo, reading, edges = edgeColours(photo, reading)) {
  const { camera } = reading;
  const { axis, handleSide, width: W } = camera;
  const k = photo.width / W;                     // reading pixels -> full-size pixels
  const facing = handleSide || 1;                 // which side of the mug faced the camera
  const fw = photo.width, fh = photo.height, src = photo.data;
  const out = { width: TEX_W, height: TEX_H, data: new Uint8Array(TEX_W * TEX_H * 4) };
  const zone = handleZone(reading);
  const edge = (row) => [0, 1, 2].map((ch) => edges.data[row * 4 + ch]);

  for (let ty = 0; ty < TEX_H; ty++) {
    const z = 1 - (ty + 0.5) / TEX_H, at = rowProjection(reading, z);
    // The edge colour at this height.
    const er = Math.min(Math.max((1 - z) * EDGE_ROWS - 0.5, 0), EDGE_ROWS - 1), e0 = Math.min(Math.floor(er), EDGE_ROWS - 2), ef = er - e0;
    const fill = edge(e0).map((v, i) => v + (edge(e0 + 1)[i] - v) * ef);
    for (let tx = 0; tx < TEX_W; tx++) {
      const a = ((tx + 0.5) / TEX_W) * 2 * Math.PI;
      // Only the side that faced the camera was photographed; the back gets the front turned
      // half round, so the print carries on around the mug.
      const toward = -facing * Math.sin(a), seen = Math.abs(toward); // 1 = facing the camera (or the back's middle), 0 = at the outline
      const ca = Math.cos(a) >= 0 ? 1 : -1, c = toward >= 0 ? ca : -ca;
      let rgb = fill, weight = 0;
      {
        const s = Math.max(seen, SAFE), [x, y] = at(s, c * Math.sqrt(1 - s * s));
        // The fitted surface says where the mug is; the cut-out mask can miss parts of the
        // print that look like the background (a white figure against a pale wall).
        // In the handle's zone the other side of the mug, mirrored, stands in (main.js does the same).
        const sx = zone && inZone(zone, x, y) ? 2 * axis - x : x;
        if (sx >= 0 && y >= 0 && sx < W - 1 && y < camera.height - 1) {
          rgb = sample(src, fw, fh, sx * k, y * k);
          weight = smooth(FADE[0], FADE[1], seen); // fades into the edge colour near the outline, as the viewer does
        }
      }
      const o = (ty * TEX_W + tx) * 4;
      for (let ch = 0; ch < 3; ch++) out.data[o + ch] = fill[ch] + (rgb[ch] - fill[ch]) * weight;
      out.data[o + 3] = 255;
    }
  }
  return out;
}

// A Gaussian blur along a list of colours (sigma in entries), the ends held.
function gaussian(list, sigma) {
  const r = Math.ceil(2.5 * sigma), w = Array.from({ length: 2 * r + 1 }, (_, i) => Math.exp(-((i - r) ** 2) / (2 * sigma * sigma)));
  return list.map((_, i) => {
    const out = list[0].map(() => 0);
    let sum = 0;
    for (let j = -r; j <= r; j++) {
      const v = list[Math.min(Math.max(i + j, 0), list.length - 1)], wj = w[j + r];
      sum += wj;
      v.forEach((x, ch) => (out[ch] += x * wj));
    }
    return out.map((x) => x / sum);
  });
}

function hexToRgb(hex) {
  return [1, 3, 5].map((i) => parseInt(hex.slice(i, i + 2), 16));
}

function sample(data, w, h, x, y) {
  const x0 = Math.min(Math.max(Math.floor(x), 0), w - 2), y0 = Math.min(Math.max(Math.floor(y), 0), h - 2);
  const fx = x - x0, fy = y - y0, out = [0, 0, 0];
  for (let c = 0; c < 3; c++) {
    const p = (yy, xx) => data[((y0 + yy) * w + x0 + xx) * 4 + c];
    out[c] = (p(0, 0) * (1 - fx) + p(0, 1) * fx) * (1 - fy) + (p(1, 0) * (1 - fx) + p(1, 1) * fx) * fy;
  }
  return out;
}

// The mean over a square about `size` wide around (x, y), from 5 × 5 samples.
function blurred(data, w, h, x, y, size) {
  const out = [0, 0, 0];
  for (let j = -2; j <= 2; j++) for (let i = -2; i <= 2; i++) {
    const c = sample(data, w, h, Math.min(Math.max(x + (i * size) / 4, 0), w - 1), Math.min(Math.max(y + (j * size) / 4, 0), h - 1));
    for (let ch = 0; ch < 3; ch++) out[ch] += c[ch] / 25;
  }
  return out;
}
