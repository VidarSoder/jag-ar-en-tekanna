// A photo file or URL -> pixels, upright (EXIF orientation applied by the browser), at two
// sizes: the small one the reader works on, and a larger one for the print texture; plus
// the larger one as an ImageBitmap for the page to show. Runs in the worker, so decoding
// never holds up the page.

import { fitToWorkSize } from "../reading/photo-reader.js";

const TEXTURE_SIZE = 1600;

// source: a Blob, or a URL (relative ones resolve against `base`).
export async function loadPhoto(source, base) {
  const blob = typeof source === "string" ? await (await fetch(new URL(source, base))).blob() : source;
  const bitmap = await createImageBitmap(blob, { imageOrientation: "from-image" });
  const [w, h] = fitToWorkSize(bitmap.width, bitmap.height);
  const s = Math.min(1, TEXTURE_SIZE / Math.max(bitmap.width, bitmap.height));
  const work = draw(bitmap, w, h);
  const full = draw(bitmap, Math.round(bitmap.width * s), Math.round(bitmap.height * s));
  bitmap.close();
  return { work, full, shown: full.canvas.transferToImageBitmap() };
}

function draw(bitmap, w, h) {
  const canvas = new OffscreenCanvas(w, h);
  const ctx = canvas.getContext("2d", { willReadFrequently: true });
  ctx.drawImage(bitmap, 0, 0, w, h);
  return { canvas, width: w, height: h, data: ctx.getImageData(0, 0, w, h).data };
}
