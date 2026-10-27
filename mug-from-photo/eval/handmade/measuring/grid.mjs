// A crop of a photo with a labelled pixel grid (in the photo's own pixels), for reading
// positions off by eye while measuring. Optionally the verified mask's outline on top.
//
//   node mug-from-photo/eval/handmade/measuring/grid.mjs <photo> <out.png> [x0 y0 x1 y1] [--step 20] [--mask m.png] [--zoom 2]

import { execFileSync } from "node:child_process";
import { imageSize } from "../viewing/images.js";

const a = process.argv.slice(2);
const opt = (n, d) => (a.includes(n) ? a[a.indexOf(n) + 1] : d);
const [photo, out] = a;
const [w, h] = imageSize(photo);
const nums = a.slice(2).filter((v, i, all) => /^\d+$/.test(v) && !["--step", "--zoom"].includes(all[i - 1])).map(Number);
const [x0, y0, x1, y1] = nums.length === 4 ? nums : [0, 0, w, h];
const step = Number(opt("--step", 20)), zoom = Number(opt("--zoom", 2));
const mask = opt("--mask", null);
const draw = [];
for (let x = Math.ceil(x0 / step) * step; x <= x1; x += step) {
  const X = (x - x0) * zoom, major = x % (step * 5) === 0;
  draw.push("-stroke", major ? "rgba(255,0,0,0.75)" : "rgba(0,160,255,0.45)", "-draw", `line ${X},0 ${X},${(y1 - y0) * zoom}`);
  if (major) draw.push("-stroke", "none", "-fill", "red", "-annotate", `+${X + 2}+12`, String(x));
}
for (let y = Math.ceil(y0 / step) * step; y <= y1; y += step) {
  const Y = (y - y0) * zoom, major = y % (step * 5) === 0;
  draw.push("-stroke", major ? "rgba(255,0,0,0.75)" : "rgba(0,160,255,0.45)", "-draw", `line 0,${Y} ${(x1 - x0) * zoom},${Y}`);
  if (major) draw.push("-stroke", "none", "-fill", "red", "-annotate", `+2+${Y - 2}`, String(y));
}
const base = ["(", photo, "-auto-orient", "-crop", `${x1 - x0}x${y1 - y0}+${x0}+${y0}`, "+repage"];
if (mask) base.push("(", mask, "-crop", `${x1 - x0}x${y1 - y0}+${x0}+${y0}`, "+repage", "-morphology", "EdgeIn", "Diamond:2", "-colorspace", "sRGB", "-type", "TrueColor", "-fill", "lime", "-opaque", "white", "-transparent", "black", ")", "-composite");
base.push(")");
execFileSync("magick", [...base, "-filter", "point", "-resize", `${zoom * 100}%`, "-font", "/System/Library/Fonts/Helvetica.ttc", "-pointsize", "12", "-strokewidth", "1", ...draw, out]);
