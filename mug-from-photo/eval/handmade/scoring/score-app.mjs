// Score the app's reading of each reference photo against the hand-made reference: the
// photo is read exactly as the page reads it (read-mug.js with the shipped cut-out model,
// at the reader's working size, as eval/run-gold.mjs --app does), and every stage is
// compared with the reference:
//
//   tilt        |app tilt − reference camera elevation|, degrees
//   profile     mean |app radius − reference radius| over the height, as a share of the
//               reference rim radius (run-gold.mjs's definition); and the taper: the app's
//               base/rim radius ratio against the reference's (below 1: more V-shaped)
//   width       |app widest / reference widest − 1| (both relative to height)
//   handle      side ("ok", "wrong side", "none seen"); mean distance between the two centre lines (both ways, in mug
//               heights); top and bottom joint heights; reach (furthest from the axis);
//               thickness and width as ratios app / reference (mid-handle)
//   colour      CIE76 ΔE between the app's and the reference glaze colours per surface
//   iou         the app's silhouette (drawn as run-gold.mjs draws it) against the photo's
//               mask, and against our reference model's silhouette
//
//   node mug-from-photo/eval/handmade/scoring/score-app.mjs [ids...] [--learned] [--record]
// --learned uses the learned tilt as the fit's start, as the page does; --record writes
// scoring/baseline.json (the run, per mug and the means); --overlays draws each photo with the mask's
// (green), the reference's (cyan) and the app's (magenta) outlines and the rim's front edge (yellow) into eval/out/references/. --browser-decode shrinks the photos
// as the page does (eval/browser-decode.mjs) instead of with ImageMagick. --camera reads with the
// camera data the reference keeps from its original photo (photo.camera: focal length and, from an
// iPhone, the tilt), as the page does with a photo that has it.

import { mkdirSync, readFileSync, writeFileSync } from "node:fs";
import { join } from "node:path";
import { execFileSync } from "node:child_process";
import { readMug } from "../../../app/src/reading/read-mug.js";
import { trustedCamera } from "../../../app/src/capture/load-photo.js";
import { createCutoutNet, cutOut, modelWeightsOf } from "../../../app/src/reading/cutout-net.js";
import { createReadingNet, readingInput, readingResult, readingWeights } from "../../../app/src/reading/reading-net.js";
import { fitToWorkSize } from "../../../app/src/reading/photo-reader.js";
import { browserRgba } from "../../browser-decode.mjs";
import { drawOutline } from "../../../app/src/reading/body-fit.js";
import { radiusAt } from "../../../app/src/description/mug.js";
import { buildReference } from "../building/model.js";
import { outerRadius, along } from "../building/reference.js";
import { centreLine } from "../building/to-mug1.js";
import { centripetal } from "../building/handle.js";
import { rasterize, silhouette } from "../viewing/raster.js";
import { imageSize, writePng } from "../viewing/images.js";
import { IDS, HANDMADE, PART, loadRef, loadPhoto, scaledCamera, iou } from "../measuring/context.js";

const args = process.argv.slice(2);
const named = args.filter((a, i) => !a.startsWith("--") && !["--reading-model", "--cutout-model"].includes(args[i - 1]));
const ids = named.length ? named : IDS;
// --cutout-model <dir>: a trial cut-out (training/export-js.py <run> --out <dir>) instead of the shipped one.
const model = args.includes("--cutout-model") ? args[args.indexOf("--cutout-model") + 1] : join(PART, "app", "models", "cutout");
const bin = readFileSync(join(model, "model.bin"));
const net = (() => { const g = JSON.parse(readFileSync(join(model, "model.json"), "utf8")); return createCutoutNet(g, modelWeightsOf(g, bin)); })();
// --learned: the learned reading's tilt as the fit's start, as the page does it (app/models/reading,
// or --reading-model <dir>: a trial from training/export-reading.py <run> --out <dir>).
const learned = args.includes("--learned") ? (() => {
  const dir = args.includes("--reading-model") ? args[args.indexOf("--reading-model") + 1] : join(PART, "app", "models", "reading"), graph = JSON.parse(readFileSync(join(dir, "model.json"), "utf8")), b = readFileSync(join(dir, "model.bin"));
  return { graph, net: createReadingNet(graph, readingWeights(graph, b.buffer.slice(b.byteOffset, b.byteOffset + b.length))) };
})() : null;

