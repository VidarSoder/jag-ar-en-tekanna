// Refine a hand-measured reference against its photo's verified silhouette, and draw the
// check picture. The hand measurements are the start; this only polishes what the outline
// can decide, and prints what it changed so every step can be looked at.
//
//   node mug-from-photo/eval/handmade/measuring/fit.mjs <id> [steps...] [--res 640] [--write] [--check]
//
// steps (run in the order given, each may repeat):
//   camera     tilt, scale, position and roll (Nelder-Mead on silhouette IoU)
//   persp      the same plus the camera's distance (perspective)
//   profile    the outer wall's radii, from the outline's edges on the side without the handle
//              (and on the handle side above and below the handle), through the camera
//   handle     the handle's path points and thickness per section key (Nelder-Mead, IoU on the
//              handle's side; --azimuth also turns the handle toward or away from the camera,
//              --width scales its width: only seen from well above or turned)
//   lip        the wall's thickness at the rim, from the inner-rim-front mark
//   (--keep-base keeps the profile's base radius, e.g. one set from a tape measurement)
//   (--keep-rim keeps the rim radius, e.g. one set from a published rim diameter / height)
//   cylinder   a straight-walled body (one radius, base edge rounding) with the camera fitted to
//              explain the outline (perspective); --radius R fixes the radius (known size)
// --principal lets the camera's optical axis sit off the mug (off-centre shots).
// --write saves the reference; --check writes eval/out/handmade/<id>.png (photo, outlines: green the
// verified mask, magenta our model's outline, rim and handle edges).

import { join } from "node:path";
import { mkdirSync } from "node:fs";
import { buildReference } from "../building/model.js";
import { bodyMeridian } from "../building/meridian.js";
import { handleTube, spurTube } from "../building/handle.js";
import { rasterize, silhouette, attribute, featureEdges } from "../viewing/raster.js";
import { writePng } from "../viewing/images.js";
import { makeCamera } from "../viewing/camera.js";
import { loadRef, saveRef, loadPhoto, scaledCamera, iou, PART } from "./context.js";

const CHECKS = join(PART, "eval", "out", "handmade"); // not in git
import { nelderMead } from "./nelder-mead.js";

const args = process.argv.slice(2);
const id = args[0];
const opt = (name, d) => (args.includes(name) ? Number(args[args.indexOf(name) + 1]) : d);
const steps = args.slice(1).filter((a, i, all) => !a.startsWith("--") && !["--res", "--iter", "--rounds", "--radius", "--distance", "--base-radius", "--edge"].includes(all[i - 1]));
const ref = loadRef(id);
const ctx = loadPhoto(ref, 1);
const k = opt("--res", 640) / Math.max(...ctx.full);
const work = loadPhoto(ref, k);
const FAST = { union: false, segments: 72, tolerance: 1e-3, handleSteps: 90, handleSides: 20 };

const meshOf = async (r) => buildReference(r, FAST);
const score = (mesh, cam, c = work) => iou(silhouette(rasterize(mesh, scaledCamera(cam, c.scale), c.W, c.H)), c.mask, c.skip);

// Points read off the photo by hand that the outline cannot show, e.g. the front of the
// rim (where the outer glaze meets the lip): the model's matching point must land on them.
// photo.marks: [{ what: "rim-front", at: [x, y] }, ...] in photo pixels.
function markPoints(r, cam) {
  const mer = bodyMeridian(r.body, { tolerance: 1e-3 });
  const camera = makeCamera(cam);
  const toward = [Math.cos((cam.azimuthDeg * Math.PI) / 180), 0, Math.sin((cam.azimuthDeg * Math.PI) / 180)];
  const front = (radius, h) => camera.project(radius * toward[0], h, radius * toward[2]);
  const at = {
    "rim-front": () => front(mer.R(mer.outerTop), mer.outerTop),
    "inner-rim-front": () => front(mer.R(mer.outerTop) - mer.W(1), mer.outerTop),
    "base-front": () => front(mer.R(0), 0),
  };
  return (r.photo.marks ?? []).map((m) => ({ ...m, model: at[m.what]() }));
}
function markPenalty(cam) {
  let p = 0;
  for (const m of markPoints(ref, cam)) p += 0.01 * (Math.hypot(m.model[0] - m.at[0], m.model[1] - m.at[1]) / 10) ** 2;
  return p;
}

