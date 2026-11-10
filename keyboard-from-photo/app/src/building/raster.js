// Painting without a canvas, the same in Node and the browser: an RGBA surface, shapes and text
// filled with antialiased coverage (an accumulation rasterizer, after Raph Levien's font-rs: each
// edge adds its signed area to the pixels it crosses, a running sum per row gives the coverage),
// TrueType glyphs read from the font files themselves (glyf outlines, quadratic curves), and a
// Gaussian blur. So the legend atlas, the decals and the monitor's letters come out the same pixel
// for pixel wherever the builder runs.
//
//   const s = surface(w, h, [128, 128, 128, 255]);
//   s.fill(path, [r, g, b, a]);                 // path: contours of [x, y] points, non-zero
//   const font = readFont(arrayBuffer);         // font.glyph(codePoint), font.path(glyph, size, x, y)
//   const font = readFont(arrayBuffer, { wght: 500 });   // a variable font at that weight (its own fvar/avar/gvar)

// --- the surface ----------------------------------------------------------------------------

export function surface(width, height, background = [0, 0, 0, 0]) {
  const data = new Uint8ClampedArray(width * height * 4);
  for (let i = 0; i < width * height; i++) data.set(background, i * 4);
  const s = {
    width, height, data,
    // A rectangle set to a colour, alpha and all (PIL's paste of a plain image).
    set(x0, y0, w, h, rgba) {
      for (let y = Math.max(0, y0); y < Math.min(height, y0 + h); y++) {
        for (let x = Math.max(0, x0); x < Math.min(width, x0 + w); x++) data.set(rgba, (y * width + x) * 4);
      }
    },
    // Coverage (0..1 per pixel, mw × mh, its top-left at ox, oy) painted in a colour, source over.
    blend(mask, mw, mh, ox, oy, [r, g, b, a = 255]) {
      for (let y = 0; y < mh; y++) {
        const py = oy + y;
        if (py < 0 || py >= height) continue;
        for (let x = 0; x < mw; x++) {
          const px = ox + x;
          const k = mask[y * mw + x] * a / 255;
          if (k <= 0 || px < 0 || px >= width) continue;
          const i = (py * width + px) * 4, da = data[i + 3] / 255, oa = k + da * (1 - k);
          if (oa <= 0) continue;
          data[i] = Math.round((r * k + data[i] * da * (1 - k)) / oa);
          data[i + 1] = Math.round((g * k + data[i + 1] * da * (1 - k)) / oa);
          data[i + 2] = Math.round((b * k + data[i + 2] * da * (1 - k)) / oa);
          data[i + 3] = Math.round(oa * 255);
        }
      }
    },
    // A path (contours of [x, y], non-zero) filled in a colour, optionally blurred first (sigma px).
    fill(path, rgba, blur = 0) {
      const box = bounds(path, blur * 3);
      if (!box) return;
      const [x0, y0, w, h] = box;
      let mask = coverage(path.map((c) => c.map(([x, y]) => [x - x0, y - y0])), w, h);
      if (blur > 0) mask = gaussian(mask, w, h, blur);
      s.blend(mask, w, h, x0, y0, rgba);
    },
  };
  return s;
}

function bounds(path, margin) {
  let x0 = Infinity, y0 = Infinity, x1 = -Infinity, y1 = -Infinity;
  for (const c of path) for (const [x, y] of c) { x0 = Math.min(x0, x); y0 = Math.min(y0, y); x1 = Math.max(x1, x); y1 = Math.max(y1, y); }
  if (!(x1 > x0 && y1 > y0)) return null;
  const left = Math.floor(x0 - margin) - 1, top = Math.floor(y0 - margin) - 1;
  return [left, top, Math.ceil(x1 + margin) - left + 2, Math.ceil(y1 + margin) - top + 2];
}

// The coverage of a path (contours, pixel space, y down) on a w × h grid.
export function coverage(path, w, h) {
  const a = new Float32Array(w * h + 4);
  for (const contour of path) {
    for (let i = 0; i < contour.length; i++) line(a, w, h, contour[i], contour[(i + 1) % contour.length]);
  }
  const out = new Float32Array(w * h);
  let acc = 0;
  for (let i = 0; i < w * h; i++) {
    acc += a[i];
    out[i] = Math.min(Math.abs(acc), 1);
  }
  return out;
}

