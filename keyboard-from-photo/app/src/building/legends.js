// The keycaps' faces as one texture: a cell per keycap top, filled with the cap's colour and its
// legends drawn where the board prints them. The twin of eval/references/building/legends.py (the
// reference, which lists the 19 arrangements): the same cells in the same places, so every cap's
// texture coordinates are the Python builder's; the legends are drawn on a canvas with the same
// fonts (Noto Sans SemiBold, then Noto Sans Symbols 2, then Noto Sans Math, chosen per character
// by the fonts' own character maps; a character none has is left out). Font rasterising differs a
// little from Pillow's, so the image is not the same bit for bit.
//
//   const layout = layoutAtlas(faces);              // the cells, without drawing
//   const png = await paintAtlas(layout, faces, fonts);
//
// fonts: loadFonts([semibold, symbols2, math]) (ArrayBuffers), or null. Without fonts or without a
// canvas (Node), the atlas is painted plain: every cell its cap colour, no legends.
//
// Marks on a cap (keyboard/1 keys[].marks: stains, dirt, scratches, shine, stickers, discoloration)
// are painted over its cell after the legends; a case decal's cell (faces[].decal) is clear round
// its text, drawn in type (decals.py drawn: the photo's pixels need its camera).

import { pyRound } from "./python-numbers.js";
import { encodePng } from "./png-encoding.js";

export const PX_PER_MM = 12;
export const PAD = 6;                                       // px of plain cap colour round each cell

// faces: [{ wMm, hMm, capRgb, legend, style, colour, worn }]. Returns the atlas's side (px), each
// face's place (px) and, per face, its rect [u0, v0, u1, v1] in 0..1 (v down, as glTF) and a
// plain spot [u, v] for the cap's sides.
export function layoutAtlas(faces) {
  const sizes = faces.map((f) => [pyRound(f.wMm * PX_PER_MM), pyRound(f.hMm * PX_PER_MM)]);
  let width = 2048, places, height;
  for (;;) {                                                // shelf packing; grow the height to fit
    let x = 0, y = 0, rowH = 0;
    places = [];
    for (const [w, h] of sizes) {
      const cw = w + 2 * PAD, ch = h + 2 * PAD;
      if (x + cw > width) { x = 0; y += rowH; rowH = 0; }
      places.push([x + PAD, y + PAD]);
      x += cw;
      rowH = Math.max(rowH, ch);
    }
    height = y + rowH;
    if (height <= width) break;
    width *= 2;
  }
  let side = 1;
  while (side < Math.max(width, height)) side *= 2;
  const cells = places.map(([px, py], i) => ({
    rect: [px / side, py / side, (px + sizes[i][0]) / side, (py + sizes[i][1]) / side],
    plain: faces[i].decal ? [px / side, py / side] : [(px - PAD / 2) / side, (py - PAD / 2) / side],
  }));
  return { side, sizes, places, cells };
}

// --- fonts: their character maps and vertical metrics, read from the files ----------------

function tables(view) {
  const out = {};
  const n = view.getUint16(4);
  for (let i = 0; i < n; i++) {
    const at = 12 + 16 * i;
    const tag = String.fromCharCode(...[0, 1, 2, 3].map((k) => view.getUint8(at + k)));
    out[tag] = view.getUint32(at + 8);
  }
  return out;
}

function characters(view, cmap) {
  const chars = new Set();
  const count = view.getUint16(cmap + 2);
  for (let i = 0; i < count; i++) {
    const platform = view.getUint16(cmap + 4 + 8 * i), encoding = view.getUint16(cmap + 6 + 8 * i);
    if (!(platform === 0 || (platform === 3 && (encoding === 1 || encoding === 10)))) continue;
    const sub = cmap + view.getUint32(cmap + 8 + 8 * i);
    const format = view.getUint16(sub);
    if (format === 4) {
      const segs = view.getUint16(sub + 6) / 2;
      const ends = sub + 14, starts = ends + 2 * segs + 2, deltas = starts + 2 * segs, ranges = deltas + 2 * segs;
      for (let s = 0; s < segs; s++) {
        const end = view.getUint16(ends + 2 * s), start = view.getUint16(starts + 2 * s);
        const delta = view.getInt16(deltas + 2 * s), range = view.getUint16(ranges + 2 * s);
        for (let c = start; c <= end && c !== 0xffff; c++) {
          let glyph = range === 0 ? c : view.getUint16(ranges + 2 * s + range + 2 * (c - start));
          if (range !== 0 && glyph === 0) continue;
          glyph = (glyph + delta) & 0xffff;
          if (glyph) chars.add(c);
        }
      }
    } else if (format === 12) {
      const groups = view.getUint32(sub + 12);
      for (let g = 0; g < groups; g++) {
        const start = view.getUint32(sub + 16 + 12 * g), end = view.getUint32(sub + 20 + 12 * g), glyph = view.getUint32(sub + 24 + 12 * g);
        for (let c = start; c <= end; c++) if (glyph + (c - start)) chars.add(c);
      }
    }
  }
  return chars;
}