async function fitCamera(persp) {
  const mesh = await meshOf(ref);
  const c0 = ref.camera;
  const pp = args.includes("--principal");
  if (pp && !c0.principal) c0.principal = [ctx.full[0] / 2, ctx.full[1] / 2];
  const dk = persp && args.includes("--distortion");
  const pack = (c) => [c.elevationDeg, Math.log(c.scale), c.target[0], c.target[1], c.rollDeg ?? 0, ...(persp ? [1 / (c.distance ?? 1e9)] : []), ...(pp ? c.principal : []), ...(dk ? [c.k1 ?? 0, c.k2 ?? 0] : [])];
  const unpack = (x) => {
    const c = { ...c0, elevationDeg: x[0], scale: Math.exp(x[1]), target: [x[2], x[3]], rollDeg: x[4], ...(persp ? { distance: x[5] > 1e-4 ? 1 / x[5] : null } : {}) };
    let i = persp ? 6 : 5;
    if (pp) { c.principal = [x[i], x[i + 1]]; i += 2; }
    if (dk) { c.k1 = x[i]; c.k2 = x[i + 1]; }
    return c;
  };
  const before = score(mesh, c0);
  const f = (x) => {
    if (persp && x[5] < 0) return 1 + x[5] * -10;
    const c = unpack(x);
    if (dk && (Math.abs(c.k1) > 0.3 || Math.abs(c.k2) > 0.3)) return 1;
    return 1 - score(mesh, c) + markPenalty(c);
  };
  const px = 1 / k;
  let best = { x: pack(c0), value: f(pack(c0)) };
  for (const scaleStep of [1, 0.4]) {
    best = nelderMead(f, best.x, [1.5 * scaleStep, 0.02 * scaleStep, 4 * px * scaleStep, 4 * px * scaleStep, 0.6 * scaleStep, ...(persp ? [0.03 * scaleStep] : []), ...(pp ? [60 * scaleStep, 60 * scaleStep] : []), ...(dk ? [0.05 * scaleStep, 0.05 * scaleStep] : [])], { iterations: opt("--iter", 160) });
  }
  ref.camera = unpack(best.x);
  console.log(`camera${persp ? "+persp" : ""}: IoU ${(100 * before).toFixed(2)}% -> ${(100 * (1 - best.value)).toFixed(2)}%  tilt ${ref.camera.elevationDeg.toFixed(2)}°  scale ${ref.camera.scale.toFixed(1)}  roll ${ref.camera.rollDeg.toFixed(2)}°  distance ${ref.camera.distance?.toFixed(2) ?? "∞"}${dk ? `  k1 ${ref.camera.k1.toFixed(3)} k2 ${ref.camera.k2.toFixed(3)}` : ""}${ref.camera.principal ? `  principal [${ref.camera.principal.map((v) => v.toFixed(0)).join(", ")}]` : ""}`);
}

