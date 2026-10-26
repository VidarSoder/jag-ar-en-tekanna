// A photo file or URL -> pixels, upright (EXIF orientation applied by the browser), at two
// sizes: the small one the reader works on, and a larger one for the print texture.

import { fitToWorkSize } from "../reading/photo-reader.js";

const TEXTURE_SIZE = 1600;

export async function loadPhoto(source) {
  const blob = typeof source === "string" ? await (await fetch(source)).blob() : source;
  const bitmap = await createImageBitmap(blob, { imageOrientation: "from-image" });
  const [w, h] = fitToWorkSize(bitmap.width, bitmap.height);
  const work = draw(bitmap, w, h);
  const s = Math.min(1, TEXTURE_SIZE / Math.max(bitmap.width, bitmap.height));
  const full = draw(bitmap, Math.round(bitmap.width * s), Math.round(bitmap.height * s));
  bitmap.close();
  return { work, full, scale: full.width / work.width };
}

function draw(bitmap, w, h) {
  const canvas = document.createElement("canvas");
  canvas.width = w; canvas.height = h;
  const ctx = canvas.getContext("2d", { willReadFrequently: true });
  ctx.drawImage(bitmap, 0, 0, w, h);
  return { canvas, width: w, height: h, data: ctx.getImageData(0, 0, w, h).data };
}
