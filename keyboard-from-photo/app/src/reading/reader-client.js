// The page's side of the reader's worker (reader-worker.js): started on the first photo, so the
// page loads without the model (7 MB); each photo a promise of what was read and its keyboard/1
// description. The worker sits beside this file here and beside the bundle in the built site.

let worker = null;
const pending = new Map();
let nextId = 0;

function start() {
  worker = new Worker(new URL("./reader-worker.js", import.meta.url), { type: "module" });
  worker.onmessage = ({ data }) => {
    const job = pending.get(data.id);
    if (!job) return;
    pending.delete(data.id);
    if (data.error) job.reject(new Error(data.error));
    else job.resolve(data);
  };
  worker.onerror = (e) => {
    for (const job of pending.values()) job.reject(new Error(e.message || "the reader's worker failed"));
    pending.clear();
    worker = null;
  };
}

// file: the photo. Resolves to { reading: { picked, sure, colours, corners }, description, backend, ms }.
export function readInBrowser(file) {
  if (!worker) start();
  const id = ++nextId;
  const folder = new URL("models/reader/", document.baseURI).href;
  return new Promise((resolve, reject) => {
    pending.set(id, { resolve, reject });
    worker.postMessage({ id, file, folder });
  });
}
