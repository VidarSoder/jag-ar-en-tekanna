// A keyboard as triangles, from the builder's input (from-description.js toRef).
//
// Millimetres; x to the right, y toward the back, z up; the case's front-left bottom corner near the
// origin. Keys come in key units (u, top-left origin, y down, as keyboard/1 and KLE), placed at the
// pitch. The case is a rounded-rectangle wedge (its top a plane rising from the front height to the
// back height), per body a tray round the mechanism with a top deck that has a hole per keycap; a
// body with its own outline (bodies[].shell.outlineMm, or case.outlineMm on a board of one body) is
// that polygon instead, walls up to the deck, a body with a placement is drawn in its own frame and
// moved where it lies, and a body with no keys (a palm rest) is its outline as a solid. The
// keycaps follow their profile's row heights and top tilts (description/keycap-profiles.json, or
// keycaps.profileGeometry; a key's own profile for a cap from another set): a frustum with rounded
// corners, the top tilted per row and dished; an artisan is drawn in its own form (dome, block,
// cylinder, gem). Every triangle carries a material; the keycaps share "keys", textured with the
// legend atlas (legends.js).
// A rotated key's cap is drawn turned; a key of kind "encoder" is a knob; knobs, rollers and buttons
// off the grid sit on the case; decals and special caps can take their pixels from the photo.
//
//   const built = build(ref, { profiles, internals });   // internals: internalsOf(mechanisms)
//   built.mesh (shapes.js Mesh), built.atlas ({ layout, faces }, painted by legends.js), built.parts

import { bodies, bodyPlaces, controlsOf, keyColours, keyRects, keyTurn } from "./from-description.js";
import { layoutAtlas } from "./legends.js";
import { cos, pyRound, radians, sin, tan } from "./python-numbers.js";
import { camera, decalTexture, photoSkin, skinAtlas, specialCap } from "./photo-print.js";
import { ccw, deck, holeEdges, insetRing, Mesh, outlineDeck, prism, roundedRect, strips, walls } from "./shapes.js";

// The case as a tray: outer walls up to the rim (rim(y)), a band across the rim's top, inner
// walls down to the floor (floor(y)), the floor, and the bottom.
export function tray(mesh, outerBox, radius, innerBox, rim, floor, mat = "case") {
  const [ox0, oy0, ox1, oy1] = outerBox;
  const [ix0, iy0, ix1, iy1] = innerBox;
  const outer = roundedRect(ox0, oy0, ox1, oy1, radius, 6);
  const inner = roundedRect(ix0, iy0, ix1, iy1, Math.max(0.5, radius - Math.min(ix0 - ox0, iy0 - oy0, ox1 - ix1, oy1 - iy1)), 6);
  const n = outer.length;
  const p = (q, z) => [q[0], q[1], z];
  for (let i = 0; i < n; i++) {
    const a = outer[i], b = outer[(i + 1) % n];
    mesh.quad(p(a, 0.0), p(b, 0.0), p(b, rim(b[1])), p(a, rim(a[1])), mat);                   // outer wall
    const c = inner[i], d = inner[(i + 1) % n];
    mesh.quad(p(a, rim(a[1])), p(b, rim(b[1])), p(d, rim(d[1])), p(c, rim(c[1])), mat);       // rim band
    mesh.quad(p(d, rim(d[1])), p(d, floor(d[1])), p(c, floor(c[1])), p(c, rim(c[1])), mat);   // inner wall
  }
  const cx = (ix0 + ix1) / 2, cy = (iy0 + iy1) / 2;
  for (let i = 0; i < n; i++) {
    const c = inner[i], d = inner[(i + 1) % n];
    mesh.tri([cx, cy, floor(cy)], p(c, floor(c[1])), p(d, floor(d[1])), mat);                // floor
    const a = outer[i], b = outer[(i + 1) % n];
    mesh.tri([(ox0 + ox1) / 2, (oy0 + oy1) / 2, 0.0], p(b, 0.0), p(a, 0.0), mat);             // bottom
  }
}

const KNOB_RIDGES = 36;          // knurls round a knob's side (an approximation: knobs vary)

// A rotary knob standing on z0: a knurled side (ridges in and out), a chamfer to a flat top, and a
// short line on the top showing where it points.
export function knob(mesh, cx, cy, z0, d, h, mat, markMat = "knob-mark") {
  const n = KNOB_RIDGES * 2;
  const at = (r, k, z) => [cx + r * cos(2 * Math.PI * k / n), cy + r * sin(2 * Math.PI * k / n), z];
  const side = (k) => (k % 2 === 0 ? d / 2 : d / 2 - 0.35);
  const ring = (f) => Array.from({ length: n }, (_, k) => f(k));
  prism(mesh, ring((k) => at(side(k), k, z0)), ring((k) => at(side(k), k, z0 + h - 0.8)), mat);
  prism(mesh, ring((k) => at(side(k), k, z0 + h - 0.8)), ring((k) => at(d / 2 - 0.8, k, z0 + h)), mat, mat, [cx, cy, z0 + h]);
  const w = 0.5, l = d * 0.28;                               // the pointer, toward the back
  mesh.quad([cx - w, cy + d / 2 - 1.4 - l, z0 + h + 0.03], [cx + w, cy + d / 2 - 1.4 - l, z0 + h + 0.03],
    [cx + w, cy + d / 2 - 1.4, z0 + h + 0.03], [cx - w, cy + d / 2 - 1.4, z0 + h + 0.03], markMat);
}

