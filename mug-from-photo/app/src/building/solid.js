// mug/1 description -> one watertight, printable solid, in millimetres, Z up.
//
// The body is the profile revolved around Z (manifold's revolve), the handle a tube swept
// along its path, and the two are unioned, so the result is always a single manifold
// solid. Anything thinner than the printing minimums is thickened, and every change is
// listed in the report.

import { radiusAt, handleReach, validate } from "../description/mug.js";
import { checkPrintability, MINIMUMS } from "./printability.js";

export const REGIONS = ["outside", "inside", "rim", "handle"];
// Texts shown on the page are Swedish (see CLAUDE.md, "Language").
const mm = (v, d) => v.toLocaleString("sv-SE", { minimumFractionDigits: d, maximumFractionDigits: d });
const SEGMENTS = 96;          // around the axis
const PROFILE_STEPS = 72;     // along the outer wall
const TUBE_SIDES = 20;        // around the handle's cross-section
const TUBE_STEPS = 14;        // per handle path segment

export function printScale(mug, longestMm) {
  const body = Math.max(...mug.body.profile);
  const longest = Math.max(1, 2 * body, body + handleReach(mug));
  return longestMm / longest;
}

// The handle's curve can bulge past its control points, so the first scale is an
// estimate: the solid is measured and, if it misses the size by more than 0.05 mm,
// built once more at the corrected scale.
export function buildSolid(wasm, mug, { longestMm = 80 } = {}) {
  const started = performance.now();
  const errors = validate(mug);
  if (errors.length) throw new Error(`inte en giltig mug/1-beskrivning:\n  ${errors.join("\n  ")}`);
  let s = printScale(mug, longestMm);
  let solid = buildAtScale(wasm, mug, s);
  const longest = (r) => Math.max(r.sizeMm.x, r.sizeMm.y, r.sizeMm.z);
  if (Math.abs(longest(solid.report) - longestMm) > 0.05) {
    s *= longestMm / longest(solid.report);
    solid = buildAtScale(wasm, mug, s);
  }
  solid.report.buildMs = performance.now() - started;
  return solid;
}

function buildAtScale(wasm, mug, s) {
  const adjustments = [];
  const atLeast = (name, value, min) => {
    if (value >= min) return value;
    adjustments.push(`${name} förtjockad från ${mm(value, 2)} till ${mm(min, 1)} mm för utskrift`);
    return min;
  };

  const H = s;
  const wall = atLeast("väggen", mug.body.wall * s, MINIMUMS.wall);
  const floor = atLeast("botten", mug.body.floor * s, MINIMUMS.floor);
  if (mug.body.foot.recess > 0) adjustments.push("urgröpningen under foten fylld: den skulle skrivas ut som en bro utan stöd");

  const R = (z) => radiusAt(mug.body.profile, z / H) * s;
  const slope = (z) => (R(Math.min(z + 0.01, H)) - R(Math.max(z - 0.01, 0))) / (Math.min(z + 0.01, H) - Math.max(z - 0.01, 0));
  const inner = (z) => R(z) - wall * Math.sqrt(1 + slope(z) ** 2);

  const profile = bodyProfile({ H, R, inner, wall, floor, lip: mug.body.lip });
  const { Manifold, CrossSection } = wasm;
  const tracked = [];
  const keep = (m) => (tracked.push(m), m);

  const bodyCs = keep(new CrossSection([profile.outline]));
  let solid = keep(keep(Manifold.revolve(bodyCs, SEGMENTS)).asOriginal());
  const ids = { body: solid.originalID() };

  let handleInfo = null;
  if (mug.handle) {
    const thickness = atLeast("handtagets tjocklek", mug.handle.thickness * s, MINIMUMS.handleThickness);
    const width = atLeast("handtagets bredd", mug.handle.width * s, MINIMUMS.handleWidth);
    const along = mug.handle.thicknessAlong?.map((v) => Math.max(v * s, MINIMUMS.handleThickness));
    const tube = handleTube({ path: mug.handle.path, s, R, wall, thickness, width, along, strict: true });
    if (tube.eased) adjustments.push("handtagets snävaste böj mjukad för utskrift");
    let handle = keep(keep(new Manifold(new wasm.Mesh({ numProp: 3, vertProperties: tube.positions, triVerts: tube.indices }))).asOriginal());
    if (handle.volume() < 0) throw new Error("handtagsröret är inverterat");
    ids.handle = handle.originalID();
    const cavity = keep(Manifold.revolve(keep(new CrossSection([profile.cavity])), SEGMENTS));
    handle = keep(handle.subtract(cavity));
    solid = keep(solid.add(handle));
    handleInfo = { thickness, width, minBendRadius: tube.minBendRadius, clearance: tube.clearance, points: tube.centre };
  }

  const status = solid.status();
  const mesh = solid.getMesh();
  const result = {
    positions: Float32Array.from(mesh.vertProperties),
    indices: Uint32Array.from(mesh.triVerts),
    regions: classify(mesh, ids, { H, R, wall, rimDrop: profile.rimDrop }),
  };
  const report = {
    status: String(status?.value ?? status),
    genus: solid.genus(),
    volumeMm3: solid.volume(),
    triangles: result.indices.length / 3,
    sizeMm: bounds(result.positions),
    scale: s,
    wall, floor,
    handle: handleInfo,
    adjustments,
  };
  report.checks = checkPrintability(report, { R, inner, H, floor, hasHandle: !!mug.handle });
  for (const m of tracked) m.delete();
  // The exact shape, for shading in the viewer (occlusion.js): radius at a height, the
  // inside wall, the floor, and the handle's centre line and half-sizes, all in mm.
  const shape = { H, R, inner, floor, handle: handleInfo && { centre: handleInfo.points, a: handleInfo.thickness / 2, b: handleInfo.width / 2 } };
  return { ...result, report, shape };
}