function line(a, w, h, p, q) {
  if (Math.abs(p[1] - q[1]) <= 1e-9) return;
  const [dir, p0, p1] = p[1] < q[1] ? [1, p, q] : [-1, q, p];
  const dxdy = (p1[0] - p0[0]) / (p1[1] - p0[1]);
  let x = p0[0];
  if (p0[1] < 0) x -= p0[1] * dxdy;
  for (let y = Math.max(0, Math.floor(p0[1])); y < Math.min(h, Math.ceil(p1[1])); y++) {
    const start = y * w;
    const dy = Math.min(y + 1, p1[1]) - Math.max(y, p0[1]);
    const xnext = x + dxdy * dy;
    const d = dy * dir;
    const [xa, xb] = x < xnext ? [x, xnext] : [xnext, x];
    const xaFloor = Math.floor(xa), xai = xaFloor, xbi = Math.ceil(xb);
    if (start + xai < 0) { x = xnext; continue; }
    if (xbi <= xai + 1) {
      const xmf = 0.5 * (x + xnext) - xaFloor;
      a[start + xai] += d - d * xmf;
      a[start + xai + 1] += d * xmf;
    } else {
      const s = 1 / (xb - xa);
      const xaf = xa - xaFloor;
      const a0 = 0.5 * s * (1 - xaf) * (1 - xaf);
      const xbf = xb - xbi + 1;
      const am = 0.5 * s * xbf * xbf;
      a[start + xai] += d * a0;
      if (xbi === xai + 2) a[start + xai + 1] += d * (1 - a0 - am);
      else {
        const a1 = s * (1.5 - xaf);
        a[start + xai + 1] += d * (a1 - a0);
        for (let xi = xai + 2; xi < xbi - 1; xi++) a[start + xi] += d * s;
        const a2 = a1 + (xbi - xai - 3) * s;
        a[start + xbi - 1] += d * (1 - a2 - am);
      }
      a[start + xbi] += d * am;
    }
    x = xnext;
  }
}

// A separable Gaussian blur of a coverage mask.
function gaussian(mask, w, h, sigma) {
  const r = Math.ceil(sigma * 3), k = new Float32Array(2 * r + 1);
  let sum = 0;
  for (let i = -r; i <= r; i++) sum += (k[i + r] = Math.exp(-(i * i) / (2 * sigma * sigma)));
  for (let i = 0; i < k.length; i++) k[i] /= sum;
  const tmp = new Float32Array(w * h), out = new Float32Array(w * h);
  for (let y = 0; y < h; y++) {
    for (let x = 0; x < w; x++) {
      let v = 0;
      for (let i = -r; i <= r; i++) { const xx = x + i; if (xx >= 0 && xx < w) v += mask[y * w + xx] * k[i + r]; }
      tmp[y * w + x] = v;
    }
  }
  for (let y = 0; y < h; y++) {
    for (let x = 0; x < w; x++) {
      let v = 0;
      for (let i = -r; i <= r; i++) { const yy = y + i; if (yy >= 0 && yy < h) v += tmp[yy * w + x] * k[i + r]; }
      out[y * w + x] = v;
    }
  }
  return out;
}

// --- shapes, as paths -------------------------------------------------------------------------

export function ellipse(cx, cy, rx, ry, n = 48) {
  return [Array.from({ length: n }, (_, k) => [cx + rx * Math.cos(2 * Math.PI * k / n), cy + ry * Math.sin(2 * Math.PI * k / n)])];
}

// An ellipse's outline `width` px wide, inside its box (PIL's ellipse with outline and width).
export function ring(cx, cy, rx, ry, width, n = 48) {
  const outer = ellipse(cx, cy, rx, ry, n)[0], inner = ellipse(cx, cy, Math.max(rx - width, 0), Math.max(ry - width, 0), n)[0].reverse();
  return [outer, inner];
}

export function roundedBox(x0, y0, x1, y1, r, n = 8) {
  const pts = [];
  for (const [cx, cy, a0] of [[x1 - r, y0 + r, -90], [x1 - r, y1 - r, 0], [x0 + r, y1 - r, 90], [x0 + r, y0 + r, 180]]) {
    for (let i = 0; i <= n; i++) {
      const a = (a0 + 90 * i / n) * Math.PI / 180;
      pts.push([cx + r * Math.cos(a), cy + r * Math.sin(a)]);
    }
  }
  return [pts];
}