const rows = [];
for (const id of ids) {
  const ref = loadRef(id);
  const size = imageSize(join(PART, ref.photo.file));
  const [W, H] = fitToWorkSize(...size);
  const photo = loadPhoto(ref, W / size[0], [W, H]);
  if (args.includes("--browser-decode")) photo.rgba = browserRgba(join(PART, ref.photo.file), ids.map((i) => join(PART, loadRef(i).photo.file))).data;
  const image = { width: W, height: H, data: photo.rgba };
  const camera = args.includes("--camera") && ref.photo.camera ? trustedCamera(ref.photo.camera, W, H) : null;
  const reading = learned ? (() => {
    const mask = cutOut(net, image);
    return readMug(image, net, { mask, camera, hint: readingResult(learned.graph, learned.net.run(readingInput(learned.graph.input, image, mask)), image) });
  })() : readMug(image, net, { camera });
  const row = { id, status: reading.status, method: reading.method ?? null, ms: Math.round(reading.readMs ?? 0) };
  // The reference, at the working size.
  const refModel = await buildReference(ref, { union: false, segments: 96, tolerance: 5e-4, handleSteps: 120, handleSides: 24 });
  const refSil = silhouette(rasterize(refModel, scaledCamera(ref.camera, photo.scale), W, H));
  row.refIou = photo.mask ? +iou(refSil, photo.mask, photo.skip).toFixed(4) : null;
  if (reading.status !== "mug") {
    row.message = reading.message;
    row.iou = 0;
    rows.push(row);
    console.log(`${id.padEnd(20)} ${reading.status}: ${reading.message}`);
    continue;
  }
  const app = reading.mug, cam = reading.camera;
  const R = outerRadius(ref.body);
  // Tilt.
  const appTilt = (Math.asin(cam.sinTilt) * 180) / Math.PI;
  row.tilt = { app: +appTilt.toFixed(2), ref: +ref.camera.elevationDeg.toFixed(2), error: +Math.abs(appTilt - ref.camera.elevationDeg).toFixed(2) };
  row.camera = { front: cam.front ? { b: cam.front.b != null ? +cam.front.b.toFixed(1) : null, contrast: +cam.front.contrast.toFixed(2) } : null, near: +(cam.near || 0).toFixed(3), persp: +(cam.persp || 0).toFixed(3), heightPx: +cam.heightPx.toFixed(1), rimY: +cam.rimY.toFixed(1), baseY: +cam.baseY.toFixed(1) };
  // Profile.
  const rim = R(1);
  let sum = 0, n = 0, signed = 0;
  for (let i = 0; i <= 60; i++) { const t = i / 60, d = radiusAt(app.body.profile, t) - R(t); sum += Math.abs(d); signed += d; n++; }
  const appWidest = Math.max(...Array.from({ length: 61 }, (_, i) => radiusAt(app.body.profile, i / 60)));
  const refWidest = Math.max(...Array.from({ length: 61 }, (_, i) => R(i / 60)));
  row.profile = {
    error: +(sum / n / rim).toFixed(4), bias: +(signed / n / rim).toFixed(4),
    appTaper: +(app.body.profile[0] / app.body.profile[15]).toFixed(3), refTaper: +(R(0) / R(1)).toFixed(3),
    widthError: +Math.abs(appWidest / refWidest - 1).toFixed(4),
    app: app.body.profile, ref: Array.from({ length: 16 }, (_, i) => +R(i / 15).toFixed(4)),
  };
  // Handle.
  const refSide = Math.sin((ref.camera.azimuthDeg * Math.PI) / 180) >= 0 ? 1 : -1;
  if (ref.handle) {
    row.handle = { side: cam.handleSide === refSide ? "ok" : cam.handleSide === 0 ? "none seen" : "wrong side" };
    if (app.handle) {
      const appLine = centripetal(app.handle.path.map(([out, h]) => [radiusAt(app.body.profile, h) + out, h]), 12);
      const { pts } = centreLine(ref);
      const refLine = pts.map(([, p]) => p);
      const near = (p, line) => Math.min(...line.map((q) => Math.hypot(p[0] - q[0], p[1] - q[1])));
      const chamfer = (appLine.reduce((s, p) => s + near(p, refLine), 0) / appLine.length + refLine.reduce((s, p) => s + near(p, appLine), 0) / refLine.length) / 2;
      const refMid = (name) => { let v = 0; for (let i = 0; i <= 12; i++) v += along(ref.handle.section, name)(0.2 + (0.6 * i) / 12) / 13; return v; };
      row.handle = {
        ...row.handle,
        pathError: +chamfer.toFixed(4),
        topJoint: { app: app.handle.path[0][1], ref: +ref.handle.path[0][1].toFixed(3) },
        bottomJoint: { app: app.handle.path.at(-1)[1], ref: +ref.handle.path.at(-1)[1].toFixed(3) },
        reach: { app: +Math.max(...appLine.map((p) => p[0])).toFixed(3), ref: +Math.max(...refLine.map((p) => p[0])).toFixed(3) },
        thickness: { app: app.handle.thickness, ref: +refMid("thickness").toFixed(4), ratio: +(app.handle.thickness / refMid("thickness")).toFixed(3) },
        width: { app: app.handle.width, ref: +refMid("width").toFixed(4), ratio: +(app.handle.width / refMid("width")).toFixed(3) },
        kind: { app: app.handle.kind, ref: ref.handle.kind },
      };
    } else row.handle.missing = true;
  }
  // Colours.
  row.colour = {};
  for (const k of ["outside", "inside", "rim", "handle"]) row.colour[k] = { app: app.surface[k], ref: ref.surface[k], deltaE: +deltaE(app.surface[k], ref.surface[k]).toFixed(1) };
  // Silhouettes.
  const appSil = appSilhouette(reading, W, H);
  row.iou = photo.mask ? +iou(appSil, photo.mask, photo.skip).toFixed(4) : null;
  row.iouVsReference = +iou(appSil, refSil, photo.skip).toFixed(4);
  if (args.includes("--overlays")) {
    // The photo with three outlines: the mask (green), our reference model (cyan), the app (magenta).
    const out = Uint8ClampedArray.from(photo.rgba), edge = (m, i) => m[i] && (!m[i - 1] || !m[i + 1] || !m[i - W] || !m[i + W]);
    for (let y = 1; y < H - 1; y++) for (let x = 1; x < W - 1; x++) {
      const i = y * W + x;
      if (photo.mask && edge(photo.mask, i)) out.set([40, 230, 120, 255], i * 4);
      if (edge(refSil, i)) out.set([40, 200, 255, 255], i * 4);
      if (edge(appSil, i)) out.set([255, 60, 220, 255], i * 4);
    }
    // The rim's front edge the reader found (rim-edge.js), yellow.
    const f = cam.front;
    if (f) for (let u = -0.8; u <= 0.8; u += 0.005) {
      const x = Math.round(cam.axis + u * f.rimR), y = Math.round(f.top + f.b * (1 + Math.sqrt(1 - u * u)));
      if (x >= 0 && x < W && y >= 0 && y < H) out.set([255, 230, 0, 255], (y * W + x) * 4);
    }
    mkdirSync(join(PART, "eval", "out", "references"), { recursive: true });
    writePng(join(PART, "eval", "out", "references", `${id}.png`), out, W, H);
  }
  rows.push(row);
  const pct = (v) => (v === null || v === undefined ? "  -  " : `${(100 * v).toFixed(1)}%`);
  console.log(`${id.padEnd(20)} tilt ${row.tilt.app.toFixed(1)}° vs ${row.tilt.ref.toFixed(1)}° (±${row.tilt.error.toFixed(1)})  profile ${pct(row.profile.error)} taper ${row.profile.appTaper} vs ${row.profile.refTaper}  ` +
    `handle ${row.handle?.side ?? "-"}${row.handle?.pathError !== undefined ? ` path ${row.handle.pathError.toFixed(3)} thick ×${row.handle.thickness.ratio} width ×${row.handle.width.ratio}` : ""}  ` +
    `ΔE out ${row.colour.outside.deltaE} in ${row.colour.inside.deltaE} handle ${row.colour.handle.deltaE}  IoU ${pct(row.iou)} (ref ${pct(row.refIou)}, vs ref ${pct(row.iouVsReference)})`);
}

