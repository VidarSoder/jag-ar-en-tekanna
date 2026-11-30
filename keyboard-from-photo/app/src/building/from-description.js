// A keyboard/1 description -> the builder's input (model.js build's `ref`). This is the only way in:
// the hand-made references, the synthetic photos and the reader's output all go through it, so a
// description alone builds the keyboard, its legends, colours, internals and animation.
//
//   const ref = toRef(description, library);   // library: description/layouts' layouts, legends, products
//
// What it reads, all keyboard/1 fields: keys[] (place and size in u, rotation r/rx/ry, legend with its
// layout and worn, role and colour, state, pressed, marks, kind "encoder") or layout.ref and its patch
// entries (expand), keycaps.profile / profileGeometry, keycaps.colourway, case.heightMm, case.bezelMm,
// case.cornerRadiusMm, case.keySinkMm, case.colour, case.finish, case.decals, features.controls,
// form.split, internals, case.outlineMm, and bodies[] (placement, shell.outlineMm, shell.heightMm) with
// keys[].body. Where a field is missing the defaults below are used; a description from a photo
// should say which of its values are assumed (provenance), as the references do.

import { cos, radians, sin } from "./python-numbers.js";

export const PITCH = 19.05;
export const DEFAULTS = { heightMm: { front: 18.0, back: 26.0 }, bezelMm: 8.0, cornerRadiusMm: 7.0, keySinkMm: 3.0, legend: "#e6e6e6" };

// The standard layout a form implies when a description names none (form.size, layout.standard).
const BY_FORM = { "100|ansi": "qmk:fullsize_ansi", "100|iso": "qmk:fullsize_iso", "full-plus|ansi": "qmk:fullsize_ansi",
  "full-plus|iso": "qmk:fullsize_iso", "96|ansi": "qmk:fullsize_ansi", "96|iso": "qmk:fullsize_iso",
  "tkl|ansi": "qmk:tkl_ansi", "tkl|iso": "qmk:tkl_iso", "75|ansi": "qmk:75_ansi", "75|iso": "qmk:75_iso",
  "65|ansi": "qmk:65_ansi", "65|iso": "qmk:65_iso", "60|ansi": "qmk:60_ansi", "60|iso": "qmk:60_iso",
  "60|hhkb": "qmk:60_hhkb", "40|ansi": "qmk:ortho_4x12", "40|ortholinear": "qmk:ortho_4x12",
  "100|jis": "qmk:fullsize_jis", "full-plus|jis": "qmk:fullsize_jis", "tkl|jis": "qmk:tkl_jis" };

// A description the builder cannot make a keyboard from, and why (in plain words).
export class BuildError extends Error {}

const copy = (o) => JSON.parse(JSON.stringify(o));
const has = (o, k) => o != null && Object.hasOwn(o, k);

export function language(kb, legends) {
  let lang = kb.keycaps?.legends?.language || "en-US";
  lang = legends.aliases[lang] ?? lang;
  if (!has(legends.byLanguage, lang)) lang = legends.aliases[lang.split("-")[0]] ?? "en-US";
  return lang;
}