// The closed outline in the (radius, z) plane that revolves into the body, and the
// outline of the cup's inside, used to keep the handle's ends out of it.
export function bodyProfile({ H, R, inner, wall, floor, lip }) {
  const chamfer = 0.4;   // softens the bottom edge and offsets "elephant's foot" on the first layers
  const rimRadius = lip === "rounded" ? (R(H) - inner(H)) / 2 : 0;
  const top = H - rimRadius;
  const outer = [];
  outer.push([R(0) - chamfer, 0]);
  for (let i = 0; i <= PROFILE_STEPS; i++) {
    const z = chamfer + ((top - chamfer) * i) / PROFILE_STEPS;
    outer.push([R(z), z]);
  }

  const rim = [];
  if (lip === "rounded") {
    const cx = (R(top) + inner(top)) / 2;
    for (let i = 1; i < 12; i++) {
      const a = (Math.PI * i) / 12;
      rim.push([cx + rimRadius * Math.cos(a), top + rimRadius * Math.sin(a)]);
    }
  }

  const fillet = Math.min(wall * 1.5, inner(floor) * 0.25);
  const innerWall = [];
  for (let i = 0; i <= PROFILE_STEPS; i++) {
    const z = top - ((top - (floor + fillet)) * i) / PROFILE_STEPS;
    innerWall.push([inner(z), z]);
  }
  const corner = [];
  const [fx, fz] = innerWall[innerWall.length - 1];
  for (let i = 1; i <= 8; i++) {
    const a = (Math.PI / 2) * (i / 8);
    corner.push([fx - fillet + fillet * Math.cos(a), fz - fillet * Math.sin(a)]);
  }

  const outline = [...outer, ...rim, ...innerWall, ...corner, [0, floor], [0, 0]];
  const cavity = [[0, floor], ...[...innerWall, ...corner].reverse(), [inner(top), H + 1], [0, H + 1]];
  return { outline: counterClockwise(dedupe(outline)), cavity: counterClockwise(dedupe(cavity)), rimDrop: rimRadius };
}

function dedupe(points) {
  return points.filter((p, i) => i === 0 || Math.hypot(p[0] - points[i - 1][0], p[1] - points[i - 1][1]) > 1e-6);
}

// manifold fills only counter-clockwise outlines (its default "positive" fill rule).
function counterClockwise(points) {
  let area2 = 0;
  for (let i = 0; i < points.length; i++) {
    const [x1, y1] = points[i], [x2, y2] = points[(i + 1) % points.length];
    area2 += x1 * y2 - x2 * y1;
  }
  return area2 >= 0 ? points : points.slice().reverse();
}

