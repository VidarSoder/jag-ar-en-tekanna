// The results harness: read every gold mug, render the mug we built through the camera we
// fitted, line it up over the photo and score it against the gold silhouette.
//
//   node mug-from-photo/eval/run-gold.mjs [--overlays] [--app | --gold-cutout | --cutout-dir <dir> | --reading <file>] [--hint <file> [--window <deg>]] [--set ycb] [--note "what changed"] [--record] [ids...]
//
// --app reads exactly as the page does (read-mug.js: the shipped model in app/models/cutout,
// run in JavaScript, then the reader). This is the score that matters.
//
// --gold-cutout reads from the gold mask instead of cutting the mug out: it measures the
// shape fit alone, separate from how well the mug is cut out (recorded as its own series).
// --cutout-dir reads from cut-outs made elsewhere (e.g. a trained model, one <id>.png per
// mug): the end-to-end score of that cut-out with our fit (its own series too).
// --reading takes the shape and camera from a learned reading model instead of the fit
// (training/predict-reading.py writes the file): its own series, per model and cut-out.
// --app --learned runs the learned tilt exactly as the page does (its own series).
// --reading-model <dir> (with --app --learned) does the same for the reading model
// (training/export-reading.py <run> --out <dir>).
// --cutout-model <dir> (with --app) uses an exported cut-out model from <dir> instead of the
// shipped one (training/export-js.py <run> --out <dir>): a trial, in its own series.
// --hint gives the fit the learned tilt instead (the same file): photos seen from above are
// turned away, and the fit only polishes within ±--window degrees (default 8) of the tilt.
// --set extra scores 23 more cups (glass, footed, saucers, a hand, part way from above), apart
// from the main set so its history stays comparable.
// --set refuse scores the refusal set: photos that are not a cup seen from the side, which the
// reader should turn away ("refused correctly").
// --no-handle-output / --no-opening-output (with --app --learned) hide the cut-out model's handle
// or opening output from the reader, to see what each adds (their own series).
// --occlude paints a yellow band, like a tape measure, in front of each mug (across one side,
// part way down) and scores against the whole gold silhouette: does the shape hold when
// something is in front? With --gold-cutout the cut-out is the gold mask minus the band.
// Its own series (":occluded").
//
// Scores per mug:
//   iou       overlap / union of our silhouette and the gold one (ignore regions skipped)
//   boundary  mean distance between the two outlines, as % of the gold mug's height
//   handle    our handle side matches the gold one
// The summary is compared with the best run so far (history.jsonl): a change is adopted
// only if it is strictly better on mean IoU and no worse on mugs read and handle sides.
// --record appends this run to history.jsonl. Overlays go to eval/out/<run>/ (not in git).
// Decoding uses ImageMagick (`magick`), a development-only dependency; with --browser-decode
// the photos are shrunk exactly as the page shrinks them instead (browser-decode.mjs).