// A cylinder: the body is a straight wall of one radius (only the base's edge rounding and
// the lip may deviate), and the camera (tilt, distance, position, roll) must explain the
// outline. Fitted together on silhouette IoU (+ hand marks). --radius R fixes the radius
// (a known real size); otherwise it is fitted too. Handle joints follow the wall.
async function fitCylinder() {
  const fixed = args.includes("--radius") ? Number(args[args.indexOf("--radius") + 1]) : null;
  const pp = args.includes("--principal");
  const c0 = ref.camera;
  if (pp && !c0.principal) c0.principal = [ctx.full[0] / 2, ctx.full[1] / 2];
  // --distance D starts (and with --fix-distance keeps) the camera D mug heights away.
  if (args.includes("--distance")) c0.distance = Number(args[args.indexOf("--distance") + 1]);
  const fixD = args.includes("--fix-distance");
  const R0 = fixed ?? ref.body.outer.reduce((a, p) => a + p[0], 0) / ref.body.outer.length;
  // --cone: a straight but sloped wall (two radii, base and rim), still no bend.
  const cone = args.includes("--cone");
  // --base-radius Rb fixes the wall's radius at the base too (a known size): only the base
  // rounding and the camera are fitted.
  const fixedE = args.includes("--edge") ? Number(args[args.indexOf("--edge") + 1]) : null;
  const dist = args.includes("--distortion");
  const fixedB = args.includes("--base-radius") ? Number(args[args.indexOf("--base-radius") + 1]) : null;
  const R0b = ref.body.outer.find((p) => p[1] >= 0.15)?.[0] ?? ref.body.outer[0][0];
  const shape = (R, e, Rb = R) => {
    const r = JSON.parse(JSON.stringify(ref));
    r.body.outer = [0, 1 / 3, 2 / 3, 1].map((h) => [Rb + (R - Rb) * h, h]);
    r.body.base = { ...r.body.base, edge: e };
    if (r.handle) for (const i of [0, r.handle.path.length - 1]) r.handle.path[i][0] = Rb + (R - Rb) * r.handle.path[i][1];
    return r;
  };
  const pack = (c) => [c.elevationDeg, Math.log(c.scale), c.target[0], c.target[1], c.rollDeg ?? 0, 1 / (c.distance ?? 1e9), ...(pp ? c.principal : []), ...(cone && fixedB === null ? [R0b - 0.1 * (ref.body.outer.at(-1)[0] - R0b)] : []), ...(fixed ? [] : [cone ? ref.body.outer.at(-1)[0] : R0]), ...(dist ? [c0.k1 ?? 0, c0.k2 ?? 0] : []), Math.log(fixedE ?? ref.body.base.edge ?? 0.03)];
  const unpack = (x) => {
    const nd = dist ? 2 : 0, n = x.length - nd, e = fixedE ?? Math.exp(x[x.length - 1]), R = fixed ?? x[n - 2], Rb = !cone ? R : fixedB ?? x[fixed ? n - 2 : n - 3];
    const kk = dist ? { k1: x[n - 1], k2: x[n] } : {};
    return { Rb, cam: { ...c0, ...kk, elevationDeg: x[0], scale: Math.exp(x[1]), target: [x[2], x[3]], rollDeg: x[4], distance: x[5] > 1e-4 ? 1 / x[5] : null, ...(pp ? { principal: [x[6], x[7]] } : {}) }, R, e };
  };
  const cost = async (x) => {
    const u = unpack(x);
    if (x[5] < 0 || u.e < 0.004 || u.e > 0.2) return 1;
    if (dist && (Math.abs(u.cam.k1) > 0.3 || Math.abs(u.cam.k2) > 0.3)) return 1;
    const r = shape(u.R, u.e, u.Rb);
    const mesh = await buildReference(r, FAST);
    const saved = ref.body; ref.body = r.body;
    const pen = markPenalty(u.cam);
    ref.body = saved;
    return 1 - score(mesh, u.cam) + pen;
  };
  // Nelder-Mead wants a synchronous f: evaluate through a small cache filled in a loop.
  const x0 = pack(c0);
  const px = 1 / k;
  const steps = [1.5, 0.02, 4 * px, 4 * px, 0.6, fixD ? 0 : 0.03, ...(pp ? [60, 60] : []), ...(cone && fixedB === null ? [0.01] : []), ...(fixed ? [] : [0.01]), ...(dist ? [0.05, 0.05] : []), fixedE === null ? 0.3 : 0];
  let best = { x: x0, value: await cost(x0) };
  const before = 1 - best.value;
  for (const sc of [1, 0.4, 0.15]) best = await nelderMeadAsync(cost, best.x, steps.map((v) => v * sc), opt("--iter", 160));
  const u = unpack(best.x);
  Object.assign(ref, shape(u.R, u.e, u.Rb));
  ref.camera = u.cam;
  console.log(`${cone ? "cone" : "cylinder"}: IoU ${(100 * before).toFixed(2)}% -> ${(100 * (1 - best.value)).toFixed(2)}%  radius ${u.R.toFixed(4)}${fixed ? " (fixed)" : ""}${cone ? `  base radius ${u.Rb.toFixed(4)}` : ""}  base edge ${u.e.toFixed(4)}${fixedE !== null ? " (fixed)" : ""}${dist ? `  k1 ${u.cam.k1.toFixed(3)} k2 ${u.cam.k2.toFixed(3)}` : ""}  tilt ${u.cam.elevationDeg.toFixed(2)}°  distance ${u.cam.distance?.toFixed(2) ?? "∞"}  roll ${u.cam.rollDeg.toFixed(2)}°${u.cam.principal ? `  principal [${u.cam.principal.map((v) => v.toFixed(0)).join(", ")}]` : ""}`);
}