let fontCount = 0;
// The three fonts (ArrayBuffers, in order of preference), registered for the canvas.
export async function loadFonts(buffers) {
  const fonts = [];
  for (const buffer of buffers) {
    const view = new DataView(buffer);
    const t = tables(view);
    const upem = view.getUint16(t.head + 18);
    const middle = (view.getInt16(t.hhea + 4) + view.getInt16(t.hhea + 6)) / 2 / upem;   // (ascender + descender) / 2, per px of size
    const family = `seetangent-legend-${++fontCount}`;
    const set = globalThis.document?.fonts ?? globalThis.fonts;
    if (set && typeof FontFace !== "undefined") {
      const face = new FontFace(family, buffer);
      await face.load();
      set.add(face);
    }
    fonts.push({ family, chars: characters(view, t.cmap), middle });
  }
  return fonts;
}

// --- drawing ----------------------------------------------------------------------------

// The line cut into runs that one font draws, chosen per character by the fonts' character maps.
function runs(line, fonts) {
  const out = [];
  for (const ch of line) {
    const cp = ch.codePointAt(0);
    const i = fonts.findIndex((f) => f.chars.has(cp) || ch === " ");
    if (i < 0) continue;                                    // no font has it: leave it out, never a box
    if (out.length && out[out.length - 1][0] === i) out[out.length - 1][1] += ch;
    else out.push([i, ch]);
  }
  return out;
}

const css = (rgb) => `rgb(${rgb[0]},${rgb[1]},${rgb[2]})`;

function text(ctx, fonts, [x, y], value, size, fill, anchor) {
  const lines = String(value ?? "").split("\n");
  const lh = size * 1.05;
  if (anchor[1] === "m") y -= (lines.length - 1) * lh / 2;
  ctx.fillStyle = css(fill);
  lines.forEach((line, i) => {
    const parts = runs(line, fonts);
    const widthOf = (f, t) => { ctx.font = `${size}px "${fonts[f].family}"`; return ctx.measureText(t).width; };
    const width = parts.reduce((s, [f, t]) => s + widthOf(f, t), 0);
    let cx = anchor[0] === "m" ? x - width / 2 : anchor[0] === "r" ? x - width : x;
    for (const [f, t] of parts) {
      ctx.font = `${size}px "${fonts[f].family}"`;
      ctx.fillText(t, cx, y + i * lh + fonts[f].middle * size);   // the anchor is the run's middle
      cx += ctx.measureText(t).width;
    }
  });
}

