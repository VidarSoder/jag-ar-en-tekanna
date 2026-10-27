// mug-ref/1 -> the reference model: the body's cross-section turned around the axis, the
// handle swept and flared into the wall, and the two joined into one watertight solid with
// manifold (the handle's buried ends and anything poking into the cup are cut away).
// Glaze regions are kept per triangle: outside (or its colour bands), inside, rim, handle, base.
// Units: the mug's height is 1, Y is up, the handle points along +X.

import Module from "../../../app/vendor/manifold-3d@3.5.4/manifold.js";
import { validate } from "./reference.js";
import { bodyMeridian } from "./meridian.js";
import { handleTube, spurTube } from "./handle.js";

let wasmPromise = null;
const manifold = () => (wasmPromise ??= Module().then((w) => (w.setup(), w)));

export async function buildReference(ref, { segments = 192, tolerance = 2e-4, handleSteps = 220, handleSides = 48, union = true } = {}) {
  const errors = validate(ref);
  if (errors.length) throw new Error(`not a valid mug-ref/1:\n  ${errors.join("\n  ")}`);
  const bands = ref.surface.bands ?? [];
  const bandOf = (h) => bands.findIndex((b) => h >= b.from && h < b.to);
  // Outside points get their colour band as the region, so band edges stay sharp.
  const mer = bodyMeridian(ref.body, { tolerance, regionOf: (r, h, region) => (region === "outside" && bandOf(h) >= 0 ? `band${bandOf(h)}` : region) });
  const line = mer.line;
  const body = revolve(line, mer.normals, segments);

  let handle = null;
  if (ref.handle) {
    const tube = handleTube(ref.handle, mer, { steps: handleSteps, sides: handleSides });
    handle = { ...tube, normals: vertexNormals(tube.positions, tube.indices) };
    if (signedVolume(handle.positions, handle.indices) < 0) flip(handle.indices);
    handle.spurs = (ref.handle.spurs ?? []).map((sp) => {
      const t = spurTube(sp, { sides: Math.max(16, Math.round(handleSides * 0.75)) });
      if (signedVolume(t.positions, t.indices) < 0) flip(t.indices);
      return { ...t, normals: vertexNormals(t.positions, t.indices) };
    });
  }
  if (signedVolume(body.positions, body.indices) < 0) flip(body.indices);

  let mesh;
  if (handle && union) mesh = await joined(body, handle, mer, segments);
  else mesh = handle ? [handle, ...handle.spurs].reduce((m, part) => concat(m, part), body) : body;
  // Regions per triangle: the handle by where it came from, the body's faces by the nearest
  // point of the cross-section (same height and radius).
  const regions = mesh.regions ?? [];
  if (!mesh.regions) {
    for (let t = 0; t < mesh.indices.length / 3; t++) regions.push(t < body.indices.length / 3 ? body.regions[t] : "handle");
  }
  return { positions: mesh.positions, normals: mesh.normals, indices: mesh.indices, regions, meridian: mer, handle, line };
}

function revolve(line, normals, segments) {
  const positions = [], nrm = [], indices = [], regions = [];
  const onAxis = (p) => p[0] < 1e-9;
  const ringStart = [];
  for (let i = 0; i < line.length; i++) {
    const [r, h] = line[i], [nr, nh] = normals[i];
    ringStart.push(positions.length / 3);
    if (onAxis(line[i])) { positions.push(0, h, 0); nrm.push(0, nh > 0 ? 1 : -1, 0); continue; }
    for (let j = 0; j < segments; j++) {
      const a = (2 * Math.PI * j) / segments, c = Math.cos(a), s = Math.sin(a);
      positions.push(r * c, h, r * s);
      nrm.push(nr * c, nh, nr * s);
    }
  }
  const at = (i, j) => (onAxis(line[i]) ? ringStart[i] : ringStart[i] + (j % segments));
  for (let i = 0; i < line.length - 1; i++) {
    const region = line[i + 1][2] === line[i][2] ? line[i][2] : (line[i][0] < 1e-9 ? line[i + 1][2] : line[i][2]);
    const a0 = onAxis(line[i]), a1 = onAxis(line[i + 1]);
    for (let j = 0; j < segments; j++) {
      if (a0 && a1) continue;
      if (a0) { indices.push(at(i, 0), at(i + 1, j + 1), at(i + 1, j)); regions.push(region); continue; }
      if (a1) { indices.push(at(i, j), at(i, j + 1), at(i + 1, 0)); regions.push(region); continue; }
      indices.push(at(i, j), at(i, j + 1), at(i + 1, j + 1), at(i, j), at(i + 1, j + 1), at(i + 1, j));
      regions.push(region, region);
    }
  }
  return { positions: Float32Array.from(positions), normals: Float32Array.from(nrm), indices: Uint32Array.from(indices), regions };
}