// A closed tube along the handle path, in the XZ plane on the +X side, ends sunk into the wall.
// strict (the print solid): a bend tighter than the tube's half-thickness is an error, as the tube
// would cross itself; for drawing it is drawn as it is (a cup is never refused for its handle).
export function handleTube({ path, s, R, wall, thickness, width, along = null, strict = false }) {
  // along: the thickness at each path point (mm), when the reading measured it; the tube's
  // half-thickness follows it along the centre line (the ends and the bends keep to the thickest).
  const a = (along ? Math.max(...along) : thickness) / 2, b = width / 2;
  // Each end keeps the tube's half-thickness clear of the base and the rim, and no part of the
  // handle goes below the table. An end where the wall steps in or out within its thickness
  // (a foot, a shoulder) moves along the wall, towards the middle, to where it is even:
  // across a step the tube's far side was inside the cup.
  const steep = (z) => Math.abs(R(Math.min(z + a, s)) - R(Math.max(z - a, 0))) > wall;
  const end = (z, towards) => {
    z = Math.min(Math.max(z, a + 1), s - a - 1);
    for (let k = 0; k < 60 && steep(z) && z + towards * 0.5 > a + 1 && z + towards * 0.5 < s - a - 1; k++) z += towards * 0.5;
    return z;
  };
  // The rest of the handle follows an end that moved, less and less towards its middle, so it
  // keeps its shape instead of hooking back to the new joint.
  const n = path.length - 1, top = end(path[0][1] * s, -1) - path[0][1] * s, bottom = end(path[n][1] * s, 1) - path[n][1] * s;
  const pts = path.map(([out, h], i) => {
    const z = Math.max(h * s + top * Math.max(0, 1 - (2 * i) / n) + bottom * Math.max(0, (2 * i) / n - 1), a);
    return [R(z) + out * s, z];
  });
  // Each end leaves the wall square to it for a half-thickness, then follows the path: where it
  // met the wall at a slant, its round cross-section reached through the wall into the cup.
  // The end itself sits mid-wall, never deeper than the inside wall anywhere across its
  // thickness (a flaring wall is closer to it above or below).
  const inner = (z) => { const k = R(Math.min(z + 0.5, s)) - R(Math.max(z - 0.5, 0)); return R(z) - wall * Math.sqrt(1 + k * k); };
  const sink = ([, z]) => [Math.min(R(z) - 0.3, Math.max(inner(z - a), inner(z), inner(z + a)) + wall * 0.5), z];
  const first = pts[0], last = pts[pts.length - 1];

  // The tube folds into itself where the centre line bends tighter than its half-thickness
  // (usually where an end turns into the wall): ease the line there until it doesn't. A thick
  // handle in a small loop has no room to leave the wall square: then a shorter square start,
  // and at last the slanted one.
  const bend = (c) => { let m = Infinity; for (let i = 1; i < c.length - 1; i++) m = Math.min(m, circumradius(c[i - 1], c[i], c[i + 1])); return m; };
  let centre, eased = false;
  for (const stub of [a, a / 2, 0]) {
    const square = ([, z]) => [R(z) + stub, z];
    centre = sampleCatmullRom([sink(first), square(first), ...pts.slice(1, -1), square(last), sink(last)], TUBE_STEPS);
    eased = false;
    for (let pass = 0; pass < 200 && bend(centre) < a * 1.05; pass++) {
      centre = centre.map((p, i) => (i === 0 || i === centre.length - 1 ? p
        : circumradius(centre[i - 1], p, centre[i + 1]) < a * 1.5 ? [0, 1].map((k) => 0.5 * p[k] + 0.25 * (centre[i - 1][k] + centre[i + 1][k])) : p));
      eased = true;
    }
    if (bend(centre) >= a * 1.05) break;
  }
  const positions = [], indices = [];
  const rings = centre.length;
  // Each ring's half-thickness: the path points' thicknesses placed at their share of the path's
  // length, read at each ring's share of the centre line's (the sunk ends belong to the ends).
  const share = (pts2) => { const d = [0]; for (let i = 1; i < pts2.length; i++) d.push(d[i - 1] + Math.hypot(pts2[i][0] - pts2[i - 1][0], pts2[i][1] - pts2[i - 1][1])); return d.map((v) => v / d[d.length - 1]); };
  const ringHalf = (() => {
    if (!along) return centre.map(() => a);
    const at = share(pts), u = share(centre);
    return u.map((v) => { let k = 1; while (k < at.length - 1 && at[k] < v) k++; const f = Math.min(Math.max((v - at[k - 1]) / (at[k] - at[k - 1] || 1), 0), 1); return (along[k - 1] + f * (along[k] - along[k - 1])) / 2; });
  })();
  for (let i = 0; i < rings; i++) {
    const prev = centre[Math.max(i - 1, 0)], next = centre[Math.min(i + 1, rings - 1)];
    let tx = next[0] - prev[0], tz = next[1] - prev[1];
    const len = Math.hypot(tx, tz);
    tx /= len; tz /= len;
    const nx = -tz, nz = tx; // in-plane normal
    for (let k = 0; k < TUBE_SIDES; k++) {
      const t = (2 * Math.PI * k) / TUBE_SIDES;
      const ai = ringHalf[i], bi = b * (ai / (thickness / 2));
      positions.push(centre[i][0] + nx * ai * Math.cos(t), bi * Math.sin(t), centre[i][1] + nz * ai * Math.cos(t));
    }
  }
  const capStart = positions.length / 3;
  positions.push(centre[0][0], 0, centre[0][1]);
  const capEnd = capStart + 1;
  positions.push(centre[rings - 1][0], 0, centre[rings - 1][1]);
  const at = (i, k) => i * TUBE_SIDES + (k % TUBE_SIDES);
  for (let i = 0; i < rings - 1; i++) {
    for (let k = 0; k < TUBE_SIDES; k++) {
      indices.push(at(i, k), at(i + 1, k), at(i + 1, k + 1), at(i, k), at(i + 1, k + 1), at(i, k + 1));
    }
  }
  for (let k = 0; k < TUBE_SIDES; k++) {
    indices.push(capStart, at(0, k), at(0, k + 1));
    indices.push(capEnd, at(rings - 1, k + 1), at(rings - 1, k));
  }
  let pos = Float32Array.from(positions), idx = Uint32Array.from(indices);
  if (signedVolume(pos, idx) < 0) idx = flip(idx);

  // How tightly the centre line bends (the tube folds into itself below its half-thickness)
  // and how far the handle stands off the body (the finger gap), both in mm.
  const minBendRadius = bend(centre);
  let clearance = 0;
  for (const [x, z] of centre) clearance = Math.max(clearance, x - R(z) - a);
  if (strict && minBendRadius < a * 1.05) throw new Error(`handtaget böjer snävare (${mm(minBendRadius, 1)} mm) än sin halva tjocklek (${mm(a, 1)} mm)`);
  return { positions: pos, indices: idx, centre, minBendRadius, clearance, eased };
}

