// Talk to the worker: each job is a promise, with progress reported along the way. The
// worker starts on first use (or warm()), so the page itself loads without it.

let worker = null;
const pending = new Map();
let nextId = 0;

export function warm() {
  if (worker) return;
  // The worker's name carries the site's root, so it finds the model wherever it is bundled.
  worker = new Worker(new URL("./worker.js", import.meta.url), { type: "module", name: new URL(".", document.baseURI).href });
  worker.onmessage = ({ data }) => {
    const job = pending.get(data.id);
    if (!job) return;
    if (data.type === "progress") { job.onProgress?.(data.stage, data.fraction); return; }
    pending.delete(data.id);
    if (data.type === "error") job.reject(new Error(data.message));
    else job.resolve(data);
  };
}

function run(job, onProgress, transfer = []) {
  warm();
  const id = ++nextId;
  return new Promise((resolve, reject) => {
    pending.set(id, { resolve, reject, onProgress });
    worker.postMessage({ ...job, id }, transfer);
  });
}

export async function readInWorker(image, onProgress) {
  const copy = new Uint8ClampedArray(image.data);
  const { reading } = await run({ type: "read", image: { width: image.width, height: image.height, data: copy } }, onProgress, [copy.buffer]);
  return reading;
}

// photo (optional): the full-size pixels { width, height, data } and the reading, for the
// print texture. Its pixels are handed over to the worker, not copied.
export async function buildInWorker(mug, longestMm, onProgress, photo = null) {
  const job = { type: "build", mug, longestMm };
  if (photo) Object.assign(job, { photo: photo.pixels, reading: photo.reading });
  const { solid, mesh, print } = await run(job, onProgress, photo ? [photo.pixels.data.buffer] : []);
  return { solid, mesh, print };
}
