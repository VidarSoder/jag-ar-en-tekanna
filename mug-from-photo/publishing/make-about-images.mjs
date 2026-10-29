// The pictures for the "Hur funkar det" page's steps: one example photo, read exactly as the
// app reads it (read-mug.js, the shipped cut-out model), shown at each step. Nothing is drawn
// by hand: the cut-out is the model's mask, the outlines are the fit's, the clay mug is the
// built mesh, and the last picture is the app itself. -> app/about/*.webp, about/steps.json
//
//   node mug-from-photo/publishing/make-about-images.mjs [example id]
//   (the last picture needs the app served: python3 mug-from-photo/dev-server.py 4817, or APP_URL)

import { execFileSync } from "node:child_process";
import { mkdirSync, readFileSync, rmSync, writeFileSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";
import { fitToWorkSize } from "../app/src/reading/photo-reader.js";
import { readMug } from "../app/src/reading/read-mug.js";
import { createCutoutNet, modelWeightsOf } from "../app/src/reading/cutout-net.js";
import { drawOutline } from "../app/src/reading/body-fit.js";
import { buildMesh } from "../app/src/building/mesh.js";

const HERE = dirname(fileURLToPath(import.meta.url));
const APP = join(HERE, "..", "app"), OUT = join(APP, "about");
const ID = process.argv[2] ?? "metal-handle-right";
const KETCHUP = [217, 65, 43], MUSTARD = [242, 193, 78];
mkdirSync(OUT, { recursive: true });

const example = JSON.parse(readFileSync(join(APP, "examples/manifest.json"), "utf8")).find((e) => e.id === ID);
const photoPath = join(APP, "examples", example.file);
const [w0, h0] = execFileSync("magick", ["identify", "-auto-orient", "-format", "%w %h", photoPath]).toString().split(" ").map(Number);
const [W, H] = fitToWorkSize(w0, h0);
const raw = execFileSync("magick", [photoPath, "-auto-orient", "-resize", `${W}x${H}!`, "-depth", "8", "rgba:-"], { maxBuffer: 1 << 26 });
const photo = new Uint8ClampedArray(raw.buffer, raw.byteOffset, raw.length);
const bin = readFileSync(join(APP, "models/cutout/model.bin"));
const net = (() => { const g = JSON.parse(readFileSync(join(APP, "models/cutout/model.json"), "utf8")); return createCutoutNet(g, modelWeightsOf(g, bin)); })();
const reading = readMug({ width: W, height: H, data: photo }, net);
if (reading.status !== "mug") throw new Error(`${ID} is not read as a mug: ${reading.message}`);
const { camera: c, mug, mask } = reading;

// An RGBA picture to WebP (alpha kept).
function save(name, rgba, w = W, h = H) {
  const tmp = join(OUT, `${name}.rgba`);
  writeFileSync(tmp, Buffer.from(rgba.buffer, rgba.byteOffset, rgba.length));
  execFileSync("magick", ["-size", `${w}x${h}`, "-depth", "8", `rgba:${tmp}`, "-quality", "80", "-define", "webp:alpha-quality=90", join(OUT, `${name}.webp`)]);
  rmSync(tmp);
}
const dimmed = (k, keep = () => false) => {
  const out = new Uint8ClampedArray(photo);
  for (let i = 0; i < W * H; i++) if (!keep(i)) for (let j = 0; j < 3; j++) out[i * 4 + j] = photo[i * 4 + j] * k + 18 * (1 - k);
  return out;
};
const dot = (img, x, y, r, rgb, alpha = 1) => {
  for (let yy = Math.floor(y - r); yy <= y + r; yy++) for (let xx = Math.floor(x - r); xx <= x + r; xx++) {
    if (xx < 0 || yy < 0 || xx >= W || yy >= H || (xx - x) ** 2 + (yy - y) ** 2 > r * r) continue;
    const i = (yy * W + xx) * 4;
    for (let j = 0; j < 3; j++) img[i + j] = img[i + j] * (1 - alpha) + rgb[j] * alpha;
  }
};
const line = (img, pts, r, rgb, alpha = 1, dash = 0) => {
  let run = 0;
  for (let k = 0; k < pts.length - 1; k++) {
    const [ax, ay] = pts[k], [bx, by] = pts[k + 1], n = Math.max(1, Math.ceil(Math.hypot(bx - ax, by - ay) * 2));
    for (let j = 0; j < n; j++, run++) if (!dash || Math.floor(run / dash) % 2 === 0) dot(img, ax + ((bx - ax) * j) / n, ay + ((by - ay) * j) / n, r, rgb, alpha);
  }
};

// 1. The photo, at the size it is read.
save("1-photo", photo);

// 2. The cut-out: the model's mask; the rest dimmed, its edge drawn.
const cut = dimmed(0.22, (i) => mask[i]);
for (let y = 1; y < H - 1; y++) for (let x = 1; x < W - 1; x++) {
  const i = y * W + x;
  if (mask[i] && (!mask[i - 1] || !mask[i + 1] || !mask[i - W] || !mask[i + W])) dot(cut, x, y, 1.2, KETCHUP);
}
save("2-cutout", cut);

// 3. The shape: the fitted body's outline, the axis, the rim and base ellipses.
const rows = Array.from({ length: H }, (_, y) => y);
const tilt = Math.asin(c.sinTilt);
const { width } = drawOutline({ tilt, persp: c.persp, near: c.near || 0, baseY: c.baseY, heightPx: c.heightPx, profile: mug.body.profile }, rows, []);
const shape = dimmed(0.45);
const left = [], right = [];
for (let y = 0; y < H; y++) if (width[y] > 0) { left.push([c.axis - width[y], y]); right.push([c.axis + width[y], y]); }
const ellipse = (cy, r, half = 0) => Array.from({ length: 73 }, (_, k) => { const a = half ? Math.PI * (k / 72) : (2 * Math.PI * k) / 72; return [c.axis + r * Math.cos(a), cy + r * c.sinTilt * Math.sin(a)]; });
const P = mug.body.profile;
line(shape, ellipse(c.rimY, P[P.length - 1] * c.heightPx), 1.1, [255, 255, 255], 0.9);
line(shape, ellipse(c.baseY, P[0] * c.heightPx, 1), 1.1, [255, 255, 255], 0.9);
line(shape, left, 1.4, [255, 255, 255]);
line(shape, right, 1.4, [255, 255, 255]);
line(shape, [[c.axis, c.rimY - 12], [c.axis, c.baseY + 12]], 0.8, MUSTARD, 0.9, 6);
for (let k = 0; k < P.length; k++) { // the 16 profile points, on the plain side
  const y = c.baseY - (k / (P.length - 1)) * (c.baseY - c.rimY);
  dot(shape, c.axis - c.handleSide * P[k] * c.heightPx, y, 2.6, KETCHUP);
}
save("3-shape", shape);

// 4. The handle: what sticks out beyond the body, and the smooth curve fitted to it.
const bodyW = (y) => width[Math.min(Math.max(Math.round(y), 0), H - 1)];
const toImage = ([out, h]) => { const y = c.baseY - h * (c.baseY - c.rimY); return [c.axis + c.handleSide * (bodyW(y) + out * c.heightPx), y]; };
const handle = dimmed(0.3, (i) => { const x = i % W, y = (i - x) / W; return mask[i] && c.handleSide * (x - c.axis) > bodyW(y) + 2; });
if (mug.handle) {
  const pts = mug.handle.path.map(toImage), curve = [];
  for (let k = 0; k < pts.length - 1; k++) {
    const p0 = pts[Math.max(k - 1, 0)], p1 = pts[k], p2 = pts[k + 1], p3 = pts[Math.min(k + 2, pts.length - 1)];
    for (let j = 0; j < 16; j++) {
      const t = j / 16, t2 = t * t, t3 = t2 * t;
      curve.push([0, 1].map((d) => 0.5 * (2 * p1[d] + (-p0[d] + p2[d]) * t + (2 * p0[d] - 5 * p1[d] + 4 * p2[d] - p3[d]) * t2 + (-p0[d] + 3 * p1[d] - 3 * p2[d] + p3[d]) * t3)));
    }
  }
  curve.push(pts[pts.length - 1]);
  line(handle, curve, (mug.handle.thickness * c.heightPx) / 2, MUSTARD, 0.45);
  line(handle, curve, 1.3, [255, 255, 255]);
  for (const p of pts) dot(handle, p[0], p[1], 3, KETCHUP);
}
save("4-handle", handle);

// 5. The 3D model, bare: the built mesh, flat-shaded so its facets show, seen from the
// photo's angle (a small rasteriser with a depth buffer).
const { mesh, report } = buildMesh(mug);
const S = 520, img = new Uint8ClampedArray(S * S * 4), depth = new Float32Array(S * S).fill(Infinity);
const pos = mesh.position, cosT = Math.cos(tilt), sinT = Math.sin(tilt);
const view = (k) => { const x = pos[k] * c.handleSide, y = pos[k + 1], z = pos[k + 2]; return [x, y * sinT + z * cosT, y * cosT - z * sinT]; };
let lo = [Infinity, Infinity], hi = [-Infinity, -Infinity];
for (let k = 0; k < pos.length; k += 3) { const [x, y] = view(k); lo = [Math.min(lo[0], x), Math.min(lo[1], y)]; hi = [Math.max(hi[0], x), Math.max(hi[1], y)]; }
const scale = (S * 0.84) / Math.max(hi[0] - lo[0], hi[1] - lo[1]), ox = S / 2 - ((lo[0] + hi[0]) / 2) * scale, oy = S / 2 + ((lo[1] + hi[1]) / 2) * scale;
const light = [-0.45, 0.55, -0.7], ll = Math.hypot(...light), clay = [222, 205, 182];
for (let k = 0; k < pos.length; k += 9) {
  const v = [view(k), view(k + 3), view(k + 6)];
  const e1 = [0, 1, 2].map((d) => v[1][d] - v[0][d]), e2 = [0, 1, 2].map((d) => v[2][d] - v[0][d]);
  const n = [e1[1] * e2[2] - e1[2] * e2[1], e1[2] * e2[0] - e1[0] * e2[2], e1[0] * e2[1] - e1[1] * e2[0]], nl = Math.hypot(...n) || 1;
  const lambert = Math.abs((n[0] * light[0] + n[1] * light[1] + n[2] * light[2]) / nl / ll);
  const shade = 0.35 + 0.65 * lambert;
  const s = v.map(([x, y, z]) => [ox + x * scale, oy - y * scale, z]);
  const x0 = Math.max(0, Math.floor(Math.min(s[0][0], s[1][0], s[2][0]))), x1 = Math.min(S - 1, Math.ceil(Math.max(s[0][0], s[1][0], s[2][0])));
  const y0 = Math.max(0, Math.floor(Math.min(s[0][1], s[1][1], s[2][1]))), y1 = Math.min(S - 1, Math.ceil(Math.max(s[0][1], s[1][1], s[2][1])));
  const area = (s[1][0] - s[0][0]) * (s[2][1] - s[0][1]) - (s[2][0] - s[0][0]) * (s[1][1] - s[0][1]);
  if (Math.abs(area) < 1e-9) continue;
  for (let y = y0; y <= y1; y++) for (let x = x0; x <= x1; x++) {
    const px = x + 0.5, py = y + 0.5;
    const a = ((s[1][0] - px) * (s[2][1] - py) - (s[2][0] - px) * (s[1][1] - py)) / area;
    const b = ((s[2][0] - px) * (s[0][1] - py) - (s[0][0] - px) * (s[2][1] - py)) / area;
    const g = 1 - a - b;
    if (a < 0 || b < 0 || g < 0) continue;
    const z = a * s[0][2] + b * s[1][2] + g * s[2][2], i = y * S + x;
    if (z >= depth[i]) continue;
    depth[i] = z;
    img.set([clay[0] * shade, clay[1] * shade, clay[2] * shade, 255], i * 4);
  }
}
save("5-model", img, S, S);

// 6. The finished mug, as the app shows it (glaze, shading, the print, the table's shadow).
// The example is clicked by its label, as the page names it. APP_URL: where the app is served.
const shot = join(OUT, "6-view.png");
execFileSync("node", [join(HERE, "capture.mjs"), process.env.APP_URL ?? "http://127.0.0.1:4817/", shot, "1100", "780", "1"], {
  env: { ...process.env, SCHEME: "dark", THEN: `[...document.querySelectorAll('.ex')].find((b) => b.getAttribute('aria-label') === ${JSON.stringify(example.label)}).click()`, THEN_WAIT: "9000" }, stdio: "ignore",
});
execFileSync("magick", [shot, "-gravity", "center", "-crop", "460x460+0-80", "+repage", "-resize", "520x520", "-quality", "80", join(OUT, "6-view.webp")]);
rmSync(shot);

// The numbers the page states about these pictures.
writeFileSync(join(OUT, "steps.json"), JSON.stringify({
  example: { id: ID, label: example.label, credit: example.credit, license: example.license, source: example.source },
  photo: { original: [w0, h0], read: [W, H] },
  cutout: { pixels: mask.reduce((s, v) => s + v, 0), of: W * H },
  shape: { tiltDeg: +((tilt * 180) / Math.PI).toFixed(1), profilePoints: P.length, fitRms: +reading.fitRms.toFixed(4) },
  handle: mug.handle ? { kind: mug.handle.kind, points: mug.handle.path.length } : null,
  model: { triangles: report.triangles, sizeMm: Object.fromEntries(Object.entries(report.sizeMm).map(([k, v]) => [k, +v.toFixed(1)])) },
}, null, 1) + "\n");
console.log(`${ID}: 6 pictures -> ${OUT}`);