// A roller (a wheel turned by its edge): ridged round its rim, its axis left to right, its middle at z.
export function roller(mesh, cx, cy, z, d, width, mat) {
  const n = KNOB_RIDGES * 2;
  const rim = (k) => (k % 2 === 0 ? d / 2 : d / 2 - 0.4);
  const at = (x, k) => [x, cy + rim(k) * cos(2 * Math.PI * k / n), z + rim(k) * sin(2 * Math.PI * k / n)];
  const x0 = cx - width / 2, x1 = cx + width / 2;
  for (let k = 0; k < n; k++) {
    mesh.quad(at(x0, k), at(x0, k + 1), at(x1, k + 1), at(x1, k), mat);
    mesh.tri([x0, cy, z], at(x0, k + 1), at(x0, k), mat);
    mesh.tri([x1, cy, z], at(x1, k), at(x1, k + 1), mat);
  }
}

export function rowOf(key, profile) {
  const rows = profile.rows ?? {};
  const want = key.profileRow;
  if (want != null && Object.hasOwn(rows, want)) return rows[want];
  const first = Object.values(rows)[0];
  return first ?? { heightMm: 9.0, topTiltDeg: 0 };
}

// lo..hi shrunk by `by` on each side, but never below `least` mm (or its own size) across: a tiny
// key (a 3 mm bar button) keeps a cap rather than turning inside out.
export function inset(lo, hi, by, least = 0.6) {
  if (hi - lo - 2 * by >= least) return [lo + by, hi - by];
  const half = Math.min(least, hi - lo) / 2, mid = (lo + hi) / 2;
  return [mid - half, mid + half];
}

// The cap's sizes from its profile: the gap to the pitch and the top's shrink, each way (mm).
function capSizes(profile) {
  const bw = profile.bottomMm ?? {}, tw = profile.topMm ?? {};
  return {
    dw: 19.05 - (bw.w || 18.16), dd: 19.05 - (bw.d || 18.16),
    sw: (bw.w || 18.16) - (tw.w || 12.36), sd: (bw.d || 18.16) - (tw.d || 14.16),
  };
}

// The cap's top face [tx0, ty0, tx1, ty1] in mm over the slot (x0..x1, y0..y1).
export function capTop(x0, y0, x1, y1, profile) {
  const { dw, dd, sw, sd } = capSizes(profile);
  const [bx0, bx1] = inset(x0, x1, dw / 2), [by0, by1] = inset(y0, y1, dd / 2);
  const [tx0, tx1] = inset(bx0, bx1, sw / 2), [ty0, ty1] = inset(by0, by1, sd / 2);
  return [tx0, ty0, tx1, ty1];
}

// A dished top's normals: its height falls with the square of the distance across from its middle, so its slope is
// linear in x, and the triangles from its centre shade as the cylinder they stand for.
const dished = (x0, x1, dish, tilt) => ([x]) => {
  const W = x1 - x0, s = W > 0 ? Math.min(Math.max(2 * (x - (x0 + x1) / 2) / W, -1), 1) : 0;
  const n = [W > 0 ? -4 * dish * s / W : 0, tan(tilt), 1];
  const len = Math.sqrt(n[0] * n[0] + n[1] * n[1] + 1);
  return n.map((v) => v / len);
};

// One keycap over the slot (x0..x1, y0..y1) in mm, base at baseZ. With `cell` (its place in the
// legend atlas), the top face maps onto the cell (the back edge at the cell's top) and the sides
// onto a plain spot of it.
export function keycap(mesh, x0, y0, x1, y1, baseZ, profile, row, mat, cell = null, cleanSides = false) {
  const { dw, dd, sw, sd } = capSizes(profile);
  const [bx0, bx1] = inset(x0, x1, dw / 2), [by0, by1] = inset(y0, y1, dd / 2);
  const [tx0, tx1] = inset(bx0, bx1, sw / 2), [ty0, ty1] = inset(by0, by1, sd / 2);
  const h = row.heightMm || 9.0;
  const tilt = radians(row.topTiltDeg || 0);
  const dish = profile.dishDepthMm || 0.0;
  const cy = (ty0 + ty1) / 2;
  const W = tx1 - tx0;
  const bottom = roundedRect(bx0, by0, bx1, by1, 1.0).map(([x, y]) => [x, y, baseZ]);
  const topZ = (x, y) => {
    const s = W > 0 ? 2 * (x - (tx0 + tx1) / 2) / W : 0;
    const k = W > 0 ? s * s : 0;
    return baseZ + h - (y - cy) * tan(tilt) - dish * (1 - Math.min(k, 1));
  };
  const top = roundedRect(tx0, ty0, tx1, ty1, 2.0).map(([x, y]) => [x, y, topZ(x, y)]);
  const centre = [(tx0 + tx1) / 2, cy, topZ((tx0 + tx1) / 2, cy)];
  if (cell && cleanSides) {
    const [u0, v0, u1, v1] = cell.rect, plain = cell.plain;
    mesh.uvOf = () => plain;                                // side skirts: solid cap colour, never smeared legends
    prism(mesh, bottom, top, mat, null);
    mesh.uvOf = (q) => {
      const fx = Math.min(Math.max((q[0] - tx0) / (tx1 - tx0), 0), 1);
      const fy = Math.min(Math.max((ty1 - q[1]) / (ty1 - ty0), 0), 1);
      return [u0 + fx * (u1 - u0), v0 + fy * (v1 - v0)];
    };
    mesh.normalOf = dished(tx0, tx1, dish, tilt);
    const n = top.length;
    for (let i = 0; i < n; i++) mesh.tri(centre, top[i], top[(i + 1) % n], mat);
    mesh.uvOf = mesh.normalOf = null;
    return;
  }
  if (cell) {
    const [u0, v0, u1, v1] = cell.rect, plain = cell.plain;
    const topLevel = baseZ + h - dish - Math.abs(ty1 - ty0) * Math.abs(tan(tilt)) - 0.5;
    mesh.uvOf = (q) => {
      if (q[2] < topLevel) return plain;                    // bottom ring: a side
      const fx = Math.min(Math.max((q[0] - tx0) / (tx1 - tx0), 0), 1);
      const fy = Math.min(Math.max((ty1 - q[1]) / (ty1 - ty0), 0), 1);
      return [u0 + fx * (u1 - u0), v0 + fy * (v1 - v0)];
    };
  }
  prism(mesh, bottom, top, mat);
  mesh.normalOf = dished(tx0, tx1, dish, tilt);
  for (let i = 0; i < top.length; i++) mesh.tri(centre, top[i], top[(i + 1) % top.length], mat);
  mesh.uvOf = mesh.normalOf = null;
}

