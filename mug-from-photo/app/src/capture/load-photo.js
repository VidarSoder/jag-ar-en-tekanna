// A photo file or URL -> pixels, upright (EXIF orientation applied by the browser), at two
// sizes: the small one the reader works on (shrunk as the training photos were, shrink.js),
// and a larger one for the print texture; plus the larger one as an ImageBitmap for the page
// to show. Runs in the worker, so decoding never holds up the page.

import { fitToWorkSize } from "../reading/photo-reader.js";
import { intermediateSize, shrinkRgba } from "./shrink.js";

const TEXTURE_SIZE = 1600;

// What the page shows when the browser cannot decode an iPhone photo (HEIC: Safari can,
// Chrome and Firefox cannot); main.js turns it into a message saying what to do.
export const UNREADABLE_HEIC = "unreadable-heic";

// source: a Blob, or a URL (relative ones resolve against `base`).
export async function loadPhoto(source, base) {
  const blob = typeof source === "string" ? await (await fetch(new URL(source, base))).blob() : source;
  const bitmap = await createImageBitmap(blob, { imageOrientation: "from-image" }).catch(async (err) => {
    throw (await isHeif(blob)) ? new Error(UNREADABLE_HEIC) : err;
  });
  const [w, h] = fitToWorkSize(bitmap.width, bitmap.height);
  const s = Math.min(1, TEXTURE_SIZE / Math.max(bitmap.width, bitmap.height));
  const big = draw(bitmap, ...intermediateSize(bitmap.width, bitmap.height));
  const work = { width: w, height: h, data: shrinkRgba(big.data, big.width, big.height, w, h) }; // as the models were trained (shrink.js)
  const full = draw(bitmap, Math.round(bitmap.width * s), Math.round(bitmap.height * s));
  bitmap.close();
  return { work, full, shown: full.canvas.transferToImageBitmap() };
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
