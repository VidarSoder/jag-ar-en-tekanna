// Real photos' tilt from the fit alone (no learned guess), with how sure it is: the free fit's
// tilt and error, the error pinned 8° either side (a sharp valley = one tilt explains the outline),
// and the cut-out's opening as an ellipse (minor/major = sin tilt), a second, independent vote.
// The rows feed pick-tilts.py, which writes real-tilts.json for train-reading.py --real-tilts.
//   node mug-from-photo/training/label-tilts.mjs <list.json: [{id, file, truth?}]> <shard> <shards> > rows.jsonl
// (shards: run several side by side; about 25 photos a minute on the M3's eight cores)
import { readFileSync } from "node:fs";
import { execFileSync } from "node:child_process";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";
const KEEP_FIT = 0.012; // pick-tilts.py's KEEP_FIT: the pinned reads only where a label could be kept
const P = join(dirname(fileURLToPath(import.meta.url)), "..");
const { pageRgba } = await import(`${P}/eval/browser-decode.mjs`);
const { fitToWorkSize, readWithCutout } = await import(`${P}/app/src/reading/photo-reader.js`);
const { createCutoutNet, cutOutParts, modelWeightsOf } = await import(`${P}/app/src/reading/cutout-net.js`);
const cg = JSON.parse(readFileSync(`${P}/app/models/cutout/model.json`, "utf8")), cb = readFileSync(`${P}/app/models/cutout/model.bin`);
const cut = createCutoutNet(cg, modelWeightsOf(cg, cb));
const [listFile, shard, shards] = [process.argv[2], +process.argv[3], +process.argv[4]];
const list = JSON.parse(readFileSync(listFile, "utf8")).filter((_, i) => i % shards === shard);
const deg = (r) => (Math.asin(r.camera.sinTilt) * 180) / Math.PI, rad = (d) => (d * Math.PI) / 180;
for (const ph of list) {
  const row = { id: ph.id, truth: ph.truth };
  try {
    const [W, H] = fitToWorkSize(...execFileSync("magick", ["identify", "-auto-orient", "-format", "%w %h", ph.file]).toString().split(" ").map(Number));
    const image = { width: W, height: H, data: pageRgba(ph.file, W, H) }, parts = cutOutParts(cut, image);
    const free = readWithCutout(image, parts.mask, { handle: parts.handle, opening: parts.opening });
    row.status = free.status;
    if (free.status === "mug") {
      const t = deg(free);
      Object.assign(row, { tilt: +t.toFixed(2), fit: +(100 * free.fitRms).toFixed(3), persp: +(free.camera.persp ?? 0).toFixed(3) });
      // pinned 8° either side (the hint pulls so hard nothing else can win)
      const pinned = (d) => { const r = readWithCutout(image, parts.mask, { handle: parts.handle, opening: parts.opening, hint: { tilt: rad(d), window: 2, pull: Infinity, above: 0, cup: 1 } }); return r.status === "mug" && r.method === "hinted" ? +(100 * r.fitRms).toFixed(3) : r.nearMiss ? +(100 * r.nearMiss.fitRms).toFixed(3) : 99; }; // 99: no mug there at all (the reader fell back to the free search)
      if (free.fitRms <= KEEP_FIT) { // (only where the label could be kept: the pinned reads are half the time)
        row.below = t - 8 >= 2 ? pinned(t - 8) : null;
        row.above = t + 8 <= 60 ? pinned(t + 8) : null;
      }
    }
    const o = parts.opening ? openingTilt(parts.opening, W, H) : null;
    if (o) Object.assign(row, { opening: +o.deg.toFixed(2), openingPx: o.n });
  } catch (err) { row.status = "error"; row.error = err.message; }
  console.log(JSON.stringify(row));
}

// An opening mask as an ellipse (second moments): minor/major axis ratio = sin tilt.
function openingTilt(open, W, H) {
  let n = 0, sx = 0, sy = 0;
  for (let i = 0; i < open.length; i++) if (open[i]) { n++; sx += i % W; sy += (i / W) | 0; }
  if (n < 50) return null;
  const mx = sx / n, my = sy / n;
  let xx = 0, yy = 0, xy = 0;
  for (let i = 0; i < open.length; i++) if (open[i]) { const dx = (i % W) - mx, dy = ((i / W) | 0) - my; xx += dx * dx; yy += dy * dy; xy += dx * dy; }
  const tr = (xx + yy) / n, det = (xx * yy - xy * xy) / n / n, d = Math.sqrt(Math.max((tr * tr) / 4 - det, 0));
  return { deg: (Math.asin(Math.min(Math.sqrt((tr / 2 - d) / (tr / 2 + d)), 1)) * 180) / Math.PI, n };
}
