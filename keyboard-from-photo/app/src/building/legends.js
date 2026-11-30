// The keycaps' faces as one texture: a cell per keycap top, filled with the cap's colour and its
// legends drawn where the board prints them, in Noto Sans SemiBold (then Noto Sans Symbols 2, then
// Noto Sans Math, chosen per character by the fonts' own character maps; a character none has is
// left out; OFL, data/fonts/). Sides of a cap sample a plain spot of its own cell, so one texture
// carries every cap colour and legend. Drawn by raster.js, so the atlas is the same pixels in Node
// and in the browser.
//
// A key's drawing comes from its legend (keyboard/1: main, shift, altgr, extra) and its layout:
//   center       main large, centred in the upper part (letters, arrows)
//   small        main small, centred (F-keys, Esc, nav and modifier names); "\n" breaks lines
//   word         main a little larger than small, centred (a word on a cap whose description gives no layout)
//   stack        shift above, main below, centred (number row, punctuation)
//   numpad       main large on top, extra[0] small below (numpad keys with a second function)
//   left         main large, at the left (a backspace arrow)
//   left-small   main small at the left, vertically centred (Caps Lock, Shift)
//   tab          main small at the left, extra stacked at the right (Tab with its arrows)
//   nordic       shift top left, main bottom left, altgr bottom right (Nordic number and punctuation keys)
//   fkey         main small above, extra[0] (an icon) below
//   corners      main top left, extra[0] top right, extra[1] bottom left (combined Nordic caps: Ø Ö / Æ)
//   letter-altgr a letter large, extra[0] (its AltGr sign) small at the lower right
//   letter-kana  main at the upper left, altgr (its kana) at the lower right (Japanese letter keys)
//   left-top     main small at the upper left, extra[0] below it (the Pi's labels)
//   letter-numpad / nordic-numpad  a letter or a Nordic key with its numpad sign small and dim at the upper right
//   logo         a mark drawn on the key: extra ["raspberry"] the Raspberry Pi berry
//   fkey-apple   main (an icon) above, extra[0] (F1...) small at the lower right
//   fkey-short   the same on a half-height key: the icon in the middle, F1... small at its right
//   left-bottom / right-bottom  main small in that corner (Apple's Shift, Tab, Return, Delete)
//   apple-mod    extra[0] (⌘ ⌥ ^) at the top right, main (cmd, alt, ctrl) at the bottom left
// Worn legends (legend.worn: "all" or "main") are left out, as the board looks. Marks (keys[].marks:
// stains, dirt, scratches, shine, stickers, discoloration) are painted over the cell, a sticker with
// its picture (an icon or text in its ink); a case decal's cell is its picture from the photo, or its
// icon or text in type, on its paper or clear.
// What people print on their own caps: legend.font draws the legend fields in another typeface
// (serif, mono, rounded, condensed, script, pixel, blackletter, hand: one free font each, then the
// three above for what it lacks), and legend.glyphs (top surface) draw over the arrangement, each at
// its pos (KLE's nine places on the top), size and colour, a text in its font or an icon by name
// (Font Awesome Free, data/fonts/icons.json). Those fonts are `extra` (loadExtra); without it they
// fall back to the three and icons are left out.
//
//   const layout = layoutAtlas(faces);              // the cells, without drawing
//   const png = await paintAtlas(layout, faces, fonts, extra);   // fonts: loadFonts([...]), or null: no legends

import { pyRound } from "./python-numbers.js";
import { encodePng } from "./png-encoding.js";
import { ellipse, readFont, ring, roundedBox, stroke, surface } from "./raster.js";

export const PX_PER_MM = 12;
export const PAD = 6;                                       // px of plain cap colour round each cell
const ATLAS_WIDTH = 2048;                                   // px, at first
// The px per mm a face w x h mm is drawn at: a decal wider than the atlas (a wide case's whole strip) is drawn smaller.
export const facePxPerMm = (w, h) => Math.min(PX_PER_MM, (ATLAS_WIDTH - 2 * PAD) / Math.max(w, h));

