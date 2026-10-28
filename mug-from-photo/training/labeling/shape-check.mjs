// Does the app read each teacher-labelled photo's mask as a cup? The photo and its combined mask
// (data/relabel/combined/) go through the app's own reader exactly as the page reads a photo:
// the reading model's tilt hint, then the body fit and its gates. A photo seen from above, or a
// mask on a teapot, a glass or a cup cut off by the frame, is turned away; such a photo teaches
// the cut-out the wrong thing, so merge-teachers.py leaves it out.
//
//   node mug-from-photo/training/labeling/shape-check.mjs [--part i/n] [--ids a,b --out file]
// writes labeling/shapes/<i>-of-<n>.json ({ id: { status, tilt, fitRms, message } }); parts run
// side by side, and merge-teachers.py reads them all.
import { execFileSync } from "node:child_process";
import { mkdirSync, readFileSync, writeFileSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";
import { pageRgba } from "../../eval/browser-decode.mjs";
import { fitToWorkSize, readWithCutout } from "../../app/src/reading/photo-reader.js";
import { createReadingNet, readingInput, readingResult, readingWeights } from "../../app/src/reading/reading-net.js";

const TRAINING = join(dirname(fileURLToPath(import.meta.url)), "..");
const MODEL = join(TRAINING, "..", "app", "models", "reading");
const [part, parts] = (process.argv.includes("--part") ? process.argv[process.argv.indexOf("--part") + 1] : "1/1").split("/").map(Number);

const graph = JSON.parse(readFileSync(join(MODEL, "model.json"), "utf8"));
const bin = readFileSync(join(MODEL, "model.bin"));
const net = createReadingNet(graph, readingWeights(graph, bin.buffer.slice(bin.byteOffset, bin.byteOffset + bin.length)));
const teachers = JSON.parse(readFileSync(join(TRAINING, "teachers-labels.json"), "utf8"));
const only = process.argv.includes("--ids") ? new Set(process.argv[process.argv.indexOf("--ids") + 1].split(",")) : null; // a trial on a few
const ids = Object.keys(teachers).filter((id, i) => (only ? only.has(id) : i % parts === part - 1) && teachers[id].flag !== "no cup");

const out = {};
const started = Date.now();
for (const [k, id] of ids.entries()) {
  const photo = join(TRAINING, "data", teachers[id].source, `${id}.jpg`);
  const [W, H] = fitToWorkSize(...execFileSync("magick", ["identify", "-auto-orient", "-format", "%w %h", photo]).toString().split(" ").map(Number));
  const image = { width: W, height: H, data: pageRgba(photo, W, H) };
  const gray = execFileSync("magick", [join(TRAINING, "data", "relabel", "combined", `${id}.png`), "-resize", `${W}x${H}!`, "-depth", "8", "gray:-"], { maxBuffer: 1 << 26 });
  const mask = Uint8Array.from(gray, (v) => (v > 127 ? 1 : 0));
  const hint = readingResult(graph, net.run(readingInput(graph.input, image, mask)), image);
  const r = readWithCutout(image, mask, { hint });
  out[id] = { status: r.status, tilt: Math.round((hint.tilt * 1800) / Math.PI) / 10, fitRms: r.fit?.rms ?? r.fitRms ?? null, message: r.status === "mug" ? null : r.message };
  if (k % 50 === 0) console.log(`${k}/${ids.length} ${((Date.now() - started) / 1000).toFixed(0)} s`);
}
mkdirSync(join(TRAINING, "labeling", "shapes"), { recursive: true });
writeFileSync(process.argv.includes("--out") ? process.argv[process.argv.indexOf("--out") + 1] : join(TRAINING, "labeling", "shapes", `${part}-of-${parts}.json`), JSON.stringify(out, null, 0) + "\n");
const read = Object.values(out).filter((r) => r.status === "mug").length;
console.log(`${ids.length} photos: ${read} read as a cup, ${ids.length - read} turned away`);