// Two rectangles (mm) of one key as an L: the taller as its stem, the other ending level with it at the back or the
// front and sticking out on one side (an ISO Enter, an old wide-foot Enter). Null when they are not that.
export function lShape(a, b) {
  const [stem, bar] = a[3] - a[1] >= b[3] - b[1] ? [a, b] : [b, a];
  const near = (p, q) => Math.abs(p - q) < 0.4;
  const back = near(bar[3], stem[3]), front = near(bar[1], stem[1]);
  const left = stem[0] - bar[0] > 1.5 && bar[2] < stem[2] + 0.4 && bar[2] > stem[0] - 0.4;
  const right = bar[2] - stem[2] > 1.5 && bar[0] > stem[0] - 0.4 && bar[0] < stem[2] + 0.4;
  if (back === front || left === right || (stem[3] - stem[1]) - (bar[3] - bar[1]) < 3) return null;
  return { stem, bar, back, left };
}

// That L's outline (counter-clockwise from above), its edges moved inward by (ix, iy) mm, its corners round.
function lRing({ stem, bar, back, left }, ix, iy, r, seg = 4) {
  const fx = left ? 1 : -1, fy = back ? 1 : -1;              // worked out as an ISO Enter (nub back left), then mirrored
  const [sx0, sx1] = [fx * (left ? stem[0] : stem[2]) + ix, fx * (left ? stem[2] : stem[0]) - ix];
  const [sy0, y1] = [fy * (back ? stem[1] : stem[3]) + iy, fy * (back ? stem[3] : stem[1]) - iy];
  const bx0 = fx * (left ? bar[0] : bar[2]) + ix, by0 = fy * (back ? bar[1] : bar[3]) + iy;
  const at = [[sx0, sy0], [sx1, sy0], [sx1, y1], [bx0, y1], [bx0, by0], [sx0, by0]];
  const len = (p, q) => Math.abs(p[0] - q[0]) + Math.abs(p[1] - q[1]);
  const out = [];
  at.forEach((p, k) => {
    const prev = at[(k + 5) % 6], next = at[(k + 1) % 6];
    const d1 = [Math.sign(p[0] - prev[0]), Math.sign(p[1] - prev[1])], d2 = [Math.sign(next[0] - p[0]), Math.sign(next[1] - p[1])];
    const q = Math.min(k === 5 ? r * 0.4 : r, 0.45 * len(p, prev), 0.45 * len(p, next));
    for (let i = 0; i <= seg; i++) {
      const t = radians(90 * i / seg), c = [p[0] + (d2[0] - d1[0]) * q, p[1] + (d2[1] - d1[1]) * q];
      out.push([fx * (c[0] - d2[0] * q * cos(t) + d1[0] * q * sin(t)), fy * (c[1] - d2[1] * q * cos(t) + d1[1] * q * sin(t))]);
    }
  });
  return fx * fy < 0 ? out.reverse() : out;
}

// The part of a ring on one side of a line across it (axis 0: x, 1: y; keep the side where sign * (v - at) >= 0).
function clipped(ring, axis, at, sign) {
  const out = [];
  ring.forEach((p, i) => {
    const q = ring[(i + 1) % ring.length];
    const [dp, dq] = [p, q].map((v) => (Math.abs(v[axis] - at) < 1e-6 ? 0 : sign * (v[axis] - at)));
    if (dp >= 0) out.push(dp === 0 ? p.map((v, k) => (k === axis ? at : v)) : p);
    if ((dp > 0 && dq < 0) || (dp < 0 && dq > 0)) {
      const t = dp / (dp - dq), m = [p[0] + t * (q[0] - p[0]), p[1] + t * (q[1] - p[1])];
      m[axis] = at;
      out.push(m);
    }
  });
  return out;
}