// A straight stroke from a to b, `width` px wide.
export function stroke([ax, ay], [bx, by], width) {
  const l = Math.hypot(bx - ax, by - ay) || 1, nx = -(by - ay) / l * width / 2, ny = (bx - ax) / l * width / 2;
  return [[[ax + nx, ay + ny], [bx + nx, by + ny], [bx - nx, by - ny], [ax - nx, ay - ny]]];
}

// --- TrueType glyphs ---------------------------------------------------------------------------

// A TrueType font (glyf outlines) from its file: its characters, metrics and glyphs as paths. axes: a
// variable font's instance by axis tag ({ wght: 500 }), drawn from the file's own variations (gvar), so the
// file stays as downloaded; without it, or for a static font, the outlines as stored (a variable font's default).
export function readFont(buffer, axes = null) {
  const v = new DataView(buffer);
  const tables = {};
  for (let i = 0, n = v.getUint16(4); i < n; i++) {
    const at = 12 + 16 * i;
    tables[String.fromCharCode(...[0, 1, 2, 3].map((k) => v.getUint8(at + k)))] = v.getUint32(at + 8);
  }
  const upem = v.getUint16(tables.head + 18), longLoca = v.getInt16(tables.head + 50) === 1;
  const ascender = v.getInt16(tables.hhea + 4), descender = v.getInt16(tables.hhea + 6), hmetrics = v.getUint16(tables.hhea + 34);
  const glyphCount = v.getUint16(tables.maxp + 4);
  const cmap = characterMap(v, tables.cmap);
  const loca = (g) => (longLoca ? v.getUint32(tables.loca + 4 * g) : 2 * v.getUint16(tables.loca + 2 * g));
  const stored = (g) => v.getUint16(tables.hmtx + 4 * Math.min(g, hmetrics - 1));
  const vary = variations(v, tables, axes);
  const outlines = new Map(), advances = new Map();
  const outline = (g) => {
    if (outlines.has(g)) return outlines.get(g);
    const deltas = vary ? (n, ends, xs, ys) => {             // n points (4 phantom ones after them): their deltas
      const d = vary(g, n, ends, xs, ys);
      if (d) advances.set(g, d[0][n - 3] - d[0][n - 4]);      // phantom 2 (the advance) less phantom 1 (the origin)
      return d;
    } : null;
    const result = g < glyphCount ? glyphContours(v, tables.glyf + loca(g), loca(g + 1) - loca(g), outline, deltas) : [];
    outlines.set(g, result);
    return result;
  };
  const advance = (g) => {
    if (!vary) return stored(g);
    outline(g);
    return stored(g) + (advances.get(g) ?? 0);
  };
  return {
    upem, middle: (ascender + descender) / 2 / upem, chars: cmap,
    glyph: (cp) => cmap.get(cp) ?? 0,
    width: (g, size) => advance(g) * size / upem,
    contours: (g) => outline(g),                            // in font units, y up: [[{ x, y, on }]]
    // The glyph's outline at `size` px, its origin (on the baseline) at x, y, y down, as a path.
    path(g, size, x, y) {
      const s = size / upem;
      return outline(g).map((c) => flatten(c).map(([px, py]) => [x + px * s, y - py * s]));
    },
  };
}

function characterMap(v, cmap) {
  const chars = new Map();
  for (let i = 0, n = v.getUint16(cmap + 2); i < n; i++) {
    const platform = v.getUint16(cmap + 4 + 8 * i), encoding = v.getUint16(cmap + 6 + 8 * i);
    if (!(platform === 0 || (platform === 3 && (encoding === 1 || encoding === 10)))) continue;
    const sub = cmap + v.getUint32(cmap + 8 + 8 * i);
    const format = v.getUint16(sub);
    if (format === 4) {
      const segs = v.getUint16(sub + 6) / 2;
      const ends = sub + 14, starts = ends + 2 * segs + 2, deltas = starts + 2 * segs, ranges = deltas + 2 * segs;
      for (let s = 0; s < segs; s++) {
        const end = v.getUint16(ends + 2 * s), start = v.getUint16(starts + 2 * s), delta = v.getInt16(deltas + 2 * s), range = v.getUint16(ranges + 2 * s);
        for (let c = start; c <= end && c !== 0xffff; c++) {
          let g = range === 0 ? c : v.getUint16(ranges + 2 * s + range + 2 * (c - start));
          if (range !== 0 && g === 0) continue;
          g = (g + delta) & 0xffff;
          if (g && !chars.has(c)) chars.set(c, g);
        }
      }
    } else if (format === 12) {
      for (let k = 0, n2 = v.getUint32(sub + 12); k < n2; k++) {
        const start = v.getUint32(sub + 16 + 12 * k), end = v.getUint32(sub + 20 + 12 * k), g0 = v.getUint32(sub + 24 + 12 * k);
        for (let c = start; c <= end; c++) if (g0 + (c - start)) chars.set(c, g0 + (c - start));
      }
    }
  }
  return chars;
}

