// The body's cross-section: one closed line in the (r, h) plane that, turned around the
// axis, is the whole body with its real wall. It runs from the middle of the underside out
// over the foot, up the outer wall, over the lip, down the inner wall and across the floor
// back to the axis. Every corner is a real fillet of the measured radius, so the revolved
// surface is smooth everywhere and its normals come straight from this line.

import { outerRadius, wallAt } from "./reference.js";

const DENSE = 400; // samples up the outer wall before simplifying

export function bodyMeridian(body, { tolerance = 0, regionOf = null } = {}) {
  const R = outerRadius(body), W = wallAt(body);
  const slope = (h) => (R(Math.min(h + 1e-4, 1)) - R(Math.max(h - 1e-4, 0))) / (Math.min(h + 1e-4, 1) - Math.max(h - 1e-4, 0));
  const tangent = (h) => { const d = slope(h), l = Math.hypot(d, 1); return [d / l, 1 / l]; };
  const inward = (h) => { const [tr, th] = tangent(h); return [-th, tr]; };
  const outerAt = (h) => [R(h), h];
  const innerAt = (h) => { const [nr, nh] = inward(h), w = W(h); return [R(h) + w * nr, h + w * nh]; };

  // --- the lip: where the outer wall ends, the cap over it, where the inner wall starts.
  const lip = body.lip;
  let outerTop, cap = [], innerTop;
  if (lip.shape === "rolled") {
    const b = lip.bead, wTop = W(1);
    const centre = [R(1 - b) - wTop + b, 1 - b];
    const dist = (h) => Math.hypot(R(h) - centre[0], h - centre[1]) - b;
    let lo = Math.max(1 - 4 * b, 0), hi = 1 - b; // dist(lo) > 0 (outside the bead), dist(hi) < 0
    for (let k = 0; k < 60; k++) { const m = (lo + hi) / 2; if (dist(m) > 0) lo = m; else hi = m; }
    outerTop = lo;
    const start = Math.atan2(outerTop - centre[1], R(outerTop) - centre[0]);
    const steps = 48;
    for (let k = 1; k < steps; k++) {
      const a = start + ((Math.PI - start) * k) / steps;
      cap.push([centre[0] + b * Math.cos(a), centre[1] + b * Math.sin(a), "rim"]);
    }
    innerTop = centre[1];
  } else {
    // A superellipse cap over the wall's end; its apex at h = 1.
    const q = lip.squareness ?? 2;
    const apexAt = (hs) => { const w = W(hs), [nr, nh] = inward(hs), [, th] = tangent(hs); return hs + (w / 2) * nh + (w / 2) * th; };
    let hs = 1 - W(1) / 2;
    for (let k = 0; k < 20; k++) hs -= apexAt(hs) - 1;
    outerTop = hs;
    const w = W(hs), n = inward(hs), t = tangent(hs), o = outerAt(hs);
    const c = [o[0] + (w / 2) * n[0], o[1] + (w / 2) * n[1]];
    const steps = 40;
    for (let k = 1; k < steps; k++) {
      const a = (Math.PI * k) / steps, ca = Math.cos(a), sa = Math.sin(a);
      const u = Math.sign(ca) * Math.abs(ca) ** (2 / q), v = Math.sign(sa) * Math.abs(sa) ** (2 / q);
      cap.push([c[0] - (w / 2) * u * n[0] + (w / 2) * v * t[0], c[1] - (w / 2) * u * n[1] + (w / 2) * v * t[1], "rim"]);
    }
    innerTop = hs;
  }

  // --- outer wall, base to lip.
  const outer = [];
  for (let i = 0; i <= DENSE; i++) { const h = (outerTop * i) / DENSE; outer.push([...outerAt(h), "outside"]); }

  // --- inner wall, lip down to the floor (a sharp corner with the floor, filleted below).
  const floor = body.floor.height;
  const inner = [];
  for (let i = 0; i <= DENSE; i++) {
    const h = innerTop - ((innerTop - floor * 0.5) * i) / DENSE;
    const p = innerAt(h);
    if (p[1] < floor) {
      const q = inner[inner.length - 1], u = (q[1] - floor) / (q[1] - p[1]);
      inner.push([q[0] + (p[0] - q[0]) * u, floor, "inside"]);
      break;
    }
    inner.push([...p, "inside"]);
  }
  if (lip.shape === "rolled") inner[0] = [inner[0][0], inner[0][1], "rim"];

  // --- underside: the ring the mug stands on, the recess inside it.
  const base = body.base ?? {};
  const R0 = R(0);
  const under = [];
  if (base.footWidth && base.recess) {
    const rIn = R0 - base.footWidth;
    under.push([0, base.recess, "base"], [Math.max(rIn - base.recess * 0.7, 0.001), base.recess, "base"], [rIn, 0, "base"]);
  } else {
    under.push([0, base.recess ?? 0, "base"]);
  }

  // The loop, with the corners that get fillets (index into the loop, radius).
  const loop = [...under];
  const corners = [];
  if (base.footWidth && base.recess && base.footEdge) { corners.push([1, base.footEdge], [2, base.footEdge]); }
  corners.push([loop.length, base.edge ?? 0]); // outer bottom edge: the first outer point
  loop.push(...outer, ...cap);
  corners.push([loop.length + inner.length - 1, body.floor.fillet ?? 0]); // inner wall meets floor
  loop.push(...inner, [0, floor, "inside"]);

  let line = filletAll(loop, corners).filter((p, i, all) => i === 0 || Math.hypot(p[0] - all[i - 1][0], p[1] - all[i - 1][1]) > 1e-7);
  // Normals from the dense line (outward: the line runs counter-clockwise in (r, h)).
  let normals = line.map((p, i) => {
    if (i === 0) return [0, -1];
    if (i === line.length - 1) return [0, 1];
    const a = line[i - 1], b = line[i + 1], tr = b[0] - a[0], th = b[1] - a[1], l = Math.hypot(tr, th) || 1;
    return [th / l, -tr / l];
  });
  if (regionOf) line = line.map(([r, h, region]) => [r, h, regionOf(r, h, region)]);
  if (tolerance > 0) {
    const keep = simplify(line, tolerance);
    line = keep.map((i) => line[i]);
    normals = keep.map((i) => normals[i]);
  }
  // The cup's cavity (for trimming the handle's ends): the inside, closed above the rim.
  const cavity = [[0, floor], ...line.filter((p) => p[2] === "inside" && p[0] > 0 && p[1] < innerTop + 1e-9).reverse().map(([r, h]) => [r, h]), [R(innerTop) - W(innerTop), 2], [0, 2]];
  return { line, normals, cavity, R, W, outerTop };
}

