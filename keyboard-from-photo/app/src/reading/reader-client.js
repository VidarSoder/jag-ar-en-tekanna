// The page's side of the reader's worker (reader-worker.js): started once the page is idle (warm(),
// which loads the model, 17 MB, at low priority) or on the first photo, so the page loads without
// it; each photo a promise of what was read and its keyboard/1 description. The worker sits beside
// this file here and beside the bundle in the built site.

let worker = null;
const pending = new Map();
let nextId = 0;

function start() {
  worker = new Worker(new URL("./reader-worker.js", import.meta.url), { type: "module" });
  worker.onmessage = ({ data }) => {
    const job = pending.get(data.id);
    if (!job) return;
    if (data.loaded) { job.loaded?.(); return; }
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

// models/reader/ by default; ?reader=reader-preview (a model exported with --out) tries another beside it.
const folder = () => {
  const asked = new URLSearchParams(location.search).get("reader");
  return new URL(`models/${asked && /^reader[-a-z0-9]*$/.test(asked) ? asked : "reader"}/`, document.baseURI).href;
};

// Loads the model in the background, unless the visitor saves data or is on a slow connection
// (then it loads with the first photo).
export function warm() {
  const c = navigator.connection;
  if (c?.saveData || /(^|-)2g$/.test(c?.effectiveType ?? "")) return;
  if (!worker) start();
  worker.postMessage({ warm: true, folder: folder() });
}

// Pass 2's letters on the same photo (reader-worker.js, letters.js). job: { corners, keys, caseMm }. Resolves to
// { language (or null), letters: [layout legend, read, how sure] per letter key, marks, share, backend, ms }. loaded is
// called once their networks are fetched and the photo is being read.
export function lettersInBrowser(file, job, loaded = null) {
  if (!worker) start();
  const id = ++nextId;
  return new Promise((resolve, reject) => {
    pending.set(id, { resolve, reject, loaded });
    worker.postMessage({ id, file, folder: folder(), letters: job });
  });
}

// file: the photo. Resolves to { reading: { picked, sure, colours, corners }, description, vocab (the reader's names:
// describe()'s), run, backend, ms }.
export function readInBrowser(file) {
  if (!worker) start();
  const id = ++nextId;
  return new Promise((resolve, reject) => {
    pending.set(id, { resolve, reject });
    worker.postMessage({ id, file, folder: folder() });
  });
}