// A glyph's contours in font units, each a list of { x, y, on } (on: an on-curve point). deltas: a variable
// font instance's (readFont's vary for this glyph), or null.
function glyphContours(v, at, length, outline, deltas = null) {
  if (length <= 0) {
    deltas?.(4, [], [0, 0, 0, 0], [0, 0, 0, 0]);             // a blank glyph: only its advance varies
    return [];
  }
  const count = v.getInt16(at);
  if (count >= 0) {
    const ends = Array.from({ length: count }, (_, i) => v.getUint16(at + 10 + 2 * i));
    const points = count ? ends[count - 1] + 1 : 0;
    let p = at + 10 + 2 * count;
    p += 2 + v.getUint16(p);                                 // the instructions
    const flags = [];
    while (flags.length < points) {
      const f = v.getUint8(p++);
      flags.push(f);
      if (f & 8) for (let r = v.getUint8(p++); r > 0; r--) flags.push(f);
    }
    const xs = [], ys = [];
    for (const [out, short, same] of [[xs, 2, 16], [ys, 4, 32]]) {
      let c = 0;
      for (const f of flags) {
        if (f & short) { const d = v.getUint8(p++); c += f & same ? d : -d; }
        else if (!(f & same)) { c += v.getInt16(p); p += 2; }
        out.push(c);
      }
    }
    const d = deltas?.(points + 4, ends, [...xs, 0, 0, 0, 0], [...ys, 0, 0, 0, 0]);
    if (d) for (let i = 0; i < points; i++) { xs[i] += d[0][i]; ys[i] += d[1][i]; }
    const contours = [];
    let first = 0;
    for (const end of ends) {
      contours.push(Array.from({ length: end - first + 1 }, (_, i) => ({ x: xs[first + i], y: ys[first + i], on: !!(flags[first + i] & 1) })));
      first = end + 1;
    }
    return contours;
  }
  const parts = [];
  let p = at + 10, flags;
  do {
    flags = v.getUint16(p);
    const g = v.getUint16(p + 2);
    p += 4;
    let dx, dy;
    if (flags & 1) { dx = v.getInt16(p); dy = v.getInt16(p + 2); p += 4; } else { dx = v.getInt8(p); dy = v.getInt8(p + 1); p += 2; }
    if (!(flags & 2)) dx = dy = 0;                         // matched points: not used by these fonts
    let a = 1, b = 0, c = 0, d = 1;
    const f2dot14 = () => { const n = v.getInt16(p) / 16384; p += 2; return n; };
    if (flags & 8) a = d = f2dot14();
    else if (flags & 0x40) { a = f2dot14(); d = f2dot14(); } else if (flags & 0x80) { a = f2dot14(); b = f2dot14(); c = f2dot14(); d = f2dot14(); }
    parts.push({ g, dx, dy, a, b, c, d });
  } while (flags & 0x20);
  // a variable instance moves each component's offset (one point per component, no interpolation)
  const moved = deltas?.(parts.length + 4, null, [...parts.map((q) => q.dx), 0, 0, 0, 0], [...parts.map((q) => q.dy), 0, 0, 0, 0]);
  const contours = [];
  parts.forEach(({ g, dx, dy, a, b, c, d }, i) => {
    if (moved) { dx += moved[0][i]; dy += moved[1][i]; }
    for (const contour of outline(g)) contours.push(contour.map(({ x, y, on }) => ({ x: a * x + c * y + dx, y: b * x + d * y + dy, on })));
  });
  return contours;
}

