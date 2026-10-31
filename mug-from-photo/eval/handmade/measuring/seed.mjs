// A first reference read off the mask, for fit.mjs to refine: the same first step as reading a
// photo by hand on gridded crops, done row by row on the verified mask. Used for the
// references added on 2026-10-31 (photos/, masks/); every seed was then fitted and checked by
// eye on the check pictures, like the hand seeds of the first fifteen.
//
// Needs a reference.json with photo (file, mask, marks), camera.azimuthDeg (+90 handle right,
// -90 left) and realSize. From the mask (a distant camera):
//   tilt    from the rim's front edge (photo.marks "rim-front": where the outer wall meets the
//           lip at the front) and the outline's top (the rim's back): sin(tilt) = rim ellipse
//           height / width; or --tilt deg
//   axis    the middle of the rim's ends (its widest row above the rim-front mark)
//   scale   from the rim's width and the published rim diameter / height (realSize), so the
//           body has its real proportions from the start; without a rim diameter, from the
//           outline's bottom (the base's front); --rim-mm d gives a rim diameter the maker
//           doesn't publish (e.g. one from the saucer's published diameter and the photo's ratio)
//   profile the outline's half-width on the side without the handle at 12 heights (rows the
//           mask does not reach, under a saucer, keep the slope of the rows above)
//   handle  rays from the handle's hole out through the handle: the middle of each crossing is
//           a path point, its length the thickness
//
//   node mug-from-photo/eval/handmade/measuring/seed.mjs <id> [--tilt deg] [--axis x] [--rim-mm d] [--kind c|d|ear|loop|square]

import { loadRef, saveRef, loadPhoto } from "./context.js";

const args = process.argv.slice(2);
const id = args[0];
const opt = (n, d) => (args.includes(n) ? args[args.indexOf(n) + 1] : d);
const ref = loadRef(id);
const { W, H, mask, skip } = loadPhoto(ref, 1);
const side = ref.camera.azimuthDeg >= 0 ? 1 : -1;
const at = (x, y) => x >= 0 && y >= 0 && x < W && y < H && mask[y * W + x] === 1;

// Rows: the mask's leftmost and rightmost pixel.
const rows = [];
for (let y = 0; y < H; y++) {
  let l = -1, r = -1;
  for (let x = 0; x < W; x++) if (mask[y * W + x]) { if (l < 0) l = x; r = x; }
  rows.push(l < 0 ? null : [l, r]);
}
const top = rows.findIndex(Boolean), bottom = rows.length - 1 - [...rows].reverse().findIndex(Boolean);

// The rim: its ends are the widest row between the outline's top (the rim's back) and the
// rim-front mark, and the axis is their middle (the top rows alone sit off-centre when the
// camera rolls). Where the handle reaches that high, the free side's end is mirrored about
// the top rows' middle instead; --axis x gives it by hand (read off the rim's ends on a grid).
const topRows = rows.slice(top, top + Math.max(6, Math.round(0.08 * (bottom - top)))).filter(Boolean);
const axisTop = topRows.reduce((s, [l, r]) => s + (l + r) / 2, 0) / topRows.length;
const freeEdge = (y) => (rows[y] ? (side > 0 ? rows[y][0] : rows[y][1]) : null);
const front = (ref.photo.marks ?? []).find((m) => m.what === "rim-front");
const frontY = front ? front.at[1] : top + 0.3 * (bottom - top);
let rimRow = top;
for (let y = top; y <= frontY; y++) if (rows[y] && (rows[y][1] - rows[y][0]) > (rows[rimRow][1] - rows[rimRow][0])) rimRow = y;
const [rl, rr] = rows[rimRow];
const handleHigh = Math.abs((side > 0 ? rr : rl) - axisTop) > 1.15 * Math.abs(axisTop - (side > 0 ? rl : rr));
const axis = args.includes("--axis") ? Number(opt("--axis")) : handleHigh ? axisTop : (rl + rr) / 2;
const rimHalf = handleHigh || args.includes("--axis") ? Math.abs(axis - (side > 0 ? rl : rr)) : (rr - rl) / 2;
// The rim marks are read on the axis column: move them onto it.
for (const m of ref.photo.marks ?? []) if (/rim-front/.test(m.what)) m.at[0] = Math.round(axis);
const tilt = args.includes("--tilt") ? Number(opt("--tilt")) : front ? (Math.asin(Math.min(0.95, (front.at[1] - top) / (2 * rimHalf))) * 180) / Math.PI : 20;
const s = Math.sin((tilt * Math.PI) / 180), c = Math.cos((tilt * Math.PI) / 180);
const rimY = top + rimHalf * s;                   // the rim's centre row
const spec = ref.realSize ?? {};
const rimMm = Number(opt("--rim-mm", spec.rimDiameterMm ?? 0));
let scale, baseY;
if (rimMm && spec.heightMm) {
  scale = rimHalf / (rimMm / 2 / spec.heightMm);
  baseY = rimY + scale * c;
} else {
  const lowHalf = Math.abs(axis - freeEdge(bottom - 2));
  baseY = bottom - lowHalf * s;
  scale = (baseY - rimY) / c;
}
const rowOf = (h) => baseY - h * scale * c;
const valid = (y) => y >= top && y <= bottom && rows[Math.round(y)] && !skip[Math.round(y) * W + Math.round(axis)];

