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

import { asBytes, asJson, fetchAgain } from "../fetch-again.js";
import { describe } from "./describe.js";
import { createLetterNets, readPassTwo } from "./letters.js";
import { createReader, modelWeights, readPhoto } from "./reader-net.js";
import { readSplit } from "./split-letters.js";

const network = async (base, name, priority) => {
  const graph = await fetchAgain(new URL(`${name}.json`, base), asJson, { priority });
  const bin = await fetchAgain(new URL(graph.weights ?? `${name}.bin`, base), asBytes, { priority });
  return [graph, modelWeights(graph, bin)];
};

// Made once and kept, until they fail or the GPU is lost under them (a laptop that slept, a phone that ran out of
// memory): then made again for the next photo.
const once = (make) => {
  let made = null;
  return async (...how) => {
    const old = made;
    if (old && await old.then((net) => net.lost, () => true) && made === old) made = null;
    const mine = (made ??= make(...how));
    mine.catch(() => { if (made === mine) made = null; });
    return mine;
  };
};
const loadReader = once(async (folder, priority = "auto") => createReader(...await network(folder, "model", priority)));
const loadLetters = once(async (folder, priority = "auto") => {
  const base = new URL("../pass-two/", folder);
  const [aligner, keys] = await Promise.all([network(base, "aligner", priority), network(base, "keys", priority)]);
  return createLetterNets(...aligner, ...keys);
});

// The photo's pixels as the reader's Python twin sees them (PIL: no colour management), upright. The last photo read
// is kept for its letters job, so a phone's photo is not decoded twice; the next photo takes its place.
let kept = null;
const named = (file) => `${file.name}|${file.size}|${file.lastModified}|${file.type}`;
async function pixels(file) {
  if (kept && file.name && kept.name === named(file)) return kept.image;   // a shared photo's Blob has no name to know it by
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
      if (nets.backend !== "webgpu") throw new Error("pass 2 needs WebGPU");
      self.postMessage({ id, loaded: true });                // the page's wait for the answer starts here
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
    const vocab = { vocab: net.vocab, colourNames: net.colourNames, mechanism: net.mechanism, refForm: net.refForm, run: net.run };   // what describe() needs
    self.postMessage({ id, reading, description, vocab, run: net.run, backend: net.lost ? "javascript" : net.backend, ms: Math.round(performance.now() - started) });
  } catch (err) {
    self.postMessage({ id, error: String(err?.message ?? err) });
  }
};