async function nelderMeadAsync(f, x0, steps, iterations) {
  const n = x0.length;
  let simplex = [x0.slice(), ...x0.map((_, i) => { const x = x0.slice(); x[i] += steps[i]; return x; })];
  let values = [];
  for (const x of simplex) values.push(await f(x));
  for (let it = 0; it < iterations; it++) {
    const order = values.map((v, i) => i).sort((a, b) => values[a] - values[b]);
    simplex = order.map((i) => simplex[i]); values = order.map((i) => values[i]);
    if (Math.abs(values[n] - values[0]) < 1e-6) break;
    const c = Array.from({ length: n }, (_, j) => simplex.slice(0, n).reduce((s, x) => s + x[j], 0) / n);
    const along = (t) => c.map((v, j) => v + t * (simplex[n][j] - v));
    const xr = along(-1), fr = await f(xr);
    if (fr < values[0]) { const xe = along(-2), fe = await f(xe); [simplex[n], values[n]] = fe < fr ? [xe, fe] : [xr, fr]; }
    else if (fr < values[n - 1]) [simplex[n], values[n]] = [xr, fr];
    else {
      const xc = fr < values[n] ? along(-0.5) : along(0.5), fc = await f(xc);
      if (fc < Math.min(fr, values[n])) [simplex[n], values[n]] = [xc, fc];
      else for (let i = 1; i <= n; i++) { simplex[i] = simplex[i].map((v, j) => simplex[0][j] + 0.5 * (v - simplex[0][j])); values[i] = await f(simplex[i]); }
    }
  }
  const b = values.indexOf(Math.min(...values));
  return { x: simplex[b], value: values[b] };
}

async function fitProfile(rounds = 4) {
  for (let round = 0; round < rounds; round++) {
    const mesh = await meshOf(ref);
    const cam = scaledCamera(ref.camera, work.scale);
    const buf = rasterize(mesh, cam, work.W, work.H);
    const sil = silhouette(buf);
    const { W, H, mask } = work;
    const side = Math.sin((ref.camera.azimuthDeg * Math.PI) / 180) >= 0 ? 1 : -1;
    // Rows the handle covers (in the model or beyond the model's body in the mask): skip
    // that side there.
    let hy0 = H, hy1 = -1;
    for (let i = 0; i < W * H; i++) if (buf.tri[i] >= 0 && buf.regions[buf.tri[i]] === "handle") { const y = Math.floor(i / W); hy0 = Math.min(hy0, y); hy1 = Math.max(hy1, y); }
    const margin = Math.round(0.04 * cam.scale);
    hy0 -= margin; hy1 += margin;
    let top = H, bottom = -1;
    for (let i = 0; i < W * H; i++) if (mask[i]) { const y = Math.floor(i / W); top = Math.min(top, y); bottom = Math.max(bottom, y); }
    const samples = [];
    let errSum = 0, errN = 0;
    for (let y = top + 3; y <= bottom - 3; y++) {
      for (const s of [-1, 1]) {
        if (s === side && y >= hy0 && y <= hy1) continue;
        const edge = (m) => { if (s < 0) { for (let x = 0; x < W; x++) if (m[y * W + x]) return x; } else { for (let x = W - 1; x >= 0; x--) if (m[y * W + x]) return x; } return -1; };
        const xm = edge(mask), xr = edge(sil);
        if (xm < 0 || xr < 0) continue;
        // Only where the outline runs up and down: near the base and rim the edge turns
        // horizontal (the ellipses), and a row's edge says little about the radius there.
        const ya = y - 3, yb = y + 3, edgeAt = (m, yy) => { if (s < 0) { for (let x = 0; x < W; x++) if (m[yy * W + x]) return x; } else { for (let x = W - 1; x >= 0; x--) if (m[yy * W + x]) return x; } return -1; };
        const xa = edgeAt(mask, ya), xb = edgeAt(mask, yb);
        if (xa < 0 || xb < 0 || Math.abs(xa - xb) > 6 * 1.2) continue;
        const i = y * W + xr;
        const region = buf.regions[buf.tri[i]];
        if (region === "handle" || region === "inside") continue;
        const p = attribute(buf, i, mesh.positions);
        const local = cam.distance ? (cam.scale * cam.distance) / buf.depth[i] : cam.scale;
        const e = s < 0 ? xr - xm : xm - xr; // > 0: our outline is inside the mask, the wall must grow
        if (Math.abs(e) > 0.08 * cam.scale) continue;
        samples.push([p[1], e / local]);
        errSum += Math.abs(e); errN++;
      }
    }
    // Spread the corrections over the control points (hat weights between neighbours).
    const pts = ref.body.outer, hs = pts.map((p) => p[1]);
    const moves = pts.map((p, j) => {
      let sw = 0, sv = 0;
      for (const [h, d] of samples) {
        const left = j > 0 ? hs[j - 1] : hs[0] - 1e-3, right = j < hs.length - 1 ? hs[j + 1] : hs[j] + 1e-3;
        const w = h < hs[j] ? (h - left) / (hs[j] - left) : (right - h) / (right - hs[j]);
        if (w > 0) { sw += w; sv += w * d; }
      }
      return sw > 2 ? sv / sw : 0;
    });
    // --keep-base: the base radius is known (measured by tape), only the wall above it moves.
    // --keep-rim: the rim radius is published (rim diameter / height), only the wall below it moves.
    pts.forEach((p, j) => { if (!(j === 0 && args.includes("--keep-base")) && !(j === pts.length - 1 && args.includes("--keep-rim"))) p[0] += 0.8 * moves[j]; });
    console.log(`profile ${round + 1}: mean edge error ${(errSum / Math.max(errN, 1) / work.scale).toFixed(2)} px (photo), IoU ${(100 * iou(sil, mask, work.skip)).toFixed(2)}%, moves ${moves.map((m) => (m * 1000).toFixed(1)).join(" ")} (‰ of height)`);
  }
}

