// mug/1 -> the mesh the viewer draws, built directly: the body's cross-section turned
// around the axis, and the handle a tube along its curve with its ends sunk into the wall.
// No boolean union: for drawing, two surfaces meeting inside the wall look the same as one
// watertight solid, and this takes milliseconds where the solid (manifold, solid.js) took
// a second. The body is symmetric, so its occlusion is computed once along its profile,
// opposite the handle, and shared around; the handle gets its own.

import { radiusAt, validate } from "../description/mug.js";
import { bodyProfile, handleTube, printScale } from "./solid.js";
import { occlusionAt, vertexNormals } from "./occlusion.js";
import { renderMesh } from "./render-mesh.js";

const SEGMENTS = 96; // around the axis

// shade: false skips the occlusion (for callers that only need the geometry or size).
// plain: without shading, still the mesh to draw (shown at once; the shading follows).
export function buildMesh(mug, { longestMm = 80, shade = true, plain = false } = {}) {
  const errors = validate(mug);
  if (errors.length) throw new Error(`inte en giltig mug/1-beskrivning:\n  ${errors.join("\n  ")}`);
  // The handle's curve can bulge past its control points: measure, and if the size is
  // off, build once more at the corrected scale (cheap here).
  let s = printScale(mug, longestMm), built = geometry(mug, s, shade);
  const longest = (b) => Math.max(b.size.x, b.size.y, b.size.z);
  if (Math.abs(longest(built) - longestMm) > 0.05) {
    s *= longestMm / longest(built);
    built = geometry(mug, s, shade);
  }
  const { positions, indices, regions, ao, size } = built;
  const report = { sizeMm: size, scale: s, triangles: indices.length / 3 };
  return { mesh: shade || plain ? renderMesh({ positions, indices, regions, ao: shade ? ao : null, report }) : null, report };
}

function geometry(mug, s, shade) {
  const H = s, wall = mug.body.wall * s, floor = mug.body.floor * s;
  const R = (z) => radiusAt(mug.body.profile, z / H) * s;
  const slope = (z) => (R(Math.min(z + 0.01, H)) - R(Math.max(z - 0.01, 0))) / (Math.min(z + 0.01, H) - Math.max(z - 0.01, 0));
  const inner = (z) => R(z) - wall * Math.sqrt(1 + slope(z) ** 2);
  const { outline, rimDrop } = bodyProfile({ H, R, inner, wall, floor, lip: mug.body.lip });

  // The body: every outline point on every one of SEGMENTS meridians, quads between them.
  const n = outline.length, positions = [], indices = [], regions = [];
  for (const [r, z] of outline) for (let j = 0; j < SEGMENTS; j++) {
    const a = (2 * Math.PI * j) / SEGMENTS;
    positions.push(r * Math.cos(a), r * Math.sin(a), z);
  }
  const regionOf = (r, z) => (z > H - rimDrop - wall * 0.35 ? 2 : z > 0.01 && r < R(z) - wall / 2 ? 1 : 0);
  for (let i = 0; i < n; i++) {
    const [r0, z0] = outline[i], [r1, z1] = outline[(i + 1) % n];
    if (r0 < 1e-6 && r1 < 1e-6) continue; // along the axis: nothing to draw
    const region = regionOf((r0 + r1) / 2, (z0 + z1) / 2);
    const i1 = (i + 1) % n;
    for (let j = 0; j < SEGMENTS; j++) {
      const j1 = (j + 1) % SEGMENTS;
      const a = i * SEGMENTS + j, b = i * SEGMENTS + j1, c = i1 * SEGMENTS + j1, d = i1 * SEGMENTS + j;
      indices.push(a, b, c, a, c, d);
      regions.push(region, region);
    }
  }
  // Occlusion for the body: once per outline point, on the meridian opposite the handle,
  // with the outline's own normal (the outline runs counter-clockwise, so outward is
  // its direction turned clockwise).
  const lineP = [], lineN = [];
  for (let i = 0; i < n; i++) {
    const [ra, za] = outline[(i + n - 1) % n], [r, z] = outline[i], [rb, zb] = outline[(i + 1) % n];
    let tr = rb - ra, tz = zb - za;
    const l = Math.hypot(tr, tz) || 1;
    tr /= l; tz /= l;
    lineP.push(-r, 0, z);
    lineN.push(-tz, 0, -tr); // (tz, -tr) in (r, z), mirrored to the −x side
  }

  let handle = null;
  const bodyVerts = positions.length / 3;
  if (mug.handle) {
    const thickness = mug.handle.thickness * s, width = mug.handle.width * s;
    const tube = handleTube({ path: mug.handle.path, s, R, wall, thickness, width });
    handle = { centre: tube.centre, a: thickness / 2, b: width / 2, tube };
    for (const v of tube.positions) positions.push(v);
    for (const v of tube.indices) indices.push(v + bodyVerts);
    for (let t = 0; t < tube.indices.length / 3; t++) regions.push(3);
  }
  const shape = { H, R, inner, floor, handle: handle && { centre: handle.centre, a: handle.a, b: handle.b } };
  const ao = new Float32Array(positions.length / 3).fill(1);
  if (shade) {
    const lineAo = occlusionAt(Float32Array.from(lineP), Float32Array.from(lineN), shape);
    for (let i = 0; i < n; i++) ao.fill(lineAo[i], i * SEGMENTS, (i + 1) * SEGMENTS);
    if (handle) ao.set(occlusionAt(handle.tube.positions, vertexNormals(handle.tube.positions, handle.tube.indices), shape), bodyVerts);
  }

  const P = Float32Array.from(positions);
  return { positions: P, indices: Uint32Array.from(indices), regions: Uint8Array.from(regions), ao, size: bounds(P) };
}

function bounds(p) {
  const lo = [Infinity, Infinity, Infinity], hi = [-Infinity, -Infinity, -Infinity];
  for (let i = 0; i < p.length; i += 3) for (let k = 0; k < 3; k++) { lo[k] = Math.min(lo[k], p[i + k]); hi[k] = Math.max(hi[k], p[i + k]); }
  return { x: hi[0] - lo[0], y: hi[1] - lo[1], z: hi[2] - lo[2] };
}
