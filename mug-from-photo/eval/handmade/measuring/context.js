// One reference mug with its photo and mask, loaded for measuring, rendering and scoring.

import { existsSync, readFileSync, writeFileSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";
import { imageSize, readMask, readRgba } from "../viewing/images.js";

export const HANDMADE = join(dirname(fileURLToPath(import.meta.url)), "..");
export const PART = join(HANDMADE, "..", "..");              // mug-from-photo/
export const MUGS = join(HANDMADE, "mugs");
export const IDS = JSON.parse(readFileSync(join(MUGS, "mugs.json"), "utf8")).mugs.map((m) => m.id);

export const refPath = (id) => join(MUGS, id, "reference.json");
export const loadRef = (id) => JSON.parse(readFileSync(refPath(id), "utf8"));

// Writes the reference with short numbers (5 decimals), one array of numbers per line.
export function saveRef(id, ref) {
  const round = (v) => (typeof v === "number" ? Math.round(v * 1e5) / 1e5 : v);
  const text = JSON.stringify(ref, (k, v) => (typeof v === "number" ? round(v) : v), 2)
    .replace(/\[\s+(-?[\d.e-]+),\s+(-?[\d.e-]+)\s+\]/g, "[$1, $2]")
    .replace(/\[\s+(-?[\d.e-]+),\s+(-?[\d.e-]+),\s+(-?[\d.e-]+)\s+\]/g, "[$1, $2, $3]");
  writeFileSync(refPath(id), text + "\n");
}

// The photo and mask at a working scale (1 = the photo's own size).
// size: the exact working size, when it is not simply the photo's times scale (the reader's
// fitToWorkSize rounds each side on its own).
export function loadPhoto(ref, scale = 1, size = null) {
  const photo = join(PART, ref.photo.file);
  const [w0, h0] = imageSize(photo);
  const [W, H] = size ?? [Math.round(w0 * scale), Math.round(h0 * scale)];
  const maskFile = join(PART, ref.photo.mask);
  const mask = existsSync(maskFile) ? readMask(maskFile, W, H) : null;
  const skip = new Uint8Array(W * H);
  for (const [x0, y0, x1, y1] of ref.photo.ignore ?? []) for (let y = Math.floor(y0 * H); y < y1 * H; y++) for (let x = Math.floor(x0 * W); x < x1 * W; x++) skip[y * W + x] = 1;
  return { W, H, full: [w0, h0], scale: W / w0, rgba: readRgba(photo, W, H), mask, skip };
}

// The camera at a working scale.
export const scaledCamera = (cam, k) => ({ ...cam, scale: cam.scale * k, target: [cam.target[0] * k, cam.target[1] * k], ...(cam.principal ? { principal: [cam.principal[0] * k, cam.principal[1] * k] } : {}) });

export function iou(a, b, skip) {
  let inter = 0, union = 0;
  for (let i = 0; i < a.length; i++) {
    if (skip?.[i]) continue;
    if (a[i] && b[i]) inter++;
    if (a[i] || b[i]) union++;
  }
  return union ? inter / union : 0;
}