// Replace each listed corner by a circular arc of the given radius, tangent to the line on
// both sides (the sides may be curved: the tangents are taken where the arc meets them).
function filletAll(points, corners) {
  // Work from the last corner to the first so earlier indices stay valid.
  const sorted = corners.filter(([, r]) => r > 0).sort((a, b) => b[0] - a[0]);
  let pts = points.slice();
  for (const [index, radius] of sorted) pts = fillet(pts, index, radius);
  return pts;
}

function fillet(pts, index, radius) {
  const c = pts[index];
  const walk = (dir, dist) => {
    // The point `dist` along the line from the corner, and the segment's direction there.
    let left = dist, i = index;
    while (true) {
      const j = i + dir;
      if (j < 0 || j >= pts.length) return { i, p: pts[i], d: unit(sub(pts[i], pts[i - dir] ?? c)) };
      const seg = Math.hypot(pts[j][0] - pts[i][0], pts[j][1] - pts[i][1]);
      if (seg >= left) {
        const u = left / seg, p = [pts[i][0] + (pts[j][0] - pts[i][0]) * u, pts[i][1] + (pts[j][1] - pts[i][1]) * u];
        return { i: j, p, d: unit(sub(pts[j], pts[i])) };
      }
      left -= seg; i = j;
    }
  };
  // The turning angle decides how far back the arc starts; refine it twice with the
  // directions found there.
  let din = unit(sub(c, pts[index - 1])), dout = unit(sub(pts[index + 1], c));
  let back, fwd;
  for (let pass = 0; pass < 3; pass++) {
    const turn = Math.acos(Math.min(Math.max(din[0] * dout[0] + din[1] * dout[1], -1), 1));
    const d = radius * Math.tan(turn / 2);
    back = walk(-1, d); fwd = walk(1, d);
    din = [-back.d[0], -back.d[1]]; dout = fwd.d;
  }
  // Arc tangent to din at back.p and to dout at fwd.p (a quadratic-free construction: the
  // centre is where the two normals meet).
  const cross = din[0] * dout[1] - din[1] * dout[0];
  if (Math.abs(cross) < 1e-9) return pts;
  const nIn = cross > 0 ? [-din[1], din[0]] : [din[1], -din[0]];
  const nOut = cross > 0 ? [-dout[1], dout[0]] : [dout[1], -dout[0]];
  // Centre: back.p + nIn * a = fwd.p + nOut * b; solve least squares for a ≈ b.
  const centre = intersect(back.p, nIn, fwd.p, nOut);
  const a0 = Math.atan2(back.p[1] - centre[1], back.p[0] - centre[0]);
  let a1 = Math.atan2(fwd.p[1] - centre[1], fwd.p[0] - centre[0]);
  if (cross > 0) { while (a1 < a0) a1 += 2 * Math.PI; } else { while (a1 > a0) a1 -= 2 * Math.PI; }
  const rA = Math.hypot(back.p[0] - centre[0], back.p[1] - centre[1]), rB = Math.hypot(fwd.p[0] - centre[0], fwd.p[1] - centre[1]);
  const steps = 16, arc = [];
  // The arc's first half takes the incoming side's region, the second half the outgoing's.
  const regionIn = pts[Math.max(index - 1, 0)][2], regionOut = pts[Math.min(index + 1, pts.length - 1)][2];
  for (let k = 0; k <= steps; k++) {
    const u = k / steps, a = a0 + (a1 - a0) * u, r = rA + (rB - rA) * u;
    arc.push([centre[0] + r * Math.cos(a), centre[1] + r * Math.sin(a), k < steps / 2 ? regionIn : regionOut]);
  }
  // walk() returns the index of the first point beyond the arc's end on each side.
  return [...pts.slice(0, back.i + 1), ...arc, ...pts.slice(fwd.i)];
}