// Profile: 12 heights; rows the mask doesn't show keep the slope of the two lowest seen.
const hs = [0, 0.04, 0.1, 0.2, 0.3, 0.4, 0.5, 0.6, 0.7, 0.8, 0.9, 1];
const seen = hs.map((h) => {
  const y = Math.round(rowOf(Math.min(h, 0.985)));
  return valid(y) ? Math.abs(freeEdge(y) - axis) / scale : null;
});
seen[hs.length - 1] = rimHalf / scale;
const known = seen.map((r, i) => [hs[i], r]).filter(([, r]) => r !== null);
const [h1, r1] = known[0], [h2, r2] = known[1];
const outer = hs.map((h, i) => [seen[i] ?? Math.max(0.05, r1 + ((r2 - r1) * (h - h1)) / (h2 - h1)), h]);

// Handle: the hole is what is enclosed by the cup but not in the mask, on the handle's side.
let handle = null;
if (ref.handle !== null) {
  const hole = [];
  for (let y = top; y <= bottom; y++) {
    const e = freeEdge(y);
    if (e === null) continue;
    const bodyEdge = axis + side * Math.abs(axis - e);
    const [l, r] = rows[y];
    const far = side > 0 ? r : l;
    for (let x = Math.round(bodyEdge) + side * 2; (x - far) * side < 0; x += side) if (!at(x, y)) {
      let inside = false;
      for (let xx = x; (xx - far) * side <= 0; xx += side) if (at(xx, y)) { inside = true; break; }
      if (inside) hole.push([x, y]);
    }
  }
  if (hole.length > 20) {
    const cx = hole.reduce((a, p) => a + p[0], 0) / hole.length, cy = hole.reduce((a, p) => a + p[1], 0) / hole.length;
    const path = [], thick = [];
    for (let k = 0; k <= 12; k++) {
      const a = (-80 + (160 * k) / 12) * (Math.PI / 180);
      const dx = side * Math.cos(a), dy = Math.sin(a);
      let t0 = null, t1 = null;
      for (let t = 1; t < 0.8 * scale; t += 0.5) {
        const x = Math.round(cx + dx * t), y = Math.round(cy + dy * t);
        if (at(x, y)) { if (t0 === null) t0 = t; t1 = t; } else if (t0 !== null) break;
      }
      if (t0 === null) continue;
      const tm = (t0 + t1) / 2, x = cx + dx * tm, y = cy + dy * tm;
      path.push([Math.abs(x - axis) / scale, 0.5 + (((baseY + rowOf(1)) / 2 - y) / (scale * c))]);
      thick.push((t1 - t0) / scale);
    }
    // The joints: the first and last points moved onto the wall.
    const R = (h) => { const i = Math.max(1, outer.findIndex(([, hh]) => hh >= h)); const [ra, ha] = outer[i - 1], [rb, hb] = outer[i]; return ra + ((rb - ra) * (h - ha)) / (hb - ha); };
    const keep = path.filter((_, i) => i % 2 === 0 || i === path.length - 1);
    keep[0] = [R(keep[0][1] + 0.02), keep[0][1] + 0.02];
    keep[keep.length - 1] = [R(keep.at(-1)[1] - 0.02), keep.at(-1)[1] - 0.02];
    const mid = thick[Math.floor(thick.length / 2)] ?? 0.08;
    handle = {
      kind: opt("--kind", "c"),
      path: keep.reverse().map(([r, h]) => [r, h]),
      section: [0, 0.5, 1].map((sk) => ({ s: sk, thickness: mid * (sk === 0.5 ? 1 : 1.15), width: mid * 1.2, outer: 2.4, inner: 2.6 })),
      fillet: { top: 0.02, bottom: 0.02 },
    };
    if (handle.path[0][1] < handle.path.at(-1)[1]) handle.path.reverse();
  }
}

ref.camera = { elevationDeg: tilt, azimuthDeg: ref.camera.azimuthDeg, rollDeg: 0, distance: null, scale, target: [axis + 0.5, (baseY + rowOf(1)) / 2], targetHeight: 0.5 };
ref.body.outer = outer;
if (handle) ref.handle = handle;
saveRef(id, ref);
console.log(`${id}: tilt ${tilt.toFixed(1)}°, axis ${axis.toFixed(0)}${handleHigh ? " (from the top rows: the handle is as high as the rim)" : ""}, rim row ${rimRow}, scale ${scale.toFixed(1)} px per height, rim radius ${(rimHalf / scale).toFixed(3)}, base row ${baseY.toFixed(0)} (mask bottom ${bottom}), handle ${handle ? handle.path.length + " points" : "none"}`);