// The description with its full key array: its own keys when complete; else its layout.ref (or the
// standard layout its form implies) with the legends of its language, and its patch entries
// applied. Returns [description, where the keys came from].
export function expand(kb, { layouts, legends, products }) {
  const keys = kb.keys || [];
  if (keys.length && (kb.keysMode ?? "complete") === "complete") {
    if (keys.some((k) => !("x" in k) || !("y" in k))) {
      throw new BuildError("some keys have no place on the key grid (x, y): devices placed by pose alone are not built yet");
    }
    return [kb, "keys"];
  }
  let layout = kb.layout || {};
  let ref = layout.ref;
  let origin = ref;
  if (ref != null && products && has(products, ref)) {        // a product's own keys and the legends its caps print
    const product = products[ref];
    const base = copy(product.keys);
    if (!layout.pitchMm) layout = { ...layout, pitchMm: { x: product.pitchMm, y: product.pitchYMm ?? product.pitchMm } };
    const features = kb.features || {};
    if (product.controls?.length && !features.controls?.length) {   // its knobs and rollers off the key grid
      kb = { ...kb, features: { ...features, controls: product.controls.map(({ source, ...c }) => c) } };
    }
    return [patched({ ...kb, layout }, languaged(kb, ref, base, legends), keys), ref];
  }
  if (ref == null || !has(layouts, ref)) {
    const form = kb.form || {};
    const std = String(ref).includes("hhkb") ? "hhkb" : form.arrangement === "ortholinear" ? "ortholinear" : layout.standard ?? "ansi";
    ref = BY_FORM[`${form.size}|${std}`] || BY_FORM[`${form.size}|ansi`];
    if (!ref) {
      throw new BuildError(`no key array: the layout ${origin || "is not named"} is not in the library and the form `
        + `(${form.size}, ${form.arrangement}) implies no standard one`);
    }
    origin = `${ref} (assumed from the form)`;
  }
  const lang = language(kb, legends);
  const table = legends.byLanguage[lang], names = { ...legends.names, ...(legends.namesByLanguage?.[lang] || {}) };   // a language's own names (DIN's Strg, Entf; the numpad's "." in English)
  const base = [];
  for (const key of copy(layouts[ref])) {
    // the language's legend at its position; else the layout's own (Apple's modifiers), else the shared name. A layout
    // legend with small prints (extra: Apple's F-row icons over the F number, make-layouts.py APPLE_F_ICONS) is what
    // that product's caps print in every language, so it comes first.
    const own = key.legend && key.legend.extra ? key.legend : null;
    const legend = own || table[key.iso ?? ""] || key.legend || (has(names, key.id) ? { main: names[key.id] } : null);
    if (legend && (legend.main || Object.keys(legend).length > 1)) key.legend = { ...legend };
    base.push(key);
  }
  return [patched(kb, base, keys), origin];
}

// A shop product's ISO layout in the language the description names (2026-11-16): its keys carry the legends of the
// firmware or the maker's photos (US or British), so a Nordic Keychron Q1 Max was drawn in English. Each alpha key's
// ISO position is found from what it prints (the US table, the ISO keys \ and # at B00 and C12), and the language's
// legend at that position goes on it, its position with it. Only when a language other than en-US is named: a
// description that names none builds as before.
function languaged(kb, ref, base, legends) {
  const named = kb.keycaps?.legends?.language;
  if (!named || !String(ref).endsWith("-iso")) return base;
  const lang = language(kb, legends);
  if (lang === "en-US") return base;
  const table = legends.byLanguage[lang], at = { "-": "E11" }, taken = new Set(), placed = [];
  for (const [pos, legend] of Object.entries(legends.byLanguage["en-US"])) {
    if (legend.main && legend.main !== "\\" && !has(at, legend.main) && !/^F\d+$/.test(legend.main)) at[legend.main] = pos;
  }
  const put = (key, pos) => { taken.add(pos); placed.push([key, pos]); };
  for (const key of base) {
    const pos = key.role === "alpha" && !key.iso ? at[key.legend?.main] : undefined;
    if (pos && !taken.has(pos)) put(key, pos);
  }
  // the two keys only ISO has, by place (firmware prints them as \ or #, on either): left of Z, right of the home row's end
  const of = (pos) => placed.find(([, p]) => p === pos)?.[0];
  const z = of("B01"), end = of("C11");
  for (const key of base) {
    if (key.role !== "alpha" || key.iso || placed.some(([k]) => k === key)) continue;
    if (z && !taken.has("B00") && Math.abs(key.y - z.y) < 0.3 && key.x < z.x) put(key, "B00");
    else if (end && !taken.has("C12") && Math.abs(key.y - end.y) < 0.3 && key.x > end.x) put(key, "C12");
  }
  for (const [key, pos] of placed) {
    key.iso = pos;
    if (table[pos]) key.legend = { ...table[pos] };
  }
  return base;
}