function intersect(p, u, q, v) {
  // p + s u = q + t v
  const det = u[0] * -v[1] - u[1] * -v[0];
  const dx = q[0] - p[0], dy = q[1] - p[1];
  const s = (dx * -v[1] - dy * -v[0]) / det;
  return [p[0] + s * u[0], p[1] + s * u[1]];
}

const sub = (a, b) => [a[0] - b[0], a[1] - b[1]];
const unit = (v) => { const l = Math.hypot(v[0], v[1]) || 1; return [v[0] / l, v[1] / l]; };

// Douglas-Peucker on the open line, keeping every point where the region changes.
function simplify(line, tol) {
  const keep = new Uint8Array(line.length);
  keep[0] = keep[line.length - 1] = 1;
  for (let i = 1; i < line.length; i++) if (line[i][2] !== line[i - 1][2]) keep[i] = keep[i - 1] = 1;
  const stack = [];
  let start = 0;
  for (let i = 1; i < line.length; i++) if (keep[i]) { stack.push([start, i]); start = i; }
  while (stack.length) {
    const [a, b] = stack.pop();
    let worst = -1, at = -1;
    const [ax, ay] = line[a], [bx, by] = line[b], len = Math.hypot(bx - ax, by - ay) || 1e-12;
    for (let i = a + 1; i < b; i++) {
      const d = Math.abs((bx - ax) * (ay - line[i][1]) - (ax - line[i][0]) * (by - ay)) / len;
      if (d > worst) { worst = d; at = i; }
    }
    if (worst > tol) { keep[at] = 1; stack.push([a, at], [at, b]); }
  }
  return [...keep.keys()].filter((i) => keep[i]);
}
