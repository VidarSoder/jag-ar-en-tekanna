// What the builder takes from the photo itself, through the camera fitted to it
// (eval/references/viewing/camera.py fits it): the case's decals (logos, text, lights: the photo's
// pixels on the case's top, clear where they match the case) and the print of special caps (stains,
// wear, stickers, swapped caps: the photo's print laid on the described cap colour, at the described
// legend's contrast, only on that cap's top). The photo is { width, height, data: RGB bytes, rows top
// first } (the caller decodes it; building/builder.py with Pillow); the camera is camera.py's JSON
// (focalPx, rotvec, translationMm, k1, imagePx).

import { facePxPerMm } from "./legends.js";
import { pyRound } from "./python-numbers.js";

// --- the camera -------------------------------------------------------------------------------

const TOP_DOWN = [[1, 0, 0], [0, -1, 0], [0, 0, -1]];          // world -> camera, looking straight down

const applyH = (m, x, y) => {
  const z = m[2][0] * x + m[2][1] * y + m[2][2];
  return [(m[0][0] * x + m[0][1] * y + m[0][2]) / z, (m[1][0] * x + m[1][1] * y + m[1][2]) / z];
};

export function camera(json) {
  if (json?.type === "homography") {
    const [W, H] = json.imagePx;
    const { g, back, extentU, pitchMm = 19.05, keyOffsets = {} } = json;
    const [left, , , front] = extentU;
    return {
      W, H, isHomography: true,
      project([X, Y], keyIdx = null) {
        const u = left + X / pitchMm, v = front - Y / pitchMm;
        const [sx, sy] = applyH(g, u, v);
        const off = keyIdx != null ? keyOffsets[keyIdx] : null;
        return applyH(back, sx + (off ? off[0] : 0), sy + (off ? off[1] : 0));
      },
    };
  }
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
function sample(photo, cam, point, keyIdx = null) {
  const [px, py] = cam.project(point, keyIdx);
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

const CLEAR = [16.0, 48.0];          // a pixel this far (RGB distance) from the case round it: clear .. fully printed

// The decal as RGBA (w, h, data): the photo sampled across its rectangle (its top row the back
// edge), clear where it matches the case round it (the median of its border), printed where not.
export function decalTexture(photo, cam, plane, decal) {
  const [[cx, cy], [w, h]] = [decal.atMm, decal.sizeMm];
  const a = (decal.rotationDeg ?? 0.0) * (Math.PI / 180);
  const k = facePxPerMm(w, h);                             // the size of its cell in the atlas
  const nw = Math.max(2, pyRound(w * k)), nh = Math.max(2, pyRound(h * k));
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
  // Only on a reading's own wide print (a homography; the references' decals are placed by hand), where the case is dark: on
  // a light one the glints hardly show, and their glare looks like the case's own light.
  if (cam.isHomography && !a && Math.max(w, h) >= GLINT_WIDE_MM && 0.2126 * kase[0] + 0.7152 * kase[1] + 0.0722 * kase[2] < GLINT_DARK) {
    const [p0, p1] = [cam.project([cx, cy, plane(cy)]), cam.project([cx + 10, cy, plane(cy)])];
    clearGlints(data, nw, nh, k, Math.hypot(p1[0] - p0[0], p1[1] - p0[1]) / 10, kase);
  }
  return { width: nw, height: nh, data };
}

const GLINT_WIDE_MM = 100, GLINT_DARK = 85;  // a case's whole strip, darker than this (0..255)
const GLINT_MM = 0.9, GLINT_PHOTO_PX = 3;    // a speck is no longer than this (the larger of the two)
const GLINT_NEAR_MM = 14, GLINT_FELLOWS = 8; // glints come many together: this many more specks within this
const CLUMP_MM = 7, CLUMP_FELLOWS = 40;      // and where they are this many, run together into clumps this long
const FIELD_FELLOWS = 450, FIELD_SOLID = 0.6; // and a whole field of them: with this many round it, and no more of it solid
const RIM_MM = 1.2;                          // an edge of the strip's surroundings along its border is no thicker

// How much of a blob is solid: its pixels whose neighbours d px off on all four sides are its own too.
function solid(label, { id, x0, x1, y0, y1 }, w, h, d) {
  const own = (x, y) => x >= 0 && x < w && y >= 0 && y < h && label[y * w + x] === id;
  let n = 0, all = 0;
  for (let y = y0; y < y1; y++) {
    for (let x = x0; x < x1; x++) {
      if (!own(x, y)) continue;
      all++;
      if (own(x - d, y) && own(x + d, y) && own(x, y - d) && own(x, y + d)) n++;
    }
  }
  return n / all;
}

// Clears what a rough case's plastic glitters with (specks by the dozen, alone or run together) and the edge of the keys' well
// cut off along the print's front, from a decal's RGBA (w x h px, k px per mm, photo px per mm, the case's RGB). A logo, text
// or lamp stays: longer than a speck, a speck without fellows, or darker than the case (a glint never is).
export function clearGlints(data, w, h, k, photoPxPerMm, kase) {
  const speck = Math.max(GLINT_MM, GLINT_PHOTO_PX / photoPxPerMm) * k;
  const measure = (min) => {
    const { label, boxes } = blobs(Uint8Array.from({ length: w * h }, (_, i) => (data[i * 4 + 3] >= min ? 1 : 0)), w, h);
    const marks = boxes.map(([y0, y1, x0, x1], i) => ({ id: i + 1, x: (x0 + x1) / 2, y: (y0 + y1) / 2, y0, y1, x0, x1, size: Math.max(y1 - y0, x1 - x0), lift: 0 }));
    for (let i = 0; i < w * h; i++) if (label[i]) marks[label[i] - 1].lift += data[i * 4] + data[i * 4 + 1] + data[i * 4 + 2] - kase[0] - kase[1] - kase[2];
    return { label, marks, light: marks.filter((m) => m.lift > 0) };
  };
  const all = measure(8), strong = measure(96);
  // Counting a speck's fellows through a grid, for a noisy photo has tens of thousands of specks.
  const near = GLINT_NEAR_MM * k, cell = (v) => Math.floor(v / near);
  const grid = (specks) => {
    const at = new Map();
    for (const m of specks) { const c = cell(m.y) * 4096 + cell(m.x); if (at.has(c)) at.get(c).push(m); else at.set(c, [m]); }
    return at;
  };
  // How many lie near the mark, counted no further than needed to say more than most.
  const fellows = (m, at, most) => {
    let n = 0;
    for (let cy = cell(m.y) - 1; cy <= cell(m.y) + 1; cy++) {
      for (let cx = cell(m.x) - 1; cx <= cell(m.x) + 1; cx++) {
        if (cx < 0 || cy < 0) continue;
        for (const o of at.get(cy * 4096 + cx) ?? []) if (Math.hypot(o.x - m.x, o.y - m.y) <= near && ++n > most) return n;
      }
    }
    return n;
  };
  const small = all.light.filter((m) => m.size <= speck), points = strong.light.filter((m) => m.size <= speck);
  const drop = new Uint8Array(all.marks.length + 1), glint = new Uint8Array(strong.marks.length + 1);
  const smallAt = grid(small), pointsAt = grid(points);
  for (const m of small) if (fellows(m, smallAt, GLINT_FELLOWS) > GLINT_FELLOWS) drop[m.id] = 1;
  for (const m of strong.light) {
    if (m.size <= speck) glint[m.id] = fellows(m, pointsAt, GLINT_FELLOWS) > GLINT_FELLOWS ? 1 : 0;
    else if (m.size <= CLUMP_MM * k) glint[m.id] = fellows(m, pointsAt, CLUMP_FELLOWS) > CLUMP_FELLOWS ? 1 : 0;
    else {
      const round = points.filter((o) => o.x > m.x0 - near && o.x < m.x1 + near && o.y > m.y0 - near && o.y < m.y1 + near).length;
      if (round > FIELD_FELLOWS && solid(strong.label, m, w, h, Math.max(1, Math.round(speck / 2))) < FIELD_SOLID) glint[m.id] = 1;
    }
  }
  // Glare that stays keeps its grainy edge: cut off there, it would look like a spot of paint.
  const stays = strong.light.filter((m) => !glint[m.id] && m.size > 2 * CLUMP_MM * k);
  const beside = (m) => stays.some((o) => m.x > o.x0 - near && m.x < o.x1 + near && m.y > o.y0 - near && m.y < o.y1 + near);
  for (const m of strong.light) if (glint[m.id] && m.size <= CLUMP_MM * k && beside(m)) glint[m.id] = 0;
  for (const m of small) if (drop[m.id] && beside(m)) drop[m.id] = 0;
  for (const m of all.marks) if (m.y1 === h && m.y1 - m.y0 <= RIM_MM * k) drop[m.id] = 1;
  // What lies nearer a glint than anything that stays goes with it: walks out from both at once, one pixel a step.
  const owner = new Uint8Array(w * h), reach = Math.ceil(speck);       // 1: stays, 2: goes
  let front = [];
  for (let i = 0; i < w * h; i++) if (strong.label[i]) { owner[i] = glint[strong.label[i]] ? 2 : 1; front.push(i); }
  for (let step = 0; step < reach && front.length; step++) {
    const next = [];
    for (const p of front) {
      const x = p % w;
      for (const [q, ok] of [[p - 1, x > 0], [p + 1, x < w - 1], [p - w, p >= w], [p + w, p < w * (h - 1)]]) {
        if (ok && all.label[q] && !owner[q]) { owner[q] = owner[p]; next.push(q); }
      }
    }
    front = next;
  }
  for (let i = 0; i < w * h; i++) if (owner[i] === 2 || drop[all.label[i]]) data[i * 4 + 3] = 0;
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
// moved, foreign or blank cap, a logo, icon glyphs, or a pass-2 photo-printed personal cap.
export function specialCap(key) {
  const legend = key.legend || {};
  return Boolean(key.photoPrint || key.marks?.length || legend.worn || (key.capSwap && Object.keys(key.capSwap).length) || legend.layout === "logo"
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

// Full-colour photo patch for a personal keycap (sticker, novelty, artisan): samples the real cap top
// from the user's photo through the key-snapped homography and feathers its outer rim seamlessly onto
// the 3D keycap's base colour.
function photoPatchCell(photo, cam, [tx0, ty0, tx1, ty1, [a, b, c]], capHex, keyIdx) {
  const k = SKIN_PX_PER_MM;
  const nw = Math.max(4, pyRound((tx1 - tx0) * k)), nh = Math.max(4, pyRound((ty1 - ty0) * k));
  const cap = [1, 3, 5].map((i) => parseInt(capHex.slice(i, i + 2), 16));
  const rgb = [], border = [];
  let inBounds = 0;
  for (let j = 0; j < nh; j++) {
    const gy = ty1 - (j + 0.5) / k;
    for (let i = 0; i < nw; i++) {
      const gx = tx0 + (i + 0.5) / k;
      const [px, py] = cam.project([gx, gy, a + b * gx + c * gy], keyIdx);
      if (px >= 1 && px < photo.width - 1 && py >= 1 && py < photo.height - 1) inBounds++;
      const p = sample(photo, cam, [gx, gy, a + b * gx + c * gy], keyIdx);
      rgb.push(p);
      if (i === 1 || i === nw - 2 || j === 1 || j === nh - 2) border.push(p);
    }
  }
  if (inBounds < 0.85 * nw * nh) return null;
  // Gentle exposure balance so photo artwork harmonizes with the 3D scene while staying vivid.
  const bMed = border.length ? medianRgb(border) : cap;
  const lumOf = (v) => 0.2126 * v[0] + 0.7152 * v[1] + 0.0722 * v[2];
  const photoLum = Math.max(lumOf(bMed), 18), capLum = Math.max(lumOf(cap), 18);
  const gain = 0.5 + 0.5 * Math.min(Math.max(capLum / photoLum, 0.78), 1.32);
  const mx = Math.max(2, nw * 0.11), my = Math.max(2, nh * 0.11);
  const smooth = (t) => { const s = Math.min(Math.max(t, 0), 1); return s * s * (3 - 2 * s); };
  const out = new Uint8Array(nw * nh * 3);
  for (let j = 0; j < nh; j++) {
    const ay = smooth(Math.min(j, nh - 1 - j) / my);
    for (let i = 0; i < nw; i++) {
      const ax = smooth(Math.min(i, nw - 1 - i) / mx);
      const alpha = ax * ay;
      const idx = j * nw + i, p = rgb[idx];
      for (let ch = 0; ch < 3; ch++) {
        const v = Math.min(Math.max(p[ch] * gain, 0), 255);
        out[idx * 3 + ch] = Math.trunc(Math.min(Math.max(cap[ch] * (1 - alpha) + v * alpha, 0), 255));
      }
    }
  }
  return { width: nw, height: nh, data: out };
}

// One cap top's skin, straightened from the photo (model.py cap_cell): RGB bytes (nh rows of nw),
// or null when the photo does not show this cap cleanly.
function capCell(photo, cam, [tx0, ty0, tx1, ty1, [a, b, c]], capHex, printed, legendHex, keyIdx = null) {
  const k = SKIN_PX_PER_MM;
  const nw = Math.max(4, pyRound((tx1 - tx0) * k)), nh = Math.max(4, pyRound((ty1 - ty0) * k));
  const e = pyRound(SKIN_SEARCH_MM * k);
  const WW = nw + 2 * e, HH = nh + 2 * e;
  const wide = [];
  for (let j = -e; j < nh + e; j++) {
    const gy = ty1 - (j + 0.5) / k;
    for (let i = -e; i < nw + e; i++) {
      const gx = tx0 + (i + 0.5) / k;
      wide.push(sample(photo, cam, [gx, gy, a + b * gx + c * gy], keyIdx));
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
    const box = [tx0, ty0, tx1, ty1, planeThrough(v)];
    const cell = k.photoPrint === "full"
      ? photoPatchCell(photo, cam, box, capOf.get(key), key)
      : capCell(photo, cam, box, capOf.get(key), printed && !legend.worn && k.photoPrint !== "wear", keyColours(kb, k)[1], cam.isHomography ? key : null);
    if (!cell) continue;
    const label = `skin:key:${key}`;
    for (const n of sel) {
      for (let j = 0; j < 3; j++) {
        const x = P[9 * n + 3 * j], y = P[9 * n + 3 * j + 1], z = P[9 * n + 3 * j + 2];
        mesh.p.push(x, y, z + SKIN_LIFT);
        mesh.uv.push((x - tx0) / (tx1 - tx0), (ty1 - y) / (ty1 - ty0));   // in the cell; placed by skinAtlas
      }
      if (mesh.n.has(n)) mesh.n.set(mesh.m.length, mesh.n.get(n));   // as curved as the top it copies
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
