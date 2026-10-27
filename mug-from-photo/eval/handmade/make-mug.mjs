// Build a reference mug's outputs from its measured description (mugs/<id>/reference.json):
//   model.glb       the reference model (watertight, smooth normals, glaze per region, real size)
//   mug1.json       the closest mug/1, and what mug/1 could not hold
//   overlay.png     the photo with our model's edges (magenta: outline, rim, handle) and the
//                   verified mask's outline (green)
//   compare.png     photo | our model rendered through the measured camera | silhouettes
//                   (grey both, magenta ours only, green the photo's only)
//   turntable.png   eight views of the model
//   check.json      silhouette IoU against the mask, the hand marks' residuals, sizes
//
//   node mug-from-photo/eval/handmade/make-mug.mjs [ids...]     (default: all ten)

import { writeFileSync, statSync } from "node:fs";
import { join } from "node:path";
import { execFileSync } from "node:child_process";
import { buildReference } from "./building/model.js";
import { toGlb, regionColour, hexRgb } from "./building/glb.js";
import { toMug1 } from "./building/to-mug1.js";
import { rasterize, silhouette, shade, featureEdges } from "./viewing/raster.js";
import { writePng } from "./viewing/images.js";
import { IDS, MUGS, loadRef, loadPhoto, iou } from "./measuring/context.js";

const ids = process.argv.slice(2).length ? process.argv.slice(2) : IDS;
const FONT = "/System/Library/Fonts/Helvetica.ttc";

for (const id of ids) {
  const started = performance.now();
  const ref = loadRef(id), dir = join(MUGS, id);
  const model = await buildReference(ref, { segments: 160, tolerance: 2.5e-4, handleSteps: 200, handleSides: 40 });
  const glb = toGlb(model, ref);
  writeFileSync(join(dir, "model.glb"), glb);
  const { mug, lost } = toMug1(ref);
  writeFileSync(join(dir, "mug1.json"), JSON.stringify({ about: `The closest mug/1 to the reference ${id} (building/to-mug1.js). 'lost': what mug/1 cannot hold.`, mug, lost }, null, 2) + "\n");

  // Through the measured camera, at the photo's size.
  const photo = loadPhoto(ref, 1);
  const { W, H } = photo;
  const buf = rasterize(model, ref.camera, W, H);
  const sil = silhouette(buf);
  const score = photo.mask ? iou(sil, photo.mask, photo.skip) : null;
  const colourOf = (r) => hexRgb(regionColour(ref, r)).map((c) => c * 255);

  // Overlay: edges on the photo, then scaled to 900 px on the long side.
  const edges = featureEdges(buf);
  const over = Uint8ClampedArray.from(photo.rgba);
  const isEdge = (m, i) => m[i] && (!m[i - 1] || !m[i + 1] || !m[i - W] || !m[i + W]);
  const thick = (i, c) => { for (const j of [i, i + 1, i + W, i + W + 1]) over.set(c, j * 4); };
  for (let y = 1; y < H - 2; y++) for (let x = 1; x < W - 2; x++) {
    const i = y * W + x;
    if (photo.mask && isEdge(photo.mask, i)) thick(i, [20, 230, 90, 255]);
    if (edges[i]) thick(i, [255, 40, 220, 255]);
  }
  const small = ["-resize", "800x800>", "-colors", "256"];
  writePng(join(dir, "overlay.png"), over, W, H, small);

  // Compare: three panels.
  const rendered = shade(rasterize(model, ref.camera, W, H, { supersample: 2 }), colourOf, { photo: null, background: [236, 234, 230] });
  const tmp = join(dir, ".tmp");
  writePng(tmp + "-render.png", rendered, W * 2, H * 2, ["-resize", "50%"]);
  const diff = new Uint8ClampedArray(W * H * 4);
  for (let i = 0; i < W * H; i++) {
    const m = photo.mask?.[i], o = sil[i];
    diff.set(photo.skip[i] ? [200, 200, 230, 255] : o && m ? [150, 150, 150, 255] : o ? [255, 40, 220, 255] : m ? [20, 200, 90, 255] : [255, 255, 255, 255], i * 4);
  }
  writePng(tmp + "-diff.png", diff, W, H);
  writePng(tmp + "-photo.png", photo.rgba, W, H);
  execFileSync("magick", ["montage", "-font", FONT, tmp + "-photo.png", tmp + "-render.png", tmp + "-diff.png", "-resize", "400x400>", "-geometry", "+4+4", "-tile", "3x", join(dir, "compare.png")]);

  // Turntable: eight views around and from above and below, on a light background.
  const views = [[18, 90], [18, 45], [18, 0], [18, -45], [18, -90], [18, 180], [55, 60], [-12, 120]];
  const tiles = [];
  for (const [el, az] of views) {
    const b = rasterize(model, { elevationDeg: el, azimuthDeg: az, rollDeg: 0, distance: 7, scale: 190, target: [240, 240], targetHeight: 0.5 }, 480, 480, { supersample: 2 });
    const f = `${tmp}-turn-${tiles.length}.png`;
    writePng(f, shade(b, colourOf), b.W, b.H, ["-resize", "50%"]);
    tiles.push(f);
  }
  execFileSync("magick", ["montage", "-font", FONT, ...tiles, "-geometry", "+0+0", "-tile", "4x", join(dir, "turntable.png")]);
  execFileSync("sh", ["-c", `rm -f '${tmp}'-*.png`]);

  const check = {
    iou: score === null ? null : +score.toFixed(4),
    mask: ref.photo.mask,
    triangles: model.indices.length / 3,
    glbBytes: statSync(join(dir, "model.glb")).size,
    heightMm: ref.realSize?.heightMm ?? null,
  };
  writeFileSync(join(dir, "check.json"), JSON.stringify(check, null, 2) + "\n");
  console.log(`${id.padEnd(20)} IoU ${score === null ? "-" : (100 * score).toFixed(2) + "%"}  ${check.triangles} triangles  GLB ${(check.glbBytes / 1024).toFixed(0)} kB  ${((performance.now() - started) / 1000).toFixed(0)} s`);
}
