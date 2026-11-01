// The heavy work, off the page's main thread so the animations stay smooth: cutting the
// mug out (the trained model), reading the photo, building the mesh with its shading and
// the print. Reports progress as it goes.

import { readMug } from "../reading/read-mug.js";
import { MIN_CUTOUT_FOR_OWN, cutoutShare, preferNearMiss, readPhoto, readWithCutoutAsync } from "../reading/photo-reader.js";
import { createCutoutNet, cutOutParts, cutOutPartsAsync, modelWeights } from "../reading/cutout-net.js";
import { createCutoutGpu, createReadingGpu } from "../reading/cutout-gpu.js";
import { createReadingNet, readingInput, readingResult, readingWeights } from "../reading/reading-net.js";
import { buildMesh } from "../building/mesh.js";
import { buildSolid } from "../building/solid.js";
import { to3mf, toStl } from "../building/export.js";
import { edgeColours, projectPrint } from "../building/print-texture.js";
import { printPhoto } from "../building/print-photo.js";
import { loadPhoto } from "../capture/load-photo.js";
import { fitBody } from "../reading/body-fit.js";

// The cut-out model (models/cutout, from training/export-js.py), in JavaScript and, where
// the browser has WebGPU, on the GPU too. If it can't be loaded the reader falls back to its
// own colour and edge cut-outs.
let gpuNet = null;
let cutoutRun = null, readingRun = null; // the models' training runs, for error reports
// The photo's own camera data (capture/exif.js): the focal length gives the camera's distance
// and, from an iPhone, the phone's tilt gives the angle. On the owner's tape-measured cups
// (eval/measured/score.mjs --camera) it cut the error in how the cup narrows to its base from
// 0.19 to 0.07. Without trusted data the reading is as before.
const READ_WITH_CAMERA = true;
let manifold = null; // the WebAssembly union, loaded on the first print download
// A model file of this app version: the version in the address, so a browser never pairs the
// app with models it kept from an earlier one (client.js puts it after the root's #).
const modelFile = (base, name) => new URL(`${name}?v=${encodeURIComponent(new URL(self.name).hash.slice(1) || "dev")}`, base);
const cutoutNet = (async () => {
  try {
    const base = new URL("models/cutout/", self.name); // the site's root, from client.js
    const [graph, bin] = await Promise.all([
      fetch(modelFile(base, "model.json")).then((r) => r.json()),
      fetch(modelFile(base, "model.bin")).then((r) => r.arrayBuffer()),
    ]);
    const weights = modelWeights(graph, bin);
    cutoutRun = graph.run ?? null;
    gpuNet = await createCutoutGpu(graph, weights);
    // Compile the shaders now, on a blank picture, so the first photo doesn't wait for it.
    gpuNet?.run(new Float32Array(3 * graph.input * graph.input)).catch(() => { gpuNet = null; });
    return createCutoutNet(graph, weights);
  } catch (err) {
    console.warn("cut-out model unavailable, using the reader's own cut-outs", err);
    return null;
  }
})();

// The learned reading model (models/reading, training/export-reading.py): its tilt is the
// fit's starting point. On the GPU where there is one, otherwise in JavaScript (~55 ms on the
// M3; without it the fit searches every tilt and reads fewer hard cups: wide 75 % against
// 83 %). Loaded after the cut-out model; until then the fit searches every tilt as before.
let readingNet = null, readingJs = null, readingGraph = null;
cutoutNet.then(async (net) => {
  if (!net) return; // no cut-out, so no mask to read
  try {
    const base = new URL("models/reading/", self.name);
    const [graph, bin] = await Promise.all([fetch(modelFile(base, "model.json")).then((r) => r.json()), fetch(modelFile(base, "model.bin")).then((r) => r.arrayBuffer())]);
    const weights = readingWeights(graph, bin);
    readingGraph = graph;
    readingRun = graph.run ?? null;
    const js = createReadingNet(graph, weights);
    readingJs = { run: async (x) => js.run(x) };
    if (gpuNet) {
      readingNet = await createReadingGpu(graph, weights);
      await readingNet?.run(new Float32Array(4 * graph.input * graph.input)); // compile now, unseen
    }
    readingNet ??= readingJs;
  } catch (err) {
    console.warn("reading model on the GPU unavailable, using JavaScript", err);
    readingNet = readingJs;
  }
});

