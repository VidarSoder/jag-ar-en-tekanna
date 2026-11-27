// The reader's worker: reads one's own photo off the page's thread, so the page keeps moving while
// it works. Gets a photo (a File) and the model's folder; loads the model once, on the GPU where
// it can (reader-net.js createReader), ahead of the first photo when the page asks it to warm up
// (at low priority): model.json and model.bin (training/reader/export-js.py), which the built site
// names by its content (model.json's "weights", publishing/build.mjs). Answers with what it read and the keyboard/1 description of it (describe.js). The photo never
// leaves the browser.

import { describe } from "./describe.js";
import { createReader, modelWeights, readPhoto } from "./reader-net.js";

let reader = null;
const loadReader = (folder, priority = "auto") => (reader ??= (async () => {
  const get = async (url) => {
    const r = await fetch(url, { priority });
    if (!r.ok) throw new Error(`${url}: ${r.status}`);
    return r;
  };
  const graph = await (await get(new URL("model.json", folder))).json();
  const bin = await (await get(new URL(graph.weights ?? "model.bin", folder))).arrayBuffer();
  return createReader(graph, modelWeights(graph, bin));
})().catch((err) => { reader = null; throw err; }));

// The photo's pixels as the reader's Python twin sees them (PIL: no colour management), upright.
async function pixels(file) {
  const bitmap = await createImageBitmap(file, { colorSpaceConversion: "none", imageOrientation: "from-image" });
  const canvas = new OffscreenCanvas(bitmap.width, bitmap.height);
  const ctx = canvas.getContext("2d", { willReadFrequently: true });
  ctx.drawImage(bitmap, 0, 0);
  bitmap.close();
  return ctx.getImageData(0, 0, canvas.width, canvas.height);
}

self.onmessage = async ({ data: { id, file, folder, warm } }) => {
  if (warm) {
    loadReader(folder, "low").catch(() => {});                // the first photo tries again
    return;
  }
  try {
    const started = performance.now();
    const [net, image] = await Promise.all([loadReader(folder), pixels(file)]);
    const reading = await readPhoto(net, image);
    const description = describe(reading.picked, reading.colours, net, net.run);
    self.postMessage({ id, reading, description, run: net.run, backend: net.backend, ms: Math.round(performance.now() - started) });
  } catch (err) {
    self.postMessage({ id, error: String(err?.message ?? err) });
  }
};
