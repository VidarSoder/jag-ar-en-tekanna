// The heavy work, off the page's main thread so the animations stay smooth: cutting the
// mug out (the trained model), reading the photo, building the mesh with its shading and
// the print. Reports progress as it goes.

import { readMug } from "../reading/read-mug.js";
import { createCutoutNet } from "../reading/cutout-net.js";
import { buildMesh } from "../building/mesh.js";
import { projectPrint } from "../building/print-texture.js";
import { loadPhoto } from "../capture/load-photo.js";

// The cut-out model (models/cutout, from training/export-js.py). If it can't be loaded the
// reader falls back to its own colour and edge cut-outs.
const cutoutNet = (async () => {
  try {
    const base = new URL("models/cutout/", self.name); // the site's root, from client.js
    const [graph, bin] = await Promise.all([
      fetch(new URL("model.json", base)).then((r) => r.json()),
      fetch(new URL("model.bin", base)).then((r) => r.arrayBuffer()),
    ]);
    return createCutoutNet(graph, new Float32Array(bin));
  } catch (err) {
    console.warn("cut-out model unavailable, using the reader's own cut-outs", err);
    return null;
  }
})();

// The photos the page has asked about, by id; only the last few are kept.
const photos = new Map();

onmessage = async ({ data: job }) => {
  const send = (message, transfer = []) => postMessage({ id: job.id, ...message }, transfer);
  const progress = (stage) => (fraction) => send({ type: "progress", stage, fraction });
  try {
    if (job.type === "photo") {
      const { work, full, shown } = await loadPhoto(job.source, self.name);
      photos.set(job.id, { work, full });
      for (const old of [...photos.keys()].slice(0, -3)) photos.delete(old);
      send({ type: "photo", photo: { id: job.id, width: work.width, height: work.height, shown } }, [shown]);
    } else if (job.type === "read") {
      const reading = readMug(photos.get(job.photo).work, await cutoutNet, { onProgress: progress("read") });
      send({ type: "read", reading }, reading.mask ? [reading.mask.buffer] : []);
    } else if (job.type === "build") {
      progress("build")(0);
      const { mesh, report } = buildMesh(job.mug, { longestMm: job.longestMm });
      const print = job.photo ? projectPrint(photos.get(job.photo).full, job.reading) : null;
      progress("shade")(1);
      const buffers = [mesh.position, mesh.normal, mesh.uv, mesh.light, mesh.region, mesh.shadow.data, print?.data];
      send({ type: "built", solid: { report }, mesh, print }, buffers.filter(Boolean).map((a) => a.buffer));
    }
  } catch (err) {
    send({ type: "error", message: err.message });
  }
};