// A variable font's instance (fvar axes, avar, gvar): a function (glyph, points, contour ends or null for a
// composite, the points' x and y) -> [dx, dy] per point, or null when the font has no variations or the
// instance is its default.
function variations(v, tables, axes) {
  if (!axes || tables.fvar == null || tables.gvar == null) return null;
  const f = tables.fvar;
  const axesAt = f + v.getUint16(f + 4), axisCount = v.getUint16(f + 8), axisSize = v.getUint16(f + 10);
  const coords = [];
  for (let i = 0; i < axisCount; i++) {                      // normalized to -1..1 round the default
    const at = axesAt + i * axisSize;
    const tag = String.fromCharCode(...[0, 1, 2, 3].map((k) => v.getUint8(at + k)));
    const min = v.getInt32(at + 4) / 65536, def = v.getInt32(at + 8) / 65536, max = v.getInt32(at + 12) / 65536;
    const want = Math.min(max, Math.max(min, axes[tag] ?? def));
    coords.push(want < def ? (want - def) / (def - min) : want > def ? (want - def) / (max - def) : 0);
  }
  if (tables.avar != null) {                                 // the designer's mapping of each axis
    let p = tables.avar + 8;
    for (let i = 0; i < axisCount; i++) {
      const n = v.getUint16(p);
      const map = Array.from({ length: n }, (_, k) => [v.getInt16(p + 2 + 4 * k) / 16384, v.getInt16(p + 4 + 4 * k) / 16384]);
      p += 2 + 4 * n;
      const c = coords[i];
      for (let k = 1; k < n; k++) {
        if (c <= map[k][0]) {
          const [a0, b0] = map[k - 1], [a1, b1] = map[k];
          coords[i] = a1 === a0 ? b0 : b0 + (c - a0) * (b1 - b0) / (a1 - a0);
          break;
        }
      }
    }
  }
  if (coords.every((c) => c === 0)) return null;
  const gv = tables.gvar;
  const sharedAt = gv + v.getUint32(gv + 8), longOffsets = v.getUint16(gv + 14) & 1, dataAt = gv + v.getUint32(gv + 16);
  const offset = (g) => (longOffsets ? v.getUint32(gv + 20 + 4 * g) : 2 * v.getUint16(gv + 20 + 2 * g));
  const tuple = (p) => Array.from({ length: axisCount }, (_, i) => v.getInt16(p + 2 * i) / 16384);
  const scalar = (peak, start, end) => {
    let s = 1;
    for (let i = 0; i < axisCount; i++) {
      const pk = peak[i], c = coords[i];
      if (pk === 0 || c === pk) continue;
      if (start) {
        if (c < start[i] || c > end[i]) return 0;
        s *= c < pk ? (pk === start[i] ? 1 : (c - start[i]) / (pk - start[i])) : (pk === end[i] ? 1 : (end[i] - c) / (end[i] - pk));
      } else {
        if (c === 0 || c < Math.min(0, pk) || c > Math.max(0, pk)) return 0;
        s *= c / pk;
      }
    }
    return s;
  };
  const pointNumbers = (p) => {                             // packed point numbers: [numbers or null (all), next]
    let n = v.getUint8(p++);
    if (n & 0x80) n = ((n & 0x7f) << 8) | v.getUint8(p++);
    if (n === 0) return [null, p];
    const out = [];
    let last = 0;
    while (out.length < n) {
      const control = v.getUint8(p++), words = control & 0x80;
      for (let r = (control & 0x7f) + 1; r > 0 && out.length < n; r--) {
        last += words ? v.getUint16(p) : v.getUint8(p);
        p += words ? 2 : 1;
        out.push(last);
      }
    }
    return [out, p];
  };
  const packedDeltas = (p, n) => {
    const out = [];
    while (out.length < n) {
      const control = v.getUint8(p++), count = (control & 0x3f) + 1;
      for (let r = 0; r < count && out.length < n; r++) {
        if (control & 0x80) out.push(0);
        else if (control & 0x40) { out.push(v.getInt16(p)); p += 2; } else { out.push(v.getInt8(p)); p += 1; }
      }
    }
    return [out, p];
  };
  return (g, n, ends, xs, ys) => {
    const start = offset(g), stop = offset(g + 1);
    if (stop <= start) return null;
    const at = dataAt + start;
    const header = v.getUint16(at), count = header & 0x0fff;
    let data = at + v.getUint16(at + 2), shared = null;
    if (header & 0x8000) [shared, data] = pointNumbers(data);
    const dx = new Float64Array(n), dy = new Float64Array(n);
    let h = at + 4;
    for (let t = 0; t < count; t++) {
      const size = v.getUint16(h), index = v.getUint16(h + 2);
      h += 4;
      let peak;
      if (index & 0x8000) { peak = tuple(h); h += 2 * axisCount; } else peak = tuple(sharedAt + 2 * axisCount * (index & 0x0fff));
      let lo = null, hi = null;
      if (index & 0x4000) { lo = tuple(h); hi = tuple(h + 2 * axisCount); h += 4 * axisCount; }
      const s = scalar(peak, lo, hi);
      const next = data + size;
      if (s !== 0) {
        let points = shared, p = data;
        if (index & 0x2000) [points, p] = pointNumbers(p);
        const m = points ? points.length : n;
        const [ddx, p2] = packedDeltas(p, m);
        const [ddy] = packedDeltas(p2, m);
        if (!points || !ends) {                              // every point given (or a composite's offsets): as they are
          for (let k = 0; k < m; k++) {
            const i = points ? points[k] : k;
            if (i < n) { dx[i] += s * ddx[k]; dy[i] += s * ddy[k]; }
          }
        } else {                                             // some points: the others interpolated (IUP)
          const tx = new Float64Array(n), ty = new Float64Array(n), touched = new Uint8Array(n);
          points.forEach((i, k) => { if (i < n) { tx[i] = ddx[k]; ty[i] = ddy[k]; touched[i] = 1; } });
          interpolateUntouched(ends, xs, tx, touched);
          interpolateUntouched(ends, ys, ty, touched);
          for (let i = 0; i < n; i++) { dx[i] += s * tx[i]; dy[i] += s * ty[i]; }
        }
      }
      data = next;
    }
    return [dx, dy];
  };
}

