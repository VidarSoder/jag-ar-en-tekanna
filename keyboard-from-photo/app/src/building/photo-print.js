// What the builder takes from the photo itself, through the camera fitted to it: the case's decals
// (logos, text, lights: the photo's pixels on the case's top, clear where they match the case) and
// the print of special caps (stains, wear, stickers, swapped caps: the photo's print laid on the
// described cap colour). The twin of the Python builder's decals.py and model.py cap_cell /
// photo_skin / skin_atlas. The photo is { width, height, data: RGB bytes, rows top first } (the
// caller decodes it; the references' Python decodes with Pillow); the camera is viewing/camera.py's
// JSON (focalPx, rotvec, translationMm, k1, imagePx).

import { pyRound } from "./python-numbers.js";

// --- the camera -------------------------------------------------------------------------------

const TOP_DOWN = [[1, 0, 0], [0, -1, 0], [0, 0, -1]];          // world -> camera, looking straight down

export function camera(json) {
  const [rx, ry, rz] = json.rotvec, theta = Math.hypot(rx, ry, rz);
  let R = [[1, 0, 0], [0, 1, 0], [0, 0, 1]];
  if (theta > 0) {                                               // Rodrigues
    const [kx, ky, kz] = [rx / theta, ry / theta, rz / theta], c = Math.cos(theta), s = Math.sin(theta), C = 1 - c;
    R = [[c + kx * kx * C, kx * ky * C - kz * s, kx * kz * C + ky * s],
      [ky * kx * C + kz * s, c + ky * ky * C, ky * kz * C - kx * s],
      [kz * kx * C - ky * s, kz * ky * C + kx * s, c + kz * kz * C]];
  }
  R = R.map((row) => [0, 1, 2].map((j) => row[0] * TOP_DOWN[0][j] + row[1] * TOP_DOWN[1][j] + row[2] * TOP_DOWN[2][j]));
  const [W, H] = json.imagePx, f = json.focalPx, k1 = json.k1, t = json.translationMm;
  return {
    W, H,
    // A world point (mm) -> photo pixel [u, v].
    project([X, Y, Z]) {
      const cx = R[0][0] * X + R[0][1] * Y + R[0][2] * Z + t[0];
      const cy = R[1][0] * X + R[1][1] * Y + R[1][2] * Z + t[1];
      const cz = R[2][0] * X + R[2][1] * Y + R[2][2] * Z + t[2];
      const x = cx / cz, y = cy / cz, d = 1 + k1 * (x * x + y * y);
      return [W / 2 + f * x * d, H / 2 + f * y * d];
    },
  };
}

// The photo's colour (bilinear, RGB floats) where the camera sees a point (mm).
function sample(photo, cam, point) {
  const [px, py] = cam.project(point);
  const u = Math.min(Math.max(px - 0.5, 0), photo.width - 1.001), v = Math.min(Math.max(py - 0.5, 0), photo.height - 1.001);
  const u0 = Math.floor(u), v0 = Math.floor(v), fu = u - u0, fv = v - v0, W = photo.width, d = photo.data;
  const at = (x, y, c) => d[(y * W + x) * 3 + c];
  return [0, 1, 2].map((c) => at(u0, v0, c) * (1 - fu) * (1 - fv) + at(u0 + 1, v0, c) * fu * (1 - fv)
    + at(u0, v0 + 1, c) * (1 - fu) * fv + at(u0 + 1, v0 + 1, c) * fu * fv);
}

const median = (values) => {
  const s = Float64Array.from(values).sort();
  const n = s.length;
  return n % 2 ? s[(n - 1) / 2] : (s[n / 2 - 1] + s[n / 2]) / 2;
};
const medianRgb = (pixels) => [0, 1, 2].map((c) => median(pixels.map((p) => p[c])));
const norm = (p, q) => Math.sqrt((p[0] - q[0]) ** 2 + (p[1] - q[1]) ** 2 + (p[2] - q[2]) ** 2);

// --- decals --------------------------------------------------------------------------------------

const DECAL_PX_PER_MM = 12;
const CLEAR = [16.0, 48.0];          // a pixel this far (RGB distance) from the case round it: clear .. fully printed