// One L-shaped keycap (lShape), as keycap: its sides plain, its top in one face, the legend's cell on its stem or
// (onBar) its bar, the rest plain.
export function keycapL(mesh, shape, baseZ, profile, row, mat, cell, onBar) {
  const { dw, dd, sw, sd } = capSizes(profile);
  const { stem, bar, back, left } = shape;
  const h = row.heightMm || 9.0, tilt = radians(row.topTiltDeg || 0), dish = profile.dishDepthMm || 0.0;
  const [ix, iy] = [dw / 2 + sw / 2, dd / 2 + sd / 2];
  const x0 = Math.min(stem[0], bar[0]) + ix, x1 = Math.max(stem[2], bar[2]) - ix, cy = (stem[1] + stem[3]) / 2;
  const topZ = (x, y) => {
    const s = 2 * (x - (x0 + x1) / 2) / (x1 - x0);
    return baseZ + h - (y - cy) * tan(tilt) - dish * (1 - Math.min(s * s, 1));
  };
  const flat = lRing(shape, ix, iy, 2.0);
  const bottom = lRing(shape, dw / 2, dd / 2, 1.0).map(([x, y]) => [x, y, baseZ]);
  const face = capTop(...(onBar ? bar : stem), profile);     // where the legend's cell lies
  const [u0, v0, u1, v1] = cell.rect;
  const onCell = (q) => [u0 + Math.min(Math.max((q[0] - face[0]) / (face[2] - face[0]), 0), 1) * (u1 - u0),
    v0 + Math.min(Math.max((face[3] - q[1]) / (face[3] - face[1]), 0), 1) * (v1 - v0)];
  mesh.uvOf = () => cell.plain;
  prism(mesh, bottom, flat.map(([x, y]) => [x, y, topZ(x, y)]), mat, null);
  // Cut beside the legend's face, so the cell lies on it undistorted, and at the inner corner: the fillet there is a
  // piece of its own (seen whole only from the corner), and all three share the corner.
  const axis = onBar ? 1 : 0, across = 1 - axis, sign = (onBar ? back : left) ? 1 : -1, beside = (onBar ? left : back) ? 1 : -1;
  const corner = [left ? stem[0] + ix : stem[2] - ix, back ? bar[1] + iy : bar[3] - iy];
  const at = corner[axis], rest = clipped(flat, axis, at, -sign), lettered = [];
  clipped(flat, axis, at, sign).forEach((p, i, ring) => {
    const q = ring[(i + 1) % ring.length];
    lettered.push(p);
    if (p[axis] === at && q[axis] === at && (p[across] - corner[across]) * (q[across] - corner[across]) < -1e-9) lettered.push(corner);
  });
  const pieces = [[lettered, onCell, null], [clipped(rest, across, corner[across], beside), () => cell.plain, null],
    [clipped(rest, across, corner[across], -beside), () => cell.plain, corner]];
  mesh.normalOf = dished(x0, x1, dish, tilt);
  for (const [piece, uv, from] of pieces) {
    if (piece.length < 3) continue;
    mesh.uvOf = uv;
    const xs = piece.map((p) => p[0]), ys = piece.map((p) => p[1]);
    const mid = from ?? [(Math.min(...xs) + Math.max(...xs)) / 2, (Math.min(...ys) + Math.max(...ys)) / 2];
    const ring = piece.map(([x, y]) => [x, y, topZ(x, y)]);
    const same = (p) => Math.hypot(p[0] - mid[0], p[1] - mid[1]) < 1e-6;
    ring.forEach((p, i) => {
      const q = ring[(i + 1) % ring.length];
      if (!same(p) && !same(q)) mesh.tri([...mid, topZ(...mid)], p, q, mat);
    });
  }
  mesh.uvOf = mesh.normalOf = null;
}

// An artisan (keys[].artisan) over the slot (x0..x1, y0..y1) in mm, base at baseZ, on the board
// profile's footprint: dome (a short base under a resin dome), block (straight sides, a flat top),
// cylinder (a round column) or gem (a block under a faceted crown with a flat table). Its picture
// (the cell) is seen from above: every point above the base maps onto the cell by where it lies
// over the footprint; the base's sides take the plain spot.
export const ARTISAN_HEIGHT = { dome: 14.0, block: 13.0, cylinder: 12.0, gem: 13.0 };

export function artisanTop(x0, y0, x1, y1, profile, shape) {
  const { dw, dd } = capSizes(profile);
  const [bx0, bx1] = inset(x0, x1, dw / 2), [by0, by1] = inset(y0, y1, dd / 2);
  if (shape !== "cylinder") return [bx0, by0, bx1, by1];
  const r = Math.min(bx1 - bx0, by1 - by0) / 2, cx = (bx0 + bx1) / 2, cy = (by0 + by1) / 2;
  return [cx - r, cy - r, cx + r, cy + r];
}

export function artisan(mesh, x0, y0, x1, y1, baseZ, profile, { shape, heightMm }, mat, cell = null) {
  const [fx0, fy0, fx1, fy1] = artisanTop(x0, y0, x1, y1, profile, shape);
  const H = heightMm ?? ARTISAN_HEIGHT[shape] ?? 13.0;
  const side = Math.min(fx1 - fx0, fy1 - fy0);
  const ringAt = (t, z, r = 1.2, seg = 4) => roundedRect(fx0 + t, fy0 + t, fx1 - t, fy1 - t, r, seg).map(([x, y]) => [x, y, baseZ + z]);
  const round = shape === "cylinder" ? side / 2 : shape === "gem" ? 2.4 : 1.2;
  const seg = shape === "cylinder" ? 10 : shape === "gem" ? 1 : 4;
  const baseH = shape === "dome" ? 4.0 : shape === "gem" ? 0.5 * H : H;
  if (cell) {
    const [u0, v0, u1, v1] = cell.rect;
    mesh.uvOf = (q) => (q[2] < baseZ + baseH - 0.5 ? cell.plain
      : [u0 + Math.min(Math.max((q[0] - fx0) / (fx1 - fx0), 0), 1) * (u1 - u0), v0 + Math.min(Math.max((fy1 - q[1]) / (fy1 - fy0), 0), 1) * (v1 - v0)]);
  }
  const rings = [ringAt(0, 0, round, seg), ringAt(0.3, baseH, round, seg)];
  if (shape === "dome") {                                    // a quarter circle's profile, inset as it rises
    const R = H - baseH, inward = Math.min(side * 0.42, R);
    for (let k = 1; k <= 6; k++) {
      const a = (k / 6) * Math.PI / 2;
      rings.push(ringAt(0.3 + inward * (1 - Math.cos(a)), baseH + R * Math.sin(a), Math.max(1.2, side * 0.42 * (1 - Math.cos(a))), 4));
    }
  } else if (shape === "gem") {                               // the crown's facets up to its table
    rings.push(ringAt(side * 0.16, 0.8 * H, round, 1), ringAt(side * 0.3, H, round, 1));
  }
  for (let k = 0; k + 1 < rings.length; k++) prism(mesh, rings[k], rings[k + 1], mat, k + 2 === rings.length ? mat : null);   // the top closed
  mesh.uvOf = null;
}

