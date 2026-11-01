// What the reading model must learn, exactly, for every synthetic photo: rebuilt from each
// scene's seed (scene.js), with the renderer's own camera (camera.js). Per photo: the true
// camera tilt, where the mug's base and rim centres land in the image (fractions of its
// width and height from the top left), the handle's direction relative to the camera, the
// image roll, the mug/1 itself, from version 3 on the catalog kind it was drawn as, and whether
// it is a close phone shot (scene.js, from seed 24000); from seed 28000, which real cup's wall it
// has (profile-bank.json), if any. -> data/synth/targets.jsonl
//
//   node mug-from-photo/training/synth/targets.mjs [--synth <dir>]
//
// --synth reads scenes.jsonl from, and writes targets.jsonl to, another folder than data/synth
// (a copy of the scenes elsewhere, when the drive that holds data/synth is away).

import { readFileSync, writeFileSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";
import { buildMesh } from "../../app/src/building/mesh.js";
import { kindOf, randomMug, randomScene, rng } from "./scene.js";
import { cameraOf, project } from "./camera.js";

const SYNTH = process.argv.includes("--synth") ? process.argv[process.argv.indexOf("--synth") + 1] : join(dirname(fileURLToPath(import.meta.url)), "..", "data", "synth");
const out = [];
for (const line of readFileSync(join(SYNTH, "scenes.jsonl"), "utf8").split("\n").filter(Boolean)) {
  const meta = JSON.parse(line), scene = randomScene(meta.seed);
  const mug = randomMug(rng(scene.mug.seed), scene.mug.version, scene.mug.bank ?? null, scene.mug.warp ?? null);
  let sizeMm;
  try {
    ({ sizeMm } = buildMesh(mug, { longestMm: 80, shade: false }).report);
  } catch (err) { // a mug the builder refuses at this size: its photo gets no targets, so no training
    console.warn(`${meta.id} skipped: ${err.message}`);
    continue;
  }
  const H = sizeMm.z, { vp } = cameraOf(scene.camera, H, Math.max(sizeMm.x, sizeMm.y) / 2);
  const c = scene.camera;
  out.push(JSON.stringify({ id: meta.id, tilt: c.tilt, handle: mug.handle ? [Math.cos(c.azimuth), Math.sin(c.azimuth)] : null, roll: c.roll, fov: c.fov,
    base: project(vp, [0, 0, 0]).map((v) => +v.toFixed(5)), rim: project(vp, [0, 0, H]).map((v) => +v.toFixed(5)),
    hidden: meta.hidden, studio: !!meta.studio, close: !!scene.close,
    // a mug with a real cup's wall is no longer the kind it was drawn as
    kind: scene.mug.version >= 3 && scene.mug.bank === undefined ? kindOf(rng(scene.mug.seed)).id : null, bank: scene.mug.bank ?? null, mug }));
}
writeFileSync(join(SYNTH, "targets.jsonl"), out.join("\n") + "\n");
console.log(out.length, "targets ->", join(SYNTH, "targets.jsonl"));
