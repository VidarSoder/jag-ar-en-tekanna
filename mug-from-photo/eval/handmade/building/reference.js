// mug-ref/1: a hand-measured reference mug, a superset of mug/1 (app/src/description/mug.js).
// All lengths are relative to the mug's height (base underside = 0, top of the lip = 1),
// like mug/1. The fields, and how each was measured, are documented in ../README.md.
//
// {
//   schema: "mug-ref/1", id, photo: {...}, why, realSize, camera: {...} (viewing/camera.js),
//   body: {
//     outer: [[r, h], ...]        outer wall, as many points as the shape needs, base to rim;
//                                 interpolated with a monotone cubic (no overshoot)
//     wall: [[h, t], ...]         wall thickness square to the wall, linear in h
//     lip: { shape: "rounded" | "rolled", squareness, bead }
//                                 rounded: a superellipse cap over the wall's end (squareness 2 =
//                                 half round, 4 = flat with round corners); rolled: a bead of
//                                 radius `bead` rolled outward (enamel, tin)
//     base: { edge, footWidth, recess, footEdge }
//                                 edge: radius of the outer bottom corner; footWidth: the ring the
//                                 mug stands on (from the outer edge inward); inside it the underside
//                                 rises by `recess`, through a corner of radius footEdge
//     floor: { height, fillet }   top of the inner floor; fillet between floor and inner wall
//   },
//   handle: null | {
//     kind: "c" | "d" | "ear" | "loop" | "square",
//     path: [[r, h], ...]         centre line in the handle's plane: r from the axis (not from the
//                                 wall, unlike mug/1), top joint to bottom joint; first and last
//                                 points sit on the outer wall
//     section: [{ s, thickness, width, outer, inner }, ...]
//                                 along the path (s = 0 top joint, 1 bottom joint): thickness in the
//                                 handle's plane, width across it, and the superellipse exponents of
//                                 the outer face (away from the finger hole) and the inner face
//                                 (2 = round, 3-4 = flattened, larger = nearly flat)
//     fillet: { top, bottom }     radius of the rounded joint into the wall
//   },
//   surface: { outside, inside, rim, handle, base, finish, bands?: [{ from, to, colour }], seen: {...} }
// }

export const SCHEMA = "mug-ref/1";

// Monotone cubic interpolation (Fritsch-Carlson) through points [x, y] sorted by x.
export function monotone(points) {
  const n = points.length;
  const x = points.map((p) => p[0]), y = points.map((p) => p[1]);
  const d = [], m = new Array(n).fill(0);
  for (let i = 0; i < n - 1; i++) d.push((y[i + 1] - y[i]) / (x[i + 1] - x[i]));
  m[0] = d[0]; m[n - 1] = d[n - 2];
  for (let i = 1; i < n - 1; i++) m[i] = d[i - 1] * d[i] <= 0 ? 0 : (d[i - 1] + d[i]) / 2;
  for (let i = 0; i < n - 1; i++) {
    if (d[i] === 0) { m[i] = 0; m[i + 1] = 0; continue; }
    const a = m[i] / d[i], b = m[i + 1] / d[i], s = a * a + b * b;
    if (s > 9) { const t = 3 / Math.sqrt(s); m[i] = t * a * d[i]; m[i + 1] = t * b * d[i]; }
  }
  return (v) => {
    if (v <= x[0]) return y[0] + m[0] * (v - x[0]);
    if (v >= x[n - 1]) return y[n - 1] + m[n - 1] * (v - x[n - 1]);
    let i = 0;
    while (v > x[i + 1]) i++;
    const h = x[i + 1] - x[i], t = (v - x[i]) / h, t2 = t * t, t3 = t2 * t;
    return (2 * t3 - 3 * t2 + 1) * y[i] + (t3 - 2 * t2 + t) * h * m[i] + (-2 * t3 + 3 * t2) * y[i + 1] + (t3 - t2) * h * m[i + 1];
  };
}

export const linear = (points) => (v) => {
  if (v <= points[0][0]) return points[0][1];
  for (let i = 0; i < points.length - 1; i++) {
    const [x0, y0] = points[i], [x1, y1] = points[i + 1];
    if (v <= x1) return y0 + ((y1 - y0) * (v - x0)) / (x1 - x0);
  }
  return points[points.length - 1][1];
};

// Smooth (cosine-eased) interpolation of a section key along s.
export function along(keys, name) {
  return (s) => {
    if (s <= keys[0].s) return keys[0][name];
    for (let i = 0; i < keys.length - 1; i++) {
      const a = keys[i], b = keys[i + 1];
      if (s <= b.s) { const u = (s - a.s) / (b.s - a.s), e = (1 - Math.cos(Math.PI * u)) / 2; return a[name] + (b[name] - a[name]) * e; }
    }
    return keys[keys.length - 1][name];
  };
}

// The outer radius as a function of height, from the outer control points.
export const outerRadius = (body) => monotone(body.outer.map(([r, h]) => [h, r]));
export const wallAt = (body) => linear(body.wall);

export function validate(ref) {
  const errors = [];
  if (ref?.schema !== SCHEMA) return [`schema must be ${SCHEMA}`];
  const b = ref.body;
  if (!Array.isArray(b?.outer) || b.outer.length < 4) errors.push("body.outer needs at least 4 points");
  else {
    for (let i = 1; i < b.outer.length; i++) if (!(b.outer[i][1] > b.outer[i - 1][1])) errors.push(`body.outer[${i}] must be higher than the point before`);
    if (b.outer[0][1] !== 0 || b.outer[b.outer.length - 1][1] !== 1) errors.push("body.outer must run from h = 0 to h = 1");
  }
  if (!Array.isArray(b?.wall) || !b.wall.length) errors.push("body.wall needs [h, t] points");
  if (!["rounded", "rolled"].includes(b?.lip?.shape)) errors.push("body.lip.shape must be rounded or rolled");
  if (ref.handle) {
    const h = ref.handle;
    if (!Array.isArray(h.path) || h.path.length < 3) errors.push("handle.path needs at least 3 points");
    if (!Array.isArray(h.section) || !h.section.length) errors.push("handle.section needs keys");
  }
  for (const k of ["outside", "inside", "rim", "handle", "base"]) if (!/^#[0-9a-f]{6}$/i.test(ref.surface?.[k] ?? "")) errors.push(`surface.${k} must be #rrggbb`);
  return errors;
}
