// A small software renderer for checking the reference mugs against their photos: a
// z-buffer over the triangles, through the measured camera (viewing/camera.js). It gives the
// silhouette, which surface each pixel shows, its depth, normal and point on the mug, and a
// shaded picture with glossy glaze. Pixel x spans [x, x+1); samples are taken at centres.

import { makeCamera } from "./camera.js";

export function rasterize(mesh, cam, W, H, { supersample = 1 } = {}) {
  const S = supersample, w = W * S, h = H * S;
  const camera = makeCamera({ ...cam, scale: cam.scale * S, target: [cam.target[0] * S, cam.target[1] * S], ...(cam.principal ? { principal: [cam.principal[0] * S, cam.principal[1] * S] } : {}) });
  const { positions: P, normals: N, indices: I, regions } = mesh;
  const nv = P.length / 3;
  const sx = new Float32Array(nv), sy = new Float32Array(nv), sz = new Float32Array(nv);
  for (let i = 0; i < nv; i++) { const [u, v, d] = camera.project(P[i * 3], P[i * 3 + 1], P[i * 3 + 2]); sx[i] = u; sy[i] = v; sz[i] = d; }
  const depth = new Float32Array(w * h).fill(Infinity);
  const tri = new Int32Array(w * h).fill(-1);
  const bary = new Float32Array(w * h * 2);
  for (let t = 0; t < I.length / 3; t++) {
    const a = I[t * 3], b = I[t * 3 + 1], c = I[t * 3 + 2];
    const ax = sx[a], ay = sy[a], bx = sx[b], by = sy[b], cx = sx[c], cy = sy[c];
    const area = (bx - ax) * (cy - ay) - (by - ay) * (cx - ax);
    if (Math.abs(area) < 1e-12) continue;
    const x0 = Math.max(Math.floor(Math.min(ax, bx, cx) - 0.5), 0), x1 = Math.min(Math.ceil(Math.max(ax, bx, cx) - 0.5), w - 1);
    const y0 = Math.max(Math.floor(Math.min(ay, by, cy) - 0.5), 0), y1 = Math.min(Math.ceil(Math.max(ay, by, cy) - 0.5), h - 1);
    if (x0 > x1 || y0 > y1) continue;
    const inv = 1 / area;
    for (let y = y0; y <= y1; y++) {
      const py = y + 0.5;
      for (let x = x0; x <= x1; x++) {
        const px = x + 0.5;
        const w0 = ((bx - px) * (cy - py) - (by - py) * (cx - px)) * inv;
        const w1 = ((cx - px) * (ay - py) - (cy - py) * (ax - px)) * inv;
        const w2 = 1 - w0 - w1;
        if (w0 < 0 || w1 < 0 || w2 < 0) continue;
        const z = w0 * sz[a] + w1 * sz[b] + w2 * sz[c];
        const i = y * w + x;
        if (z < depth[i]) { depth[i] = z; tri[i] = t; bary[i * 2] = w0; bary[i * 2 + 1] = w1; }
      }
    }
  }
  return { W: w, H: h, depth, tri, bary, mesh, camera, regions };
}

export function silhouette(buf) {
  const m = new Uint8Array(buf.W * buf.H);
  for (let i = 0; i < m.length; i++) m[i] = buf.tri[i] >= 0 ? 1 : 0;
  return m;
}

// Interpolated attribute (positions or normals) at a pixel.
export function attribute(buf, i, arr) {
  const t = buf.tri[i], I = buf.mesh.indices;
  const w0 = buf.bary[i * 2], w1 = buf.bary[i * 2 + 1], w2 = 1 - w0 - w1;
  const a = I[t * 3] * 3, b = I[t * 3 + 1] * 3, c = I[t * 3 + 2] * 3;
  return [0, 1, 2].map((k) => w0 * arr[a + k] + w1 * arr[b + k] + w2 * arr[c + k]);
}