function same(a, b) {
  if (a === b) return true;
  if (typeof a !== "object" || typeof b !== "object" || a === null || b === null || Array.isArray(a) !== Array.isArray(b)) return false;
  const ka = Object.keys(a), kb = Object.keys(b);
  return ka.length === kb.length && ka.every((k) => has(b, k) && same(a[k], b[k]));
}

// The full key array `base` with the description's patch entries applied.
function patched(kb, base, keys) {
  for (const entry of kb.keysMode === "patch" ? keys : []) {
    const m = match(base, entry);
    if (m != null && entry.remove) base.splice(base.findIndex((k) => same(k, m)), 1);   // list.remove: the first equal one
    else if (m != null) {
      for (const [f, v] of Object.entries(entry)) {
        if (f === "at" || f === "remove") continue;
        m[f] = f === "legend" && v && typeof v === "object" && !Array.isArray(v) ? { ...(m[f] ?? {}), ...v } : v;
      }
    } else if (!entry.remove && "x" in entry && "y" in entry) {
      base.push(Object.fromEntries(Object.entries(entry).filter(([f]) => f !== "at" && f !== "remove")));
    }
  }
  return { ...kb, keys: base, keysMode: "complete" };
}

function match(keys, entry) {
  for (const f of ["iso", "id"]) {
    if (entry[f]) {
      const hit = keys.find((k) => k[f] === entry[f]);
      if (hit !== undefined) return hit;
    }
  }
  const main = ((entry.legend || {}).main || "").toLowerCase();
  if (main && !keys.some((k) => k.iso)) {                    // a product layout has no ISO positions: by what the cap says
    const hit = keys.find((k) => ((k.legend || {}).main || "").toLowerCase() === main);
    if (hit !== undefined) return hit;
  }
  if (entry.at?.length) {
    const [px, py] = entry.at;
    return keys.find((k) => keyRects(k).some(([x, y, w, h]) => x <= px && px <= x + w && y <= py && py <= y + h)) ?? null;
  }
  return null;
}

// keyboard/1's colourway fallback (key.role): these groups use the modifier colours when the set
// has none of their own, and modifier and accent use alpha's.
const FALLBACK = { function: "modifier", nav: "modifier", numpad: "modifier", macro: "modifier", media: "modifier",
  thumb: "modifier", system: "modifier", space: "modifier", modifier: "alpha", accent: "alpha" };

// A key's cap and legend colours (#rrggbb): its own (key.colour), else its role's group in the
// colourway, else down the fallback chain to alpha, else the defaults.
export function keyColours(kb, key) {
  const way = kb.keycaps?.colourway || {};
  const own = key.colour || {};
  const chain = [];
  let role = key.role ?? "alpha";
  while (role && !chain.includes(role)) {
    chain.push(role);
    role = FALLBACK[role];
  }
  if (!chain.includes("alpha")) chain.push("alpha");
  const pick = (field) => own[field] || (chain.map((g) => (way[g] || {})[field]).find((v) => v) ?? null);
  return [pick("cap") || "#e8e8e8", pick("legend") || DEFAULTS.legend];
}

// A key's slots on the grid (u): one, or two for an ISO Enter or other stepped key (KLE's defaults).
export function keyRects(key) {
  const w = key.w ?? 1, h = key.h ?? 1;
  const rects = [[key.x, key.y, w, h]];
  if (["x2", "y2", "w2", "h2"].some((f) => f in key)) rects.push([key.x + (key.x2 ?? 0), key.y + (key.y2 ?? 0), key.w2 ?? w, key.h2 ?? h]);
  return rects;
}

