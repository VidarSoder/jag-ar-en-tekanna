// The page's side of the builder's worker (build-worker.js). buildBytes resolves to a GLB's bytes (an ArrayBuffer),
// built in the worker, or on the page's own thread where the worker cannot (it is tried again for the next one).

import { buildAll, loadKit } from "./build-keyboard.js";

let worker = null, nextId = 0;
const pending = new Map();
const base = new URL(".", document.baseURI).href;

function start() {
  if (worker) return worker;
  const mine = worker = new Worker(new URL("./build-worker.js", import.meta.url), { type: "module" });
  mine.onmessage = ({ data }) => {
    const job = pending.get(data.id);
    pending.delete(data.id);
    if (data.error) job?.reject(new Error(data.error));
    else job?.resolve(data.bytes);
  };
  mine.onerror = (e) => {
    e.preventDefault?.();
    for (const job of pending.values()) job.reject(new Error(e.message || "the builder's worker failed"));
    pending.clear();
    if (worker === mine) worker = null;
    mine.terminate();
  };
  return mine;
}

// Starts the worker and its kit ahead of the first build.
export function warmBuilder() {
  try { start().postMessage({ base }); } catch { /* the build itself says */ }
}

export async function buildBytes(description, options) {
  try {
    return await new Promise((resolve, reject) => {
      const id = ++nextId;
      pending.set(id, { resolve, reject });
      start().postMessage({ id, base, description, options });
    });
  } catch (err) {
    console.warn("building on the page's thread:", err);
    const { glb } = await buildAll(description, await loadKit(), options);
    return glb.byteLength === glb.buffer.byteLength ? glb.buffer : glb.slice().buffer;
  }
}