// A shaded picture: glaze colour per region, a soft key light, sky fill, a crisp highlight
// (glossy glaze), on a background or over a photo (alpha where the mug is).
export function shade(buf, colourOf, { background = [236, 234, 230], gloss = 0.55, photo = null } = {}) {
  const { W, H } = buf, out = new Uint8ClampedArray(W * H * 4);
  const cam = buf.camera, I = buf.mesh.indices, Pn = buf.mesh.normals, Pp = buf.mesh.positions;
  const L = norm(add(add(scale(cam.right, -0.55), scale(cam.up, 0.75)), scale(cam.forward, -0.6)));
  const F = norm(add(scale(cam.right, 0.7), scale(cam.forward, -0.7)));
  const toLin = (c) => ((c / 255) <= 0.04045 ? c / 255 / 12.92 : ((c / 255 + 0.055) / 1.055) ** 2.4);
  const toSrgb = (v) => 255 * (v <= 0.0031308 ? 12.92 * v : 1.055 * Math.min(v, 1.5) ** (1 / 2.4) - 0.055);
  const colours = new Map();
  const C = cam.position, fwd = cam.forward;
  for (let i = 0; i < W * H; i++) {
    const t = buf.tri[i];
    if (t < 0) {
      if (photo) { out[i * 4] = photo[i * 4]; out[i * 4 + 1] = photo[i * 4 + 1]; out[i * 4 + 2] = photo[i * 4 + 2]; }
      else { out[i * 4] = background[0]; out[i * 4 + 1] = background[1]; out[i * 4 + 2] = background[2]; }
      out[i * 4 + 3] = 255;
      continue;
    }
    const region = buf.regions[t];
    let albedo = colours.get(region);
    if (!albedo) { albedo = colourOf(region).map(toLin); colours.set(region, albedo); }
    const w0 = buf.bary[i * 2], w1 = buf.bary[i * 2 + 1], w2 = 1 - w0 - w1;
    const a = I[t * 3] * 3, b = I[t * 3 + 1] * 3, c = I[t * 3 + 2] * 3;
    let nx = w0 * Pn[a] + w1 * Pn[b] + w2 * Pn[c], ny = w0 * Pn[a + 1] + w1 * Pn[b + 1] + w2 * Pn[c + 1], nz = w0 * Pn[a + 2] + w1 * Pn[b + 2] + w2 * Pn[c + 2];
    let l = Math.hypot(nx, ny, nz) || 1; nx /= l; ny /= l; nz /= l;
    let vx, vy, vz;
    if (C) {
      vx = C[0] - (w0 * Pp[a] + w1 * Pp[b] + w2 * Pp[c]); vy = C[1] - (w0 * Pp[a + 1] + w1 * Pp[b + 1] + w2 * Pp[c + 1]); vz = C[2] - (w0 * Pp[a + 2] + w1 * Pp[b + 2] + w2 * Pp[c + 2]);
      l = Math.hypot(vx, vy, vz) || 1; vx /= l; vy /= l; vz /= l;
    } else { vx = -fwd[0]; vy = -fwd[1]; vz = -fwd[2]; }
    let nv = nx * vx + ny * vy + nz * vz;
    if (nv < 0) { nx = -nx; ny = -ny; nz = -nz; nv = -nv; } // the inside, seen through the opening
    const diff = Math.max(nx * L[0] + ny * L[1] + nz * L[2], 0), back = Math.max(nx * F[0] + ny * F[1] + nz * F[2], 0);
    const sky = 0.5 + 0.5 * ny;
    let hx = L[0] + vx, hy = L[1] + vy, hz = L[2] + vz; l = Math.hypot(hx, hy, hz) || 1;
    const s1 = Math.max((nx * hx + ny * hy + nz * hz) / l, 0) ** 90;
    hx = F[0] + vx; hy = F[1] + vy; hz = F[2] + vz; l = Math.hypot(hx, hy, hz) || 1;
    const s2 = Math.max((nx * hx + ny * hy + nz * hz) / l, 0) ** 40;
    const spec = s1 * gloss + s2 * gloss * 0.25, fres = (0.04 + 0.5 * (1 - nv) ** 5) * 0.25;
    const amb = region === "inside" ? 0.22 + 0.25 * sky : 0.3 + 0.25 * sky;
    const k = amb + 0.75 * diff + 0.2 * back;
    out[i * 4] = toSrgb(albedo[0] * k + spec + fres); out[i * 4 + 1] = toSrgb(albedo[1] * k + spec + fres); out[i * 4 + 2] = toSrgb(albedo[2] * k + spec + fres); out[i * 4 + 3] = 255;
  }
  return out;
}

// Lines where the model's visible surface changes: its outline, the rim's two edges, the
// handle's outline (by region change or a jump in depth).
export function featureEdges(buf) {
  const { W, H } = buf, e = new Uint8Array(W * H);
  const group = (i) => {
    if (buf.tri[i] < 0) return -1;
    const r = buf.regions[buf.tri[i]];
    return r === "inside" ? 1 : r === "rim" ? 2 : r === "handle" ? 3 : 0;
  };
  for (let y = 1; y < H - 1; y++) for (let x = 1; x < W - 1; x++) {
    const i = y * W + x, g = group(i);
    for (const j of [i + 1, i + W]) {
      const gj = group(j);
      if (g !== gj || (g >= 0 && Math.abs(buf.depth[i] - buf.depth[j]) > 0.05)) { e[i] = 1; break; }
    }
  }
  return e;
}

const dot = (a, b) => a[0] * b[0] + a[1] * b[1] + a[2] * b[2];
const add = (a, b) => [a[0] + b[0], a[1] + b[1], a[2] + b[2]];
const sub = (a, b) => [a[0] - b[0], a[1] - b[1], a[2] - b[2]];
const scale = (a, k) => [a[0] * k, a[1] * k, a[2] * k];
const norm = (a) => { const l = Math.hypot(...a) || 1; return a.map((v) => v / l); };