// The decal as RGBA (w, h, data): the photo sampled across its rectangle (its top row the back
// edge), clear where it matches the case round it (the median of its border), printed where not.
export function decalTexture(photo, cam, plane, decal) {
  const [[cx, cy], [w, h]] = [decal.atMm, decal.sizeMm];
  const a = (decal.rotationDeg ?? 0.0) * (Math.PI / 180);
  const nw = Math.max(2, pyRound(w * DECAL_PX_PER_MM)), nh = Math.max(2, pyRound(h * DECAL_PX_PER_MM));
  const rgb = [];
  for (let j = 0; j < nh; j++) {
    const ly = h / 2 - (j + 0.5) / nh * h;
    for (let i = 0; i < nw; i++) {
      const lx = (i + 0.5) / nw * w - w / 2;
      const x = cx + lx * Math.cos(a) - ly * Math.sin(a), y = cy + lx * Math.sin(a) + ly * Math.cos(a);
      rgb.push(sample(photo, cam, [x, y, plane(y)]));
    }
  }
  const border = [];
  for (let i = 0; i < nw; i++) border.push(rgb[i]);
  for (let i = 0; i < nw; i++) border.push(rgb[(nh - 1) * nw + i]);
  for (let j = 0; j < nh; j++) border.push(rgb[j * nw]);
  for (let j = 0; j < nh; j++) border.push(rgb[j * nw + nw - 1]);
  const kase = medianRgb(border);
  const data = new Uint8ClampedArray(nw * nh * 4);
  rgb.forEach((p, i) => {
    const alpha = Math.min(Math.max((norm(p, kase) - CLEAR[0]) / (CLEAR[1] - CLEAR[0]), 0), 1);
    data.set([Math.trunc(p[0]), Math.trunc(p[1]), Math.trunc(p[2]), Math.trunc(alpha * 255)], i * 4);
  });
  return { width: nw, height: nh, data };
}

// --- the print of special caps ----------------------------------------------------------------

const SKIN_LIFT = 0.05;              // mm over the cap top it covers
const SKIN_PX_PER_MM = 10;           // the skin's resolution on the cap
const SKIN_SEARCH_MM = 2.5;          // how far the photo's cap may sit off the model's (fit error)
const SKIN_MARGIN = 0.07;            // each side of a cap top kept in its own colour (fit error)
const SKIN_INK = [18.0, 52.0];       // RGB distance from the cap's own colour: clear .. fully printed
const SKIN_CONTRAST = 1.3;           // a photo's print is softer than the cap's: a little more
const SKIN_MOST_INK = 0.38;          // a cap whose top is more "ink" than this is misread: no skin

// Whether the description calls a cap special (model.py special_cap): marks, a worn legend, a
// moved, foreign or blank cap, a logo or icon glyphs.
export function specialCap(key) {
  const legend = key.legend || {};
  return Boolean(key.marks?.length || legend.worn || (key.capSwap && Object.keys(key.capSwap).length) || legend.layout === "logo"
    || (legend.glyphs ?? []).some((g) => g && typeof g === "object" && g.icon));
}

// numpy's percentile (linear).
function percentile(values, q) {
  const s = Float64Array.from(values).sort();
  const pos = (s.length - 1) * q / 100, lo = Math.floor(pos), hi = Math.ceil(pos);
  return s[lo] + (s[hi] - s[lo]) * (pos - lo);
}

// The connected blobs (4-neighbours, as scipy's ndimage.label) of a boolean grid: a label per
// pixel (0: none) and each blob's bounding box [y0, y1, x0, x1] (exclusive ends), in label order.
function blobs(mask, w, h) {
  const label = new Int32Array(w * h), boxes = [];
  let n = 0;
  for (let i = 0; i < w * h; i++) {
    if (!mask[i] || label[i]) continue;
    n++;
    const box = [h, 0, w, 0], stack = [i];
    label[i] = n;
    while (stack.length) {
      const p = stack.pop(), y = Math.floor(p / w), x = p % w;
      box[0] = Math.min(box[0], y); box[1] = Math.max(box[1], y + 1); box[2] = Math.min(box[2], x); box[3] = Math.max(box[3], x + 1);
      for (const [q, ok] of [[p - 1, x > 0], [p + 1, x < w - 1], [p - w, y > 0], [p + w, y < h - 1]]) {
        if (ok && mask[q] && !label[q]) { label[q] = n; stack.push(q); }
      }
    }
    boxes.push(box);
  }
  return { label, boxes };
}

