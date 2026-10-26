// Read every example photo with the reader and report what came out; optionally write
// an overlay per photo (mask outline in green) for looking at.
//   node mug-from-photo/eval/run-photos.mjs [--overlays <dir>]
// Decoding uses ImageMagick (`magick`), a development-only dependency; the app decodes in the browser.

import { execFileSync } from "node:child_process";
import { readFileSync, mkdirSync, writeFileSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";
import { readPhoto, fitToWorkSize } from "../app/src/reading/photo-reader.js";

const app = join(dirname(fileURLToPath(import.meta.url)), "..", "app");
const manifest = JSON.parse(readFileSync(join(app, "examples", "manifest.json"), "utf8"));
const outDir = process.argv.includes("--overlays") ? process.argv[process.argv.indexOf("--overlays") + 1] : null;
if (outDir) mkdirSync(outDir, { recursive: true });

export function decode(path) {
  const [w0, h0] = execFileSync("magick", ["identify", "-auto-orient", "-format", "%w %h", path]).toString().split(" ").map(Number);
  const [w, h] = fitToWorkSize(w0, h0);
  const data = execFileSync("magick", [path, "-auto-orient", "-resize", `${w}x${h}!`, "-depth", "8", "rgba:-"], { maxBuffer: 1 << 26 });
  return { width: w, height: h, data: new Uint8ClampedArray(data.buffer, data.byteOffset, data.length) };
}

for (const p of manifest) {
  const image = decode(join(app, "examples", p.file));
  const r = readPhoto(image);
  const tilt = r.camera ? ((Math.asin(r.camera.sinTilt) * 180) / Math.PI).toFixed(1) + "°" : "";
  const handle = r.mug?.handle ? `handle ${r.mug.handle.kind}` : r.mug ? "no handle" : "";
  console.log(`${p.id.padEnd(24)} ${r.status.padEnd(6)} ${tilt.padStart(6)} ${handle.padEnd(10)} ${String(r.readMs?.toFixed(0)).padStart(4)} ms  ${r.message}  [${p.expect}]`);
  if (process.argv.includes("--candidates") && r.candidates) {
    for (const c of r.candidates) console.log(`    ${c.method.padEnd(7)} ${c.status.padEnd(6)} rms ${c.fitRms ? (100 * c.fitRms).toFixed(2) + "%" : "-"} handle ${c.handleSide} lead ${c.lead?.toFixed(3)}  ${c.message}`);
  }
  if (outDir && r.mask) {
    const { width: W, height: H, data } = image, out = Buffer.from(data);
    for (let y = 1; y < H - 1; y++) for (let x = 1; x < W - 1; x++) {
      const i = y * W + x;
      if (r.mask[i] && (!r.mask[i - 1] || !r.mask[i + 1] || !r.mask[i - W] || !r.mask[i + W])) out.set([0, 230, 90, 255], i * 4);
    }
    const raw = join(outDir, `${p.id}.rgba`);
    writeFileSync(raw, out);
    execFileSync("magick", ["-size", `${W}x${H}`, "-depth", "8", `rgba:${raw}`, join(outDir, `${p.id}.png`)]);
  }
}