async function joined(body, handle, mer, segments) {
  const w = await manifold();
  const withNormals = (m) => {
    const n = m.positions.length / 3, props = new Float32Array(n * 6);
    for (let i = 0; i < n; i++) { props.set(m.positions.subarray(i * 3, i * 3 + 3), i * 6); props.set(m.normals.subarray(i * 3, i * 3 + 3), i * 6 + 3); }
    return new w.Manifold(new w.Mesh({ numProp: 6, vertProperties: props, triVerts: m.indices }));
  };
  const B = withNormals(body).asOriginal();
  let Hn = withNormals(handle);
  for (const sp of handle.spurs ?? []) { const S = withNormals(sp); const joinedH = Hn.add(S); Hn.delete(); S.delete(); Hn = joinedH; }
  Hn = Hn.asOriginal();
  const bodyId = B.originalID(), handleId = Hn.originalID();
  const cavLine = mer.cavity.map(([r, h]) => [r, h, "cavity"]);
  // Real normals for the cavity: where it trims the handle, its faces stay in the model.
  const cavNormals = cavLine.map((p, i) => {
    const a = cavLine[Math.max(i - 1, 0)], b = cavLine[Math.min(i + 1, cavLine.length - 1)], tr = b[0] - a[0], th = b[1] - a[1], l = Math.hypot(tr, th) || 1;
    return [-th / l, tr / l];
  });
  const cav = revolve(cavLine, cavNormals, segments);
  if (signedVolume(cav.positions, cav.indices) < 0) flip(cav.indices);
  const C = withNormals(cav);
  const trimmed = Hn.subtract(C);
  const solid = B.add(trimmed);
  const status = String(solid.status()?.value ?? solid.status());
  const out = solid.getMesh();
  const np = out.numProp, nv = out.vertProperties.length / np;
  const positions = new Float32Array(nv * 3), normals = new Float32Array(nv * 3);
  for (let i = 0; i < nv; i++) {
    positions.set(out.vertProperties.subarray(i * np, i * np + 3), i * 3);
    const nx = out.vertProperties[i * np + 3], ny = out.vertProperties[i * np + 4], nz = out.vertProperties[i * np + 5], l = Math.hypot(nx, ny, nz) || 1;
    normals.set([nx / l, ny / l, nz / l], i * 3);
  }
  const indices = Uint32Array.from(out.triVerts);
  const source = new Uint32Array(indices.length / 3);
  for (let r = 0; r < out.runOriginalID.length; r++) for (let t = out.runIndex[r] / 3; t < out.runIndex[r + 1] / 3; t++) source[t] = out.runOriginalID[r];
  // Body triangles: the region of the nearest cross-section segment.
  const line = mer.line;
  const regions = [];
  for (let t = 0; t < indices.length / 3; t++) {
    if (source[t] === handleId) { regions.push("handle"); continue; }
    let x = 0, y = 0, z = 0;
    for (let k = 0; k < 3; k++) { const v = indices[t * 3 + k] * 3; x += positions[v] / 3; y += positions[v + 1] / 3; z += positions[v + 2] / 3; }
    const r = Math.hypot(x, z);
    regions.push(source[t] === bodyId ? nearestRegion(line, r, y) : "inside");
  }
  for (const m of [B, Hn, C, trimmed, solid]) m.delete();
  return { positions, normals, indices, regions, status, genus: null };
}

function nearestRegion(line, r, h) {
  // Distance to each segment of the cross-section; the region of the closest one.
  let best = Infinity, region = "outside";
  for (let i = 0; i < line.length - 1; i++) {
    const [ax, ay] = line[i], [bx, by] = line[i + 1];
    const dx = bx - ax, dy = by - ay, l2 = dx * dx + dy * dy || 1e-18;
    const u = Math.min(Math.max(((r - ax) * dx + (h - ay) * dy) / l2, 0), 1);
    const d = (ax + dx * u - r) ** 2 + (ay + dy * u - h) ** 2;
    if (d < best) { best = d; region = line[i][2] === line[i + 1][2] ? line[i][2] : u < 0.5 ? line[i][2] : line[i + 1][2]; }
  }
  return region;
}

function concat(a, b) {
  const na = a.positions.length / 3;
  const positions = new Float32Array(a.positions.length + b.positions.length); positions.set(a.positions); positions.set(b.positions, a.positions.length);
  const normals = new Float32Array(positions.length); normals.set(a.normals); normals.set(b.normals, a.normals.length);
  const indices = new Uint32Array(a.indices.length + b.indices.length); indices.set(a.indices); for (let i = 0; i < b.indices.length; i++) indices[a.indices.length + i] = b.indices[i] + na;
  return { positions, normals, indices };
}

export function vertexNormals(p, idx) {
  const n = new Float32Array(p.length);
  for (let i = 0; i < idx.length; i += 3) {
    const [a, b, c] = [idx[i] * 3, idx[i + 1] * 3, idx[i + 2] * 3];
    const ux = p[b] - p[a], uy = p[b + 1] - p[a + 1], uz = p[b + 2] - p[a + 2];
    const vx = p[c] - p[a], vy = p[c + 1] - p[a + 1], vz = p[c + 2] - p[a + 2];
    const nx = uy * vz - uz * vy, ny = uz * vx - ux * vz, nz = ux * vy - uy * vx;
    for (const v of [a, b, c]) { n[v] += nx; n[v + 1] += ny; n[v + 2] += nz; }
  }
  for (let i = 0; i < n.length; i += 3) { const l = Math.hypot(n[i], n[i + 1], n[i + 2]) || 1; n[i] /= l; n[i + 1] /= l; n[i + 2] /= l; }
  return n;
}

function signedVolume(p, idx) {
  let v = 0;
  for (let i = 0; i < idx.length; i += 3) {
    const [a, b, c] = [idx[i] * 3, idx[i + 1] * 3, idx[i + 2] * 3];
    v += p[a] * (p[b + 1] * p[c + 2] - p[b + 2] * p[c + 1]) - p[a + 1] * (p[b] * p[c + 2] - p[b + 2] * p[c]) + p[a + 2] * (p[b] * p[c + 1] - p[b + 1] * p[c]);
  }
  return v / 6;
}

function flip(idx) { for (let i = 0; i < idx.length; i += 3) [idx[i + 1], idx[i + 2]] = [idx[i + 2], idx[i + 1]]; }
