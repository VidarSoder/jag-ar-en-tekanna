// A photo file or URL -> pixels, upright (EXIF orientation applied by the browser), at two
// sizes: the small one the reader works on (shrunk as the training photos were, shrink.js),
// and a larger one for the print texture; plus the larger one as an ImageBitmap for the page
// to show; and what the camera said about itself, where it can be trusted (trustedCamera).
// Runs in the worker, so decoding never holds up the page.

import { readCamera } from "./exif.js";
import { fitToWorkSize } from "../reading/photo-reader.js";
import { intermediateSize, shrinkRgba } from "./shrink.js";

const TEXTURE_SIZE = 1600;

// What the page shows when the browser cannot decode an iPhone photo (HEIC: Safari can,
// Chrome and Firefox cannot); main.js turns it into a message saying what to do.
export const UNREADABLE_HEIC = "unreadable-heic";
// ... or anything else it cannot decode (another kind of file, a broken one).
export const UNREADABLE = "unreadable-photo";

// source: a Blob, or a URL (relative ones resolve against `base`).
export async function loadPhoto(source, base) {
  const blob = typeof source === "string" ? await (await fetch(new URL(source, base))).blob() : source;
  const said = readCamera(new Uint8Array(await blob.slice(0, 1 << 20).arrayBuffer()));
  const bitmap = await createImageBitmap(blob, { imageOrientation: "from-image" }).catch(async (err) => {
    throw new Error((await isHeif(blob)) ? UNREADABLE_HEIC : UNREADABLE, { cause: err });
  });
  const [w, h] = fitToWorkSize(bitmap.width, bitmap.height);
  const s = Math.min(1, TEXTURE_SIZE / Math.max(bitmap.width, bitmap.height));
  const big = draw(bitmap, ...intermediateSize(bitmap.width, bitmap.height));
  const work = { width: w, height: h, data: shrinkRgba(big.data, big.width, big.height, w, h) }; // as the models were trained (shrink.js)
  const full = draw(bitmap, Math.round(bitmap.width * s), Math.round(bitmap.height * s));
  const camera = trustedCamera(said, bitmap.width, bitmap.height);
  bitmap.close();
  return { work, full, shown: full.canvas.transferToImageBitmap(), camera };
}

// An HEIF file starts with an ftyp box naming one of these brands (HEIC is HEIF with HEVC).
async function isHeif(blob) {
  const head = String.fromCharCode(...new Uint8Array(await blob.slice(4, 12).arrayBuffer()));
  return head.startsWith("ftyp") && /^(heic|heix|heim|heis|hevc|hevx|mif1|msf1)$/.test(head.slice(4));
}

function draw(bitmap, w, h) {
  const canvas = new OffscreenCanvas(w, h);
  const ctx = canvas.getContext("2d", { willReadFrequently: true });
  ctx.drawImage(bitmap, 0, 0, w, h);
  return { canvas, width: w, height: h, data: ctx.getImageData(0, 0, w, h).data };
}

// The camera's own word (exif.js), where it can be trusted: the lens's focal length as a share
// of the picture's diagonal (most phones and cameras write it), and on iPhones how far the
// phone was tipped down (Apple's acceleration vector; Android has no such tag). Only for the
// whole picture (the proportions the camera took it at: a crop moves the centre the angles
// count from); the tilt only from a phone held still (gravity close to 1 g) and level (turned
// at most 8° about the lens). Whatever fails is null, and the reading goes on without it.
const MAX_ROLL = 8;
export function trustedCamera(said, width, height) {
  if (!(said?.focal35 > 0) || !said.width || !said.height) return null;
  const ratio = (a, b) => Math.min(a, b) / Math.max(a, b);
  if (Math.abs(ratio(width, height) - ratio(said.width, said.height)) > 0.01) return null;
  return { pitch: pitchOf(said.gravity), focal: said.focal35 / 43.27 }; // 43.27 mm: a 35 mm frame's diagonal
}

function pitchOf(gravity) {
  if (!gravity) return null;
  const [gx, gy, gz] = gravity, g = Math.hypot(gx, gy, gz);
  // The picture is turned by whole quarter turns (the orientation tag): level means gravity
  // across the screen lies along one of the phone's edges.
  if (Math.hypot(gx, gy) > 0.2 * g) {
    const along = (Math.atan2(gx, gy) * 180) / Math.PI;
    const off = Math.abs(((along % 90) + 90) % 90);
    if (Math.min(off, 90 - off) > MAX_ROLL) return null;
  }
  return Math.asin(Math.min(Math.max(-gz / g, -1), 1));
}
