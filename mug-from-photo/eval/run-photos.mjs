// Read every example photo on the page (app/examples) as the page does: the cut-out model, the
// learned tilt, the fit. Each is compared with examples-baseline.json (the shipped models'
// reading), and anything that moved past what a reader would notice is flagged: a verdict or
// handle side that changed, the taper or the height/width that moved by more than a sixth, the
// tilt by more than 8°. A new model or reading change is not shipped with a flag it cannot
// explain (Koppsax-12 shipped a cone for the striped Moomin; the gold sets did not show it).
//
//   node mug-from-photo/eval/run-photos.mjs [--cutout-model <dir>] [--reading-model <dir>] [--overlays <dir>] [--record]
// --record writes the baseline. Decoding uses ImageMagick, as the other harnesses do.

import { readFileSync, mkdirSync, writeFileSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";
import { createCutoutNet, cutOutParts, modelWeightsOf } from "../app/src/reading/cutout-net.js";
import { createReadingNet, readingInput, readingResult, readingWeights } from "../app/src/reading/reading-net.js";
import { fitToWorkSize } from "../app/src/reading/photo-reader.js";
import { readMug } from "../app/src/reading/read-mug.js";
import { drawOutline } from "../app/src/reading/body-fit.js";
import { imageSize, writePng } from "./handmade/viewing/images.js";
import { pageRgba } from "./browser-decode.mjs";

const HERE = dirname(fileURLToPath(import.meta.url)), APP = join(HERE, "..", "app");
const args = process.argv.slice(2), option = (k) => (args.includes(k) ? args[args.indexOf(k) + 1] : null);
const BASELINE = join(HERE, "examples-baseline.json");
const LIMITS = { taper: 1 / 6, aspect: 1 / 6, tilt: 8 };

const cdir = option("--cutout-model") ?? join(APP, "models", "cutout"), cbin = readFileSync(join(cdir, "model.bin"));
const cgraph = JSON.parse(readFileSync(join(cdir, "model.json"), "utf8"));
const net = createCutoutNet(cgraph, modelWeightsOf(cgraph, cbin));
const rdir = option("--reading-model") ?? join(APP, "models", "reading"), rgraph = JSON.parse(readFileSync(join(rdir, "model.json"), "utf8")), rbin = readFileSync(join(rdir, "model.bin"));
const rnet = createReadingNet(rgraph, readingWeights(rgraph, rbin.buffer.slice(rbin.byteOffset, rbin.byteOffset + rbin.length)));
const overlays = option("--overlays");
if (overlays) mkdirSync(overlays, { recursive: true });

const manifest = JSON.parse(readFileSync(join(APP, "examples", "manifest.json"), "utf8"));
const baseline = (() => { try { return JSON.parse(readFileSync(BASELINE, "utf8")); } catch { return { examples: {} }; } })();
const deg = (r) => (r * 180) / Math.PI;
const rows = {};
let flags = 0;
for (const p of manifest) {
  const file = join(APP, "examples", p.file);
  const [W, H] = fitToWorkSize(...imageSize(file)), image = { width: W, height: H, data: pageRgba(file, W, H) };
  // (with the handle's and the opening's masks, as the page's worker passes them: without the
  // opening the fit reads the green tumbler 15° steeper than the page does)
  const { mask, handle, opening } = cutOutParts(net, image), hint = readingResult(rgraph, rnet.run(readingInput(rgraph.input, image, mask)), image);
  const r = readMug(image, net, { mask, handle, opening, hint });
  const prof = r.mug?.body.profile;
  const row = r.status === "mug"
    ? { status: "mug", tilt: +deg(Math.asin(r.camera.sinTilt)).toFixed(1), taper: +(prof[0] / prof[prof.length - 1]).toFixed(3), aspect: +(2 * Math.max(...prof)).toFixed(3), side: r.camera.handleSide > 0 ? "right" : r.camera.handleSide < 0 ? "left" : "none", fitRms: +(100 * r.fitRms).toFixed(2) }
    : { status: r.status, message: r.message };
  rows[p.id] = row;
  const was = baseline.examples[p.id], notes = [];
  if (was) {
    if (was.status !== row.status) notes.push(`${was.status} -> ${row.status}`);
    else if (row.status === "mug") {
      if (was.side !== row.side) notes.push(`handle ${was.side} -> ${row.side}`);
      if (Math.abs(row.taper / was.taper - 1) > LIMITS.taper) notes.push(`taper ${was.taper} -> ${row.taper}`);
      if (Math.abs(row.aspect / was.aspect - 1) > LIMITS.aspect) notes.push(`width/height ${was.aspect} -> ${row.aspect}`);
      if (Math.abs(row.tilt - was.tilt) > LIMITS.tilt) notes.push(`tilt ${was.tilt}° -> ${row.tilt}°`);
    }
  }
  flags += notes.length ? 1 : 0;
  const text = row.status === "mug" ? `tilt ${String(row.tilt).padStart(5)}°  taper ${row.taper.toFixed(2)}  w/h ${row.aspect.toFixed(2)}  ${row.side.padEnd(5)}  fit ${row.fitRms.toFixed(2)} %` : row.message;
  console.log(`${p.id.padEnd(24)} ${row.status.padEnd(6)} ${text}${notes.length ? "   FLAG: " + notes.join(", ") : ""}`);
  if (overlays && r.status === "mug") {
    const out = Uint8ClampedArray.from(image.data), c = r.camera;
    const { width } = drawOutline({ tilt: Math.asin(c.sinTilt), persp: c.persp, near: c.near || 0, baseY: c.baseY, heightPx: c.heightPx, profile: prof }, Array.from({ length: H }, (_, y) => y), []);
    for (let y = 0; y < H; y++) if (width[y] > 0) for (const x of [Math.round(c.axis - width[y]), Math.round(c.axis + width[y])]) for (const k of [-1, 0, 1]) if (x + k >= 0 && x + k < W) out.set([255, 0, 220, 255], (y * W + x + k) * 4);
    writePng(join(overlays, `${p.id}.png`), out, W, H);
  }
}
console.log(`${manifest.length} examples, cut-out ${cgraph.run}: ${flags ? `${flags} flagged against the baseline (${baseline.cutout ?? "none"})` : "none flagged"}`);
if (args.includes("--record")) writeFileSync(BASELINE, JSON.stringify({ about: "The shipped reading of the page's example photos (eval/run-photos.mjs --record).", made: new Date().toISOString(), cutout: cgraph.run, reading: rgraph.run, examples: rows }, null, 1) + "\n");