// gvar's interpolation of untouched points (IUP), along one coordinate: each untouched point of a contour
// moves as its touched neighbours before and after it do, by where it lies between them.
function interpolateUntouched(ends, pos, delta, touched) {
  let first = 0;
  for (const end of ends) {
    const idx = [];
    for (let i = first; i <= end; i++) if (touched[i]) idx.push(i);
    if (idx.length && idx.length < end - first + 1) {
      for (let k = 0; k < idx.length; k++) {
        const a = idx[k], b = idx[(k + 1) % idx.length];
        const len = end - first + 1;
        for (let step = 1, i = a; step < ((b - a + len) % len || len); step++) {
          i = i === end ? first : i + 1;
          const [p1, p2, d1, d2] = pos[a] <= pos[b] ? [pos[a], pos[b], delta[a], delta[b]] : [pos[b], pos[a], delta[b], delta[a]];
          const x = pos[i];
          delta[i] = p1 === p2 ? (d1 === d2 ? d1 : 0) : x <= p1 ? d1 : x >= p2 ? d2 : d1 + (x - p1) * (d2 - d1) / (p2 - p1);
        }
      }
    }
    first = end + 1;
  }
}

// A TrueType contour (quadratic, implied on-curve points between two off-curve ones) as straight
// segments.
function flatten(contour) {
  const n = contour.length;
  if (!n) return [];
  const pts = [];
  for (let i = 0; i < n; i++) {
    const p = contour[i], q = contour[(i + 1) % n];
    pts.push(p);
    if (!p.on && !q.on) pts.push({ x: (p.x + q.x) / 2, y: (p.y + q.y) / 2, on: true });
  }
  let start = pts.findIndex((p) => p.on);
  if (start < 0) return [];
  const ring = pts.slice(start).concat(pts.slice(0, start));
  const out = [[ring[0].x, ring[0].y]];
  for (let i = 1; i <= ring.length; i++) {
    const p = ring[i % ring.length];
    if (p.on) { out.push([p.x, p.y]); continue; }
    const from = ring[i - 1], to = ring[(i + 1) % ring.length];
    for (let k = 1; k <= 8; k++) {
      const t = k / 8, u = 1 - t;
      out.push([u * u * from.x + 2 * u * t * p.x + t * t * to.x, u * u * from.y + 2 * u * t * p.y + t * t * to.y]);
    }
    i++;
  }
  return out;
}
