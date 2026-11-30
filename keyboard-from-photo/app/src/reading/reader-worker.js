// The reader's worker: reads one's own photo off the page's thread, so the page keeps moving while
// it works. Gets a photo (a File) and the model's folder; loads the model once, on the GPU where
// it can (reader-net.js createReader), ahead of the first photo when the page asks it to warm up
// (at low priority): model.json and model.bin (training/reader/export-js.py), which the built site
// names by its content (model.json's "weights", publishing/build.mjs). Answers with what it read and the keyboard/1 description of it (describe.js). The photo never
// leaves the browser.
//
// Pass 2's letters (letters.js) on the same photo, when the page asks (a job with `letters`: the reader's corners, the
// expanded description's keys and the built case's size): their networks (models/pass-two/, export-js.py in
// training/keys) are fetched once a photo is read on WebGPU. A split board's job (`split`) is split-letters.js'.

import { describe } from "./describe.js";
import { createLetterNets, readPassTwo } from "./letters.js";
import { createReader, modelWeights, readPhoto } from "./reader-net.js";
import { readSplit } from "./split-letters.js";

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

let letterNets = null;
const loadLetters = (folder, priority = "auto") => (letterNets ??= (async () => {
  const base = new URL("../pass-two/", folder);
  const part = async (name) => {
    const r = await fetch(new URL(`${name}.json`, base), { priority });
    if (!r.ok) throw new Error(`${name}.json: ${r.status}`);
    const graph = await r.json();
    const b = await fetch(new URL(graph.weights ?? `${name}.bin`, base), { priority });
    if (!b.ok) throw new Error(`${name}.bin: ${b.status}`);
    return [graph, modelWeights(graph, await b.arrayBuffer())];
  };
  const [aligner, keys] = await Promise.all([part("aligner"), part("keys")]);
  return createLetterNets(...aligner, ...keys);
})().catch((err) => { letterNets = null; throw err; }));

// The photo's pixels as the reader's Python twin sees them (PIL: no colour management), upright. The last photo read
// is kept for its letters job, so a phone's photo is not decoded twice; the next photo takes its place.
let kept = null;
const named = (file) => `${file.name}|${file.size}|${file.lastModified}|${file.type}`;
async function pixels(file) {
  if (kept?.name === named(file)) return kept.image;
  kept = null;
  const image = await decode(file);
  kept = { name: named(file), image };
  return image;
}
async function decode(file) {
  const bitmap = await createImageBitmap(file, { colorSpaceConversion: "none", imageOrientation: "from-image" });
  const canvas = new OffscreenCanvas(bitmap.width, bitmap.height);
  const ctx = canvas.getContext("2d", { willReadFrequently: true });
  ctx.fillStyle = "#fff";                                    // a cut-out's clear pixels are white paper, not black
  ctx.fillRect(0, 0, canvas.width, canvas.height);
  ctx.drawImage(bitmap, 0, 0);
  bitmap.close();
  return ctx.getImageData(0, 0, canvas.width, canvas.height);
}

self.onmessage = async ({ data: { id, file, folder, warm, letters } }) => {
  if (warm) {
    loadReader(folder, "low").catch(() => {});                // the first photo tries again
    return;
  }
  if (letters) {
    try {
      const started = performance.now();
      const [nets, image] = await Promise.all([loadLetters(folder), pixels(file)]);
      const said = await (letters.split ? readSplit : readPassTwo)(nets, image, letters);
      const wantsPhoto = Boolean(said.camera && (Object.values(said.personal ?? {}).some((p) => p.photoPrint) || (said.caseDecals ?? []).length));
      let photo = null;
      const transfer = [];
      if (wantsPhoto) {
        const n = image.width * image.height, rgb = new Uint8Array(n * 3), src = image.data;
        for (let i = 0; i < n; i++) { rgb[i * 3] = src[i * 4]; rgb[i * 3 + 1] = src[i * 4 + 1]; rgb[i * 3 + 2] = src[i * 4 + 2]; }
        photo = { width: image.width, height: image.height, data: rgb };
        transfer.push(rgb.buffer);
      }
      kept = null;
      self.postMessage({ id, language: said.language, layoutRef: said.layoutRef ?? null, letters: said.letters.map((k) => [k.layoutMain, ...k.read.main]),
        accents: said.accents, legendColours: said.legendColours, isRainbowRgb: said.isRainbowRgb, refinedAlpha: said.refinedAlpha, refinedMod: said.refinedMod, refinedLegend: said.refinedLegend,
        personal: said.personal, controls: said.controls, mediaIcons: said.mediaIcons,
        missing: said.missing, stemColour: said.stemColour, caseColour: said.caseColour, extraBezelMm: said.extraBezelMm, caseDecals: said.caseDecals, halfRow: said.halfRow,
        camera: said.camera, photo, marks: said.marks, share: said.share, backend: nets.backend, times: said.times,
        ms: Math.round(performance.now() - started) }, transfer);
    } catch (err) {
      self.postMessage({ id, error: String(err?.message ?? err) });
    }
    return;
  }
  try {
    const started = performance.now();
    const [net, image] = await Promise.all([loadReader(folder), pixels(file)]);
    const reading = await readPhoto(net, image);
    const description = describe(reading.picked, reading.colours, net, net.run);
    if (net.backend === "webgpu") loadLetters(folder).catch(() => {});   // ahead of pass 2
    else kept = null;
    self.postMessage({ id, reading, description, run: net.run, backend: net.backend, ms: Math.round(performance.now() - started) });
  } catch (err) {
    self.postMessage({ id, error: String(err?.message ?? err) });
  }
};