const rgb = (h) => [1, 3, 5].map((i) => parseInt(h.slice(i, i + 2), 16));
const MISSING = ["cap-missing", "switch-missing", "empty"];

// Triangles for the case and every key, and the parts (for the GLB's nodes and the animation).
// With ref.photo (RGB pixels) and ref.camera (fitted to it), decals take their pixels from the
// photo and special caps its print (photo-print.js).
export function build(ref, { profiles, internals, cleanSides = false }) {
  const kb = ref.keyboard;
  const pitch = ref.pitchMm ?? 19.05;
  const c = ref.case;                                       // in u: left, back (top of photo), right, front
  const [left, back, right, front] = c.extentU;
  const W = (right - left) * pitch, D = (front - back) * pitch;
  const fh = c.frontHeightMm, bh = c.backHeightMm;
  const r = c.cornerRadiusMm ?? 6.0;
  const toMm = (u, v) => [(u - left) * pitch, (front - v) * pitch];   // u (y down) -> mm (y back)
  const plane = (y) => fh + (bh - fh) * y / D;
  const mesh = new Mesh();
  const keycaps = kb.keycaps ?? {};
  let profile = keycaps.profileGeometry || (Object.hasOwn(profiles, keycaps.profile ?? "") ? profiles[keycaps.profile] : profiles.oem);
  if (profile.basis === "unknown") profile = profiles.oem;
  const sink = c.keySinkMm ?? 2.0;
  const capBase = (y) => plane(y) - sink;
  const drawing = ref.legendDrawing ?? {};
  // A key's own profile (keys[].profile: a cap from another set) when the table has it, else the board's.
  const profileOf = (key) => (key.profile && Object.hasOwn(profiles, key.profile) && profiles[key.profile].basis !== "unknown" ? profiles[key.profile] : profile);
  const caps = [], faces = [], slots = new Map(), capOf = new Map(), legendParts = new Map();
  kb.keys.forEach((key, i) => {
    const state = key.state ?? "complete";
    const [cap, legendColour] = keyColours(kb, key);
    const rects = keyRects(key);
    // On an ISO Enter (1.25×2u vertical stem overlapped at top by a 1.5×1u top bar), place the legend on the
    // unobstructed wide top bar (j=1) so the top cap never slices across the "Enter" text.
    const legendPart = rects.length === 2 && rects[0][3] > 1.5 && rects[1][2] > rects[0][2] && Math.abs(rects[1][1] - rects[0][1]) < 0.01 ? 1 : 0;
    legendParts.set(i, legendPart);
    rects.forEach(([x, y, w, h], j) => {
      const [ax, ay] = toMm(x, y + h);
      const [bx, by] = toMm(x + w, y);
      if (j === 0) slots.set(i, [key, ax, ay, bx, by, state]);
      if (MISSING.includes(state)) return;                  // no cap on it: the board as it is
      const [tx0, ty0, tx1, ty1] = key.artisan ? artisanTop(ax, ay, bx, by, profile, key.artisan.shape) : capTop(ax, ay, bx, by, profileOf(key));
      const draw = drawing[String(i)] ?? {};
      faces.push({ wMm: tx1 - tx0, hMm: ty1 - ty0, capRgb: rgb(cap), legend: j === legendPart ? draw.legend ?? key.legend : null,
        style: draw.style ?? "center", worn: draw.worn, bar: draw.bar && j === legendPart, colour: rgb(legendColour), marks: j === legendPart ? key.marks : null });
      caps.push([i, key, ax, ay, bx, by]);
      if (!capOf.has(i)) capOf.set(i, cap);
    });
  });
  // A rotated key (KLE's r, rx, ry): its cap is drawn turned (mesh.xform); its switch, holes and
  // cut-outs sit under the turned cap's middle, square to the board.
  const turnOf = (key) => {
    const t = keyTurn(key);
    if (!t) return null;
    const [cx, cy] = toMm(t[1], t[2]);
    const a = -radians(t[0]);                                // clockwise on the layout (y down) is negative here
    return (q) => [cx + (q[0] - cx) * cos(a) - (q[1] - cy) * sin(a), cy + (q[0] - cx) * sin(a) + (q[1] - cy) * cos(a), ...q.slice(2)];
  };
  const turns = new Map();
  kb.keys.forEach((k, i) => { if (keyTurn(k)) turns.set(i, turnOf(k)); });
  const settled = (i, ax, ay, bx, by) => {
    if (!turns.has(i)) return [ax, ay, bx, by];
    const [mx, my] = turns.get(i)([(ax + bx) / 2, (ay + by) / 2]);
    return [mx - (bx - ax) / 2, my - (by - ay) / 2, mx + (bx - ax) / 2, my + (by - ay) / 2];
  };
  // The description's own bodies (bodies[], from-description.js bodyPlaces): each drawn in its own
  // frame (the layout as drawn) and moved where it lies by mesh.xform, turned yawDeg (clockwise seen
  // from above) round the middle of its keys, then shifted dxMm, dyMm (toward the typist). A key on a
  // moved body has its cap turned by its own turn first. Without bodies[] nothing moves.
  const places = bodyPlaces(kb, pitch);
  const moveOf = (b) => {
    if (!b.moved) return null;
    const [cx, cy] = toMm(...b.pivot);
    const a = -radians(b.yawDeg);
    return (q) => [cx + (q[0] - cx) * cos(a) - (q[1] - cy) * sin(a) + b.dxMm, cy + (q[0] - cx) * sin(a) + (q[1] - cy) * cos(a) - b.dyMm, ...q.slice(2)];
  };
  const moves = places ? places.map(moveOf) : [];
  const placeOf = new Map();                                 // key -> its body's move
  moves.forEach((move, g) => { if (move) for (const i of places[g].keys) placeOf.set(i, move); });
  const seated = (i, ax, ay, bx, by) => {                    // settled, then where its body lies
    const q = settled(i, ax, ay, bx, by);
    if (!placeOf.has(i)) return q;
    const [mx, my] = placeOf.get(i)([(q[0] + q[2]) / 2, (q[1] + q[3]) / 2]);
    return [mx - (q[2] - q[0]) / 2, my - (q[3] - q[1]) / 2, mx + (q[2] - q[0]) / 2, my + (q[3] - q[1]) / 2];
  };
  const movedAnatomy = (a, move) => {                        // what the internals place, where the body lies
    const at = (p) => move(p).slice(0, 2).map((v) => pyRound(v, 2));
    return { ...a, ...(a.controller ? { controller: { ...a.controller, atMm: at(a.controller.atMm) } } : {}),
      ...(a.connector ? { connector: { ...a.connector, atMm: at(a.connector.atMm) } } : {}), ...(a.screws ? { screws: a.screws.map(at) } : {}) };
  };
  // What is inside, per body (a split board's halves each have theirs): the mechanism's layers and
  // every key's switch, under its cap.
  const formSplit = kb.form?.split;
  const groups = places ? places.map((b) => b.keys)
    : kb.keys.length > 1 ? bodies(kb.keys, { split: formSplit === "split", whole: formSplit === "unibody" }) : [kb.keys.map((_, i) => i)];
  const bezel = kb.case?.bezelMm || {};
  const margin = ["left", "top", "right", "bottom"].reduce((s, side) => s + (bezel[side] || 8.0), 0) / 4;
  const lines = new Map(), subs = [], anatomy = [], outlines = [];
  let inside = null;
  for (const [g, members] of groups.entries()) {
    const mine = new Map(members.filter((i) => slots.has(i)).map((i) => [i, settled(i, ...slots.get(i).slice(1, 5))]));
    if (!mine.size) continue;
    const v = [...mine.values()];
    let area = [Math.min(...v.map((q) => q[0])) - 1.5, Math.min(...v.map((q) => q[1])) - 1.5, Math.max(...v.map((q) => q[2])) + 1.5, Math.max(...v.map((q) => q[3])) + 1.5];
    const move = places ? moves[g] : null;
    // A body's own outline (in its frame, mm, counter-clockwise from above): the internals fill it,
    // 1.5 mm in from its walls.
    const poly = places?.[g].outline ? ccw(places[g].outline.map(([x, y]) => toMm(x, y))) : null;
    const inner = poly ? insetRing(poly, 1.5) : null;
    if (inner) area = [Math.min(...inner.map((p) => p[0])), Math.min(...inner.map((p) => p[1])), Math.max(...inner.map((p) => p[0])), Math.max(...inner.map((p) => p[1]))];
    else if (!places || places.solo) area = [Math.max(area[0], 2.0), Math.max(area[1], 2.0), Math.min(area[2], W - 2.0), Math.min(area[3], D - 2.0)];
    mesh.xform = move;
    inside = internals.add(mesh, ref, [...mine.keys()].sort((a, b) => a - b).map((i) => [i, slots.get(i)[0], ...mine.get(i), slots.get(i)[5]]), capBase, area, inner);
    mesh.xform = null;
    for (const [group, items] of inside.lines) {
      if (!lines.has(group)) lines.set(group, []);
      lines.get(group).push(...(move ? items.map(([mat, segs]) => [mat, segs.map((s) => s.map(move))]) : items));
    }
    const known = new Set(subs.map((q) => q.label));
    subs.push(...inside.subs.filter((p) => !known.has(p.label)));
    anatomy.push(move ? movedAnatomy(inside.anatomy, move) : inside.anatomy);
    const outer = places && !places.solo ? [area[0] - margin + 1.5, area[1] - margin + 1.5, area[2] + margin - 1.5, area[3] + margin - 1.5]
      : places || groups.length === 1 ? [0, 0, W, D] : [Math.max(area[0] - margin + 1.5, 0), Math.max(area[1] - margin + 1.5, 0),
        Math.min(area[2] + margin - 1.5, W), Math.min(area[3] + margin - 1.5, D)];
    outlines.push([outer, area, members, move, poly]);
  }
  const { build: buildName, layers, zero } = inside;
  const anatomyOf = anatomy.length === 1 ? anatomy[0] : { build: anatomy[0].build, bodies: anatomy };
  // The case: per body a tray round them, its rim at the case top, its floor under the lowest
  // layer, and its top deck over the key area with a hole per keycap (its bottom, 0.35 mm round).
  const lowest = Math.min(...layers.map(([, b]) => b));
  const floor = (y) => Math.max(1.2, zero(y) + lowest - 0.3);
  mesh.group = "case";
  const { dw, dd } = capSizes(profile);
  const gw = dw / 2 - 0.35, gd = dd / 2 - 0.35;
  let holeInk = [];
  // A tube along the back (Apple's battery tube, case.sideProfile "tube-back"): a cylinder as tall
  // as the back, the tray ending at its axis, under it.
  const tubeR = kb.case?.sideProfile === "tube-back" && outlines.length === 1 ? bh / 2 : 0;
  const rims = [];                                           // each body's outline where it lies (the plan's)
  for (const [outer, area, members, move, poly] of outlines) {
    mesh.xform = move;
    if (poly) {                                              // its own outline: walls up to the deck, a bottom
      walls(mesh, poly, () => 0.0, plane, "case");
      outlineDeck({ tri: (a, b, c, m) => mesh.tri(a, c, b, m) }, poly, [], () => 0.0, "case");
    } else if (tubeR) {
      tray(mesh, [outer[0], outer[1], outer[2], outer[3] - tubeR], r, area, plane, floor);
      const ring = (x) => Array.from({ length: 32 }, (_, k) => [x, D - tubeR + tubeR * cos(k * Math.PI / 16), tubeR + tubeR * sin(k * Math.PI / 16)]);
      prism(mesh, ring(outer[0]), ring(outer[2]), "case", "case", null, "case");
    } else tray(mesh, outer, r, area, plane, floor);
    const holes = [];
    for (const i of members) {
      const key = kb.keys[i];
      if (key.state === "empty") continue;                  // no key at all here: the case is whole
      for (const [x, y, w, h] of keyRects(key)) {
        const [ax, ay] = toMm(x, y + h);
        const [bx, by] = toMm(x + w, y);
        if (turns.has(i)) {                                  // a turned key: its turned outline, in strips no wider than its cap there
          const pts = [[ax + gw, ay + gd], [bx - gw, ay + gd], [bx - gw, by - gd], [ax + gw, by - gd]].map((p) => turns.get(i)(p));
          for (const [sx0, sy0, sx1, sy1] of strips(pts, 1.2)) {
            const q = [Math.max(sx0, area[0]), Math.max(sy0, area[1]), Math.min(sx1, area[2]), Math.min(sy1, area[3])];
            if (q[0] < q[2] && q[1] < q[3]) holes.push(q);
          }
          continue;
        }
        holes.push([Math.max(ax + gw, area[0]), Math.max(ay + gd, area[1]), Math.min(bx - gw, area[2]), Math.min(by - gd, area[3])]);
      }
    }
    const drawn = poly ? outlineDeck(mesh, poly, holes, plane) : deck(mesh, area, holes, plane);
    const ink = cleanSides ? holeEdges(drawn, holes) : drawn;
    mesh.xform = null;
    holeInk = holeInk.concat(move ? ink.map((s) => s.map(move)) : ink);
    if (places) {
      const ring = poly ?? roundedRect(...outer, r, 6);
      rims.push(move ? ring.map(move) : ring);
    }
  }
  // A body with no keys (a palm rest): its outline as a solid, its top a plane from its own front
  // height to its back height (shell.heightMm, else the case's) across its own depth, moved where it
  // lies.
  (places ?? []).forEach((b, g) => {
    if (b.keys.length || !b.outline) return;
    const poly = ccw(b.outline.map(([x, y]) => toMm(x, y)));
    const y0 = Math.min(...poly.map((q) => q[1])), y1 = Math.max(...poly.map((q) => q[1]));
    const [f, k] = b.heights ? [b.heights.front, b.heights.back] : [fh, bh];
    const top = (y) => f + (k - f) * (y - y0) / Math.max(y1 - y0, 1e-6);
    mesh.group = "case";
    mesh.xform = moves[g];
    walls(mesh, poly, () => 0.0, top, "case");
    outlineDeck(mesh, poly, [], top, "case");
    outlineDeck({ tri: (a, c, d, m) => mesh.tri(a, d, c, m) }, poly, [], () => 0.0, "case");
    mesh.xform = null;
    rims.push(moves[g] ? poly.map(moves[g]) : poly);
  });
  // What is printed on the case outside the keys (case.decals): taken from the photo where there is
  // one (through its fitted camera), else drawn from its text; packed into the same atlas.
  const cam = ref.photo && ref.camera ? camera(ref.camera) : null;
  const marks = [];
  for (const decal of kb.case?.decals || []) {
    if (!decal.atMm?.length || !decal.sizeMm?.length) continue;
    faces.push({ wMm: decal.sizeMm[0], hMm: decal.sizeMm[1], decal, image: cam ? decalTexture(ref.photo, cam, plane, decal) : null });
    marks.push(decal);
  }
  const layout = layoutAtlas(faces);
  let cells = layout.cells;
  marks.forEach((decal, n) => {
    const cell = cells[cells.length - marks.length + n];
    const [[cx, cy], [w, h]] = [decal.atMm, decal.sizeMm];
    const a = radians(decal.rotationDeg ?? 0.0);
    const corner = (lx, ly) => [cx + lx * cos(a) - ly * sin(a), cy + lx * sin(a) + ly * cos(a)];
    const [u0, v0, u1, v1] = cell.rect;
    const pts = [corner(-w / 2, -h / 2), corner(w / 2, -h / 2), corner(w / 2, h / 2), corner(-w / 2, h / 2)];
    const uvs = new Map([[pts[0], [u0, v1]], [pts[1], [u1, v1]], [pts[2], [u1, v0]], [pts[3], [u0, v0]]].map(([p, uv]) => [`${p[0]},${p[1]}`, uv]));
    mesh.uvOf = (q) => uvs.get(`${q[0]},${q[1]}`) ?? [u0, v0];   // the cell's top is the back
    mesh.group = "case";
    mesh.quad(...pts.map(([x, y]) => [x, y, plane(y) + 0.06]), "decal");
    mesh.uvOf = null;
  });
  if (marks.length) cells = cells.slice(0, cells.length - marks.length);
  const spans = new Map();
  const travel = internals.TRAVEL[buildName] ?? 3.5;
  caps.forEach(([i, key, ax, ay, bx, by], n) => {
    const base = capBase((ay + by) / 2) - (key.pressed ? travel : 0.0);   // held down in the photo
    mesh.key = i;
    const turn = turns.get(i) ?? null, move = placeOf.get(i) ?? null;
    mesh.xform = move ? (turn ? (q) => move(turn(q)) : move) : turn;
    if (key.kind === "encoder") {                            // a knob in the key's place, its own colour or metal
      const own = key.colour?.cap;
      knob(mesh, (ax + bx) / 2, (ay + by) / 2, base, Math.min(bx - ax, by - ay) * 0.92, (rowOf(key, profile).heightMm || 9.0) + 3.0, own ? `int:${own}` : "knob");
    } else if (key.artisan) {
      artisan(mesh, ax, ay, bx, by, base, profile, key.artisan, "keys", cells[n]);
    } else {
      const own = profileOf(key), parts = cleanSides && !specialCap(key) ? caps.slice(Math.max(n - 1, 0), n + 2).filter((q) => q[0] === i).map((q) => q.slice(2)) : [];
      const shape = parts.length === 2 && cells[n] ? lShape(...parts) : null;
      const first = shape && caps[n - 1]?.[0] !== i;
      if (first) {                                           // an ISO Enter's two rectangles are one cap
        const onBar = legendParts.get(i) === 1 ? shape.bar === parts[1] : shape.bar === parts[0];
        keycapL(mesh, shape, base, own, rowOf(key, own), "keys", cells[n + (legendParts.get(i) ?? 0)], onBar);
      } else if (!shape) keycap(mesh, ax, ay, bx, by, base, own, rowOf(key, own), "keys", cells[n], cleanSides);
    }
    mesh.xform = null;
    const [sx0, sy0, sx1, sy1] = seated(i, ax, ay, bx, by);
    const [x0, y0, x1, y1, z] = spans.get(i) ?? [sx0, sy0, sx1, sy1, base];
    spans.set(i, [Math.min(x0, sx0), Math.min(y0, sy0), Math.max(x1, sx1), Math.max(y1, sy1), Math.min(z, base)]);
  });
  mesh.key = -1;
  mesh.group = "case";                                       // knobs, dials, rollers and buttons on the case
  for (const ctl of controlsOf(kb)) {                       // drawn in its body's frame, moved where the body lies
    const [cx, cy] = toMm(ctl.x, ctl.y);
    const mat = ctl.colour ? `int:${ctl.colour}` : "knob";
    mesh.xform = places ? moves[places.findIndex((b) => b.id === (ctl.body ?? "main"))] ?? null : null;
    if (ctl.kind === "knob" || ctl.kind === "dial") {
      const d = ctl.diameterMm || (ctl.kind === "knob" ? 18.0 : 30.0);
      knob(mesh, cx, cy, plane(cy), d, ctl.kind === "knob" ? 10.0 : 6.0, mat);
    } else if (ctl.kind === "roller" || ctl.kind === "scroll-wheel") {   // a wheel turned by its edge, half sunk in the case
      const d = ctl.diameterMm || 16.0;
      roller(mesh, cx, cy, plane(cy) - d * 0.15, d, (ctl.w || 1.0) * pitch * 0.9, mat);
    } else {                                                 // a small flat button: w by 2/3 w, or w by h with round ends
      const w = (ctl.w || 0.5) * pitch;
      const half = ctl.h ? ctl.h * pitch / 2 : w / 3;
      const ring = ctl.h ? roundedRect(cx - w / 2, cy - half, cx + w / 2, cy + half, Math.min(half, w / 2), 8)
        : roundedRect(cx - w / 2, cy - w / 3, cx + w / 2, cy + w / 3, 1.2);
      prism(mesh, ring.map(([x, y]) => [x, y, plane(cy)]), ring.map(([x, y]) => [x, y, plane(cy) + 1.6]), mat, mat);
    }
  }
  mesh.xform = null;
  const unskinned = placeOf.size ? new Map([...turns, ...placeOf]) : turns;   // turned or moved caps keep their drawn legends
  const [skins, skinCells] = cam ? photoSkin(mesh, kb, ref.photo, cam, capOf, unskinned, keyColours) : [[], []];
  const skinImage = skins.length ? skinAtlas(mesh, skins, skinCells) : null;
  // Each key as a part of its own: its pivot (the middle of its footprint, at its base, in mm) and
  // where it sits in the layout.
  const keys = [...spans].sort((a, b) => a[0] - b[0]).map(([i, [x0, y0, x1, y1, z]]) => {
    const key = kb.keys[i];
    return { index: i, pivotMm: [pyRound((x0 + x1) / 2, 3), pyRound((y0 + y1) / 2, 3), pyRound(z, 3)],
      u: [key.x, key.y], w: key.w ?? 1, legend: (key.legend ?? {}).main ?? "",
      sizeMm: [pyRound(x1 - x0, 3), pyRound(y1 - y0, 3)], cap: capOf.get(i) };
  });
  const switches = [];
  for (const [i, [k, ax0, ay0, bx0, by0, st]] of [...slots].sort((a, b) => a[0] - b[0])) {
    if (st === "switch-missing" || st === "empty") continue;
    const [ax, ay, bx, by] = settled(i, ax0, ay0, bx0, by0);
    const [px, py] = placeOf.has(i) ? placeOf.get(i)([(ax + bx) / 2, (ay + by) / 2]) : [(ax + bx) / 2, (ay + by) / 2];
    switches.push({ index: i, pivotMm: [pyRound(px, 3), pyRound(py, 3), pyRound(zero((ay + by) / 2), 3)], w: k.w ?? 1 });
  }
  const stabs = [...new Set(mesh.g.filter((g) => g.startsWith("stab:")).map((g) => Number(g.slice(5))))].sort((a, b) => a - b);
  const parts = { keys, switches, layers: layers.map(([label]) => label), internals: buildName, travelMm: travel, stabs, ink: { case: holeInk }, skins, skinImage,
    lines, anatomy: anatomyOf, subs,
    case: { widthMm: pyRound(W, 3), depthMm: pyRound(D, 3), frontMm: fh, backMm: bh, cornerMm: r, ...(places ? { outlinesMm: rims } : {}) } };
  return { mesh, atlas: { layout, faces }, parts };
}
