// Pictures in and out through ImageMagick (`magick`, a development-only dependency, as in
// eval/run-gold.mjs).

import { execFileSync } from "node:child_process";
import { writeFileSync, rmSync } from "node:fs";

export function imageSize(path) {
  return execFileSync("magick", ["identify", "-auto-orient", "-format", "%w %h", path]).toString().trim().split(" ").map(Number);
}

export function readRgba(path, W, H) {
  const out = execFileSync("magick", [path, "-auto-orient", "-resize", `${W}x${H}!`, "-depth", "8", "rgba:-"], { maxBuffer: 1 << 28 });
  return new Uint8ClampedArray(out.buffer, out.byteOffset, out.length);
}

export function readMask(path, W, H) {
  const out = execFileSync("magick", [path, "-auto-orient", "-resize", `${W}x${H}!`, "-depth", "8", "gray:-"], { maxBuffer: 1 << 28 });
  return Uint8Array.from(out, (v) => (v > 127 ? 1 : 0));
}

// extra: ImageMagick options applied before writing (e.g. ["-resize", "50%"]).
export function writePng(path, rgba, W, H, extra = []) {
  const raw = path + ".rgba";
  writeFileSync(raw, Buffer.from(rgba.buffer, rgba.byteOffset, rgba.byteLength));
  execFileSync("magick", ["-size", `${W}x${H}`, "-depth", "8", `rgba:${raw}`, ...extra, "-strip", path]);
  rmSync(raw);
}

export function writeMask(path, mask, W, H) {
  const raw = path + ".gray";
  writeFileSync(raw, Buffer.from(Uint8Array.from(mask, (v) => (v ? 255 : 0))));
  execFileSync("magick", ["-size", `${W}x${H}`, "-depth", "8", `gray:${raw}`, "-strip", path]);
  rmSync(raw);
}