import { browserRgba, pageRgba } from "./browser-decode.mjs";
import { execFileSync } from "node:child_process";
import { appendFileSync, existsSync, mkdirSync, readFileSync, writeFileSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";
import { readPhoto, readWithCutout, fitToWorkSize } from "../app/src/reading/photo-reader.js";
import { readMug } from "../app/src/reading/read-mug.js";
import { createCutoutNet, cutOutParts, modelWeightsOf } from "../app/src/reading/cutout-net.js";
import { drawOutline } from "../app/src/reading/body-fit.js";
import { createReadingNet, readingInput, readingResult, readingWeights } from "../app/src/reading/reading-net.js";

const HERE = dirname(fileURLToPath(import.meta.url));
// --set ycb: the YCB photos with exact 3D truth (gold3d/ycb); --set wide: gold.json's wide set
// (other shapes, materials, handles and views, scored apart); otherwise the main gold set.
const SET = process.argv.includes("--set") ? process.argv[process.argv.indexOf("--set") + 1] : "main";
const GOLD = ["main", "wide", "refuse", "extra"].includes(SET) ? join(HERE, "gold") : join(HERE, "gold3d", SET);
const args = process.argv.slice(2);
const flag = (name) => args.includes(name);
const option = (name) => (args.includes(name) ? args[args.indexOf(name) + 1] : null);
const only = args.filter((a, i) => !a.startsWith("--") && !["--note", "--cutout-dir", "--cutout-model", "--reading-model", "--set", "--reading", "--hint", "--window"].includes(args[i - 1]));
const cutoutDir = option("--cutout-dir");
const learned = option("--reading") ? JSON.parse(readFileSync(option("--reading"), "utf8")) : null;
const hints = option("--hint") ? JSON.parse(readFileSync(option("--hint"), "utf8")) : null;
const hintFor = (id) => (hints ? { tilt: hints.mugs[id].tilt, window: Number(option("--window") ?? 8) } : null);
const SERIES = (hints ? `hint:${hints.run}±${option("--window") ?? 8}:` : "") + (learned ? `reading:${learned.run}:${learned.cutout === "gold" ? "gold" : learned.cutout.split("/").pop()}` : (flag("--gold-cutout") ? "fit-on-gold-cutout" : cutoutDir ? `cutout:${cutoutDir.split("/").pop()}` : flag("--app") ? (flag("--learned") ? "app+learned" + (option("--reading-model") ? `:${JSON.parse(readFileSync(join(option("--reading-model"), "model.json"), "utf8")).run}` : "") : "app") + (option("--cutout-model") ? `:${JSON.parse(readFileSync(join(option("--cutout-model"), "model.json"), "utf8")).run}` : "") : "full")) + (flag("--no-handle-output") ? ":no-handle-output" : "") + (flag("--no-opening-output") ? ":no-opening-output" : "") + (flag("--occlude") ? ":occluded" : "") + (flag("--browser-decode") ? ":browser" : "") + (SET === "main" ? "" : `@${SET}`);
// --learned (with --app): the learned reading's tilt as the fit's start, exactly as the page
// does it, with the exported model (app/models/reading) run in JavaScript.
const learnedNet = flag("--learned") ? (() => {
  const model = option("--reading-model") ?? join(HERE, "..", "app", "models", "reading");
  const graph = JSON.parse(readFileSync(join(model, "model.json"), "utf8")), bin = readFileSync(join(model, "model.bin"));
  return { graph, net: createReadingNet(graph, readingWeights(graph, bin.buffer.slice(bin.byteOffset, bin.byteOffset + bin.length))) };
})() : null;
const appNet = flag("--app") ? (() => {
  const model = option("--cutout-model") ?? join(HERE, "..", "app", "models", "cutout");
  const bin = readFileSync(join(model, "model.bin"));
  return (() => { const g = JSON.parse(readFileSync(join(model, "model.json"), "utf8")); return createCutoutNet(g, modelWeightsOf(g, bin)); })();
})() : null;
const goldSets = JSON.parse(readFileSync(join(GOLD, "gold.json"), "utf8"));
// The wide set's handles can point toward or away from the camera, or be two or none: only a
// handle to the left or right is checked against the side read.
// The refusal set: photos the reader should turn away (no mask; only "refused correctly" counts).
const mugs = SET === "wide" ? goldSets.wide.map((g) => ({ ...g, handle: ["left", "right"].includes(g.handle) ? g.handle : null })) : SET === "refuse" ? goldSets.refuse : SET === "extra" ? goldSets.extra : goldSets.mugs;

function decode(path, w, h, gray = false) {
  const out = execFileSync("magick", [path, "-auto-orient", "-resize", `${w}x${h}!`, "-depth", "8", gray ? "gray:-" : "rgba:-"], { maxBuffer: 1 << 26 });
  return new Uint8ClampedArray(out.buffer, out.byteOffset, out.length);
}

// Our mug's silhouette in the photo: the fitted body (drawOutline is the reader's own
// projection) plus the handle stroked along its path.
export function renderSilhouette(reading, W, H) {
  const sil = new Uint8Array(W * H);
  const c = reading.camera, mug = reading.mug;
  const rows = Array.from({ length: H }, (_, y) => y);
  const { width } = drawOutline({ tilt: Math.asin(c.sinTilt), persp: c.persp, near: c.near || 0, baseY: c.baseY, heightPx: c.heightPx, profile: mug.body.profile }, rows, []);
  for (let y = 0; y < H; y++) {
    if (width[y] <= 0) continue;
    for (let x = Math.max(0, Math.ceil(c.axis - width[y] - 0.5)); x <= Math.min(W - 1, Math.floor(c.axis + width[y] - 0.5)); x++) sil[y * W + x] = 1;
  }
  if (mug.handle) {
    const rimY = c.baseY - c.heightPx * c.cosTilt, w = (y) => width[Math.min(Math.max(Math.round(y), 0), H - 1)];
    const pts = mug.handle.path.map(([out, h]) => { const y = c.baseY - h * (c.baseY - rimY); return [c.axis + c.handleSide * (w(y) + out * c.heightPx), y]; });
    // The tube as the camera sees it: as thick as the handle across it, and from above also some
    // of its width (a level stretch shows thickness·cos tilt + width·sin tilt from top to bottom);
    // the thickness along the handle where the reading measured it.
    const along = mug.handle.thicknessAlong ?? mug.handle.path.map(() => mug.handle.thickness);
    const samples = catmull(pts, 24), last = samples.length - 1;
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

// A learned reading as the reader's result: the camera from the base and rim centres and
// the tilt (a distant camera, no roll), the mug from the profile and handle. Seen from
// above (tilt over 50°) is turned away, as the reader does.
function learnedReading(p, W, H) {
  const tilt = Math.min(Math.max(p.tilt, 0), Math.PI / 2 - 0.01);
  if (tilt > (50 * Math.PI) / 180) return { status: "refuse", message: "seen from above", readMs: p.ms };
  const [bx, baseY] = [p.base[0] * W, p.base[1] * H], [rx, rimY] = [p.rim[0] * W, p.rim[1] * H];
  const side = p.side ?? (p.handle < 0.5 ? "none" : p.dir[0] < -0.3 ? "left" : p.dir[0] > 0.3 ? "right" : "front");
  const handleSide = side === "left" ? -1 : side === "right" ? 1 : 0;
  const handle = p.handle >= 0.5 ? { path: p.path, thickness: p.thickness, width: p.width } : null;
  return {
    status: "mug", readMs: p.ms, method: "learned",
    mug: { body: { profile: p.profile.map((r) => Math.max(r, 0)), wall: p.wall }, handle },
    camera: { axis: (bx + rx) / 2, rimY, baseY, heightPx: (baseY - rimY) / Math.cos(tilt), sinTilt: Math.sin(tilt), cosTilt: Math.cos(tilt), persp: 0, handleSide, width: W, height: H },
  };
}

function catmull(pts, per) {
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

// Distance (in pixels) from every pixel to the nearest boundary pixel of a mask (two-pass chamfer).
function boundaryDistance(mask, W, H) {
  const INF = 1e9, d = new Float32Array(W * H).fill(INF);
  for (let y = 0; y < H; y++) for (let x = 0; x < W; x++) {
    const i = y * W + x;
    if (mask[i] && (x === 0 || y === 0 || x === W - 1 || y === H - 1 || !mask[i - 1] || !mask[i + 1] || !mask[i - W] || !mask[i + W])) d[i] = 0;
  }
  const a = 1, b = Math.SQRT2;
  for (let y = 0; y < H; y++) for (let x = 0; x < W; x++) {
    const i = y * W + x;
    if (x > 0) d[i] = Math.min(d[i], d[i - 1] + a);
    if (y > 0) { d[i] = Math.min(d[i], d[i - W] + a); if (x > 0) d[i] = Math.min(d[i], d[i - W - 1] + b); if (x < W - 1) d[i] = Math.min(d[i], d[i - W + 1] + b); }
  }
  for (let y = H - 1; y >= 0; y--) for (let x = W - 1; x >= 0; x--) {
    const i = y * W + x;
    if (x < W - 1) d[i] = Math.min(d[i], d[i + 1] + a);
    if (y < H - 1) { d[i] = Math.min(d[i], d[i + W] + a); if (x < W - 1) d[i] = Math.min(d[i], d[i + W + 1] + b); if (x > 0) d[i] = Math.min(d[i], d[i + W - 1] + b); }
  }
  return d;
}

function score(ours, gold, skip, W, H) {
  let inter = 0, union = 0, top = H, bottom = 0;
  for (let i = 0; i < W * H; i++) {
    if (gold[i]) { const y = Math.floor(i / W); top = Math.min(top, y); bottom = Math.max(bottom, y); }
    if (skip[i]) continue;
    if (ours[i] && gold[i]) inter++;
    if (ours[i] || gold[i]) union++;
  }
  const dGold = boundaryDistance(gold, W, H), dOurs = boundaryDistance(ours, W, H);
  let sum = 0, n = 0;
  for (let i = 0; i < W * H; i++) {
    if (skip[i]) continue;
    if (dOurs[i] === 0) { sum += dGold[i]; n++; }
    if (dGold[i] === 0) { sum += dOurs[i]; n++; }
  }
  return { iou: union ? inter / union : 0, boundary: n ? sum / n / Math.max(bottom - top, 1) : 1 };
}

// A band 8 % of the mug's height, 55 % of the way down, from beyond its left side to 65 % across
// it, painted tape yellow over the photo. Returns the band's pixels.
function occlude(rgba, gold, W, H) {
  let x0 = W, x1 = 0, y0 = H, y1 = 0;
  for (let y = 0; y < H; y++) for (let x = 0; x < W; x++) if (gold[y * W + x]) { x0 = Math.min(x0, x); x1 = Math.max(x1, x); y0 = Math.min(y0, y); y1 = Math.max(y1, y); }
  const w = x1 - x0, h = y1 - y0, band = new Uint8Array(W * H);
  const top = Math.round(y0 + 0.55 * h), bottom = Math.round(top + 0.08 * h);
  for (let y = Math.max(0, top); y < Math.min(H, bottom); y++) {
    for (let x = Math.max(0, Math.round(x0 - 0.3 * w)); x < Math.min(W, Math.round(x0 + 0.65 * w)); x++) {
      const i = y * W + x, shade = (x % 9 === 0 ? 0.55 : 1);  // tick marks
      band[i] = 1; rgba[4 * i] = 236 * shade; rgba[4 * i + 1] = 200 * shade; rgba[4 * i + 2] = 40 * shade;
    }
  }
  return band;
}

function overlay(path, rgba, ours, gold, W, H) {
  const out = Buffer.from(rgba);
  const edge = (m, i) => m[i] && (!m[i - 1] || !m[i + 1] || !m[i - W] || !m[i + W]);
  for (let y = 1; y < H - 1; y++) for (let x = 1; x < W - 1; x++) {
    const i = y * W + x;
    if (edge(gold, i)) out.set([40, 230, 120, 255], i * 4);
    if (edge(ours, i)) out.set([255, 60, 220, 255], i * 4);
  }
  writeFileSync(path + ".rgba", out);
  execFileSync("magick", ["-size", `${W}x${H}`, "-depth", "8", `rgba:${path}.rgba`, path + ".png"]);
  execFileSync("rm", [path + ".rgba"]);
}

const run = new Date().toISOString().replace(/[:.]/g, "-");
const outDir = join(HERE, "out", run);
if (flag("--overlays")) mkdirSync(outDir, { recursive: true });
const rows = [];
for (const g of mugs) {
  if (only.length && !only.includes(g.id)) continue;
  const photo = join(GOLD, g.photo);
  const browser = flag("--browser-decode") ? browserRgba(photo, mugs.map((m) => join(GOLD, m.photo))) : null;
  const [W, H] = browser ? [browser.width, browser.height] : fitToWorkSize(...execFileSync("magick", ["identify", "-auto-orient", "-format", "%w %h", photo]).toString().split(" ").map(Number));
  const rgba = browser ? browser.data : pageRgba(photo, W, H);
  const gold = g.expect === "refuse" && !g.mask ? new Uint8Array(W * H) : Uint8Array.from(decode(join(GOLD, g.mask ?? join("masks", `${g.id}.png`)), W, H, true), (v) => (v > 127 ? 1 : 0));
  const skip = new Uint8Array(W * H);
  for (const [x0, y0, x1, y1] of g.ignore ?? []) for (let y = Math.floor(y0 * H); y < y1 * H; y++) for (let x = Math.floor(x0 * W); x < x1 * W; x++) skip[y * W + x] = 1;
  const band = flag("--occlude") ? occlude(rgba, gold, W, H) : null;
  const visible = band ? Uint8Array.from(gold, (v, i) => v & (1 - band[i])) : gold;
  const image = { width: W, height: H, data: rgba };
  const reading = learned ? learnedReading(learned.mugs[g.id], W, H)
    : flag("--gold-cutout") ? readWithCutout(image, visible, { hint: hintFor(g.id) })
    : cutoutDir ? readWithCutout(image, Uint8Array.from(decode(join(cutoutDir, `${g.id}.png`), W, H, true), (v) => (v > 127 ? 1 : 0)), { hint: hintFor(g.id) })
    : appNet && learnedNet ? (() => {
      const { mask, handle, opening } = cutOutParts(appNet, image);
      const hint = readingResult(learnedNet.graph, learnedNet.net.run(readingInput(learnedNet.graph.input, image, mask)), image);
      return readMug(image, appNet, { mask, handle: flag("--no-handle-output") ? null : handle, opening: flag("--no-opening-output") ? null : opening, hint });
    })()
    : appNet ? readMug(image, appNet)
    : readPhoto(image);
  const expect = g.expect ?? "read";
  let result = { id: g.id, background: g.background, expect, status: reading.status, ms: Math.round(reading.readMs), iou: 0, boundary: 1, handle: false,
    correct: expect === "refuse" ? reading.status !== "mug" : expect === "read" ? reading.status === "mug" : null };
  if (reading.status === "mug") {
    const ours = renderSilhouette(reading, W, H);
    const s = score(ours, gold, skip, W, H);
    const side = reading.camera.handleSide > 0 ? "right" : reading.camera.handleSide < 0 ? "left" : "none";
    result = { ...result, ...s, handle: g.handle === null ? null : side === g.handle, side };
    if (g.truth) {
      // Exact 3D truth: the camera's tilt, the profile and the width-to-height ratio.
      const p = reading.mug.body.profile, t = g.truth.profile, rim = Math.max(...t);
      result.tiltErr = Math.abs((Math.asin(reading.camera.sinTilt) * 180) / Math.PI - g.truth.tilt_deg);
      result.profileErr = p.reduce((a, v, i) => a + Math.abs(v - t[i]), 0) / p.length / rim;
      result.ratioErr = Math.abs(Math.max(...p) / Math.max(...t) - 1);
    }
    if (flag("--overlays")) overlay(join(outDir, g.id), rgba, ours, gold, W, H);
  } else if (flag("--overlays")) {
    overlay(join(outDir, g.id), rgba, new Uint8Array(W * H), gold, W, H);
  }
  rows.push(result);
  const pct = (v) => `${(100 * v).toFixed(1)}%`.padStart(6);
  const truthText = result.tiltErr !== undefined ? `  tilt ±${result.tiltErr.toFixed(1)}°  profile ${pct(result.profileErr)}  width/height ${pct(result.ratioErr)}` : "";
  const expectText = expect === "read" ? "" : `  [${expect}: ${result.correct === null ? "edge case" : result.correct ? "right" : "WRONG"}]`;
  console.log(`${g.id.padEnd(20)} ${result.status.padEnd(6)} iou ${pct(result.iou)}  boundary ${pct(result.boundary)}  handle ${result.handle === null ? "-  " : result.handle ? "ok " : "NO "} ${String(result.ms).padStart(5)} ms${appNet ? `  ${(reading.method ?? "-").padEnd(6)}` : ""}${truthText}${expectText}  ${reading.status === "mug" ? "" : reading.message}`);
}

const mean = (k, rs = rows) => rs.reduce((s, r) => s + r[k], 0) / Math.max(rs.length, 1);
// Scored on the mugs that should be read; refusals are checked separately.
const toRead = rows.filter((r) => r.expect === "read");
const withTruth = toRead.filter((r) => r.tiltErr !== undefined);
const summary = {
  run, series: SERIES, note: option("--note") ?? "", commit: execFileSync("git", ["rev-parse", "--short", "HEAD"]).toString().trim(),
  mugs: toRead.length, read: toRead.filter((r) => r.status === "mug").length, meanIou: +mean("iou", toRead).toFixed(4),
  refusalsRight: rows.filter((r) => r.expect === "refuse" && r.correct).length, refusals: rows.filter((r) => r.expect === "refuse").length,
  meanIouPlain: +mean("iou", rows.filter((r) => r.background === "plain")).toFixed(4), meanIouReal: +mean("iou", rows.filter((r) => r.background === "real")).toFixed(4),
  meanBoundary: +mean("boundary", toRead).toFixed(4), handleRight: rows.filter((r) => r.handle).length, meanMs: Math.round(mean("ms")),
  ...(withTruth.length ? { meanTiltErr: +mean("tiltErr", withTruth).toFixed(2), meanProfileErr: +mean("profileErr", withTruth).toFixed(4), meanRatioErr: +mean("ratioErr", withTruth).toFixed(4) } : {}),
};
if (summary.meanTiltErr !== undefined) console.log(`\n3D truth (${withTruth.length} read): tilt ±${summary.meanTiltErr}°  profile ${(100 * summary.meanProfileErr).toFixed(1)}%  width/height ${(100 * summary.meanRatioErr).toFixed(1)}%`);
if (summary.refusals) console.log(`refused correctly: ${summary.refusalsRight}/${summary.refusals}`);
console.log(`\nread ${summary.read}/${summary.mugs}  mean IoU ${(100 * summary.meanIou).toFixed(1)}% (plain ${(100 * summary.meanIouPlain).toFixed(1)}%, real ${(100 * summary.meanIouReal).toFixed(1)}%)  boundary ${(100 * summary.meanBoundary).toFixed(1)}%  handle side ${summary.handleRight}/${summary.mugs}  ${summary.meanMs} ms`);

const history = join(HERE, "history.jsonl");
if (!only.length && existsSync(history)) {
  const past = readFileSync(history, "utf8").trim().split("\n").filter(Boolean).map((l) => JSON.parse(l));
  const comparable = (p) => (p.series ?? "full").replace(/^(cutout:[^@]*|app)/, "full") === SERIES.replace(/^(cutout:[^@]*|app)/, "full");
  const best = past.filter(comparable).reduce((a, b) => (!a || b.meanIou > a.meanIou ? b : a), null);
  if (best) {
    const better = summary.meanIou > best.meanIou && summary.read >= best.read && summary.handleRight >= best.handleRight;
    console.log(`best so far: ${(100 * best.meanIou).toFixed(1)}% (${best.run}, "${best.note}") -> ${better ? "ADOPT: strictly better" : "do not adopt"}`);
  }
}
if (flag("--record") && !only.length) appendFileSync(history, JSON.stringify(summary) + "\n");
if (flag("--overlays")) console.log(`overlays: ${outDir}`);
