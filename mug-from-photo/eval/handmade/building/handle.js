// The handle: a tube swept along its centre line in the handle's plane (z = 0, on +x), with
// a cross-section that changes along it (thickness in the plane, width across it, and how
// flat each face is), and its ends flared into the wall as real fillets of the measured
// radius. The ends run on into the wall; the union with the body (model.js) trims them.

import { along } from "./reference.js";

export function handleTube(handle, { R, W }, { steps = 220, sides = 48 } = {}) {
  const slope = (h) => { const a = Math.max(h - 1e-4, 0), b = Math.min(h + 1e-4, 1); return (R(b) - R(a)) / (b - a); };
  const outward = (h) => { const d = slope(h), l = Math.hypot(1, d); return [1 / l, -d / l]; };
  const path = handle.path;
  const thickness = along(handle.section, "thickness"), width = along(handle.section, "width");
  const nOuter = along(handle.section.map((k) => ({ ...k, outer: k.outer ?? 2 })), "outer");
  const nInner = along(handle.section.map((k) => ({ ...k, inner: k.inner ?? 2 })), "inner");

  // Run the ends on into the wall, square to it, deep enough to bury the flared section.
  const bury = (p, s) => {
    const n = outward(p[1]), depth = Math.max(W(p[1]) * 0.8, thickness(s) * 0.6);
    return [p[0] - n[0] * depth, p[1] - n[1] * depth];
  };
  const first = bury(path[0], 0), last = bury(path[path.length - 1], 1);
  const dense = centripetal([first, ...path, last], 40);

  // Arc length, and s = 0 / 1 at the two joints on the wall.
  const len = [0];
  for (let i = 1; i < dense.length; i++) len.push(len[i - 1] + Math.hypot(dense[i][0] - dense[i - 1][0], dense[i][1] - dense[i - 1][1]));
  const nearest = (p) => { let best = 0, d = Infinity; dense.forEach((q, i) => { const e = Math.hypot(q[0] - p[0], q[1] - p[1]); if (e < d) { d = e; best = i; } }); return len[best]; };
  const s0 = nearest(path[0]), s1 = nearest(path[path.length - 1]);
  const total = len[len.length - 1];
  const at = (L) => {
    let i = 1;
    while (i < len.length - 1 && len[i] < L) i++;
    const u = (L - len[i - 1]) / (len[i] - len[i - 1] || 1);
    return [dense[i - 1][0] + (dense[i][0] - dense[i - 1][0]) * u, dense[i - 1][1] + (dense[i][1] - dense[i - 1][1]) * u];
  };
  const centre = Array.from({ length: steps + 1 }, (_, k) => at((total * k) / steps));
  const sOf = (k) => ((total * k) / steps - s0) / (s1 - s0);

  const fTop = handle.fillet?.top ?? 0, fBottom = handle.fillet?.bottom ?? 0;
  const smooth = (a, b, x) => { const t = Math.min(Math.max((x - a) / (b - a), 0), 1); return t * t * (3 - 2 * t); };
  const flare = (rho, d) => (rho <= 0 ? 0 : d <= 0 ? rho : d >= rho ? 0 : rho * (1 - Math.sqrt(Math.max(0, 1 - (1 - d / rho) ** 2))));
  const wallDistance = (x, y, z) => {
    const h = Math.min(Math.max(y, 0), 1);
    return (Math.hypot(x, z) - R(h)) / Math.hypot(1, slope(h));
  };

  const positions = [];
  const rings = centre.length;
  for (let i = 0; i < rings; i++) {
    const p = centre[i], q = centre[Math.max(i - 1, 0)], r = centre[Math.min(i + 1, rings - 1)];
    let tr = r[0] - q[0], th = r[1] - q[1];
    const l = Math.hypot(tr, th); tr /= l; th /= l;
    const N = [-th, tr]; // the outer face: away from the finger hole (the path runs clockwise)
    const s = Math.min(Math.max(sOf(i), 0), 1);
    const a = thickness(s) / 2, b = width(s) / 2, no = nOuter(s), ni = nInner(s);
    const sRaw = sOf(i);
    const wTop = 1 - smooth(0.2, 0.42, sRaw), wBottom = smooth(0.58, 0.8, sRaw);
    for (let k = 0; k < sides; k++) {
      const ang = (2 * Math.PI * k) / sides, c = Math.cos(ang), sn = Math.sin(ang);
      const n = c >= 0 ? no : ni;
      const u = a * Math.sign(c) * Math.abs(c) ** (2 / n), v = b * Math.sign(sn) * Math.abs(sn) ** (2 / n);
      let x = p[0] + N[0] * u, y = p[1] + N[1] * u, z = v;
      const d = wallDistance(x, y, z);
      const extra = wTop * flare(fTop, d) + wBottom * flare(fBottom, d);
      if (extra > 0) {
        const rl = Math.hypot(u, v) || 1;
        x += (N[0] * u / rl) * extra; y += (N[1] * u / rl) * extra; z += (v / rl) * extra;
      }
      positions.push(x, y, z);
    }
  }
  const capA = positions.length / 3; positions.push(centre[0][0], centre[0][1], 0);
  const capB = capA + 1; positions.push(centre[rings - 1][0], centre[rings - 1][1], 0);
  const indices = [];
  const idx = (i, k) => i * sides + (k % sides);
  for (let i = 0; i < rings - 1; i++) for (let k = 0; k < sides; k++) {
    indices.push(idx(i, k), idx(i + 1, k), idx(i + 1, k + 1), idx(i, k), idx(i + 1, k + 1), idx(i, k + 1));
  }
  for (let k = 0; k < sides; k++) { indices.push(capA, idx(0, k), idx(0, k + 1)); indices.push(capB, idx(rings - 1, k + 1), idx(rings - 1, k)); }

  // The tightest bend: the tube folds into itself where it is under the half-thickness.
  let minBend = Infinity;
  for (let i = 1; i < rings - 1; i++) {
    const s = sOf(i);
    if (s < 0.02 || s > 0.98) continue;
    minBend = Math.min(minBend, circumradius(centre[i - 1], centre[i], centre[i + 1]) / (thickness(Math.min(Math.max(s, 0), 1)) / 2));
  }
  return { positions: Float32Array.from(positions), indices: Uint32Array.from(indices), centre, sOf, minBend };
}