// A key's rotation (KLE's: r degrees clockwise on the layout, round rx, ry in u), or null.
export function keyTurn(key) {
  const r = key.r || 0;
  return r ? [r, key.rx ?? 0, key.ry ?? 0] : null;
}

// Points in u, rotated as the key is (KLE: clockwise on the layout, y down).
export function turned(points, turn) {
  if (!turn) return points;
  const [r, rx, ry] = turn;
  const a = radians(r);
  return points.map(([x, y]) => [rx + (x - rx) * cos(a) - (y - ry) * sin(a), ry + (x - rx) * sin(a) + (y - ry) * cos(a)]);
}

// Each of a key's rectangles as its four corners in u, rotated as the key is.
export const keyCorners = (key) => keyRects(key).map(([x, y, w, h]) => turned([[x, y], [x + w, y], [x + w, y + h], [x, y + h]], keyTurn(key)));

// The keys in groups that sit together: a split board's halves, a keypad apart from its board.
// Keys within `gap` u of each other (their bounding boxes) are one body; a board said to be split
// whose halves come that close is cut in two at the widest gap across; one said to be one piece
// (whole) is one body however far its blocks stand apart.
export function bodies(keys, { gap = 0.8, split = false, whole = false } = {}) {
  if (whole) return [keys.map((_, i) => i)];
  const boxes = keys.map((k) => {
    const pts = keyCorners(k).flat();
    return [Math.min(...pts.map((p) => p[0])), Math.min(...pts.map((p) => p[1])), Math.max(...pts.map((p) => p[0])), Math.max(...pts.map((p) => p[1]))];
  });
  const parent = keys.map((_, i) => i);
  const root = (i) => {
    while (parent[i] !== i) {
      parent[i] = parent[parent[i]];
      i = parent[i];
    }
    return i;
  };
  boxes.forEach((a, i) => {
    for (let j = i + 1; j < boxes.length; j++) {
      const b = boxes[j];
      if (a[0] - gap <= b[2] && b[0] - gap <= a[2] && a[1] - gap <= b[3] && b[1] - gap <= a[3]) parent[root(i)] = root(j);
    }
  });
  const groups = new Map();
  keys.forEach((_, i) => {
    const r = root(i);
    if (!groups.has(r)) groups.set(r, []);
    groups.get(r).push(i);
  });
  if (split && groups.size === 1 && keys.length > 1) {
    const mid = boxes.map((a, i) => [(a[0] + a[2]) / 2, i]).sort((p, q) => p[0] - q[0] || p[1] - q[1]);
    let cut = 1;
    for (let n = 2; n < mid.length; n++) if (mid[n][0] - mid[n - 1][0] > mid[cut][0] - mid[cut - 1][0]) cut = n;
    const byIndex = (a, b) => a - b;
    return [mid.slice(0, cut).map((m) => m[1]).sort(byIndex), mid.slice(cut).map((m) => m[1]).sort(byIndex)];
  }
  const left = (g) => Math.min(...g.map((i) => boxes[i][0]));
  return [...groups.values()].sort((a, b) => left(a) - left(b));
}

