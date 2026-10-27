// Read glaze colours off the photo by hand: for each named spot (a disc picked by eye on a
// part of the surface that faces the camera and is neither in shadow nor in a highlight),
// the median colour, and the median of its 40-80 % brightness band (shading and specks
// trimmed away). The spots and the colours chosen from them go into reference.json
// (surface.seen.spots and surface.*).
//
//   node mug-from-photo/eval/handmade/measuring/colours.mjs <id> name:x,y,r [name:x,y,r ...]
//   node mug-from-photo/eval/handmade/measuring/colours.mjs <id>        (re-reads surface.seen.spots)
//   --show out.png draws the spots on the photo, to check where they fell.

import { execFileSync } from "node:child_process";
import { join } from "node:path";
import { loadRef, loadPhoto, PART } from "./context.js";

const argv = process.argv.slice(2);
const show = argv.includes("--show") ? argv.splice(argv.indexOf("--show"), 2)[1] : null;
const [id, ...spec] = argv;
const ref = loadRef(id);
const photo = loadPhoto(ref, 1);
const spots = spec.length ? spec.map((s) => { const [name, v] = s.split(":"); const [x, y, r] = v.split(",").map(Number); return { name, at: [x, y], r }; }) : ref.surface.seen?.spots ?? [];
const hex = (c) => "#" + c.map((v) => Math.round(v).toString(16).padStart(2, "0")).join("");
for (const s of spots) {
  const px = [];
  for (let y = Math.floor(s.at[1] - s.r); y <= s.at[1] + s.r; y++) for (let x = Math.floor(s.at[0] - s.r); x <= s.at[0] + s.r; x++) {
    if ((x - s.at[0]) ** 2 + (y - s.at[1]) ** 2 > s.r * s.r || x < 0 || y < 0 || x >= photo.W || y >= photo.H) continue;
    const i = (y * photo.W + x) * 4;
    px.push([photo.rgba[i], photo.rgba[i + 1], photo.rgba[i + 2]]);
  }
  const lum = (c) => 0.2126 * c[0] + 0.7152 * c[1] + 0.0722 * c[2];
  px.sort((a, b) => lum(a) - lum(b));
  const med = (list) => [0, 1, 2].map((k) => { const v = list.map((c) => c[k]).sort((a, b) => a - b); return v[Math.floor(v.length / 2)]; });
  const band = px.slice(Math.floor(px.length * 0.4), Math.ceil(px.length * 0.8));
  console.log(`${s.name.padEnd(12)} at [${s.at.join(", ")}] r ${s.r}: median ${hex(med(px))}  lit band ${hex(med(band))}  (${px.length} px)`);
}

if (show) {
  const draw = spots.flatMap((s) => ["-stroke", "magenta", "-strokewidth", "2", "-fill", "none", "-draw", `circle ${s.at[0]},${s.at[1]} ${s.at[0] + s.r + 3},${s.at[1]}`, "-stroke", "none", "-fill", "magenta", "-annotate", `+${s.at[0] + s.r + 5}+${s.at[1]}`, s.name]);
  execFileSync("magick", [join(PART, ref.photo.file), "-auto-orient", "-font", "/System/Library/Fonts/Helvetica.ttc", "-pointsize", "22", ...draw, "-resize", "1000x1000>", show]);
}