// faces: [{ wMm, hMm, capRgb, legend, style, colour, worn }]. Returns the atlas's side (px), each
// face's place (px) and, per face, its rect [u0, v0, u1, v1] in 0..1 (v down, as glTF) and a
// plain spot [u, v] for the cap's sides.
export function layoutAtlas(faces) {
  const sizes = faces.map((f) => [f.wMm, f.hMm].map((v) => pyRound(v * (f.decal ? facePxPerMm(f.wMm, f.hMm) : PX_PER_MM))));
  let width = ATLAS_WIDTH, places, height;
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

// The three fonts (ArrayBuffers, in order of preference), read for drawing.
export async function loadFonts(buffers, axes = null) {   // axes: a variable font's instance ({ wght: 500 })
  return buffers.map((b) => readFont(b, axes));
}

// The custom caps' fonts, read for drawing: families { serif: ArrayBuffer, ... }, icons { solid, brands }
// (ArrayBuffers) and names (icons.json: name -> [font, code point], font "text" for a legend font's).
export async function loadExtra({ families, icons, names }) {
  const read = (o) => Object.fromEntries(Object.entries(o).map(([k, b]) => [k, readFont(b)]));
  return { families: read(families), icons: read(icons), names: names.icons ?? names };
}

// The fonts a legend in this family is drawn with: its own first, then the three.
const typeface = (fonts, extra, family) => (family && extra?.families[family] ? [extra.families[family], ...fonts] : fonts);

// An icon by name, its outline's box centred on [x, y] (anchor "mm"; "lm" / "rm": its left or right
// edge there), `size` px tall as a glyph of that font. Left out when no font has it.
function icon(s, fonts, extra, name, [x, y], size, fill, anchor = "mm") {
  const [which, cp] = extra?.names[name] ?? [];
  const font = which === "text" ? fonts.find((f) => f.chars.has(cp)) : extra?.icons[which];
  if (!font || !font.chars.has(cp)) return;
  const path = font.path(font.glyph(cp), size, 0, 0);
  const xs = path.flat().map((q) => q[0]), ys = path.flat().map((q) => q[1]);
  if (!xs.length) return;
  const [x0, x1, y0, y1] = [Math.min(...xs), Math.max(...xs), Math.min(...ys), Math.max(...ys)];
  const dx = anchor[0] === "l" ? x - x0 : anchor[0] === "r" ? x - x1 : x - (x0 + x1) / 2;
  s.fill(path.map((c) => c.map(([px, py]) => [px + dx, py + y - (y0 + y1) / 2])), [...fill, 255]);
}

// legend.glyphs' places on a cap's top: across (share of the top from its left, or 0.14 u in from
// an edge), down (share of its depth) and the anchor.
const PLACES = { "top-left": ["l", 0.28], "top-center": ["m", 0.28], "top-right": ["r", 0.28], "center-left": ["l", 0.5], center: ["m", 0.45],
  "center-right": ["r", 0.5], "bottom-left": ["l", 0.72], "bottom-center": ["m", 0.72], "bottom-right": ["r", 0.72] };
const GLYPH_SIZE = { small: 0.21, normal: 0.30, large: 0.42 };

function drawGlyphs(s, fonts, extra, [x0, y0, x1, y1], glyphs, colour) {
  const w = x1 - x0, h = y1 - y0, u = Math.min(w, h);
  for (const g of glyphs) {
    if ((g.surface ?? "top") !== "top" || !((g.pos ?? "center") in PLACES)) continue;
    const [across, down] = PLACES[g.pos ?? "center"];
    const x = across === "l" ? x0 + 0.14 * u : across === "r" ? x1 - 0.14 * u : (x0 + x1) / 2;
    const fill = g.colour ? rgbOf(g.colour) : colour;
    if (g.icon) {
      icon(s, fonts, extra, g.icon, [x, y0 + down * h], pyRound((GLYPH_SIZE[g.size ?? "normal"] + 0.06) * u), fill, `${across}m`);
    } else if (g.text) {
      const faces = typeface(fonts, extra, g.font);
      let size = pyRound(GLYPH_SIZE[g.size ?? "normal"] * u);
      const widest = Math.max(...String(g.text).split("\n").map((line) => runs(line, faces).reduce((n, [f, t]) => n + runWidth(faces[f], t, size), 0)));
      if (widest > 0.84 * w) size = Math.max(6, Math.trunc(size * 0.84 * w / widest));   // a word fitted to its cap
      text(s, faces, [x, y0 + down * h], g.text, size, fill, `${across}m`);
    }
  }
}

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

const runWidth = (font, text, size) => [...text].reduce((w, ch) => w + font.width(font.glyph(ch.codePointAt(0)), size), 0);

// Text on the surface: "\n" breaks lines; anchor as PIL's ("mm", "lm", "rm": left, middle or
// right; middle of the line's height), each run placed by its own font's metrics. When `clip`
// ([cx0, cy0, cx1, cy1]) is given, glyphs are clipped to that cell so no pixel can spill into PAD.
export function text(s, fonts, [x, y], value, size, fill, anchor, clip = null) {
  const lines = String(value ?? "").split("\n");
  const lh = size * 1.05;
  if (anchor[1] === "m") y -= (lines.length - 1) * lh / 2;
  const target = clip ? surface(Math.max(1, clip[2] - clip[0]), Math.max(1, clip[3] - clip[1])) : s;
  const ox = clip ? clip[0] : 0, oy = clip ? clip[1] : 0;
  lines.forEach((line, i) => {
    const parts = runs(line, fonts);
    const width = parts.reduce((w, [f, t]) => w + runWidth(fonts[f], t, size), 0);
    let cx = anchor[0] === "m" ? x - width / 2 : anchor[0] === "r" ? x - width : x;
    for (const [f, t] of parts) {
      const font = fonts[f], base = y + i * lh + font.middle * size;   // the anchor is the run's middle
      for (const ch of t) {
        const g = font.glyph(ch.codePointAt(0));
        const path = font.path(g, size, cx - ox, base - oy);
        if (path.length) target.fill(path, [...fill, 255]);
        cx += font.width(g, size);
      }
    }
  });
  if (clip) {
    const cw = target.width, ch = target.height;
    for (let py = 0; py < ch; py++) {
      const sy = oy + py;
      if (sy < 0 || sy >= s.height) continue;
      for (let px = 0; px < cw; px++) {
        const sx = ox + px;
        if (sx < 0 || sx >= s.width) continue;
        const ti = (py * cw + px) * 4;
        const a = target.data[ti + 3];
        if (!a) continue;
        const si = (sy * s.width + sx) * 4;
        const k = a / 255, da = s.data[si + 3] / 255, oa = k + da * (1 - k);
        if (oa <= 0) continue;
        s.data[si] = Math.round((target.data[ti] * k + s.data[si] * da * (1 - k)) / oa);
        s.data[si + 1] = Math.round((target.data[ti + 1] * k + s.data[si + 1] * da * (1 - k)) / oa);
        s.data[si + 2] = Math.round((target.data[ti + 2] * k + s.data[si + 2] * da * (1 - k)) / oa);
        s.data[si + 3] = Math.round(oa * 255);
      }
    }
  }
}

// Shrinks `size` when `value` (possibly multi-line) exceeds `maxW` or `maxH`, keeping legends crisp and inside the cap.
function fitSize(fonts, value, size, maxW, maxH = Infinity) {
  const lines = String(value ?? "").split("\n");
  if (!lines.length || !lines.some(Boolean)) return size;
  let widest = 0;
  for (const line of lines) {
    const w = runs(line, fonts).reduce((acc, [f, t]) => acc + runWidth(fonts[f], t, size), 0);
    if (w > widest) widest = w;
  }
  let s = size;
  if (widest > maxW && maxW > 0) s = Math.min(s, Math.trunc(size * maxW / widest));
  const totalH = lines.length * s * 1.05;
  if (totalH > maxH && maxH > 0) s = Math.min(s, Math.trunc(s * maxH / totalH));
  return Math.max(6, s);
}

// The raised bar on F and J, moulded in the cap: its lit back edge and the shadow along its front, in the cap's colour.
function homingBar(s, [x0, y0, x1, y1], capRgb) {
  const u = Math.min(x1 - x0, y1 - y0), cx = (x0 + x1) / 2, y = y0 + 0.85 * (y1 - y0), half = 0.15 * u, t = Math.max(1.5, 0.022 * u);
  const to = (target, k) => [...capRgb.map((c) => Math.round(c + (target - c) * k)), 255];
  s.fill(roundedBox(cx - half, y, cx + half, y + 2 * t, t), to(0, 0.34));
  s.fill(roundedBox(cx - half, y - t, cx + half, y + t, t), to(255, 0.3));
}

// box: [x0, y0, x1, y1] px of the cap's top face in the atlas.
function drawCell(s, base, box, capRgb, legend, style, colour, worn, custom = null, bar = false) {
  const [x0, y0, x1, y1] = box;
  s.set(x0 - PAD, y0 - PAD, x1 - x0 + 2 * PAD + 1, y1 - y0 + 2 * PAD + 1, [...capRgb, 255]);
  if (bar && base) homingBar(s, box, capRgb);
  if (worn === "all" || !legend || !base) return;
  if (legend.glyphs?.length) drawGlyphs(s, base, custom, [x0, y0, x1, y1], legend.glyphs, colour);
  const fonts = typeface(base, custom, legend.font);
  const w = x1 - x0, h = y1 - y0;
  const u = Math.min(w, h);                                 // the size legends scale with: a 1 u cap's top
  const main = worn === "main" ? "" : legend.main ?? "";
  const big = pyRound(0.42 * u), mid = pyRound(0.30 * u), small = pyRound(0.21 * u);
  const cx = (x0 + x1) / 2;
  const extra = legend.extra ?? [];
  const clip = [x0 + 2, y0 + 2, x1 - 2, y1 - 2];
  const put = (xy, value, size, anchor, fill = colour, maxW = 0.82 * w, maxH = 0.78 * h) => {
    if (!value) return;
    const fitted = fitSize(fonts, value, size, maxW, maxH);
    text(s, fonts, xy, value, fitted, fill, anchor, clip);
  };
  if (style === "center") put([cx, y0 + 0.44 * h], main, big, "mm", colour, 0.80 * w, 0.72 * h);
  else if (style === "small") put([cx, y0 + 0.48 * h], main, small, "mm", colour, 0.82 * w, 0.76 * h);
  else if (style === "word") put([cx, y0 + 0.48 * h], main, pyRound(0.255 * u), "mm", colour, 0.82 * w, 0.76 * h);
  else if (style === "stack") {
    put([cx, y0 + 0.28 * h], legend.shift ?? "", mid, "mm", colour, 0.80 * w, 0.36 * h);
    put([cx, y0 + 0.70 * h], main, mid, "mm", colour, 0.80 * w, 0.36 * h);
  } else if (style === "numpad") {
    put([cx, y0 + 0.32 * h], main, big, "mm", colour, 0.80 * w, 0.42 * h);
    for (const e of extra.slice(0, 1)) put([cx, y0 + 0.75 * h], e, small, "mm", colour, 0.82 * w, 0.30 * h);
  } else if (style === "left") put([x0 + 0.14 * u, y0 + 0.48 * h], main, big, "lm", colour, Math.max(0.6 * w, w - 0.28 * u), 0.72 * h);
  else if (style === "left-small") put([x0 + 0.14 * u, y0 + 0.50 * h], main, small, "lm", colour, Math.max(0.6 * w, w - 0.28 * u), 0.72 * h);
  else if (style === "nordic") {
    put([x0 + 0.14 * u, y0 + 0.30 * h], legend.shift ?? "", mid, "lm", colour, 0.72 * w, 0.36 * h);
    put([x0 + 0.14 * u, y0 + 0.68 * h], main, mid, "lm", colour, legend.altgr ? 0.44 * w : 0.72 * w, 0.36 * h);
    put([x1 - 0.14 * u, y0 + 0.68 * h], legend.altgr ?? "", mid, "rm", colour, 0.44 * w, 0.36 * h);
  } else if (style === "fkey") {
    put([cx, y0 + 0.30 * h], main, small, "mm", colour, 0.80 * w, 0.34 * h);
    for (const e of extra.slice(0, 1)) put([cx, y0 + 0.68 * h], e, small, "mm", colour, 0.80 * w, 0.34 * h);
  } else if (style === "corners") {
    put([x0 + 0.14 * u, y0 + 0.31 * h], main, mid, "lm", colour, 0.40 * w, 0.36 * h);
    if (extra.length > 0) put([x1 - 0.14 * u, y0 + 0.31 * h], extra[0], mid, "rm", colour, 0.40 * w, 0.36 * h);
    if (extra.length > 1) put([x0 + 0.14 * u, y0 + 0.70 * h], extra[1], mid, "lm", colour, 0.44 * w, 0.36 * h);
  } else if (style === "letter-altgr") {
    put([cx, y0 + 0.40 * h], main, big, "mm", colour, 0.76 * w, 0.52 * h);
    put([x1 - 0.14 * u, y0 + 0.74 * h], extra[0] ?? legend.altgr ?? "", small, "rm", colour, 0.44 * w, 0.30 * h);
  } else if (style === "letter-kana") {
    put([x0 + 0.15 * u, y0 + 0.32 * h], main, mid, "lm", colour, 0.46 * w, 0.38 * h);
    put([x1 - 0.14 * u, y0 + 0.70 * h], legend.altgr ?? "", mid, "rm", colour, 0.46 * w, 0.38 * h);
  } else if (style === "left-top") {
    put([x0 + 0.12 * u, y0 + 0.30 * h], main, small, "lm", colour, Math.max(0.6 * w, w - 0.24 * u), 0.34 * h);
    for (const e of extra.slice(0, 1)) put([x0 + 0.12 * u, y0 + 0.30 * h + 1.15 * small], e, small, "lm", colour, Math.max(0.6 * w, w - 0.24 * u), 0.34 * h);
  } else if (style === "letter-numpad" || style === "nordic-numpad") {
    if (style === "letter-numpad") {
      put([x0 + 0.15 * u, y0 + 0.42 * h], main, big, "lm", colour, 0.52 * w, 0.52 * h);
      if (extra.length > 1) put([x1 - 0.14 * u, y0 + 0.74 * h], extra[1], small, "rm", colour, 0.40 * w, 0.28 * h);
    } else {
      put([x0 + 0.14 * u, y0 + 0.30 * h], legend.shift ?? "", mid, "lm", colour, 0.44 * w, 0.34 * h);
      put([x0 + 0.14 * u, y0 + 0.68 * h], main, mid, "lm", colour, legend.altgr ? 0.44 * w : 0.72 * w, 0.34 * h);
      put([x1 - 0.14 * u, y0 + 0.68 * h], legend.altgr ?? "", mid, "rm", colour, 0.44 * w, 0.34 * h);
    }
    if (extra.length) put([x1 - 0.14 * u, y0 + 0.22 * h], extra[0], small, "rm", colour.map((c) => Math.trunc(c * 0.72)), 0.36 * w, 0.26 * h);
  } else if (style === "logo") {                            // a maker's mark; "raspberry": the Pi's berry
    if (extra.includes("raspberry")) {
      const bx = (x0 + x1) / 2, by = y0 + 0.52 * h, r = 0.075 * u;
      const circle = (ex0, ey0, ex1, ey1) => s.fill(ring((ex0 + ex1) / 2, (ey0 + ey1) / 2, (ex1 - ex0) / 2, (ey1 - ey0) / 2, 2), [...colour, 255]);
      for (const [dx, dy] of [[-1, -0.6], [1, -0.6], [0, -0.2], [-1.1, 0.4], [1.1, 0.4], [0, 0.9], [-0.55, 1.4], [0.55, 1.4], [0, 0.4]]) {
        circle(bx + dx * r * 1.05 - r, by + dy * r * 1.05 - r, bx + dx * r * 1.05 + r, by + dy * r * 1.05 + r);
      }
      circle(bx - 2.1 * r, by - 2.4 * r, bx - 0.2 * r, by - 1.2 * r);
      circle(bx + 0.2 * r, by - 2.4 * r, bx + 2.1 * r, by - 1.2 * r);
    }
  } else if (style === "fkey-apple") {
    put([cx, y0 + 0.40 * h], main, mid, "mm", colour, 0.76 * w, 0.42 * h);
    for (const e of extra.slice(0, 1)) put([x1 - 0.12 * u, y0 + 0.78 * h], e, pyRound(0.16 * u), "rm", colour, 0.44 * w, 0.24 * h);
  } else if (style === "fkey-short") {
    put([cx, y0 + 0.48 * h], main, big, "mm", colour, 0.40 * w, 0.72 * h);
    for (const e of extra.slice(0, 1)) put([x1 - 0.14 * u, y0 + 0.70 * h], e, pyRound(0.24 * u), "rm", colour, 0.28 * w, 0.44 * h);
  } else if (style === "left-bottom") put([x0 + 0.14 * u, y0 + 0.72 * h], main, small, "lm", colour, Math.max(0.6 * w, w - 0.28 * u), 0.36 * h);
  else if (style === "right-bottom") put([x1 - 0.14 * u, y0 + 0.72 * h], main, small, "rm", colour, Math.max(0.6 * w, w - 0.28 * u), 0.36 * h);
  else if (style === "apple-mod") {
    for (const e of extra.slice(0, 1)) put([x1 - 0.14 * u, y0 + 0.28 * h], e, small, "rm", colour, 0.44 * w, 0.30 * h);
    const right = String(legend.side ?? "").includes("Right");
    put([right ? x1 - 0.14 * u : x0 + 0.14 * u, y0 + 0.74 * h], main, small, right ? "rm" : "lm", colour, Math.max(0.6 * w, w - 0.28 * u), 0.34 * h);
  } else if (style === "tab") {
    put([x0 + 0.12 * u, y0 + 0.52 * h], main, small, "lm", colour, Math.max(0.42 * w, w - 0.54 * u), 0.60 * h);
    extra.slice(0, 2).forEach((e, i) => put([x1 - 0.22 * u, y0 + (0.32 + 0.36 * i) * h], e, small, "mm", colour, 0.32 * u, 0.30 * h));
  }
}

const rgbOf = (h) => [1, 3, 5].map((i) => parseInt(h.slice(i, i + 2), 16));

// A case decal with no photo to take it from (decals.py drawn): on its paper (background) or clear,
// its icon, else its text in type, fitted to its cell; else fully clear.
function drawDecal(s, fonts, [px, py, w, h], decal, extra = null) {
  s.set(px - PAD, py - PAD, w + 2 * PAD, h + 2 * PAD, [0, 0, 0, 0]);
  if (decal.background) s.fill(roundedBox(px, py, px + w, py + h, Math.min(w, h) * 0.12), [...rgbOf(decal.background), 255]);
  const ink = rgbOf(decal.colour || (decal.background ? "#202020" : "#d8d8d8"));
  if (decal.icon && fonts) return icon(s, fonts, extra, decal.icon, [px + w / 2, py + h / 2], Math.min(w, h) * 0.7, ink);
  if (!decal.text || !fonts) return;
  let size = Math.max(8, Math.trunc(h * 0.8));
  while (runWidth(fonts[0], decal.text, size) > w * 0.95 && size > 8) size -= 2;
  text(s, [fonts[0]], [px + w / 2, py + h / 2], decal.text, size, ink, "mm");
}

// Marks on a cap's top as the photo shows them: what each kind draws, its colour and strength
// when the mark gives none (legends.py MARKS), and the same small generator (legends.py _rng),
// so a mark lands where Python's does. Painted over the cap's cell, clipped to it.
const MARKS = { stain: ["#5b4a36", 0.45], dirt: ["#3a2f25", 0.6], scratch: ["#ffffff", 0.35], shine: ["#ffffff", 0.22],
  sticker: ["#f4f1e8", 1.0], discoloration: ["#c9b26b", 0.25] };

function* lcg(seed) {
  let state = (BigInt(Math.trunc(seed)) * 2654435761n + 1n) % 4294967296n;
  for (;;) {
    state = (1664525n * state + 1013904223n) % 4294967296n;
    yield Number(state) / 4294967296;
  }
}

function drawMarks(atlas, [x0, y0, x1, y1], marks, fonts = null, extra = null) {
  if (!marks?.length) return;
  const w = x1 - x0, h = y1 - y0, u = Math.min(w, h);
  const cell = surface(w, h);
  for (let y = 0; y < h; y++) cell.data.set(atlas.data.subarray(((y0 + y) * atlas.width + x0) * 4, ((y0 + y) * atlas.width + x1) * 4), y * w * 4);
  for (const mark of marks) {
    const kind = mark.kind ?? "stain";
    const [colour, strength] = MARKS[kind] ?? MARKS.stain;
    const fill = [...rgbOf(mark.colour || colour), Math.round(255 * Number(mark.opacity ?? strength))];
    const [mu, mv] = mark.at ?? [0.5, 0.5];
    const cx = mu * w, cy = mv * h;
    const r = Math.max(1.0, Number(mark.size ?? 0.35) * u / 2);
    const rand = lcg(mark.seed ?? 1);
    const next = () => rand.next().value;
    if (kind === "discoloration") cell.fill([[[0, 0], [w, 0], [w, h], [0, h]]], fill);
    else if (kind === "sticker") {                           // its paper, then its picture in its ink
      const round = mark.shape === "round";
      cell.fill(round ? ellipse(cx, cy, r, r) : roundedBox(cx - r, cy - r * 0.7, cx + r, cy + r * 0.7, r * 0.12), fill);
      const ink = rgbOf(mark.ink || "#202020");
      if (mark.icon && fonts) icon(cell, fonts, extra, mark.icon, [cx, cy], r * (round ? 1.1 : 1.0), ink);
      else if (mark.text && fonts) {
        let size = Math.max(6, Math.trunc(r * 0.9));
        while (runWidth(fonts[0], mark.text, size) > r * (round ? 1.5 : 1.8) && size > 6) size -= 1;
        text(cell, fonts, [cx, cy], mark.text, size, ink, "mm");
      }
    } else if (kind === "dirt") {
      for (let n = Math.trunc(20 + 80 * Number(mark.size ?? 0.35)); n > 0; n--) {
        const a = next() * 6.2832, dist = next() ** 0.5 * r, sz = 0.6 + next() * 1.6;
        cell.fill(ellipse(cx + dist * Math.cos(a), cy + dist * Math.sin(a), sz, sz, 12), fill);
      }
    } else if (kind === "scratch") {
      for (let n = 0; n < 3; n++) {
        const a = next() * 3.1416, off = (next() - 0.5) * r, dx = Math.cos(a) * r, dy = Math.sin(a) * r;
        cell.fill(stroke([cx - dx + off, cy - dy], [cx + dx + off, cy + dy], Math.max(1, Math.round(u / 90))), fill);
      }
    } else cell.fill(ellipse(cx, cy, r, r * 0.75), fill, r * (kind === "stain" ? 0.35 : 0.6));   // stain, shine: a soft blot
  }
  for (let y = 0; y < h; y++) atlas.data.set(cell.data.subarray(y * w * 4, (y + 1) * w * 4), ((y0 + y) * atlas.width + x0) * 4);
}

// The atlas as PNG bytes.
export async function paintAtlas(layout, faces, fonts = null, extra = null) {
  const { side, sizes, places } = layout;
  const s = surface(side, side, [128, 128, 128, 255]);
  faces.forEach((f, i) => {
    const [px, py] = places[i], [w, h] = sizes[i];
    if (f.image) {                                          // a ready picture (a decal from the photo): as it is
      s.set(px - PAD, py - PAD, w + 2 * PAD, h + 2 * PAD, [0, 0, 0, 0]);
      for (let y = 0; y < Math.min(h, f.image.height); y++) {
        s.data.set(f.image.data.subarray(y * f.image.width * 4, (y * f.image.width + Math.min(w, f.image.width)) * 4), ((py + y) * side + px) * 4);
      }
    } else if (f.decal) drawDecal(s, fonts, [px, py, w, h], f.decal, extra);
    else {
      drawCell(s, fonts, [px, py, px + w, py + h], f.capRgb, f.legend, f.style ?? "center", f.colour ?? [230, 230, 230], f.worn, extra, f.bar);
      drawMarks(s, [px, py, px + w, py + h], f.marks, fonts, extra);
    }
  });
  return encodePng(s.data, side, side);
}