// A description's own bodies (keyboard/1 bodies[], each key naming its own by key.body, else
// "main"), in bodies[] order, then any body a key names that bodies[] does not: per body its id,
// its keys (indices), its outline (shell.outlineMm, u in the layout frame, or null; a board of one
// body takes case.outlineMm when its shell has none), its heights (shell.heightMm, or null: the
// case's) and its placement in the layout frame in u: turned yawDeg clockwise seen from above (as a
// key's r) round the middle of its keys' bounds (rotated keys by their corners; a body with no keys,
// a palm rest, round the middle of its outline's), then shifted (dxMm, dyMm: y toward the typist).
// `at(points)` places points of the body's frame (u). A board without bodies[] but with
// case.outlineMm is one body "main" of all its keys. Null for a board with neither (its keys are then
// grouped by bodies()). A body with no keys and no outline is left out.
// The array's `solo` is true when one body holds every key and has neither an outline nor a
// placement (a board with keyless bodies beside its one keyed case, e.g. a raised back section): its
// case is then drawn, and its extent found, as on a board without bodies[], and the keyless bodies
// are drawn where their outlines say, outside that extent if need be.
export function bodyPlaces(kb, pitch = PITCH) {
  const list = kb.bodies?.length ? kb.bodies : kb.case?.outlineMm?.length >= 3 ? [{ id: "main", role: "main" }] : null;
  if (!list) return null;
  const ids = list.map((b) => b.id);
  const members = new Map(ids.map((id) => [id, []]));
  kb.keys.forEach((k, i) => {
    const id = k.body ?? (kb.bodies?.length ? "main" : ids[0]);
    if (!members.has(id)) members.set(id, []);
    members.get(id).push(i);
  });
  const own = (body) => body.shell?.outlineMm ?? (list.length === 1 ? kb.case?.outlineMm : null);
  const out = [];
  for (const [id, keys] of members) {
    const body = list.find((b) => b.id === id) ?? {};
    const outline = own(body)?.length >= 3 ? own(body).map(([x, y]) => [x / pitch, y / pitch]) : null;
    if (!keys.length && !outline) continue;
    const p = body.placement ?? {};
    const yaw = p.yawDeg || 0, dx = (p.dxMm || 0) / pitch, dy = (p.dyMm || 0) / pitch;
    const [gx0, gy0, gx1, gy1] = keys.length ? keyGrid(keys.map((i) => kb.keys[i]))
      : [Math.min(...outline.map((q) => q[0])), Math.min(...outline.map((q) => q[1])), Math.max(...outline.map((q) => q[0])), Math.max(...outline.map((q) => q[1]))];
    const pivot = [(gx0 + gx1) / 2, (gy0 + gy1) / 2];
    const h = body.shell?.heightMm;
    const heights = h && (h.front != null || h.back != null) ? { front: h.front ?? h.back, back: h.back ?? h.front } : null;
    const moved = Boolean(yaw || dx || dy);
    const at = (points) => (moved ? turned(points, [yaw, ...pivot]).map(([x, y]) => [x + dx, y + dy]) : points);
    out.push({ id, role: body.role ?? null, keys, outline, heights, pivot, yawDeg: yaw, dxMm: p.dxMm || 0, dyMm: p.dyMm || 0, moved, at });
  }
  const keyed = out.filter((b) => b.keys.length);
  out.solo = keyed.length === 1 && !keyed[0].outline && !keyed[0].moved;
  return out;
}

// The key grid's bounds (u): left, top, right, bottom (rotated keys by their corners).
export function keyGrid(keys) {
  const pts = keys.flatMap((k) => keyCorners(k).flat());
  return [Math.min(...pts.map((p) => p[0])), Math.min(...pts.map((p) => p[1])), Math.max(...pts.map((p) => p[0])), Math.max(...pts.map((p) => p[1]))];
}

// The controls off the key grid that the builder draws (knobs, dials, rollers, wheels, buttons).
const DRAWN = ["knob", "dial", "roller", "scroll-wheel", "button"];
export const controlsOf = (kb) => (kb.features?.controls || []).filter((c) => DRAWN.includes(c.kind) && "x" in c && "y" in c);

