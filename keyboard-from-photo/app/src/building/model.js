// A keyboard as triangles, from the builder's input (from-description.js toRef). The twin of
// eval/references/building/model.py, the reference, which says how each piece is shaped.
//
// Millimetres; x to the right, y toward the back, z up; the case's front-left bottom corner near
// the origin. Keys come in key units (u, top-left origin, y down, as keyboard/1), placed at the
// pitch. The case is a tray round the mechanism with a top deck that has a hole per keycap; the
// keycaps follow their profile's row heights and top tilts (description/keycap-profiles.json),
// share the material "keys" and are textured with the legend atlas (legends.js).
//
//   const built = build(ref, { profiles, internals });   // internals: internalsOf(mechanisms)
//   built.mesh (shapes.js Mesh), built.atlas ({ layout, faces }, painted by legends.js), built.parts

import { keyColours, keyRects } from "./from-description.js";
import { layoutAtlas } from "./legends.js";
import { pyRound, radians } from "./python-numbers.js";
import { Mesh, prism, roundedRect } from "./shapes.js";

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

export function rowOf(key, profile) {
  const rows = profile.rows ?? {};
  const want = key.profileRow;
  if (want != null && Object.hasOwn(rows, want)) return rows[want];
  const first = Object.values(rows)[0];
  return first ?? { heightMm: 9.0, topTiltDeg: 0 };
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
  return [x0 + dw / 2 + sw / 2, y0 + dd / 2 + sd / 2, x1 - dw / 2 - sw / 2, y1 - dd / 2 - sd / 2];
}

// One keycap over the slot (x0..x1, y0..y1) in mm, base at baseZ. With `cell` (its place in the
// legend atlas), the top face maps onto the cell (the back edge at the cell's top) and the sides
// onto a plain spot of it.
export function keycap(mesh, x0, y0, x1, y1, baseZ, profile, row, mat, cell = null) {
  const { dw, dd, sw, sd } = capSizes(profile);
  const bx0 = x0 + dw / 2, bx1 = x1 - dw / 2, by0 = y0 + dd / 2, by1 = y1 - dd / 2;
  const tx0 = bx0 + sw / 2, tx1 = bx1 - sw / 2;
  const ty0 = by0 + sd / 2, ty1 = by1 - sd / 2;
  const h = row.heightMm || 9.0;
  const tilt = radians(row.topTiltDeg || 0);
  const dish = profile.dishDepthMm || 0.0;
  const cy = (ty0 + ty1) / 2;
  const W = tx1 - tx0;
  const bottom = roundedRect(bx0, by0, bx1, by1, 1.0).map(([x, y]) => [x, y, baseZ]);
  const topZ = (x, y) => {
    const s = W > 0 ? 2 * (x - (tx0 + tx1) / 2) / W : 0;
    const k = W > 0 ? s * s : 0;
    return baseZ + h - (y - cy) * Math.tan(tilt) - dish * (1 - Math.min(k, 1));
  };
  const top = roundedRect(tx0, ty0, tx1, ty1, 2.0).map(([x, y]) => [x, y, topZ(x, y)]);
  const centre = [(tx0 + tx1) / 2, cy, topZ((tx0 + tx1) / 2, cy)];
  if (cell) {
    const [u0, v0, u1, v1] = cell.rect, plain = cell.plain;
    const topLevel = baseZ + h - dish - Math.abs(ty1 - ty0) * Math.abs(Math.tan(tilt)) - 0.5;
    mesh.uvOf = (q) => {
      if (q[2] < topLevel) return plain;                    // bottom ring: a side
      const fx = Math.min(Math.max((q[0] - tx0) / (tx1 - tx0), 0), 1);
      const fy = Math.min(Math.max((ty1 - q[1]) / (ty1 - ty0), 0), 1);
      return [u0 + fx * (u1 - u0), v0 + fy * (v1 - v0)];
    };
  }
  prism(mesh, bottom, top, mat, mat, centre);
  mesh.uvOf = null;
}

const rgb = (h) => [1, 3, 5].map((i) => parseInt(h.slice(i, i + 2), 16));
const MISSING = ["cap-missing", "switch-missing", "empty"];