// The body fits of a photo are independent (the free shape and a straight wall per camera
// distance): a few fit workers run them side by side. Where a worker can't start workers,
// they run here one after another, with the same answers.
// How long to wait for a fit worker to say it is running, and for a fit's answer (ms).
const READY_WAIT = 1500, FIT_WAIT = 8000;
const fitPool = (() => {
  try {
    const size = Math.max(1, Math.min(5, (navigator.hardwareConcurrency || 2) - 1));
    const workers = Array.from({ length: size }, () => new Worker(new URL("./fit-worker.js", import.meta.url), { type: "module" }));
    const waiting = new Map(), ready = [];
    let next = 0, k = 0;
    const someReady = new Promise((resolve) => {
      for (const w of workers) w.onmessage = ({ data }) => {
        if (data.ready) { ready.push(w); resolve(); return; }
        const p = waiting.get(data.id);
        if (!p) return; // fitted here meanwhile (FIT_WAIT)
        waiting.delete(data.id);
        data.error ? p.reject(new Error(data.error)) : p.resolve(data.fit);
      };
    });
    // Jobs go only to fit workers that said they are running; with none after READY_WAIT (a
    // browser that started fewer workers than asked for, or none) and for a job not answered
    // within FIT_WAIT, the fit runs here instead, so a reading never waits for ever.
    const here = (job) => fitBody(job.observed, null, () => {}, job.hint, job.shape);
    return async (jobs) => {
      await Promise.race([someReady, new Promise((r) => setTimeout(r, READY_WAIT))]);
      if (!ready.length) return jobs.map(here);
      return Promise.all(jobs.map((job) => new Promise((resolve, reject) => {
        const id = ++next;
        waiting.set(id, { resolve, reject });
        ready[k++ % ready.length].postMessage({ id, job });
        setTimeout(() => { if (waiting.delete(id)) { try { resolve(here(job)); } catch (err) { reject(err); } } }, FIT_WAIT);
      })));
    };
  } catch (err) {
    console.warn("no fit workers, the fits run one after another", err);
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
      const { work, full, shown, camera } = await loadPhoto(job.source, self.name);
      photos.set(job.id, { work, full, camera });
      for (const old of [...photos.keys()].slice(0, -3)) photos.delete(old);
      send({ type: "photo", photo: { id: job.id, width: work.width, height: work.height, shown } }, [shown]);
    } else if (job.type === "read") {
      const { work, camera: said } = photos.get(job.photo), net = await cutoutNet;
      const camera = READ_WITH_CAMERA ? said : null;
      // The cut-out on the GPU when there is one; if that fails, JavaScript from then on. Either
      // way it is made here, before the reading, so the learned tilt and the fit pool get it.
      let mask = null, handle = null, opening = null, cutMs = 0, cutBackend = "javascript";
      if (gpuNet?.lost) gpuNet = null;
      if (gpuNet) {
        const started = performance.now();
        try { ({ mask, handle, opening } = await cutOutPartsAsync(gpuNet, work)); cutMs = performance.now() - started; cutBackend = "webgpu"; } catch (err) { console.warn("WebGPU cut-out failed, using JavaScript", err); gpuNet = null; }
      }
      if (!mask && net) {
        progress("read")(0.02);
        const started = performance.now();
        ({ mask, handle, opening } = cutOutParts(net, work));
        cutMs = performance.now() - started;
      }
      // The learned tilt for the fit, from the photo and its cut-out, when the model is there.
      let hint = null, hintMs = 0;
      if (readingNet?.lost) readingNet = readingJs;
      if (mask && readingNet) {
        const started = performance.now();
        try { hint = readingResult(readingGraph, await readingNet.run(readingInput(readingGraph.input, work, mask)), work); hintMs = performance.now() - started; } catch (err) { console.warn("reading model failed", err); readingNet = readingNet === readingJs ? null : readingJs; }
      }
      // With the model's cut-out and a fit pool, the fits run side by side; otherwise as before.
      let reading = null;
      if (mask && fitPool) {
        progress("read")(0.3);
        reading = await readWithCutoutAsync(work, mask, fitPool, { hint, camera, handle, opening });
        if (reading.status !== "mug" && !reading.fromAbove && !reading.notCup && cutoutShare(mask, work.width, work.height) >= MIN_CUTOUT_FOR_OWN) { // the reader's own cut-outs, as readMug does
          const own = preferNearMiss(reading, readPhoto(work, { onProgress: (f) => progress("read")(0.9 + 0.1 * f) }));
          if (own.status === "mug") reading = own;
        }
      }
      reading ??= readMug(work, net, { onProgress: progress("read"), mask, handle, opening, hint, camera });
      if (hint) console.info(`learned tilt: ${((hint.tilt * 180) / Math.PI).toFixed(1)}°, ${Math.round(hintMs)} ms`);
      if (mask) reading.cutMs = cutMs;
      reading.models = { cutout: mask ? cutoutRun : null, reading: hint ? readingRun : null };
      if (hint) reading.hintTilt = Math.round((hint.tilt * 1800) / Math.PI) / 10;
      if (said) reading.camera35 = Math.round(said.focal * 43.27); // the lens, when the photo says it (for the error report)
      if (said?.pitch != null) reading.cameraPitch = Math.round((said.pitch * 1800) / Math.PI) / 10; // the phone's own tilt (iPhone)
      if (mask) reading.cutShare = cutoutShare(mask, work.width, work.height);
      reading.cutBackend = cutBackend;
      console.info(`cut-out: ${reading.cutBackend}, ${Math.round(reading.cutMs ?? 0)} ms`);
      send({ type: "read", reading }, reading.mask ? [reading.mask.buffer] : []);
    } else if (job.type === "print-photo") {
      // The photo for the print, with everything outside the mug filled with its own colours
      // (print-photo.js), and the colours its edges carry on with round the sides
      // (print-texture.js): the photo kept for a later download's texture, both sent to the viewer.
      const kept = photos.get(job.photo), started = performance.now();
      kept.print = printPhoto(kept.full, kept.work, job.reading);
      const edges = edgeColours(kept.print, job.reading);
      console.info(`print photo: ${Math.round(performance.now() - started)} ms`);
      const { width, height, data } = kept.print, image = await createImageBitmap(new ImageData(data, width, height));
      send({ type: "print-photo", image, edges }, [image, edges.data.buffer]);
    } else if (job.type === "print") {
      // The print as a flat texture, only for a download (GLB): the viewer projects the photo itself.
      const kept = photos.get(job.photo), print = projectPrint(kept.print ?? kept.full, job.reading);
      send({ type: "print", print }, [print.data.buffer]);
    } else if (job.type === "shade") {
      // The baked shading for a mesh already shown plain: only its light per vertex.
      const { mesh } = buildMesh(job.mug, { longestMm: job.longestMm });
      send({ type: "shaded", light: mesh.light }, [mesh.light.buffer]);
    } else if (job.type === "solid") {
      // A print file: body and handle unioned into one sealed solid (solid.js, with manifold),
      // as 3MF or STL. Manifold (~0.6 MB) loads on the first print download, never before.
      manifold ??= import(new URL("vendor/manifold-3d@3.5.4/manifold.js", self.name).href).then(async (m) => { const wasm = await m.default(); wasm.setup(); return wasm; });
      const solid = buildSolid(await manifold, job.mug, { longestMm: job.longestMm });
      const bytes = job.format === "3mf" ? to3mf(solid, job.mug) : toStl(solid);
      send({ type: "solid", bytes, report: { sizeMm: solid.report.sizeMm, triangles: solid.report.triangles, genus: solid.report.genus } }, [bytes.buffer]);
    } else if (job.type === "build") {
      progress("build")(0);
      const { mesh, report } = buildMesh(job.mug, { longestMm: job.longestMm, shade: !job.plain, plain: job.plain });
      const kept = job.photo ? photos.get(job.photo) : null, print = kept ? projectPrint(kept.print ?? kept.full, job.reading) : null;
      progress("shade")(1);
      const buffers = [mesh.position, mesh.normal, mesh.uv, mesh.light, mesh.region, mesh.shadow.data, print?.data];
      send({ type: "built", solid: { report }, mesh, print }, buffers.filter(Boolean).map((a) => a.buffer));
    }
  } catch (err) {
    send({ type: "error", message: err.message });
  }
};
