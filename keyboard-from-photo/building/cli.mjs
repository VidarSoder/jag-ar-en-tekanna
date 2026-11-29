// The keyboard builder from the command line: the page's own builder (app/src/building/), for
// everything outside the page (the references, the examples, the standard keyboard, the synthetic
// photos, reading a photo, the tests). One process takes any number of jobs, one JSON object per
// line on stdin, and answers each with one line on stdout, in order, so a caller keeps it open for
// thousands of builds (builder.py does).
//
//   node keyboard-from-photo/building/cli.mjs < jobs.jsonl
//
// Jobs (every path absolute or relative to the working directory):
//   { "op": "build", "description": {...} | "descriptionPath": "...",
//     "glb": "out.glb",                 the GLB (optional)
//     "desk": true,                     on the gaming desk (app/scene/setting.glb)
//     "keep": ["case", "key:"],         a static GLB of only these parts (no outlines, no animation)
//     "cleanSides": true,               the caps' sides in their plain colour (the examples, the standard keyboard)
//     "finish": "matte", "metal": false,  the case's finish (default: the description's), metallic shell
//     "photo": { "rgb": "photo.rgb", "width": W, "height": H }, "camera": {...},   decals and
//                                       special caps from the photo (RGB bytes, rows top first)
//     "mesh": "out.mesh",               the triangles, for a caller that draws them (builder.py reads it)
//     "atlas": "out.png",               the legend atlas
//     "parts": true }                   the build's parts (keys, switches, case, ...) and its input
//                                       (ref: toRef's, without photo and camera) in the answer
//   { "op": "ref", "description": {...} }      -> { "ref" }: the builder's input (toRef), no build
//   { "op": "expand", "description": {...} }   -> { "description", "origin" }
//   { "op": "keyColours", "description": {...}, "key": {...} }   -> { "colours": [cap, legend] }
//   { "op": "merge", "glbPath": "in.glb", "glb": "out.glb" }   a built keyboard put on the desk
//   { "op": "describe", "picked": {...}, "colours": {...}, "run": "r3" }   -> { "description" }
// Every answer has "ok" (and "error" when false) and the job's "id" if it gave one.

import { existsSync, readFileSync, writeFileSync } from "node:fs";
import { createInterface } from "node:readline";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";
import { buildAll, FAMILY_FILES, FONT_FILES, ICON_FILES, JAPANESE_FILE, makeKit } from "../app/src/building/build-keyboard.js";
import { expand, keyColours, keyGrid, toRef } from "../app/src/building/from-description.js";
import { INTERNALS } from "../app/src/building/glb.js";
import { mergeSetting } from "../app/src/building/merge-setting.js";
import { describe } from "../app/src/reading/describe.js";

const PART = join(dirname(fileURLToPath(import.meta.url)), "..");
const json = (path) => JSON.parse(readFileSync(path, "utf8"));
const bytes = (path) => { const b = readFileSync(path); return b.buffer.slice(b.byteOffset, b.byteOffset + b.length); };

const LAYOUTS = join(PART, "description", "layouts");
// The owner's catalogue's QMK layouts (make-catalog-layouts.py) beside the standard ones, for the synthetic
// photos: a description names one by its layout.ref and gets its language's legends; the page never loads them.
const CATALOG = join(LAYOUTS, "catalog-layouts.json");
const catalog = existsSync(CATALOG) ? Object.entries(json(CATALOG).layouts).map(([ref, entry]) => [ref, entry.keys]) : [];
const FONTS = join(PART, "app", "src", "building", "data", "fonts");
const kit = await makeKit({
  profiles: json(join(PART, "description", "keycap-profiles.json")), mechanisms: json(join(PART, "description", "mechanisms.json")),
  layouts: { ...json(join(LAYOUTS, "layouts.json")).layouts, ...Object.fromEntries(catalog) }, legends: json(join(LAYOUTS, "legends.json")), products: json(join(LAYOUTS, "products.json")),
  fonts: FONT_FILES.map((f) => bytes(join(FONTS, f))), japanese: bytes(join(FONTS, JAPANESE_FILE)),
  extra: { families: Object.fromEntries(Object.entries(FAMILY_FILES).map(([k, f]) => [k, bytes(join(FONTS, f))])),
    icons: Object.fromEntries(Object.entries(ICON_FILES).map(([k, f]) => [k, bytes(join(FONTS, f))])), names: json(join(FONTS, "icons.json")) },
  setting: new Uint8Array(readFileSync(join(PART, "app", "scene", "setting.glb"))),
});
const vocab = json(join(PART, "training", "reader", "vocab.json"));