function sampleCatmullRom(points, steps) {
  // Centripetal Catmull-Rom: no loops or cusps between control points.
  const p = [points[0], ...points, points[points.length - 1]];
  const out = [];
  for (let i = 1; i < p.length - 2; i++) {
    const [p0, p1, p2, p3] = [p[i - 1], p[i], p[i + 1], p[i + 2]];
    const d = (u, v) => Math.max(Math.hypot(v[0] - u[0], v[1] - u[1]) ** 0.5, 1e-4);
    const t0 = 0, t1 = t0 + d(p0, p1), t2 = t1 + d(p1, p2), t3 = t2 + d(p2, p3);
    for (let j = 0; j < steps; j++) {
      const t = t1 + ((t2 - t1) * j) / steps;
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
  return area2 < 1e-12 ? Infinity : (ab * bc * ca) / (2 * area2);
}

function signedVolume(pos, idx) {
  let v = 0;
  for (let i = 0; i < idx.length; i += 3) {
    const [a, b, c] = [idx[i] * 3, idx[i + 1] * 3, idx[i + 2] * 3];
    v += pos[a] * (pos[b + 1] * pos[c + 2] - pos[b + 2] * pos[c + 1])
       - pos[a + 1] * (pos[b] * pos[c + 2] - pos[b + 2] * pos[c])
       + pos[a + 2] * (pos[b] * pos[c + 1] - pos[b + 1] * pos[c]);
  }
  return v / 6;
}

function flip(idx) {
  const out = idx.slice();
  for (let i = 0; i < out.length; i += 3) [out[i + 1], out[i + 2]] = [out[i + 2], out[i + 1]];
  return out;
}

// Which surface each triangle belongs to, for colours: handle by where it came from,
// the body's faces by where they sit.
function classify(mesh, ids, { H, R, wall, rimDrop }) {
  const tris = mesh.triVerts.length / 3;
  const regions = new Uint8Array(tris);
  const source = new Uint32Array(tris);
  for (let r = 0; r < mesh.runOriginalID.length; r++) {
    for (let t = mesh.runIndex[r] / 3; t < mesh.runIndex[r + 1] / 3; t++) source[t] = mesh.runOriginalID[r];
  }
  const p = mesh.vertProperties, np = mesh.numProp;
  for (let t = 0; t < tris; t++) {
    if (source[t] === ids.handle) { regions[t] = 3; continue; }
    let x = 0, y = 0, z = 0;
    for (let k = 0; k < 3; k++) {
      const v = mesh.triVerts[t * 3 + k] * np;
      x += p[v] / 3; y += p[v + 1] / 3; z += p[v + 2] / 3;
    }
    const r = Math.hypot(x, y);
    if (z > H - rimDrop - wall * 0.35) regions[t] = 2;
    else if (z > 0.01 && r < R(z) - wall / 2) regions[t] = 1;
    else regions[t] = 0;
  }
  return regions;
}

function bounds(pos) {
  const lo = [Infinity, Infinity, Infinity], hi = [-Infinity, -Infinity, -Infinity];
  for (let i = 0; i < pos.length; i += 3) {
    for (let c = 0; c < 3; c++) { lo[c] = Math.min(lo[c], pos[i + c]); hi[c] = Math.max(hi[c], pos[i + c]); }
  }
  return { x: hi[0] - lo[0], y: hi[1] - lo[1], z: hi[2] - lo[2] };
}
