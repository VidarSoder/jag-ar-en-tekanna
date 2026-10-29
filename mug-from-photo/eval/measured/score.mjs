// The app's reading of the owner's measured cups (cups.json): how far the read proportions are
// from the tape's, per photo, read as the page reads it (cut-out model, learned tilt, fit) and,
// with --camera, with each photo's own camera data as the page uses it. The proportions need no
// scale: the rim's radius over the height, and the base over the rim.
//
//   node mug-from-photo/eval/measured/score.mjs [--camera] [--cutout-model <dir>] [--reading-model <dir>]
import { readFileSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";
import { createCutoutNet, cutOut, modelWeightsOf } from "../../app/src/reading/cutout-net.js";
import { createReadingNet, readingInput, readingResult, readingWeights } from "../../app/src/reading/reading-net.js";
import { fitToWorkSize } from "../../app/src/reading/photo-reader.js";
import { readMug } from "../../app/src/reading/read-mug.js";
import { trustedCamera } from "../../app/src/capture/load-photo.js";
import { pageRgba, photoSize } from "../browser-decode.mjs";

const HERE = dirname(fileURLToPath(import.meta.url)), APP = join(HERE, "..", "..", "app");
const args = process.argv.slice(2), option = (k) => (args.includes(k) ? args[args.indexOf(k) + 1] : null);
const cdir = option("--cutout-model") ?? join(APP, "models", "cutout"), cgraph = JSON.parse(readFileSync(join(cdir, "model.json"), "utf8"));
const net = createCutoutNet(cgraph, modelWeightsOf(cgraph, readFileSync(join(cdir, "model.bin"))));
const rdir = option("--reading-model") ?? join(APP, "models", "reading"), rgraph = JSON.parse(readFileSync(join(rdir, "model.json"), "utf8")), rbin = readFileSync(join(rdir, "model.bin"));
const rnet = createReadingNet(rgraph, readingWeights(rgraph, rbin.buffer.slice(rbin.byteOffset, rbin.byteOffset + rbin.length)));
const set = JSON.parse(readFileSync(join(HERE, "cups.json"), "utf8"));

const errors = { rim: [], taper: [] };
for (const cup of set.cups) {
  const truth = { rim: cup.rimMm / 2 / cup.heightMm, taper: cup.baseMm / cup.rimMm };
  for (const p of cup.photos) {
    const file = join(HERE, p.file), [W, H] = fitToWorkSize(...photoSize(file));
    const image = { width: W, height: H, data: pageRgba(file, W, H) };
    const camera = args.includes("--camera") ? trustedCamera(p.camera, ...photoSize(file)) : null;
    const mask = cutOut(net, image), hint = readingResult(rgraph, rnet.run(readingInput(rgraph.input, image, mask)), image);
    const r = readMug(image, net, { mask, hint, camera });
    if (r.status !== "mug") { console.log(`${cup.id.padEnd(18)} ${p.file.padEnd(20)} ${r.status}: ${r.message}`); continue; }
    const prof = r.mug.body.profile, rim = prof[prof.length - 1] / 1, taper = prof[0] / prof[prof.length - 1];
    errors.rim.push(Math.abs(rim - truth.rim)); errors.taper.push(Math.abs(taper - truth.taper));
    console.log(`${cup.id.padEnd(18)} ${p.file.padEnd(20)} ${r.method.padEnd(7)} tilt ${((Math.asin(r.camera.sinTilt) * 180) / Math.PI).toFixed(1).padStart(5)}°  rim/height ${rim.toFixed(2)} (tape ${truth.rim.toFixed(2)})  base/rim ${taper.toFixed(2)} (tape ${truth.taper.toFixed(2)})`);
  }
}
const mean = (a) => a.reduce((s, v) => s + v, 0) / Math.max(a.length, 1);
console.log(`${errors.rim.length} read${args.includes("--camera") ? " with camera data" : ""}: mean error rim/height ${mean(errors.rim).toFixed(3)}, base/rim ${mean(errors.taper).toFixed(3)}`);