// The triangles as one binary file: a JSON header's length (uint32), the header (count, materials,
// groups, and the plain colour of each material that has one: the inside's and the knobs'), then per triangle 9 float32 corner coordinates (mm, z up), per triangle 6 float32 uv,
// a uint16 material, a uint32 group and an int32 key (-1: none), each array in turn.
function meshFile(mesh) {
  const count = mesh.m.length;
  const materials = [...new Set(mesh.m)], groups = [...new Set(mesh.g)];
  const mi = new Map(materials.map((m, i) => [m, i])), gi = new Map(groups.map((g, i) => [g, i]));
  const colours = Object.fromEntries(materials.filter((m) => INTERNALS[m] || m.startsWith("int:#")).map((m) => [m, INTERNALS[m]?.[0] ?? m.slice(4)]));
  const header = Buffer.from(JSON.stringify({ count, materials, groups, colours }));
  const pad = (4 - ((4 + header.length) % 4)) % 4;
  const head = Buffer.alloc(4 + header.length + pad, 0x20);
  head.writeUInt32LE(header.length + pad, 0);
  header.copy(head, 4);
  return Buffer.concat([head, Buffer.from(Float32Array.from(mesh.p).buffer), Buffer.from(Float32Array.from(mesh.uv).buffer),
    Buffer.from(Uint16Array.from(mesh.m, (m) => mi.get(m)).buffer), Buffer.from(Uint32Array.from(mesh.g, (g) => gi.get(g)).buffer),
    Buffer.from(Int32Array.from(mesh.k).buffer)]);
}

async function run(job) {
  if (job.op === "expand") {
    const [description, origin] = expand(job.description, kit.library);
    return { description, origin };
  }
  if (job.op === "describe") return { description: describe(job.picked, job.colours, vocab, job.run) };
  if (job.op === "keyColours") return { colours: keyColours(job.description, job.key) };
  if (job.op === "ref") {
    const { photo, camera, ...ref } = toRef(job.description, kit.library);
    return { ref, keyGrid: keyGrid(ref.keyboard.keys) };
  }
  if (job.op === "merge") {
    writeFileSync(job.glb, await mergeSetting(new Uint8Array(readFileSync(job.glbPath)), kit.setting, kit.fonts));
    return {};
  }
  if (job.op !== "build") throw new Error(`unknown op ${job.op}`);
  const description = job.description ?? json(job.descriptionPath);
  const photo = job.photo ? { width: job.photo.width, height: job.photo.height, data: new Uint8Array(readFileSync(job.photo.rgb)) } : null;
  const { ref, built, atlasPng, glb } = await buildAll(description, kit, { caseFinish: job.finish ?? null, metal: !!job.metal, photo,
    camera: job.camera ?? null, desk: !!job.desk, keep: job.keep ?? null, cleanSides: !!job.cleanSides });
  if (job.glb) writeFileSync(job.glb, glb);
  if (job.mesh) writeFileSync(job.mesh, meshFile(built.mesh));
  if (job.atlas) writeFileSync(job.atlas, atlasPng);
  const answer = { bytes: glb.length };
  if (job.parts) {
    const { skinImage, ink, lines, ...parts } = built.parts;
    const { photo: _p, camera: _c, ...input } = ref;
    answer.parts = { ...parts, keyGrid: keyGrid(ref.keyboard.keys) };
    answer.ref = input;
  }
  return answer;
}

const out = (line) => new Promise((resolve) => (process.stdout.write(`${line}\n`) ? resolve() : process.stdout.once("drain", resolve)));
for await (const line of createInterface({ input: process.stdin, crlfDelay: Infinity })) {
  if (!line.trim()) continue;
  let job = {};
  try {
    job = JSON.parse(line);
    await out(JSON.stringify({ id: job.id, ok: true, ...(await run(job)) }));
  } catch (err) {
    await out(JSON.stringify({ id: job.id, ok: false, error: String(err?.stack ?? err) }));
  }
}