// How a board prints its caps, for the keys whose description does not say (legend.layout): whether its caps carry
// third signs (a board that prints AltGr signs sets them all in the corners), whether it is an Apple layout (words in
// the lower corners, hardly any third signs), the numpad's second functions by key id, and the grid's middle.
const KANA = /^[\u3040-\u30ff\u31f0-\u31ff]/u, LETTER = /^\p{L}$/u;
function legendBoard(kb, legends) {
  const ref = kb.layout?.ref ?? "", [x0, , x1] = keyGrid(kb.keys);
  const lang = language(kb, legends), apple = /^catalog:apple-(magic|macbook|aluminium|white)/.test(ref), swedish = lang === "sv-SE";
  const kana = /_jis/.test(ref);                              // a board only its language says is Japanese is misread: no kana
  const third = (l) => (!l?.altgr || (apple ? !(swedish && l.altgr === "@") : !kana && KANA.test(l.altgr)) ? "" : l.altgr);
  const names = { ...legends.names, ...(legends.namesByLanguage?.[lang] || {}) };
  const numpad = /^qmk:(fullsize|numpad)/.test(ref) ? { kp7: names.home, kp8: names.up, kp9: names.pgup, kp4: names.left, kp6: names.right,
    kp1: names.end, kp2: names.down, kp3: names.pgdn, kp0: names.ins, kpdot: names.del } : {};
  return { apple, swedish, iso: /-iso$/.test(ref), third, numpad, corners: !apple && kb.keys.some((k) => third(k.legend) && k.legend.shift), middle: (x0 + x1) / 2 };
}

// What a Swedish Apple keyboard prints where a PC's prints another sign, and the words by the modifiers' signs.
const APPLE_SWEDISH = { "½": "°", "¤": "€" }, APPLE_MODS = { "⌥": ["option", "alt"], "⌘": ["command", "cmd"] }, APPLE_EDGE = /^[⇥⇪⇧⌫]$/u;

// The place of a key's legends when its description names none, and the legends themselves where the board prints
// more than the description holds: every sign its cap carries is drawn. Shifted signs over the main one, or in the
// corners on a board with AltGr signs; a letter with its AltGr sign or its kana below; a numpad digit over its second
// function; words (Ctrl, F1, Page Up) small, as caps print them; the rest alone in the middle.
function legendStyle(key, board) {
  const legend = key.legend ?? {}, { main = "", extra = [] } = legend, altgr = board.third(legend);
  if (!key.legend || legend.worn || key.artisan) return { style: "center" };
  const left = key.x + (key.w ?? 1) / 2 < board.middle, short = (key.h ?? 1) < 0.8;
  if (extra.length) return { style: board.apple && /^F\d+$/.test(extra[0]) ? (short ? "fkey-short" : "fkey-apple") : "center" };
  if (altgr && !legend.shift && LETTER.test(main)) return { style: KANA.test(altgr) ? "letter-kana" : "letter-altgr" };
  if (legend.shift || altgr) {
    const shift = board.apple && board.swedish ? APPLE_SWEDISH[legend.shift] ?? legend.shift : legend.shift;
    return { style: board.corners || altgr ? "nordic" : "stack", legend: { ...legend, shift, altgr } };
  }
  if (board.numpad[key.id] && /^[\d.,]$/.test(main)) return { style: "numpad", legend: { ...legend, extra: [board.numpad[key.id]] } };
  if (board.apple && Object.hasOwn(APPLE_MODS, main)) {
    return { style: "apple-mod", legend: { ...legend, main: APPLE_MODS[main][board.iso ? 1 : 0], extra: [main], side: left ? "Left" : "Right" } };
  }
  if (board.apple && key.role === "modifier" && !short && ([...main].length > 1 || APPLE_EDGE.test(main))) return { style: left ? "left-bottom" : "right-bottom" };
  return { style: [...main].length > 1 && !short ? "word" : "center" };
}