// box: [x0, y0, x1, y1] px of the cap's top face in the atlas.
function drawCell(ctx, fonts, [x0, y0, x1, y1], capRgb, legend, style, colour, worn) {
  ctx.fillStyle = css(capRgb);
  ctx.fillRect(x0 - PAD, y0 - PAD, x1 - x0 + 2 * PAD + 1, y1 - y0 + 2 * PAD + 1);
  if (worn === "all" || !legend || !fonts) return;
  const w = x1 - x0, h = y1 - y0;
  const u = Math.min(w, h);                                 // the size legends scale with: a 1 u cap's top
  const main = worn === "main" ? "" : legend.main ?? "";
  const big = pyRound(0.42 * u), mid = pyRound(0.30 * u), small = pyRound(0.21 * u);
  const cx = (x0 + x1) / 2;
  const extra = legend.extra ?? [];
  const put = (xy, value, size, anchor, fill = colour) => text(ctx, fonts, xy, value, size, fill, anchor);
  if (style === "center") put([cx, y0 + 0.40 * h], main, big, "mm");
  else if (style === "small") put([cx, y0 + 0.45 * h], main, small, "mm");
  else if (style === "stack") {
    put([cx, y0 + 0.28 * h], legend.shift ?? "", mid, "mm");
    put([cx, y0 + 0.70 * h], main, mid, "mm");
  } else if (style === "numpad") {
    put([cx, y0 + 0.32 * h], main, big, "mm");
    for (const e of extra.slice(0, 1)) put([cx, y0 + 0.76 * h], e, small, "mm");
  } else if (style === "left") put([x0 + 0.12 * u, y0 + 0.45 * h], main, big, "lm");
  else if (style === "left-small") put([x0 + 0.12 * u, y0 + 0.5 * h], main, small, "lm");
  else if (style === "nordic") {
    put([x0 + 0.14 * u, y0 + 0.30 * h], legend.shift ?? "", mid, "lm");
    put([x0 + 0.14 * u, y0 + 0.68 * h], main, mid, "lm");
    put([x1 - 0.14 * u, y0 + 0.68 * h], legend.altgr ?? "", mid, "rm");
  } else if (style === "fkey") {
    put([cx, y0 + 0.30 * h], main, small, "mm");
    for (const e of extra.slice(0, 1)) put([cx, y0 + 0.66 * h], e, small, "mm");
  } else if (style === "corners") {
    put([x0 + 0.16 * u, y0 + 0.32 * h], main, mid, "lm");
    if (extra.length > 0) put([x0 + 0.52 * u, y0 + 0.32 * h], extra[0], mid, "lm");
    if (extra.length > 1) put([x0 + 0.16 * u, y0 + 0.70 * h], extra[1], mid, "lm");
  } else if (style === "letter-altgr") {
    put([cx, y0 + 0.40 * h], main, big, "mm");
    for (const e of extra.slice(0, 1)) put([x1 - 0.14 * u, y0 + 0.74 * h], e, small, "rm");
  } else if (style === "left-top") {
    put([x0 + 0.12 * u, y0 + 0.30 * h], main, small, "lm");
    for (const e of extra.slice(0, 1)) put([x0 + 0.12 * u, y0 + 0.30 * h + 1.15 * small], e, small, "lm");
  } else if (style === "letter-numpad" || style === "nordic-numpad") {
    if (style === "letter-numpad") {
      put([x0 + 0.16 * u, y0 + 0.42 * h], main, big, "lm");
      if (extra.length > 1) put([x1 - 0.14 * u, y0 + 0.74 * h], extra[1], small, "rm");
    } else {
      put([x0 + 0.14 * u, y0 + 0.30 * h], legend.shift ?? "", mid, "lm");
      put([x0 + 0.14 * u, y0 + 0.68 * h], main, mid, "lm");
      put([x1 - 0.14 * u, y0 + 0.68 * h], legend.altgr ?? "", mid, "rm");
    }
    if (extra.length) put([x1 - 0.14 * u, y0 + 0.22 * h], extra[0], small, "rm", colour.map((c) => Math.trunc(c * 0.72)));
  } else if (style === "logo") {                            // a maker's mark; "raspberry": the Pi's berry
    if (extra.includes("raspberry")) {
      const bx = (x0 + x1) / 2, by = y0 + 0.52 * h, r = 0.075 * u;
      ctx.strokeStyle = css(colour);
      ctx.lineWidth = 2;
      const ring = (ex0, ey0, ex1, ey1) => {
        ctx.beginPath();
        ctx.ellipse((ex0 + ex1) / 2, (ey0 + ey1) / 2, Math.max((ex1 - ex0) / 2 - 1, 0), Math.max((ey1 - ey0) / 2 - 1, 0), 0, 0, 2 * Math.PI);
        ctx.stroke();
      };
      for (const [dx, dy] of [[-1, -0.6], [1, -0.6], [0, -0.2], [-1.1, 0.4], [1.1, 0.4], [0, 0.9], [-0.55, 1.4], [0.55, 1.4], [0, 0.4]]) {
        ring(bx + dx * r * 1.05 - r, by + dy * r * 1.05 - r, bx + dx * r * 1.05 + r, by + dy * r * 1.05 + r);
      }
      ring(bx - 2.1 * r, by - 2.4 * r, bx - 0.2 * r, by - 1.2 * r);
      ring(bx + 0.2 * r, by - 2.4 * r, bx + 2.1 * r, by - 1.2 * r);
    }
  } else if (style === "fkey-apple") {
    put([cx, y0 + 0.40 * h], main, mid, "mm");
    for (const e of extra.slice(0, 1)) put([x1 - 0.12 * u, y0 + 0.78 * h], e, pyRound(0.16 * u), "rm");
  } else if (style === "left-bottom") put([x0 + 0.14 * u, y0 + 0.72 * h], main, small, "lm");
  else if (style === "right-bottom") put([x1 - 0.14 * u, y0 + 0.72 * h], main, small, "rm");
  else if (style === "apple-mod") {
    for (const e of extra.slice(0, 1)) put([x1 - 0.14 * u, y0 + 0.28 * h], e, small, "rm");
    const right = String(legend.side ?? "").includes("Right");
    put([right ? x1 - 0.14 * u : x0 + 0.14 * u, y0 + 0.74 * h], main, small, right ? "rm" : "lm");
  } else if (style === "tab") {
    put([x0 + 0.12 * u, y0 + 0.55 * h], main, small, "lm");
    extra.slice(0, 2).forEach((e, i) => put([x1 - 0.25 * u, y0 + (0.3 + 0.4 * i) * h], e, small, "mm"));
  }
}

