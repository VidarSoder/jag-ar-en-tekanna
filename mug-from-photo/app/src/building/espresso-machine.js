// The espresso machine the mug is shown on: a classic dual-boiler machine with an E61-style
// group, built from simple solids in millimetres. The mug stands on the drip tray's grille at
// the origin, the machine's front towards -y. Its height follows the mug (clearance): the
// spouts always end a little over the rim, so a tall mug lifts the group, the gauge and the
// top instead of meeting them, and a small one never looks lost under a high group.
//
// machineMesh(mugHeight) -> { position, normal, uv, material, ao } (Float32Arrays, plain
// triangles), drawn by viewer.js (MACHINE_FS gives each material its look):
//   0 chrome, 1 brushed steel, 2 black plastic, 3 dark wood, 4 gauge face, 5 rubber,
//   6 white porcelain, 7 the tray's dark inside.

export const MATERIAL = { chrome: 0, steel: 1, black: 2, wood: 3, gauge: 4, rubber: 5, porcelain: 6, dark: 7 };
export const COUNTER = -42;          // the counter's top, under the machine's feet (mm)
const GAP = 16, LOWEST = 72;         // the spouts' tips this far over the rim; never lower than LOWEST
const BODY = { x: 150, front: 100, back: 470 }; // half width, front face, back
export const FOOTPRINT = { x: BODY.x, front: -98, back: BODY.back }; // for the shadow on the counter

// The clearance under the spouts for a mug this tall.
export const clearanceFor = (mugHeight) => Math.max(mugHeight + GAP, LOWEST);