// The builder's input from a keyboard/1 description (its key array expanded first). The key pitch:
// as given, else the layout's, else 19.05 mm. With the photo (RGB pixels: photo-print.js) and the
// camera fitted to it, the case's decals and special caps take their pixels from it.
export function toRef(description, library, { pitch = null, photo = null, camera = null } = {}) {
  const [kb, origin] = expand(description, library);
  pitch = pitch || kb.layout?.pitchMm?.x || PITCH;
  const c = kb.case ?? {};
  let [gx0, gy0, gx1, gy1] = keyGrid(kb.keys);
  for (const ctl of controlsOf(kb)) {                          // the case reaches round its controls too
    const rx = (ctl.w || (ctl.diameterMm || 18.0) / pitch) / 2;
    const ry = (ctl.h || (ctl.diameterMm || 18.0) / pitch) / 2;
    [gx0, gy0, gx1, gy1] = [Math.min(gx0, ctl.x - rx), Math.min(gy0, ctl.y - ry), Math.max(gx1, ctl.x + rx), Math.max(gy1, ctl.y + ry)];
  }
  const bezel = {};
  for (const side of ["left", "top", "right", "bottom"]) bezel[side] = (c.bezelMm || {})[side] ?? DEFAULTS.bezelMm;
  let extentU = null;
  const places = bodyPlaces(kb, pitch);
  if (places && !places.solo) {                                // bodies[] or an outline: the case round the bodies where they lie
    const pts = [], loose = [];                                // outlines as given; keys of a body without one, plus the border
    for (const b of places) {
      if (b.outline) pts.push(...b.at(b.outline));
      else loose.push(...b.keys.flatMap((i) => b.at(keyCorners(kb.keys[i]).flat())));
    }
    if (loose.length) {
      const [lx0, ly0, lx1, ly1] = [Math.min(...loose.map((p) => p[0])), Math.min(...loose.map((p) => p[1])), Math.max(...loose.map((p) => p[0])), Math.max(...loose.map((p) => p[1]))];
      pts.push([lx0 - bezel.left / pitch, ly0 - bezel.top / pitch], [lx1 + bezel.right / pitch, ly1 + bezel.bottom / pitch]);
    }
    extentU = [Math.min(...pts.map((p) => p[0])), Math.min(...pts.map((p) => p[1])), Math.max(...pts.map((p) => p[0])), Math.max(...pts.map((p) => p[1]))];
  }
  const height = { ...DEFAULTS.heightMm };
  for (const [k, v] of Object.entries(c.heightMm || {})) if (v != null) height[k] = v;
  const alpha = (kb.keycaps?.colourway || {}).alpha || {};
  const sink = c.keySinkMm;
  const drawing = {};
  const board = legendBoard(kb, library.legends);
  // The bars on F and J: on the boards of the F12 age (a board that prints F12, or one of the standard arrays).
  const bars = /^qmk:|^catalog:apple-(magic|macbook|aluminium|white)/.test(kb.layout?.ref ?? "") || kb.keys.some(({ legend: l }) => l?.main === "F12" || l?.extra?.[0] === "F12");
  kb.keys.forEach((key, i) => {
    const legend = key.legend || {};
    const told = legend.layout && !(board.apple && legend.layout === "fkey" && /^F\d+$/.test(legend.extra?.[0] ?? ""));   // pass 2's icons: set as Apple's others
    drawing[String(i)] = { ...(told ? { style: legend.layout } : legendStyle(key, board)), ...("worn" in legend ? { worn: legend.worn } : {}),
      ...(bars && /^[FJ]$/.test(legend.main ?? "") && !key.artisan && !Object.keys(key.capSwap ?? {}).length ? { bar: true } : {}) };
  });
  return {
    keyboard: kb,
    pitchMm: pitch,
    case: {
      extentU: extentU ?? [gx0 - bezel.left / pitch, gy0 - bezel.top / pitch, gx1 + bezel.right / pitch, gy1 + bezel.bottom / pitch],
      frontHeightMm: height.front, backHeightMm: height.back,
      cornerRadiusMm: c.cornerRadiusMm || DEFAULTS.cornerRadiusMm,
      keySinkMm: sink == null ? DEFAULTS.keySinkMm : sink,
    },
    legendColour: alpha.legend || DEFAULTS.legend,
    legendDrawing: drawing,
    keysFrom: origin,
    photo,
    camera,
  };
}
