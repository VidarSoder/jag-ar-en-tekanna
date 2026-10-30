// The builder's triangles and the shapes it makes them from (model.py's Mesh, rounded_rect and
// prism, kept in a module of their own so model.js and internals.js can both use them).
//
// Millimetres; x to the right, y toward the back, z up. Every triangle carries a material name, a
// texture coordinate per corner (`uvOf`, a function of the point; (0, 0) where the material has
// no texture), the key it belongs to (-1: not a key) and its part (case, layer:*, switch:i,
// stab:i, key:i).

import { cos, radians, sin } from "./python-numbers.js";

export class Mesh {
  constructor() {
    this.p = [];        // x, y, z per corner, three corners per triangle
    this.uv = [];       // u, v per corner
    this.m = [];        // material per triangle
    this.k = [];        // key per triangle
    this.g = [];        // part per triangle
    this.uvOf = null;
    this.key = -1;      // the key the next triangles belong to (-1: the case)
    this.group = "case"; // the part they belong to
    this.xform = null;  // a rotated key's turn, applied to every point drawn for it
  }

  tri(a, b, c, mat) {
    for (const q of [a, b, c]) {
      const uv = this.uvOf ? this.uvOf(q) : [0.0, 0.0];   // from the unturned point
      const p = this.xform ? this.xform(q) : q;
      this.p.push(p[0], p[1], p[2]);
      this.uv.push(uv[0], uv[1]);
    }
    this.m.push(mat);
    this.k.push(this.key);
    this.g.push(this.key >= 0 ? `key:${this.key}` : this.group);
  }

  quad(a, b, c, d, mat) {
    this.tri(a, b, c, mat);
    this.tri(a, c, d, mat);
  }

  get count() {
    return this.m.length;
  }
}

// Counter-clockwise outline (seen from above) of a rectangle with rounded corners.
export function roundedRect(x0, y0, x1, y1, r, seg = 4) {
  r = Math.max(0.0, Math.min(r, (x1 - x0) / 2 - 1e-6, (y1 - y0) / 2 - 1e-6));
  const pts = [];
  for (const [cx, cy, a0] of [[x1 - r, y0 + r, -90], [x1 - r, y1 - r, 0], [x0 + r, y1 - r, 90], [x0 + r, y0 + r, 180]]) {
    for (let i = 0; i <= seg; i++) {
      const a = radians(a0 + 90 * i / seg);
      pts.push([cx + r * cos(a), cy + r * sin(a)]);
    }
  }
  return pts;
}

function mean(ring) {
  const s = [0, 0, 0];
  for (const q of ring) { s[0] += q[0]; s[1] += q[1]; s[2] += q[2]; }
  return [s[0] / ring.length, s[1] / ring.length, s[2] / ring.length];
}

// Walls between two rings of the same length (counter-clockwise from above), a fan on top
// (around topCentre when given, for a dish), and optionally a bottom.
export function prism(mesh, ringBottom, ringTop, matSide, matTop = null, topCentre = null, matBottom = null) {
  const n = ringBottom.length;
  for (let i = 0; i < n; i++) {
    mesh.quad(ringBottom[i], ringBottom[(i + 1) % n], ringTop[(i + 1) % n], ringTop[i], matSide);
  }
  if (matTop) {
    const centre = topCentre ?? mean(ringTop);
    for (let i = 0; i < n; i++) mesh.tri(centre, ringTop[i], ringTop[(i + 1) % n], matTop);
  }
  if (matBottom) {
    const centre = mean(ringBottom);
    for (let i = 0; i < n; i++) mesh.tri(centre, ringBottom[(i + 1) % n], ringBottom[i], matBottom);
  }
}

// The case's top between the keys: the key area at height top(y), less a hole per keycap. Cut
// into bands at every hole edge, the solid runs of each band one quad each. Returns the holes'
// outlines (mm segments at the deck), for the ink.
export function deck(mesh, area, holes, top, mat = "deck") {
  const [x0, y0, x1, y1] = area;
  const sorted = (vs) => [...new Set(vs)].sort((a, b) => a - b);
  const xs = sorted([x0, x1, ...holes.flatMap((h) => [h[0], h[2]]).filter((v) => x0 < v && v < x1)]);
  const ys = sorted([y0, y1, ...holes.flatMap((h) => [h[1], h[3]]).filter((v) => y0 < v && v < y1)]);
  const quad = (xa, xb, ya, yb) => mesh.quad([xa, ya, top(ya)], [xb, ya, top(ya)], [xb, yb, top(yb)], [xa, yb, top(yb)], mat);
  for (let j = 0; j + 1 < ys.length; j++) {
    const ya = ys[j], yb = ys[j + 1];
    const band = holes.filter((h) => h[1] < (ya + yb) / 2 && (ya + yb) / 2 < h[3]);
    let run = null;
    for (let i = 0; i + 1 < xs.length; i++) {
      const xa = xs[i], xb = xs[i + 1];
      if (band.some((h) => h[0] < (xa + xb) / 2 && (xa + xb) / 2 < h[2])) {
        if (run !== null) { quad(run, xa, ya, yb); run = null; }
      } else if (run === null) run = xa;
    }
    if (run !== null) quad(run, xs[xs.length - 1], ya, yb);
  }
  const lift = 0.05;
  const segs = [];
  for (const [hx0, hy0, hx1, hy1] of holes) {
    for (const [a, b] of [[[hx0, hy0], [hx1, hy0]], [[hx1, hy0], [hx1, hy1]], [[hx1, hy1], [hx0, hy1]], [[hx0, hy1], [hx0, hy0]]]) {
      segs.push([[a[0], a[1], top(a[1]) + lift], [b[0], b[1], top(b[1]) + lift]]);
    }
  }
  return segs;
}