// Triangles for the case and every key, and the parts (for the GLB's nodes and the animation).
export function build(ref, { profiles, internals }) {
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
  const caps = [], faces = [], slots = new Map(), capOf = new Map();
  kb.keys.forEach((key, i) => {
    const state = key.state ?? "complete";
    const [cap, legendColour] = keyColours(kb, key);
    keyRects(key).forEach(([x, y, w, h], j) => {
      const [ax, ay] = toMm(x, y + h);
      const [bx, by] = toMm(x + w, y);
      if (j === 0) slots.set(i, [key, ax, ay, bx, by, state]);
      if (MISSING.includes(state)) return;                  // no cap on it: the board as it is
      const [tx0, ty0, tx1, ty1] = capTop(ax, ay, bx, by, profile);
      const draw = drawing[String(i)] ?? {};
      faces.push({ wMm: tx1 - tx0, hMm: ty1 - ty0, capRgb: rgb(cap), legend: j === 0 ? key.legend : null,
        style: draw.style ?? "center", worn: draw.worn, colour: rgb(legendColour) });
      caps.push([i, key, ax, ay, bx, by]);
      if (!capOf.has(i)) capOf.set(i, cap);
    });
  });
  // What is inside: the mechanism's layers and every key's switch, under its cap.
  const s = [...slots.values()];
  let area = [Math.min(...s.map((v) => v[1])) - 1.5, Math.min(...s.map((v) => v[2])) - 1.5,
    Math.max(...s.map((v) => v[3])) + 1.5, Math.max(...s.map((v) => v[4])) + 1.5];
  area = [Math.max(area[0], 2.0), Math.max(area[1], 2.0), Math.min(area[2], W - 2.0), Math.min(area[3], D - 2.0)];
  const [buildName, layers, zero] = internals.add(mesh, ref,
    [...slots].map(([i, [k, ax, ay, bx, by, st]]) => [i, k, ax, ay, bx, by, st]), capBase, area);
  // The case: a tray round them, its rim at the case top, its floor under the lowest layer, and
  // its top deck over the key area with a hole per keycap (its bottom, 0.35 mm round).
  const lowest = Math.min(...layers.map(([, b]) => b));
  const floor = (y) => Math.max(1.2, zero(y) + lowest - 0.3);
  mesh.group = "case";
  tray(mesh, [0, 0, W, D], r, area, plane, floor);
  const { dw, dd } = capSizes(profile);
  const gw = dw / 2 - 0.35, gd = dd / 2 - 0.35;
  const holes = [];
  for (const key of kb.keys) {
    if (key.state === "empty") continue;                    // no key at all here: the case is whole
    for (const [x, y, w, h] of keyRects(key)) {
      const [ax, ay] = toMm(x, y + h);
      const [bx, by] = toMm(x + w, y);
      holes.push([Math.max(ax + gw, area[0]), Math.max(ay + gd, area[1]), Math.min(bx - gw, area[2]), Math.min(by - gd, area[3])]);
    }
  }
  const holeInk = deck(mesh, area, holes, plane);
  const layout = layoutAtlas(faces);
  const spans = new Map();
  const travel = internals.TRAVEL[buildName] ?? 3.5;
  caps.forEach(([i, key, ax, ay, bx, by], n) => {
    const base = capBase((ay + by) / 2) - (key.pressed ? travel : 0.0);   // held down in the photo
    mesh.key = i;
    keycap(mesh, ax, ay, bx, by, base, profile, rowOf(key, profile), "keys", layout.cells[n]);
    const [x0, y0, x1, y1, z] = spans.get(i) ?? [ax, ay, bx, by, base];
    spans.set(i, [Math.min(x0, ax), Math.min(y0, ay), Math.max(x1, bx), Math.max(y1, by), Math.min(z, base)]);
  });
  mesh.key = -1;
  // Each key as a part of its own: its pivot (the middle of its footprint, at its base, in mm) and
  // where it sits in the layout.
  const keys = [...spans].sort((a, b) => a[0] - b[0]).map(([i, [x0, y0, x1, y1, z]]) => {
    const key = kb.keys[i];
    return { index: i, pivotMm: [pyRound((x0 + x1) / 2, 3), pyRound((y0 + y1) / 2, 3), pyRound(z, 3)],
      u: [key.x, key.y], w: key.w ?? 1, legend: (key.legend ?? {}).main ?? "",
      sizeMm: [pyRound(x1 - x0, 3), pyRound(y1 - y0, 3)], cap: capOf.get(i) };
  });
  const switches = [...slots].sort((a, b) => a[0] - b[0]).filter(([, v]) => v[5] !== "switch-missing" && v[5] !== "empty")
    .map(([i, [k, ax, ay, bx, by]]) => ({ index: i, pivotMm: [pyRound((ax + bx) / 2, 3), pyRound((ay + by) / 2, 3), pyRound(zero((ay + by) / 2), 3)], w: k.w ?? 1 }));
  const stabs = [...new Set(mesh.g.filter((g) => g.startsWith("stab:")).map((g) => Number(g.slice(5))))].sort((a, b) => a - b);
  const parts = { keys, switches, layers: layers.map(([label]) => label), internals: buildName, stabs, ink: { case: holeInk },
    case: { widthMm: pyRound(W, 3), depthMm: pyRound(D, 3), frontMm: fh, backMm: bh, cornerMm: r } };
  return { mesh, atlas: { layout, faces }, parts };
}