// One cap top's skin, straightened from the photo (model.py cap_cell): RGB bytes (nh rows of nw),
// or null when the photo does not show this cap cleanly.
function capCell(photo, cam, [tx0, ty0, tx1, ty1, [a, b, c]], capHex, printed, legendHex) {
  const k = SKIN_PX_PER_MM;
  const nw = Math.max(4, pyRound((tx1 - tx0) * k)), nh = Math.max(4, pyRound((ty1 - ty0) * k));
  const e = pyRound(SKIN_SEARCH_MM * k);
  const WW = nw + 2 * e, HH = nh + 2 * e;
  const wide = [];
  for (let j = -e; j < nh + e; j++) {
    const gy = ty1 - (j + 0.5) / k;
    for (let i = -e; i < nw + e; i++) {
      const gx = tx0 + (i + 0.5) / k;
      wide.push(sample(photo, cam, [gx, gy, a + b * gx + c * gy]));
    }
  }
  const at = (dx, dy, x, y) => wide[(e + dy + y) * WW + e + dx + x];
  const mx = pyRound(nw * SKIN_MARGIN), my = pyRound(nh * SKIN_MARGIN);
  const inner = (x, y) => y >= my && y < nh - my && x >= mx && x < nw - mx;
  const rim = (x, y) => inner(x, y) && !(y >= my + 3 && y < nh - my - 3 && x >= mx + 3 && x < nw - mx - 3);
  const ownOf = (dx, dy) => {
    const px = [];
    for (let y = 0; y < nh; y++) for (let x = 0; x < nw; x++) if (inner(x, y)) px.push(at(dx, dy, x, y));
    return medianRgb(px);
  };
  let own = ownOf(0, 0);
  const marked = wide.map((p) => norm(p, own) > SKIN_INK[1]);
  const step = Math.max(1, pyRound(0.5 * k));
  let best = null;
  for (let dy = -e; dy <= e; dy += step) {
    for (let dx = -e; dx <= e; dx += step) {
      let hits = 0, count = 0;
      for (let y = 0; y < nh; y++) for (let x = 0; x < nw; x++) if (rim(x, y)) { count++; if (marked[(e + dy + y) * WW + e + dx + x]) hits++; }
      const score = [hits / count + 0.01 * Math.hypot(dx, dy) / Math.max(e, 1), dx, dy];
      if (!best || score[0] < best[0] || (score[0] === best[0] && (dx < best[1] || (dx === best[1] && dy < best[2])))) best = score;
    }
  }
  const [, dx, dy] = best;                                    // the window where the photo's cap top fits
  own = ownOf(dx, dy);
  const rgb = [], ink = new Float64Array(nw * nh), dist = new Float64Array(nw * nh);
  for (let y = 0; y < nh; y++) {
    for (let x = 0; x < nw; x++) {
      const p = at(dx, dy, x, y), i = y * nw + x;
      rgb.push(p);
      dist[i] = norm(p, own);
      ink[i] = inner(x, y) ? Math.min(Math.max((dist[i] - SKIN_INK[0]) / (SKIN_INK[1] - SKIN_INK[0]), 0), 1) : 0;
    }
  }
  let innerCount = 0, inked = 0;
  for (let y = 0; y < nh; y++) for (let x = 0; x < nw; x++) if (inner(x, y)) { innerCount++; if (ink[y * nw + x] > 0.5) inked++; }
  if (inked / innerCount > SKIN_MOST_INK) return null;
  const { label, boxes } = blobs(Array.from(ink, (v) => v > 0.15), nw, nh);
  const [x0, x1, y0, y1] = [mx, nw - mx - 1, my, nh - my - 1];   // the trusted area's rim
  for (let n = 1; n <= boxes.length; n++) {                   // a long thin mark along the rim is the cap's edge or the gap
    const [ys, ye, xs, xe] = boxes[n - 1], bh = ye - ys, bw = xe - xs;
    const alongX = (ys <= y0 || ye - 1 >= y1) && bw >= 0.35 * (x1 - x0) && bh <= 0.3 * (y1 - y0);
    const alongY = (xs <= x0 || xe - 1 >= x1) && bh >= 0.35 * (y1 - y0) && bw <= 0.3 * (x1 - x0);
    if (alongX || alongY) {
      for (let i = 0; i < nw * nh; i++) if (label[i] === n) ink[i] = 0;
    } else {
      let strong = 0;
      for (let y = ys; y < ye; y++) for (let x = xs; x < xe; x++) if (ink[y * nw + x] > 0.5) strong++;
      if (strong >= 6 && (ys <= y0 || ye - 1 >= y1 || xs <= x0 || xe - 1 >= x1)) return null;   // print cut by the rim
    }
  }
  let printedPx = 0;
  for (let i = 0; i < nw * nh; i++) if (ink[i] > 0.5) printedPx++;
  if (printed && printedPx < 0.004 * innerCount) return null; // the cap has a legend the photo does not show here
  const cap = [1, 3, 5].map((i) => parseInt(capHex.slice(i, i + 2), 16));
  let gain = SKIN_CONTRAST;
  if (legendHex && printedPx) {                               // print as strong as the described legend
    const want = norm([1, 3, 5].map((i) => parseInt(legendHex.slice(i, i + 2), 16)), cap);
    const got = percentile(Array.from(dist).filter((_, i) => ink[i] > 0.5), 90);
    gain = Math.min(Math.max(want / Math.max(got, 1.0), SKIN_CONTRAST), 3.0);
  }
  const out = new Uint8Array(nw * nh * 3);
  rgb.forEach((p, i) => {
    for (let ch = 0; ch < 3; ch++) out[i * 3 + ch] = Math.trunc(Math.min(Math.max(cap[ch] + gain * (p[ch] - own[ch]) * ink[i], 0), 255));
  });
  return { width: nw, height: nh, data: out };
}