async function fitHandle() {
  if (!ref.handle) return;
  const mer = bodyMeridian(ref.body, { tolerance: 1e-3 });
  const bodyMesh = await buildReference({ ...ref, handle: null }, FAST);
  const cam = scaledCamera(ref.camera, work.scale);
  const bodySil = silhouette(rasterize(bodyMesh, cam, work.W, work.H));
  for (const sp of ref.handle.spurs ?? []) {
    const t = spurTube(sp);
    const s = silhouette(rasterize({ positions: t.positions, normals: t.positions, indices: t.indices, regions: [] }, cam, work.W, work.H));
    for (let i = 0; i < s.length; i++) if (s[i]) bodySil[i] = 1;
  }
  const { W, H, mask } = work;
  // The window: the handle side of the body, rows around the handle.
  const side = Math.sin((ref.camera.azimuthDeg * Math.PI) / 180) >= 0 ? 1 : -1;
  const axisX = cam.target[0];
  const win = new Uint8Array(W * H);
  for (let y = 0; y < H; y++) for (let x = 0; x < W; x++) if ((x - axisX) * side > 0) win[y * W + x] = 1;
  const path = ref.handle.path, n = path.length;
  const keys = ref.handle.section.length, t0 = ref.handle.section.map((s) => s.thickness), w0 = ref.handle.section.map((s) => s.width);
  const withW = args.includes("--width");
  const withAz = args.includes("--azimuth");
  // x: top joint height, inner points (r, h), bottom joint height, a log thickness factor per
  // section key, and (--azimuth) the handle's turn toward the camera.
  const nP = 1 + (n - 2) * 2 + 1;
  const pack = () => [path[0][1], ...path.slice(1, -1).flat(), path[n - 1][1], ...new Array(keys).fill(0), ...(withW ? [0] : []), ...(withAz ? [ref.camera.azimuthDeg / 30] : [])];
  const unpack = (x) => {
    const p = [[mer.R(x[0]), x[0]]];
    for (let i = 1; i < n - 1; i++) p.push([x[1 + (i - 1) * 2], x[2 + (i - 1) * 2]]);
    const hb = x[nP - 1];
    p.push([mer.R(hb), hb]);
    const wf = withW ? Math.exp(x[nP + keys]) : 1;
    return { ...ref.handle, path: p, section: ref.handle.section.map((s, i) => ({ ...s, thickness: t0[i] * Math.exp(x[nP + i]), width: w0[i] * wf })) };
  };
  const f = (x) => {
    const h = unpack(x);
    const c = withAz ? scaledCamera({ ...ref.camera, azimuthDeg: x[x.length - 1] * 30 }, work.scale) : cam;
    let tube;
    try { tube = handleTube(h, mer, { steps: 90, sides: 20 }); } catch { return 1; }
    const sil = silhouette(rasterize({ positions: tube.positions, normals: tube.positions, indices: tube.indices, regions: [] }, c, W, H));
    let inter = 0, union = 0;
    for (let i = 0; i < W * H; i++) {
      if (!win[i] || work.skip[i]) continue;
      const o = sil[i] || bodySil[i];
      if (o && mask[i]) inter++;
      if (o || mask[i]) union++;
    }
    // A tube bent tighter than its half-thickness folds into itself: not a real handle.
    return 1 - inter / union + Math.max(0, 1.1 - tube.minBend) * 0.2;
  };
  const x0 = pack();
  const before = 1 - f(x0);
  let best = { x: x0, value: f(x0) };
  for (const st of [0.02, 0.008]) best = nelderMead(f, best.x, x0.map((_, i) => (i >= nP + keys + (withW ? 1 : 0) ? 0.2 : i >= nP ? 0.08 : st)), { iterations: opt("--iter", 300) });
  ref.handle = unpack(best.x);
  if (withAz) ref.camera.azimuthDeg = best.x[best.x.length - 1] * 30;
  console.log(`handle: IoU on the handle side ${(100 * before).toFixed(2)}% -> ${(100 * (1 - best.value)).toFixed(2)}%  thickness ${ref.handle.section.map((s) => s.thickness.toFixed(3)).join(" ")}  width ${ref.handle.section.map((s) => s.width.toFixed(3)).join(" ")}  azimuth ${ref.camera.azimuthDeg.toFixed(1)}°`);
  console.log(`  path ${ref.handle.path.map(([r, h]) => `[${r.toFixed(3)}, ${h.toFixed(3)}]`).join(" ")}`);
}