export function machineMesh(mugHeight) {
  const C = clearanceFor(mugHeight), H = C + 215; // spouts' tips, the top of the body
  const m = new Mesh();
  const { chrome, steel, black, wood, gauge, rubber, porcelain, dark } = MATERIAL;

  // Feet, the body, and its front panel (brushed: a mirror that size shows every lamp as a blot).
  for (const x of [-125, 125]) for (const y of [-70, 440]) m.lathe([0, 0, 1], [x, y, COUNTER], [[0, 0], [13, 0], [13, 0], [13, 10], [13, 10], [0, 10]], rubber, 0.5);
  m.box([0, (BODY.front + BODY.back) / 2, (COUNTER + 10 + H) / 2], [BODY.x, (BODY.back - BODY.front) / 2, (H - COUNTER - 10) / 2], 12, steel, 1);
  m.box([0, BODY.front - 2, (COUNTER + 12 + H - 4) / 2], [BODY.x - 4, 3, (H - 4 - COUNTER - 12) / 2], 6, steel, 1);

  // The drip tray: a steel tub with a chrome lip, its dark inside, and a grille of bars the
  // mug stands on (their tops at z = 0).
  m.box([0, 2, -18], [132, 98, 14], 6, steel, 0.9);
  m.box([0, -95, -18], [136, 4, 12], 3, chrome, 1);
  m.box([0, 2, -8], [124, 90, 0.5], 0.4, dark, 0.35);
  for (const [cx, cy, hx, hy] of [[0, -90, 128, 4], [0, 94, 128, 4], [-126, 2, 4, 94], [126, 2, 4, 94]]) m.box([cx, cy, -2], [hx, hy, 2], 1.5, chrome, 0.95);
  for (let x = -117; x <= 117.1; x += 7.8) m.box([x, 2, -2], [1.5, 87, 2], 0.9, steel, 0.85, 2);

  // The group: its neck out of the front, the bell, the lever, the portafilter under it with
  // its handle out to the front left, and two spouts.
  const G = [0, 8];
  m.lathe([0, -1, 0], [0, BODY.front, C + 80], [[0, -3], [44, -3], [44, -3], [44, 4], [44, 4], [32, 6], [30, 30], [30, 62], [0, 62]], chrome, 1);
  m.lathe([0, 0, 1], [G[0], G[1], C + 40], [[0, 0], [36, 0], [36, 0], [40, 6], [40, 14], [35, 22], [34, 30], [34, 58], [31, 66], [24, 74], [12, 78], [0, 79]], chrome, 1);
  m.tube([[0, G[1], C + 116], [10, G[1] - 4, C + 130], [34, G[1] - 14, C + 140], [62, G[1] - 22, C + 142]], 4.2, chrome, 1);
  m.lathe([0, 0, 1], [64, G[1] - 22, C + 133], [[0, 0], [7, 1], [10, 5], [10, 12], [7, 16], [0, 17]], black, 1);
  m.lathe([0, 0, 1], [G[0], G[1], C + 14], [[0, 0], [24, 0], [24, 0], [30, 3], [34, 10], [36, 20], [36, 20], [41, 21], [41, 26], [0, 26]], chrome, 0.95);
  const hand = [-Math.sin(0.6), -Math.cos(0.6), -0.07]; // out to the front left, clear of the view
  const at = (d) => [G[0] + hand[0] * d, G[1] + hand[1] * d, C + 24 + hand[2] * d];
  m.lathe(hand, at(36), [[0, 0], [9, 0], [9, 0], [10, 6], [10, 22], [12, 24], [12, 24], [0, 24]], chrome, 1);
  m.lathe(hand, at(60), [[0, 0], [12, 0], [12, 4], [13.5, 40], [14.5, 90], [13, 112], [8, 120], [0, 122]], wood, 1);
  m.lathe([0, 0, 1], [G[0], G[1], C + 6], [[0, 0], [7, 0], [11, 3], [13, 8], [0, 8]], chrome, 0.9);
  for (const s of [-1, 1]) m.tube([[G[0] + s * 5, G[1], C + 8], [G[0] + s * 8, G[1], C + 4], [G[0] + s * 10, G[1], C]], 3.2, chrome, 0.9);

  // The steam wand on the left and the hot-water spout on the right, each under its knob.
  for (const s of [-1, 1]) m.lathe([0, -1, 0], [s * 108, BODY.front, C + 138], [[0, 0], [14, 0], [14, 0], [18, 4], [18, 20], [15, 24], [0, 25]], black, 1);
  for (const s of [-1, 1]) m.lathe([0, -1, 0], [s * 108, BODY.front - 25, C + 138], [[0, 0], [6, 0], [6, 0], [6, 3], [0, 4]], chrome, 1);
  m.lathe([0, -1, 0], [-118, BODY.front, C + 92], [[0, 0], [11, 0], [11, 0], [11, 10], [7, 14], [0, 14]], chrome, 1);
  m.tube(curve([-118, BODY.front - 10, C + 92], [-122, 30, C + 88], [-127, 4, C + 30], [-128, -6, Math.max(C - 60, 30)]), 4.5, chrome, 1);
  m.lathe([0, 0, -1], [-128, -6, Math.max(C - 60, 30)], [[0, 0], [5, 0], [4, 10], [0, 12]], chrome, 1);
  m.lathe([0, -1, 0], [118, BODY.front, C + 92], [[0, 0], [11, 0], [11, 0], [11, 10], [7, 14], [0, 14]], chrome, 1);
  m.tube(curve([118, BODY.front - 10, C + 92], [120, 50, C + 90], [122, 40, C + 50], [122, 38, C + 28]), 5, chrome, 1);

  // The pressure gauge over the group, in a chrome bezel under glass, and two switches.
  const gz = C + 182;
  m.lathe([0, -1, 0], [0, BODY.front, gz], [[0, 0], [36, 0], [36, 0], [37, 4], [35, 9], [31, 11], [30, 9], [30, 9], [0, 9]], chrome, 1);
  m.disc([0, BODY.front - 8.6, gz], 29.5, gauge);
  for (const s of [-1, 1]) m.box([s * 64, BODY.front - 6, gz], [7, 5, 12], 2.5, black, 1);

  // The cup warmer on top: a chrome rail on four posts, and three small cups upside down.
  const top = H + 24, rx = 134, ry0 = BODY.front + 18, ry1 = BODY.back - 18;
  m.tube(roundedRectangle(rx, ry0, ry1, top, 18), 4, chrome, 1, true);
  for (const x of [-rx, rx]) for (const y of [ry0 + 18, ry1 - 18]) m.tube([[x, y, H - 2], [x, y, top]], 3.4, chrome, 1);
  for (const [x, y] of [[-62, 210], [-4, 236], [54, 205]]) {
    m.lathe([0, 0, 1], [x, y, H], [[0, 0], [33, 0], [33, 0], [34, 2], [31, 4], [0, 5]], porcelain, 0.8);
    m.lathe([0, 0, 1], [x, y, H + 4], [[0, 0], [27, 0], [27, 0], [28, 4], [26, 22], [21, 40], [19, 46], [19, 46], [0, 47]], porcelain, 0.9);
  }
  return m.arrays();
}