const read = rows.filter((r) => r.status === "mug");
const mean = (f, rs = read) => { const v = rs.map(f).filter((x) => typeof x === "number"); return v.length ? +(v.reduce((a, b) => a + b, 0) / v.length).toFixed(4) : null; };
const summary = {
  mugs: rows.length, read: read.length,
  meanIou: mean((r) => r.iou, rows), meanRefIou: mean((r) => r.refIou, rows), meanIouVsReference: mean((r) => r.iouVsReference),
  meanTiltError: mean((r) => r.tilt.error), meanProfileError: mean((r) => r.profile.error), meanProfileBias: mean((r) => r.profile.bias),
  meanTaper: { app: mean((r) => r.profile.appTaper), ref: mean((r) => r.profile.refTaper) },
  handleSideRight: read.filter((r) => r.handle?.side === "ok").length,
  meanHandlePathError: mean((r) => r.handle?.pathError), meanHandleThicknessRatio: mean((r) => r.handle?.thickness?.ratio), meanHandleWidthRatio: mean((r) => r.handle?.width?.ratio),
  meanDeltaE: { outside: mean((r) => r.colour.outside.deltaE), inside: mean((r) => r.colour.inside.deltaE), rim: mean((r) => r.colour.rim.deltaE), handle: mean((r) => r.colour.handle.deltaE) },
};
console.log("\n" + JSON.stringify(summary));
if (args.includes("--record")) {
  const commit = execFileSync("git", ["rev-parse", "--short", "HEAD"]).toString().trim();
  writeFileSync(join(HANDMADE, "scoring", "baseline.json"), JSON.stringify({ about: "The app's reading (read-mug.js, shipped cut-out model) scored against the hand-made references: scoring/score-app.mjs --record.", run: new Date().toISOString(), commit, summary, mugs: rows }, null, 1) + "\n");
}

