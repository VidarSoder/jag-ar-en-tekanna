// Talk to the worker: each job is a promise, with progress reported along the way.

const worker = new Worker(new URL("./worker.js", import.meta.url), { type: "module" });
const pending = new Map();
let nextId = 0;

worker.onmessage = ({ data }) => {
  const job = pending.get(data.id);
  if (!job) return;
  if (data.type === "progress") { job.onProgress?.(data.stage, data.fraction); return; }
  pending.delete(data.id);
  if (data.type === "error") job.reject(new Error(data.message));
  else job.resolve(data);
};

function run(job, onProgress, transfer = []) {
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

export async function buildInWorker(mug, longestMm, onProgress) {
  const { solid } = await run({ type: "build", mug, longestMm }, onProgress);
  return solid;
}
