// The results harness: read every gold mug, render the mug we built through the camera we
// fitted, line it up over the photo and score it against the gold silhouette.
//
//   node mug-from-photo/eval/run-gold.mjs [--overlays] [--gold-cutout] [--note "what changed"] [--record] [ids...]
//
// --gold-cutout reads from the gold mask instead of cutting the mug out: it measures the
// shape fit alone, separate from how well the mug is cut out (recorded as its own series).
//
// Scores per mug:
//   iou       overlap / union of our silhouette and the gold one (ignore regions skipped)
//   boundary  mean distance between the two outlines, as % of the gold mug's height
//   handle    our handle side matches the gold one
// The summary is compared with the best run so far (history.jsonl): a change is adopted
// only if it is strictly better on mean IoU and no worse on mugs read and handle sides.
// --record appends this run to history.jsonl. Overlays go to eval/out/<run>/ (not in git).
// Decoding uses ImageMagick (`magick`), a development-only dependency.

import { execFileSync } from "node:child_process";
import { appendFileSync, existsSync, mkdirSync, readFileSync, writeFileSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";
import { readPhoto, readWithCutout, fitToWorkSize } from "../app/src/reading/photo-reader.js";
import { drawOutline } from "../app/src/reading/body-fit.js";

const HERE = dirname(fileURLToPath(import.meta.url));
const GOLD = join(HERE, "gold");
const args = process.argv.slice(2);
const flag = (name) => args.includes(name);
const option = (name) => (args.includes(name) ? args[args.indexOf(name) + 1] : null);
const only = args.filter((a, i) => !a.startsWith("--") && !["--note"].includes(args[i - 1]));
const { mugs } = JSON.parse(readFileSync(join(GOLD, "gold.json"), "utf8"));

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
  const { width } = drawOutline({ tilt: Math.asin(c.sinTilt), persp: c.persp, baseY: c.baseY, heightPx: c.heightPx, profile: mug.body.profile }, rows, []);
  for (let y = 0; y < H; y++) {
    if (width[y] <= 0) continue;
    for (let x = Math.max(0, Math.ceil(c.axis - width[y] - 0.5)); x <= Math.min(W - 1, Math.floor(c.axis + width[y] - 0.5)); x++) sil[y * W + x] = 1;
  }
  if (mug.handle) {
    const rimY = c.baseY - c.heightPx * c.cosTilt, w = (y) => width[Math.min(Math.max(Math.round(y), 0), H - 1)];
    const pts = mug.handle.path.map(([out, h]) => { const y = c.baseY - h * (c.baseY - rimY); return [c.axis + c.handleSide * (w(y) + out * c.heightPx), y]; });
    const r = (mug.handle.thickness * c.heightPx) / 2;
    for (const [x0, y0] of catmull(pts, 24)) {
      for (let y = Math.floor(y0 - r); y <= y0 + r; y++) for (let x = Math.floor(x0 - r); x <= x0 + r; x++) {
        if (x >= 0 && y >= 0 && x < W && y < H && (x - x0) ** 2 + (y - y0) ** 2 <= r * r) sil[y * W + x] = 1;
      }
    }
  }
  return sil;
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
  const [w0, h0] = execFileSync("magick", ["identify", "-auto-orient", "-format", "%w %h", photo]).toString().split(" ").map(Number);
  const [W, H] = fitToWorkSize(w0, h0);
  const rgba = decode(photo, W, H);
  const gold = Uint8Array.from(decode(join(GOLD, "masks", `${g.id}.png`), W, H, true), (v) => (v > 127 ? 1 : 0));
  const skip = new Uint8Array(W * H);
  for (const [x0, y0, x1, y1] of g.ignore ?? []) for (let y = Math.floor(y0 * H); y < y1 * H; y++) for (let x = Math.floor(x0 * W); x < x1 * W; x++) skip[y * W + x] = 1;
  const reading = flag("--gold-cutout") ? readWithCutout({ width: W, height: H, data: rgba }, gold) : readPhoto({ width: W, height: H, data: rgba });
  let result = { id: g.id, background: g.background, status: reading.status, ms: Math.round(reading.readMs), iou: 0, boundary: 1, handle: false };
  if (reading.status === "mug") {
    const ours = renderSilhouette(reading, W, H);
    const s = score(ours, gold, skip, W, H);
    const side = reading.camera.handleSide > 0 ? "right" : reading.camera.handleSide < 0 ? "left" : "none";
    result = { ...result, ...s, handle: side === g.handle, side };
    if (flag("--overlays")) overlay(join(outDir, g.id), rgba, ours, gold, W, H);
  } else if (flag("--overlays")) {
    overlay(join(outDir, g.id), rgba, new Uint8Array(W * H), gold, W, H);
  }
  rows.push(result);
  const pct = (v) => `${(100 * v).toFixed(1)}%`.padStart(6);
  console.log(`${g.id.padEnd(20)} ${result.status.padEnd(6)} iou ${pct(result.iou)}  boundary ${pct(result.boundary)}  handle ${result.handle ? "ok " : "NO "} ${String(result.ms).padStart(5)} ms  ${reading.status === "mug" ? "" : reading.message}`);
}

const mean = (k, rs = rows) => rs.reduce((s, r) => s + r[k], 0) / Math.max(rs.length, 1);
const summary = {
  run, series: flag("--gold-cutout") ? "fit-on-gold-cutout" : "full", note: option("--note") ?? "", commit: execFileSync("git", ["rev-parse", "--short", "HEAD"]).toString().trim(),
  mugs: rows.length, read: rows.filter((r) => r.status === "mug").length, meanIou: +mean("iou").toFixed(4),
  meanIouPlain: +mean("iou", rows.filter((r) => r.background === "plain")).toFixed(4), meanIouReal: +mean("iou", rows.filter((r) => r.background === "real")).toFixed(4),
  meanBoundary: +mean("boundary").toFixed(4), handleRight: rows.filter((r) => r.handle).length, meanMs: Math.round(mean("ms")),
};
console.log(`\nread ${summary.read}/${summary.mugs}  mean IoU ${(100 * summary.meanIou).toFixed(1)}% (plain ${(100 * summary.meanIouPlain).toFixed(1)}%, real ${(100 * summary.meanIouReal).toFixed(1)}%)  boundary ${(100 * summary.meanBoundary).toFixed(1)}%  handle side ${summary.handleRight}/${summary.mugs}  ${summary.meanMs} ms`);

const history = join(HERE, "history.jsonl");
if (!only.length && existsSync(history)) {
  const past = readFileSync(history, "utf8").trim().split("\n").filter(Boolean).map((l) => JSON.parse(l));
  const series = flag("--gold-cutout") ? "fit-on-gold-cutout" : "full";
  const best = past.filter((p) => (p.series ?? "full") === series).reduce((a, b) => (!a || b.meanIou > a.meanIou ? b : a), null);
  if (best) {
    const better = summary.meanIou > best.meanIou && summary.read >= best.read && summary.handleRight >= best.handleRight;
    console.log(`best so far: ${(100 * best.meanIou).toFixed(1)}% (${best.run}, "${best.note}") -> ${better ? "ADOPT: strictly better" : "do not adopt"}`);
  }
}
if (flag("--record") && !only.length) appendFileSync(history, JSON.stringify(summary) + "\n");
if (flag("--overlays")) console.log(`overlays: ${outDir}`);