// A case decal with no photo to take it from: its text in type, fitted to its cell, else clear.
function drawDecal(ctx, fonts, [px, py, w, h], decal) {
  if (!decal.text || !fonts) return;
  const rgb = rgbOf(decal.colour || "#d8d8d8");
  let size = Math.max(8, Math.trunc(h * 0.8));
  const width = () => { ctx.font = `${size}px "${fonts[0].family}"`; return ctx.measureText(decal.text).width; };
  while (width() > w * 0.95 && size > 8) size -= 2;
  ctx.fillStyle = css(rgb);
  ctx.textAlign = "center";
  ctx.fillText(decal.text, px + w / 2, py + h / 2 + fonts[0].middle * size);
  ctx.textAlign = "left";
}

// Marks on a cap's top as the photo shows them: what each kind draws, its colour and strength
// when the mark gives none (legends.py MARKS), and the same small generator, so a mark lands in
// the same place as in Python's atlas.
const MARKS = { stain: ["#5b4a36", 0.45], dirt: ["#3a2f25", 0.6], scratch: ["#ffffff", 0.35], shine: ["#ffffff", 0.22],
  sticker: ["#f4f1e8", 1.0], discoloration: ["#c9b26b", 0.25] };
const rgbOf = (h) => [1, 3, 5].map((i) => parseInt(h.slice(i, i + 2), 16));

function* lcg(seed) {
  let state = Number((BigInt(Math.trunc(seed)) * 2654435761n + 1n) % 4294967296n);
  for (;;) {
    state = Number((1664525n * BigInt(state) + 1013904223n) % 4294967296n);
    yield state / 4294967296;
  }
}