// The wall at the rim, from the hand mark on the rim's inner front edge (the outline can't
// show how thick the lip is; the photo's rim band can).
function fitLip() {
  const mark = (ref.photo.marks ?? []).find((m) => m.what === "inner-rim-front");
  if (!mark) return;
  const top = ref.body.wall[ref.body.wall.length - 1];
  const err = (t) => { top[1] = t; const m = markPoints(ref, ref.camera).find((q) => q.what === "inner-rim-front"); return Math.hypot(m.model[0] - m.at[0], m.model[1] - m.at[1]); };
  let lo = 0.012, hi = 0.16;
  for (let k = 0; k < 40; k++) { const a = lo + (hi - lo) * 0.382, b = lo + (hi - lo) * 0.618; if (err(a) < err(b)) hi = b; else lo = a; }
  const t = (lo + hi) / 2, e = err(t);
  console.log(`lip: wall at the rim ${t.toFixed(4)} (mark off by ${e.toFixed(1)} px)`);
}

for (const s of steps) {
  if (s === "lip") fitLip();
  else if (s === "cylinder") await fitCylinder();
  else if (s === "camera") await fitCamera(false);
  else if (s === "persp") await fitCamera(true);
  else if (s === "profile") await fitProfile(opt("--rounds", 4));
  else if (s === "handle") await fitHandle();
  else throw new Error(`unknown step ${s}`);
}

// Full-resolution score, and the check picture.
const full = await buildReference(ref, { union: false });
const buf = rasterize(full, ref.camera, ctx.W, ctx.H);
const sil = silhouette(buf);
console.log(`${id}: IoU at full size ${(100 * iou(sil, ctx.mask, ctx.skip)).toFixed(2)}%  (tilt ${ref.camera.elevationDeg.toFixed(2)}°)`);
if (args.includes("--write")) { saveRef(id, ref); console.log("saved"); }
if (args.includes("--check")) {
  const out = Uint8ClampedArray.from(ctx.rgba);
  const { W, H, mask } = ctx;
  const edges = featureEdges(buf);
  const isEdge = (m, i) => m[i] && (!m[i - 1] || !m[i + 1] || !m[i - W] || !m[i + W]);
  for (let y = 1; y < H - 1; y++) for (let x = 1; x < W - 1; x++) {
    const i = y * W + x;
    if (edges[i]) out.set([255, 40, 220, 255], i * 4);
    if (mask && isEdge(mask, i)) out.set([20, 230, 90, 255], i * 4);
  }
  for (const m of markPoints(ref, ref.camera)) {
    console.log(`mark ${m.what}: photo [${m.at.join(", ")}], model [${m.model.slice(0, 2).map((v) => v.toFixed(1)).join(", ")}]`);
    for (const [x, y, c] of [[...m.at, [0, 220, 255]], [...m.model.slice(0, 2), [255, 220, 0]]]) for (let d = -6; d <= 6; d++) {
      for (const [px, py] of [[Math.round(x) + d, Math.round(y)], [Math.round(x), Math.round(y) + d]]) if (px >= 0 && py >= 0 && px < W && py < H) out.set([...c, 255], (py * W + px) * 4);
    }
  }
  mkdirSync(CHECKS, { recursive: true });
  writePng(join(CHECKS, `${id}.png`), out, W, H);
}