// z = a + b x + c y through points, least squares (np.linalg.lstsq).
function planeThrough(pts) {
  const m = [[0, 0, 0], [0, 0, 0], [0, 0, 0]], r = [0, 0, 0];
  for (const [x, y, z] of pts) {
    const row = [1, x, y];
    for (let i = 0; i < 3; i++) { r[i] += row[i] * z; for (let j = 0; j < 3; j++) m[i][j] += row[i] * row[j]; }
  }
  for (let i = 0; i < 3; i++) {                               // Gauss-Jordan with partial pivoting
    let p = i;
    for (let k = i + 1; k < 3; k++) if (Math.abs(m[k][i]) > Math.abs(m[p][i])) p = k;
    [m[i], m[p]] = [m[p], m[i]];
    [r[i], r[p]] = [r[p], r[i]];
    for (let k = 0; k < 3; k++) {
      if (k === i || m[i][i] === 0) continue;
      const f = m[k][i] / m[i][i];
      for (let j = 0; j < 3; j++) m[k][j] -= f * m[i][j];
      r[k] -= f * r[i];
    }
  }
  return r.map((v, i) => v / m[i][i]);
}

// The photo laid onto the special caps (model.py photo_skin): each whose photo reads cleanly gets
// a copy of its top lifted SKIN_LIFT in material "photo", in a group per key ("skin:key:i").
// Turned keys keep their drawn legends. Returns [the groups, the cells].
export function photoSkin(mesh, kb, photo, cam, capOf, turned, keyColours) {
  const P = mesh.p, nT = mesh.m.length;
  if (!nT) return [[], []];
  const tops = new Map();
  for (let n = 0; n < nT; n++) {
    const key = mesh.k[n];
    if (key < 0 || turned.has(key) || mesh.m[n] !== "keys") continue;
    const q = [0, 1, 2].map((j) => [P[9 * n + 3 * j], P[9 * n + 3 * j + 1], P[9 * n + 3 * j + 2]]);
    const e1 = [0, 1, 2].map((a) => q[1][a] - q[0][a]), e2 = [0, 1, 2].map((a) => q[2][a] - q[0][a]);
    const nx = e1[1] * e2[2] - e1[2] * e2[1], ny = e1[2] * e2[0] - e1[0] * e2[2], nz = e1[0] * e2[1] - e1[1] * e2[0];
    if (nz / Math.max(Math.sqrt(nx * nx + ny * ny + nz * nz), 1e-12) > 0.7) {
      if (!tops.has(key)) tops.set(key, []);
      tops.get(key).push(n);
    }
  }
  let xMin = Infinity, xMax = -Infinity;
  for (let i = 0; i < P.length; i += 3) { xMin = Math.min(xMin, P[i]); xMax = Math.max(xMax, P[i]); }
  const W = Math.max(xMax - xMin, 1e-6);
  const groups = [], cells = [];
  for (const key of [...tops.keys()].sort((a, b) => a - b)) {
    const k = kb.keys[key];
    if (!specialCap(k)) continue;                             // a normal cap: its drawn legend says it all
    const sel = tops.get(key);
    const v = sel.flatMap((n) => [0, 1, 2].map((j) => [P[9 * n + 3 * j], P[9 * n + 3 * j + 1], P[9 * n + 3 * j + 2]]));
    const tx0 = Math.min(...v.map((p) => p[0])), ty0 = Math.min(...v.map((p) => p[1])), tx1 = Math.max(...v.map((p) => p[0])), ty1 = Math.max(...v.map((p) => p[1]));
    const legend = k.legend || {};
    const printed = Object.entries(legend).some(([f, val]) => f !== "layout" && f !== "worn" && typeof val === "string" && val.trim());
    const cell = capCell(photo, cam, [tx0, ty0, tx1, ty1, planeThrough(v)], capOf.get(key), printed && !legend.worn, keyColours(kb, k)[1]);
    if (!cell) continue;
    const label = `skin:key:${key}`;
    for (const n of sel) {
      for (let j = 0; j < 3; j++) {
        const x = P[9 * n + 3 * j], y = P[9 * n + 3 * j + 1], z = P[9 * n + 3 * j + 2];
        mesh.p.push(x, y, z + SKIN_LIFT);
        mesh.uv.push((x - tx0) / (tx1 - tx0), (ty1 - y) / (ty1 - ty0));   // in the cell; placed by skinAtlas
      }
      mesh.m.push("photo");
      mesh.k.push(-1);
      mesh.g.push(label);
    }
    groups.push({ label, parent: `key:${key}`, kind: "key", at: pyRound(Math.min(Math.max(((tx0 + tx1) / 2 - xMin) / W, 0.0), 1.0), 4) });
    cells.push(cell);
  }
  return [groups, cells];
}