// The app's silhouette as eval/run-gold.mjs draws it (renderSilhouette there; that script
// runs on import, so its few lines are mirrored here): the fitted body as the reader's own
// union of ellipses, plus the handle stroked along its path.
function appSilhouette(reading, W, H) {
  const sil = new Uint8Array(W * H);
  const c = reading.camera, mug = reading.mug;
  const { width } = drawOutline({ tilt: Math.asin(c.sinTilt), persp: c.persp, near: c.near || 0, baseY: c.baseY, heightPx: c.heightPx, profile: mug.body.profile }, Array.from({ length: H }, (_, y) => y), []);
  for (let y = 0; y < H; y++) {
    if (width[y] <= 0) continue;
    for (let x = Math.max(0, Math.ceil(c.axis - width[y] - 0.5)); x <= Math.min(W - 1, Math.floor(c.axis + width[y] - 0.5)); x++) sil[y * W + x] = 1;
  }
  if (mug.handle) {
    const rimY = c.baseY - c.heightPx * c.cosTilt, w = (y) => width[Math.min(Math.max(Math.round(y), 0), H - 1)];
    const pts = mug.handle.path.map(([out, h]) => { const y = c.baseY - h * (c.baseY - rimY); return [c.axis + c.handleSide * (w(y) + out * c.heightPx), y]; });
    // As run-gold.mjs: the tube as the camera sees it (thickness across, plus some width from above).
    const along = mug.handle.thicknessAlong ?? mug.handle.path.map(() => mug.handle.thickness);
    const samples = uniformCatmull(pts, 24), last = samples.length - 1;
    samples.forEach(([x0, y0], i) => {
      const u = (i / last) * (along.length - 1), k = Math.min(Math.floor(u), along.length - 2), t = along[k] + (u - k) * (along[k + 1] - along[k]);
      const rx = (t * c.heightPx) / 2, ry = rx * c.cosTilt + ((mug.handle.width * c.heightPx) / 2) * Math.abs(c.sinTilt);
      for (let y = Math.floor(y0 - ry); y <= y0 + ry; y++) for (let x = Math.floor(x0 - rx); x <= x0 + rx; x++) {
        if (x >= 0 && y >= 0 && x < W && y < H && ((x - x0) / rx) ** 2 + ((y - y0) / ry) ** 2 <= 1) sil[y * W + x] = 1;
      }
    });
  }
  return sil;
}

function uniformCatmull(pts, per) {
  const out = [];
  for (let i = 0; i < pts.length - 1; i++) {
    const p0 = pts[Math.max(i - 1, 0)], p1 = pts[i], p2 = pts[i + 1], p3 = pts[Math.min(i + 2, pts.length - 1)];
    for (let j = 0; j < per; j++) {
      const t = j / per, t2 = t * t, t3 = t2 * t;
      out.push([0, 1].map((k) => 0.5 * (2 * p1[k] + (-p0[k] + p2[k]) * t + (2 * p0[k] - 5 * p1[k] + 4 * p2[k] - p3[k]) * t2 + (-p0[k] + 3 * p1[k] - 3 * p2[k] + p3[k]) * t3)));
    }
  }
  out.push(pts[pts.length - 1]);
  return out;
}

function lab(hex) {
  const lin = (c) => (c <= 0.04045 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4);
  const [r, g, b] = [1, 3, 5].map((i) => lin(parseInt(hex.slice(i, i + 2), 16) / 255));
  const f = (t) => (t > 0.008856 ? Math.cbrt(t) : 7.787 * t + 16 / 116);
  const x = f((0.4124 * r + 0.3576 * g + 0.1805 * b) / 0.9505), y = f(0.2126 * r + 0.7152 * g + 0.0722 * b), z = f((0.0193 * r + 0.1192 * g + 0.9505 * b) / 1.089);
  return [116 * y - 16, 500 * (x - y), 200 * (y - z)];
}
function deltaE(a, b) { const p = lab(a), q = lab(b); return Math.hypot(p[0] - q[0], p[1] - q[1], p[2] - q[2]); }