function drawMarks(ctx, [x0, y0, x1, y1], marks) {
  if (!marks?.length) return;
  const w = x1 - x0, h = y1 - y0, u = Math.min(w, h);
  ctx.save();
  ctx.beginPath();
  ctx.rect(x0, y0, w, h);
  ctx.clip();
  for (const mark of marks) {
    const kind = mark.kind ?? "stain";
    const [colour, strength] = MARKS[kind] ?? MARKS.stain;
    const rgb = rgbOf(mark.colour || colour);
    const alpha = Math.round(255 * Number(mark.opacity ?? strength)) / 255;
    const [mu, mv] = mark.at ?? [0.5, 0.5];
    const cx = x0 + mu * w, cy = y0 + mv * h;
    const r = Math.max(1.0, Number(mark.size ?? 0.35) * u / 2);
    const rand = lcg(mark.seed ?? 1);
    const next = () => rand.next().value;
    ctx.fillStyle = ctx.strokeStyle = `rgba(${rgb[0]},${rgb[1]},${rgb[2]},${alpha})`;
    ctx.filter = "none";
    if (kind === "discoloration") ctx.fillRect(x0, y0, w, h);
    else if (kind === "sticker") {
      ctx.beginPath();
      ctx.roundRect(cx - r, cy - r * 0.7, 2 * r, 1.4 * r, r * 0.12);
      ctx.fill();
    } else if (kind === "dirt") {
      for (let n = Math.trunc(20 + 80 * Number(mark.size ?? 0.35)); n > 0; n--) {
        const a = next() * 6.2832, dist = next() ** 0.5 * r, s = 0.6 + next() * 1.6;
        ctx.beginPath();
        ctx.ellipse(cx + dist * Math.cos(a), cy + dist * Math.sin(a), s, s, 0, 0, 2 * Math.PI);
        ctx.fill();
      }
    } else if (kind === "scratch") {
      ctx.lineWidth = Math.max(1, Math.round(u / 90));
      for (let n = 0; n < 3; n++) {
        const a = next() * 3.1416, off = (next() - 0.5) * r, dx = Math.cos(a) * r, dy = Math.sin(a) * r;
        ctx.beginPath();
        ctx.moveTo(cx - dx + off, cy - dy);
        ctx.lineTo(cx + dx + off, cy + dy);
        ctx.stroke();
      }
    } else {                                                // stain, shine: a soft blot
      ctx.filter = `blur(${r * (kind === "stain" ? 0.35 : 0.6)}px)`;
      ctx.beginPath();
      ctx.ellipse(cx, cy, r, r * 0.75, 0, 0, 2 * Math.PI);
      ctx.fill();
    }
  }
  ctx.restore();
}

function canvasOf(side) {
  if (typeof OffscreenCanvas !== "undefined") return new OffscreenCanvas(side, side);
  if (globalThis.document) return Object.assign(document.createElement("canvas"), { width: side, height: side });
  return null;
}

async function pngOf(canvas) {
  const blob = canvas.convertToBlob ? await canvas.convertToBlob({ type: "image/png" })
    : await new Promise((resolve) => canvas.toBlob(resolve, "image/png"));
  return new Uint8Array(await blob.arrayBuffer());
}

// The atlas as PNG bytes.
export async function paintAtlas(layout, faces, fonts = null) {
  const { side, sizes, places } = layout;
  const canvas = canvasOf(side);
  if (!canvas) return paintPlain(layout, faces);
  const ctx = canvas.getContext("2d");
  ctx.fillStyle = "rgb(128,128,128)";
  ctx.fillRect(0, 0, side, side);
  ctx.textBaseline = "alphabetic";
  ctx.textAlign = "left";
  faces.forEach((f, i) => {
    const [px, py] = places[i], [w, h] = sizes[i];
    if (f.decal) {
      ctx.clearRect(px - PAD, py - PAD, w + 2 * PAD, h + 2 * PAD);
      drawDecal(ctx, fonts, [px, py, w, h], f.decal);
      return;
    }
    drawCell(ctx, fonts, [px, py, px + w, py + h], f.capRgb, f.legend, f.style ?? "center", f.colour ?? [230, 230, 230], f.worn);
    drawMarks(ctx, [px, py, px + w, py + h], f.marks);
  });
  return pngOf(canvas);
}

// Without a canvas: every cell its cap colour, no legends; a decal's cell clear.
async function paintPlain({ side, sizes, places }, faces) {
  const rgba = new Uint8Array(side * side * 4);
  for (let i = 0; i < side * side; i++) rgba.set([128, 128, 128, 255], i * 4);
  faces.forEach((f, i) => {
    const [px, py] = places[i], [w, h] = sizes[i];
    const fill = f.decal ? [0, 0, 0, 0] : [...f.capRgb, 255], reach = f.decal ? PAD - 1 : PAD;
    for (let y = Math.max(py - PAD, 0); y <= Math.min(py + h + reach, side - 1); y++) {
      for (let x = Math.max(px - PAD, 0); x <= Math.min(px + w + reach, side - 1); x++) rgba.set(fill, (y * side + x) * 4);
    }
  });
  return encodePng(rgba, side, side);
}