// Points along a cubic Bézier, for the wands.
function curve(a, b, c, d, n = 24) {
  const out = [];
  for (let i = 0; i <= n; i++) {
    const t = i / n, s = 1 - t;
    out.push([0, 1, 2].map((k) => s * s * s * a[k] + 3 * s * s * t * b[k] + 3 * s * t * t * c[k] + t * t * t * d[k]));
  }
  return out;
}

// A closed rectangle with rounded corners at height z, for the rail.
function roundedRectangle(x, y0, y1, z, r) {
  const out = [], corner = (cx, cy, a0) => { for (let i = 0; i <= 6; i++) { const a = a0 + (i / 6) * (Math.PI / 2); out.push([cx + r * Math.cos(a), cy + r * Math.sin(a), z]); } };
  corner(x - r, y0 + r, -Math.PI / 2); corner(x - r, y1 - r, 0); corner(-x + r, y1 - r, Math.PI / 2); corner(-x + r, y0 + r, Math.PI);
  return out;
}

const sub = (a, b) => [a[0] - b[0], a[1] - b[1], a[2] - b[2]];
const cross = (a, b) => [a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0]];
const norm = (a) => { const l = Math.hypot(...a) || 1; return [a[0] / l, a[1] / l, a[2] / l]; };

// Triangles with a normal, uv, material and occlusion per corner (drawn from both sides, so
// winding does not matter). Each solid is a grid of points (rows × columns) made into quads.
class Mesh {
  constructor() { this.p = []; this.n = []; this.uv = []; this.m = []; this.ao = []; }

  grid(P, N, UV, mat, ao) {
    const rows = P.length, cols = P[0].length;
    const put = (i, j) => { this.p.push(...P[i][j]); this.n.push(...N[i][j]); this.uv.push(...UV[i][j]); this.m.push(mat); this.ao.push(ao); };
    for (let i = 0; i < rows - 1; i++) for (let j = 0; j < cols - 1; j++) {
      put(i, j); put(i + 1, j); put(i + 1, j + 1);
      put(i, j); put(i + 1, j + 1); put(i, j + 1);
    }
  }

  // A solid of revolution round `axis` through `base`: profile [[radius, distance along the
  // axis]]. A point given twice makes a sharp edge there.
  lathe(axis, base, profile, mat, ao, seg = 56) {
    const w = norm(axis), u = norm(Math.abs(w[2]) < 0.9 ? cross(w, [0, 0, 1]) : cross(w, [1, 0, 0])), v = cross(w, u);
    const P = [], N = [], UV = [];
    // The profile's own normals (outwards, in the radius-height plane), sharp where repeated.
    const pn = profile.map(([r, h], k) => {
      const prev = profile[k - 1], next = profile[k + 1];
      const before = prev && (prev[0] !== r || prev[1] !== h) ? prev : null, after = next && (next[0] !== r || next[1] !== h) ? next : null;
      const a = before ?? [r, h], b = after ?? [r, h];
      let t = [b[0] - a[0], b[1] - a[1]];
      if (!before && !after) t = [0, 1];
      const l = Math.hypot(...t) || 1;
      return [t[1] / l, -t[0] / l]; // (dr, dh) turned: outward radial, along the axis
    });
    // A repeated point keeps the side it continues: the first copy faces back, the second forward.
    for (let k = 0; k < profile.length; k++) {
      const [r, h] = profile[k], prev = profile[k - 1], next = profile[k + 1];
      if (next && next[0] === r && next[1] === h && prev) { const t = [r - prev[0], h - prev[1]], l = Math.hypot(...t) || 1; pn[k] = [t[1] / l, -t[0] / l]; }
    }
    for (let k = 0; k < profile.length; k++) {
      const [r, h] = profile[k], [nr, nh] = pn[k];
      const row = [], nrow = [], uvrow = [];
      for (let j = 0; j <= seg; j++) {
        const a = (j / seg) * 2 * Math.PI, c = Math.cos(a), s = Math.sin(a);
        const radial = [u[0] * c + v[0] * s, u[1] * c + v[1] * s, u[2] * c + v[2] * s];
        row.push([0, 1, 2].map((i) => base[i] + radial[i] * r + w[i] * h));
        nrow.push(norm([0, 1, 2].map((i) => radial[i] * nr + w[i] * nh)));
        uvrow.push([j / seg, k / (profile.length - 1)]);
      }
      P.push(row); N.push(nrow); UV.push(uvrow);
    }
    this.grid(P, N, UV, mat, ao);
  }