// The skin cells packed in rows into one image (model.py skin_atlas, which writes a JPEG; here a
// PNG, as the builder has no JPEG encoder): each skin triangle's uv moved from its cell's 0..1 into
// the cell's place. Returns the image as RGBA { width, height, data }.
export function skinAtlas(mesh, groups, cells, pad = 2) {
  let width = 1024, places;
  for (;;) {
    places = [];
    let x = 0, y = 0, row = 0;
    for (const c of cells) {
      if (x + c.width + 2 * pad > width) { x = 0; y += row; row = 0; }
      places.push([x + pad, y + pad]);
      x += c.width + 2 * pad;
      row = Math.max(row, c.height + 2 * pad);
    }
    if (y + row <= width) break;
    width *= 2;
  }
  const data = new Uint8ClampedArray(width * width * 4);
  for (let i = 0; i < width * width; i++) data.set([128, 128, 128, 255], i * 4);
  cells.forEach((c, n) => {
    const [px, py] = places[n];
    for (let y = -pad; y < c.height + pad; y++) {             // the tile, its edge repeated as a bleed for filtering
      for (let x = -pad; x < c.width + pad; x++) {
        const sx = Math.min(Math.max(x, 0), c.width - 1), sy = Math.min(Math.max(y, 0), c.height - 1), s = (sy * c.width + sx) * 3;
        data.set([c.data[s], c.data[s + 1], c.data[s + 2], 255], ((py + y) * width + px + x) * 4);
      }
    }
  });
  const rect = new Map(groups.map((g, n) => [g.label, [places[n][0] / width, places[n][1] / width,
    (places[n][0] + cells[n].width) / width, (places[n][1] + cells[n].height) / width]]));
  mesh.g.forEach((label, n) => {
    if (!rect.has(label)) return;
    const [u0, v0, u1, v1] = rect.get(label);
    for (let j = 0; j < 3; j++) {
      const i = 6 * n + 2 * j;
      mesh.uv[i] = u0 + mesh.uv[i] * (u1 - u0);
      mesh.uv[i + 1] = v0 + mesh.uv[i + 1] * (v1 - v0);
    }
  });
  return { width, height: width, data };
}
