// The builder's triangles and the shapes it makes them from: the Mesh (every triangle with a
// material, a texture coordinate per corner, its key and its part), rounded rectangles, prisms and
// the deck with its holes.
//
// Millimetres; x to the right, y toward the back, z up. Parts: case, layer:*, switch:i, stab:i, key:i.

import { cos, radians, sin } from "./python-numbers.js";

export class Mesh {
  constructor() {
    this.p = [];        // x, y, z per corner, three corners per triangle
    this.uv = [];       // u, v per corner
    this.m = [];        // material per triangle
    this.k = [];        // key per triangle
    this.g = [];        // part per triangle
    this.n = new Map(); // a curved face's own normals: triangle -> x, y, z per corner (the rest are flat)
    this.uvOf = null;
    this.normalOf = null; // the surface's direction at a point, while a curved face is drawn
    this.key = -1;      // the key the next triangles belong to (-1: the case)
    this.group = "case"; // the part they belong to
    this.xform = null;  // a rotated key's turn, applied to every point drawn for it
  }

  tri(a, b, c, mat) {
    if (this.normalOf) {
      this.n.set(this.m.length, [a, b, c].flatMap((q) => {
        const n = this.normalOf(q);
        if (!this.xform) return n;
        const p = this.xform(q), t = this.xform([q[0] + n[0], q[1] + n[1], q[2] + n[2]]);   // a turn is rigid
        return [t[0] - p[0], t[1] - p[1], t[2] - p[2]];
      }));
    }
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

// A deck's hole lines (deck, outlineDeck) without what runs inside another hole: one key's two rectangles overlap.
export function holeEdges(segs, holes) {
  return segs.flatMap(([p, q]) => {
    const along = Math.abs(q[0] - p[0]) >= Math.abs(q[1] - p[1]) ? 0 : 1, across = 1 - along;
    if (Math.abs(q[across] - p[across]) > 1e-9) return [[p, q]];
    let left = [[0, 1]];                                     // the line's shares still drawn
    for (const h of holes) {
      if (p[across] <= h[across] + 1e-6 || p[across] >= h[across + 2] - 1e-6) continue;
      const [a, b] = [h[along], h[along + 2]].map((v) => (v - p[along]) / (q[along] - p[along])).sort((m, n) => m - n);
      left = left.flatMap(([t0, t1]) => [[t0, Math.min(t1, a)], [Math.max(t0, b), t1]].filter(([m, n]) => n - m > 1e-6));
    }
    const at = (t) => (t === 0 ? p : t === 1 ? q : p.map((v, i) => v + t * (q[i] - v)));
    return left.map(([t0, t1]) => [at(t0), at(t1)]);
  });
}

// --- outlines (a split board's halves, read as polygons) ------------------------------------------

// A polygon's signed area (mm^2): positive when counter-clockwise seen from above (x right, y back).
export function signedArea(ring) {
  let s = 0;
  for (let i = 0; i < ring.length; i++) {
    const [ax, ay] = ring[i], [bx, by] = ring[(i + 1) % ring.length];
    s += ax * by - bx * ay;
  }
  return s / 2;
}

// The ring counter-clockwise seen from above.
export const ccw = (ring) => (signedArea(ring) < 0 ? [...ring].reverse() : ring);

// Whether (x, y) is inside the polygon (even-odd).
export function insidePolygon(ring, x, y) {
  let inside = false;
  for (let i = 0, j = ring.length - 1; i < ring.length; j = i++) {
    const [xi, yi] = ring[i], [xj, yj] = ring[j];
    if ((yi > y) !== (yj > y) && x < (xj - xi) * (y - yi) / (yj - yi) + xi) inside = !inside;
  }
  return inside;
}

// A convex ring cut across y into rectangles at most `step` high, each as wide as the ring is at the
// strip's narrower edge (so every rectangle lies inside the ring).
export function strips(ring, step) {
  const y0 = Math.min(...ring.map((p) => p[1])), y1 = Math.max(...ring.map((p) => p[1]));
  const span = (y) => {
    const xs = [];
    for (let i = 0; i < ring.length; i++) {
      const [px, py] = ring[i], [qx, qy] = ring[(i + 1) % ring.length];
      if ((py <= y && y <= qy) || (qy <= y && y <= py)) {
        if (Math.abs(qy - py) < 1e-9) xs.push(px, qx);
        else xs.push(px + (qx - px) * (y - py) / (qy - py));
      }
    }
    return [Math.min(...xs), Math.max(...xs)];
  };
  const n = Math.max(1, Math.ceil((y1 - y0) / step)), out = [];
  for (let k = 0; k < n; k++) {
    const ya = y0 + (y1 - y0) * k / n, yb = y0 + (y1 - y0) * (k + 1) / n;
    const [a, b] = [span(ya), span(yb)];
    const q = [Math.max(a[0], b[0]), ya, Math.min(a[1], b[1]), yb];
    if (q[0] < q[2]) out.push(q);
  }
  return out;
}

// A counter-clockwise ring moved `by` mm inward: each edge shifted along its inner normal, the
// corners where the shifted edges meet (a mitre).
export function insetRing(ring, by) {
  const n = ring.length;
  const shifted = ring.map((a, i) => {
    const b = ring[(i + 1) % n];
    const dx = b[0] - a[0], dy = b[1] - a[1], l = Math.hypot(dx, dy) || 1;
    const nx = -dy / l * by, ny = dx / l * by;               // the left normal: inward on a ccw ring
    return [[a[0] + nx, a[1] + ny], [b[0] + nx, b[1] + ny]];
  });
  return shifted.map((e, i) => {
    const [[x1, y1], [x2, y2]] = shifted[(i + n - 1) % n], [[x3, y3], [x4, y4]] = e;
    const d = (x1 - x2) * (y3 - y4) - (y1 - y2) * (x3 - x4);
    if (Math.abs(d) < 1e-9) return [x3, y3];                 // straight on: the shifted point
    const t = ((x1 - x3) * (y3 - y4) - (y1 - y3) * (x3 - x4)) / d;
    return [x1 + t * (x2 - x1), y1 + t * (y2 - y1)];
  });
}

// The walls round a counter-clockwise ring, from zb(y) up to zt(y), facing out.
export function walls(mesh, ring, zb, zt, mat) {
  const n = ring.length;
  for (let i = 0; i < n; i++) {
    const [ax, ay] = ring[i], [bx, by] = ring[(i + 1) % n];
    mesh.quad([ax, ay, zb(ay)], [bx, by, zb(by)], [bx, by, zt(by)], [ax, ay, zt(ay)], mat);
  }
}

// The face of a polygon (concave allowed) at height top(y), less rectangular holes, facing up:
// cut into bands at every corner's and hole edge's y, each band's inside spans (between pairs of
// the outline's edges) less the holes, one quad each. Returns the holes' outlines, as deck does.
export function outlineDeck(mesh, ring, holes, top, mat = "deck") {
  const n = ring.length;
  const y0 = Math.min(...ring.map((p) => p[1])), y1 = Math.max(...ring.map((p) => p[1]));
  const ys = [...new Set([...ring.map((p) => p[1]), ...holes.flatMap((h) => [h[1], h[3]]).filter((v) => y0 < v && v < y1)])].sort((a, b) => a - b);
  const tri = (a, b, c) => {
    if (Math.abs((b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0])) > 1e-9) mesh.tri(a, b, c, mat);
  };
  for (let j = 0; j + 1 < ys.length; j++) {
    const ya = ys[j], yb = ys[j + 1], ym = (ya + yb) / 2;
    const cross = [];
    for (let i = 0; i < n; i++) {
      const [px, py] = ring[i], [qx, qy] = ring[(i + 1) % n];
      if ((py < ym) === (qy < ym)) continue;
      const at = (y) => px + (qx - px) * (y - py) / (qy - py);
      cross.push([at(ym), at(ya), at(yb)]);
    }
    cross.sort((a, b) => a[0] - b[0]);
    const band = holes.filter((h) => h[1] < ym && ym < h[3]).map((h) => [h[0], h[2]]).sort((a, b) => a[0] - b[0]);
    const cuts = [];                                         // the band's holes, overlapping ones merged
    for (const h of band) {
      if (cuts.length && h[0] <= cuts[cuts.length - 1][1]) cuts[cuts.length - 1][1] = Math.max(cuts[cuts.length - 1][1], h[1]);
      else cuts.push([...h]);
    }
    for (let k = 0; k + 1 < cross.length; k += 2) {
      const L = cross[k], R = cross[k + 1];
      let left = [L[1], L[2]];                               // the piece's left side at ya and yb
      for (const [h0, h1] of cuts) {
        if (h1 <= L[0] || h0 >= R[0]) continue;
        const right = [Math.min(h0, R[1]), Math.min(h0, R[2])];
        const a = [left[0], ya], b = [Math.max(right[0], left[0]), ya], c = [Math.max(right[1], left[1]), yb], d = [left[1], yb];
        tri([a[0], a[1], top(ya)], [b[0], b[1], top(ya)], [c[0], c[1], top(yb)]);
        tri([a[0], a[1], top(ya)], [c[0], c[1], top(yb)], [d[0], d[1], top(yb)]);
        left = [Math.max(h1, L[1]), Math.max(h1, L[2])];
      }
      const a = [left[0], ya], b = [Math.max(R[1], left[0]), ya], c = [Math.max(R[2], left[1]), yb], d = [left[1], yb];
      tri([a[0], a[1], top(ya)], [b[0], b[1], top(ya)], [c[0], c[1], top(yb)]);
      tri([a[0], a[1], top(ya)], [c[0], c[1], top(yb)], [d[0], d[1], top(yb)]);
    }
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