  // A flat disc facing -y (the gauge's face), its uv across it (0..1).
  disc(center, radius, mat, seg = 64) {
    const P = [[], []], N = [[], []], UV = [[], []];
    for (let j = 0; j <= seg; j++) {
      const a = (j / seg) * 2 * Math.PI, c = Math.cos(a), s = Math.sin(a);
      P[0].push([...center]); P[1].push([center[0] + radius * c, center[1], center[2] + radius * s]);
      N[0].push([0, -1, 0]); N[1].push([0, -1, 0]);
      UV[0].push([0.5, 0.5]); UV[1].push([0.5 + 0.5 * c, 0.5 + 0.5 * s]);
    }
    this.grid(P, N, UV, mat, 1);
  }

  // A box with rounded edges: centre, half sizes, edge radius. Each face is a grid, its
  // points pushed out from the inner box (half sizes less the radius) to the radius, which
  // rounds the edges and corners; `edge` points go round each rounded edge.
  box(c, h, r, mat, ao, edge = 4) {
    r = Math.min(r, ...h);
    const inner = h.map((v) => v - r);
    const steps = (i) => {
      const s = [];
      for (let k = edge; k >= 1; k--) s.push(-inner[i] - r * Math.sin((k / edge) * (Math.PI / 2)));
      s.push(-inner[i]); s.push(inner[i]);
      for (let k = 1; k <= edge; k++) s.push(inner[i] + r * Math.sin((k / edge) * (Math.PI / 2)));
      return s;
    };
    for (const axis of [0, 1, 2]) for (const side of [-1, 1]) {
      const [a, b] = [0, 1, 2].filter((i) => i !== axis), sa = steps(a), sb = steps(b);
      const P = [], N = [], UV = [];
      for (const x of sa) {
        const row = [], nrow = [], uvrow = [];
        for (const y of sb) {
          const q = [0, 0, 0]; q[axis] = side * h[axis]; q[a] = x; q[b] = y;
          const k = q.map((v, i) => Math.max(-inner[i], Math.min(inner[i], v)));
          const d = norm(sub(q, k));
          row.push([0, 1, 2].map((i) => c[i] + k[i] + d[i] * r)); nrow.push(d);
          uvrow.push([(x + h[a]) / (2 * h[a]), (y + h[b]) / (2 * h[b])]);
        }
        P.push(row); N.push(nrow); UV.push(uvrow);
      }
      this.grid(P, N, UV, mat, ao);
    }
  }

  // A tube of round section along a path (closed: a loop), its ends left open (they meet a
  // body or a knob).
  tube(path, radius, mat, ao, closed = false, seg = 20) {
    const pts = closed ? [...path, path[0], path[1]] : path;
    const n = closed ? pts.length - 1 : pts.length;
    let t0 = norm(sub(pts[1], pts[0])), side = norm(Math.abs(t0[2]) < 0.9 ? cross(t0, [0, 0, 1]) : cross(t0, [1, 0, 0]));
    const P = [], N = [], UV = [];
    for (let k = 0; k < n; k++) {
      const t = norm(k === 0 ? sub(pts[1], pts[0]) : k === pts.length - 1 ? sub(pts[k], pts[k - 1]) : sub(pts[k + 1], pts[k - 1]));
      side = norm(cross(cross(t, side), t)); // carried along without twisting
      const up = cross(t, side);
      const row = [], nrow = [], uvrow = [];
      for (let j = 0; j <= seg; j++) {
        const a = (j / seg) * 2 * Math.PI, d = [0, 1, 2].map((i) => side[i] * Math.cos(a) + up[i] * Math.sin(a));
        row.push([0, 1, 2].map((i) => pts[k][i] + d[i] * radius)); nrow.push(d); uvrow.push([j / seg, k / (n - 1)]);
      }
      P.push(row); N.push(nrow); UV.push(uvrow);
    }
    this.grid(P, N, UV, mat, ao);
  }

  arrays() {
    return { position: new Float32Array(this.p), normal: new Float32Array(this.n), uv: new Float32Array(this.uv), material: new Float32Array(this.m), ao: new Float32Array(this.ao) };
  }
}
