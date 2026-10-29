// Talk to the worker: each job is a promise, with progress reported along the way. The
// worker starts on first use (or warm()), so the page itself loads without it. Photos
// stay in the worker: the page gets an id and a bitmap to show.

let worker = null;
const pending = new Map();
let nextId = 0;

export function warm() {
  if (worker) return;
  // The worker's name carries the site's root (the page's folder, unless a
  // <meta name="app-root"> says otherwise), so it finds the model wherever it is bundled, and
  // after a # the app's version, so it fetches that version's models, never older ones a
  // browser kept (paths made from the root drop the #).
  const root = new URL(document.querySelector('meta[name="app-root"]')?.content ?? ".", document.baseURI).href;
  const version = document.querySelector('meta[name="app-version"]')?.content ?? "dev";
  worker = new Worker(new URL("./worker.js", import.meta.url), { type: "module", name: `${root}#${version}` });
  worker.onmessage = ({ data }) => {
    const job = pending.get(data.id);
    if (!job) return;
    if (data.type === "progress") { job.onProgress?.(data.stage, data.fraction); return; }
    pending.delete(data.id);
    if (data.type === "error") job.reject(new Error(data.message));
    else job.resolve(data);
  };
}

function run(job, onProgress) {
  warm();
  const id = ++nextId;
  return new Promise((resolve, reject) => {
    pending.set(id, { resolve, reject, onProgress });
    worker.postMessage({ ...job, id });
  });
}

// source: a File or a URL. Returns { id, width, height (the reading size), shown (ImageBitmap) }.
export async function photoInWorker(source) {
  const { photo } = await run({ type: "photo", source });
  return photo;
}

export async function readInWorker(photo, onProgress) {
  const { reading } = await run({ type: "read", photo: photo.id }, onProgress);
  return reading;
}

// The baked shading for a mesh built plain: its light per vertex (render-mesh.js).
export async function shadeInWorker(mug, longestMm) {
  const { light } = await run({ type: "shade", mug, longestMm });
  return light;
}

// The photo made ready for the print (print-photo.js) as an ImageBitmap, and its edge colours
// (print-texture.js edgeColours): { image, edges }. reading: the reading's { mug, camera, mask };
// the mask is copied, the reading keeps it.
export async function printPhotoInWorker(photo, reading) {
  const { image, edges } = await run({ type: "print-photo", photo: photo.id, reading });
  return { image, edges };
}

// The print as a flat texture { width, height, data } (for a download).
export async function printInWorker(photo, reading) {
  const { print } = await run({ type: "print", photo: photo.id, reading });
  return print;
}

// With a photo and its reading, the print texture is projected from it too (the share card;
// the page lets the viewer project the photo while drawing instead).
// plain: without the baked shading (shadeInWorker brings it after the mug is shown).
export async function buildInWorker(mug, longestMm, onProgress, { photo = null, reading = null, plain = false } = {}) {
  const { solid, mesh, print } = await run({ type: "build", mug, longestMm, photo: photo?.id, reading, plain }, onProgress);
  return { solid, mesh, print };
}

// A print file (3MF or STL) of one sealed solid, the mug's longest side longestMm.
export async function solidInWorker(mug, longestMm, format) {
  const { bytes } = await run({ type: "solid", mug, longestMm, format });
  return bytes;
}
