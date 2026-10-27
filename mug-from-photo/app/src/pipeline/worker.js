// The heavy work, off the page's main thread so the animations stay smooth: cutting the
// mug out (the trained model), reading the photo, building the mesh with its shading and
// the print. Reports progress as it goes.

import { readMug } from "../reading/read-mug.js";
import { createCutoutNet, cutOutAsync } from "../reading/cutout-net.js";
import { createCutoutGpu } from "../reading/cutout-gpu.js";
import { buildMesh } from "../building/mesh.js";
import { projectPrint } from "../building/print-texture.js";
import { loadPhoto } from "../capture/load-photo.js";

// The cut-out model (models/cutout, from training/export-js.py), in JavaScript and, where
// the browser has WebGPU, on the GPU too. If it can't be loaded the reader falls back to its
// own colour and edge cut-outs.
let gpuNet = null;
const cutoutNet = (async () => {
  try {
    const base = new URL("models/cutout/", self.name); // the site's root, from client.js
    const [graph, bin] = await Promise.all([
      fetch(new URL("model.json", base)).then((r) => r.json()),
      fetch(new URL("model.bin", base)).then((r) => r.arrayBuffer()),
    ]);
    const weights = new Float32Array(bin);
    gpuNet = await createCutoutGpu(graph, weights);
    // Compile the shaders now, on a blank picture, so the first photo doesn't wait for it.
    gpuNet?.run(new Float32Array(3 * graph.input * graph.input)).catch(() => { gpuNet = null; });
    return createCutoutNet(graph, weights);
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
      const work = photos.get(job.photo).work, net = await cutoutNet;
      // The cut-out on the GPU when there is one; if that fails, JavaScript from then on.
      let mask = null, cutMs = 0;
      if (gpuNet?.lost) gpuNet = null;
      if (gpuNet) {
        const started = performance.now();
        try { mask = await cutOutAsync(gpuNet, work); cutMs = performance.now() - started; } catch (err) { console.warn("WebGPU cut-out failed, using JavaScript", err); gpuNet = null; }
      }
      const reading = readMug(work, net, { onProgress: progress("read"), mask });
      if (mask) reading.cutMs = cutMs;
      reading.cutBackend = mask ? "webgpu" : "javascript";
      console.info(`cut-out: ${reading.cutBackend}, ${Math.round(reading.cutMs ?? 0)} ms`);
      send({ type: "read", reading }, reading.mask ? [reading.mask.buffer] : []);
    } else if (job.type === "print") {
      // The print as a flat texture, only for a download (GLB): the viewer projects the photo itself.
      const print = projectPrint(photos.get(job.photo).full, job.reading);
      send({ type: "print", print }, [print.data.buffer]);
    } else if (job.type === "shade") {
      // The baked shading for a mesh already shown plain: only its light per vertex.
      const { mesh } = buildMesh(job.mug, { longestMm: job.longestMm });
      send({ type: "shaded", light: mesh.light }, [mesh.light.buffer]);
    } else if (job.type === "build") {
      progress("build")(0);
      const { mesh, report } = buildMesh(job.mug, { longestMm: job.longestMm, shade: !job.plain, plain: job.plain });
      const print = job.photo ? projectPrint(photos.get(job.photo).full, job.reading) : null;
      progress("shade")(1);
      const buffers = [mesh.position, mesh.normal, mesh.uv, mesh.light, mesh.region, mesh.shadow.data, print?.data];
      send({ type: "built", solid: { report }, mesh, print }, buffers.filter(Boolean).map((a) => a.buffer));
    }
  } catch (err) {
    send({ type: "error", message: err.message });
  }
};