// Centripetal Catmull-Rom through the points (no loops or cusps), `per` samples a span.
export function centripetal(points, per) {
  const p = [points[0], ...points, points[points.length - 1]];
  const out = [];
  for (let i = 1; i < p.length - 2; i++) {
    const [p0, p1, p2, p3] = [p[i - 1], p[i], p[i + 1], p[i + 2]];
    const d = (u, v) => Math.max(Math.hypot(v[0] - u[0], v[1] - u[1]) ** 0.5, 1e-6);
    const t0 = 0, t1 = d(p0, p1), t2 = t1 + d(p1, p2), t3 = t2 + d(p2, p3);
    for (let j = 0; j < per; j++) {
      const t = t1 + ((t2 - t1) * j) / per;
      const lerp = (u, v, ta, tb) => [0, 1].map((c) => ((tb - t) / (tb - ta)) * u[c] + ((t - ta) / (tb - ta)) * v[c]);
      const a1 = lerp(p0, p1, t0, t1), a2 = lerp(p1, p2, t1, t2), a3 = lerp(p2, p3, t2, t3);
      const b1 = lerp(a1, a2, t0, t2), b2 = lerp(a2, a3, t1, t3);
      out.push(lerp(b1, b2, t1, t2));
    }
  }
  out.push(points[points.length - 1]);
  return out;
}

function circumradius(a, b, c) {
  const ab = Math.hypot(b[0] - a[0], b[1] - a[1]), bc = Math.hypot(c[0] - b[0], c[1] - b[1]), ca = Math.hypot(a[0] - c[0], a[1] - c[1]);
  const area2 = Math.abs((b[0] - a[0]) * (c[1] - a[1]) - (c[0] - a[0]) * (b[1] - a[1]));
  return area2 < 1e-14 ? Infinity : (ab * bc * ca) / (2 * area2);
}

// A spur: a free-standing piece of the handle (e.g. the end of a square handle's bar that
// runs on below the lower arm), swept along its own path with rounded ends.
// spur: { path: [[r, h], ...], thickness, width, outer, inner, endRound } (endRound: how long
// the rounded ends are; default half the thickness, a half-round end)
export function spurTube(spur, { steps = 60, sides = 32 } = {}) {
  const dense = centripetal(spur.path, 30);
  const len = [0];
  for (let i = 1; i < dense.length; i++) len.push(len[i - 1] + Math.hypot(dense[i][0] - dense[i - 1][0], dense[i][1] - dense[i - 1][1]));
  const total = len[len.length - 1];
  const at = (L) => { let i = 1; while (i < len.length - 1 && len[i] < L) i++; const u = (L - len[i - 1]) / (len[i] - len[i - 1] || 1); return [0, 1].map((k) => dense[i - 1][k] + (dense[i][k] - dense[i - 1][k]) * u); };
  const a = spur.thickness / 2, b = spur.width / 2, no = spur.outer ?? 2, ni = spur.inner ?? 2;
  const positions = [];
  for (let i = 0; i <= steps; i++) {
    const L = (total * i) / steps, p = at(L), q = at(Math.max(L - 1e-3, 0)), r = at(Math.min(L + 1e-3, total));
    let tr = r[0] - q[0], th = r[1] - q[1]; const l = Math.hypot(tr, th) || 1; tr /= l; th /= l;
    const N = [-th, tr];
    const e = spur.endRound ?? a, d = Math.min(L, total - L), k = d >= e ? 1 : Math.sqrt(Math.max(1 - (1 - d / e) ** 2, 0.0004));
    for (let j = 0; j < sides; j++) {
      const ang = (2 * Math.PI * j) / sides, c = Math.cos(ang), sn = Math.sin(ang), n = c >= 0 ? no : ni;
      const u = k * a * Math.sign(c) * Math.abs(c) ** (2 / n), v = k * b * Math.sign(sn) * Math.abs(sn) ** (2 / n);
      positions.push(p[0] + N[0] * u, p[1] + N[1] * u, v);
    }
  }
  const rings = steps + 1, indices = [];
  const idx = (i, j) => i * sides + (j % sides);
  for (let i = 0; i < rings - 1; i++) for (let j = 0; j < sides; j++) indices.push(idx(i, j), idx(i + 1, j), idx(i + 1, j + 1), idx(i, j), idx(i + 1, j + 1), idx(i, j + 1));
  const capA = positions.length / 3; positions.push(...at(0), 0);
  const capB = capA + 1; positions.push(...at(total), 0);
  for (let j = 0; j < sides; j++) { indices.push(capA, idx(0, j), idx(0, j + 1)); indices.push(capB, idx(rings - 1, j + 1), idx(rings - 1, j)); }
  return { positions: Float32Array.from(positions), indices: Uint32Array.from(indices) };
}
