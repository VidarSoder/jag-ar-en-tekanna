// Pass 2 on a split board: its caps' own colours and its missing caps, and nothing else. A photo shows the halves
// apart and turned (corne-split-oled-wood's right half: 60 degrees), so the board is not straightened through its
// corners and fitted as one; each half's keys (grouped as the builder's bodies() groups them) are laid on the
// aligner's marks by themselves, by a turn, a scale and a shift first and then a homography on the caps that landed
// (the Python chain's half by half fit: eval/end-to-end/split_place.py). A half counts only when nearly all of its
// keys have a mark under them and nearly all marks round it have a key (a layout a column short of the photo's board
// would else colour the wrong keys); a half that does not count gets nothing, and a board with no such half is built
// as pass 1 read it. Photo prints, stickers, decals, knobs, the bezel and the language are never read here.

import { bodies } from "../building/from-description.js";
import { CANVAS, apply, boardCanvas, boardFrame, capBox, cutKey, halved, homography, inverse, keyEntries, peaks, personalColours, sampleStemColour, turnedCentre } from "./letters.js";

const MIN_KEYS = 12;                    // fewer keys are no half to be sure of
const PART_GAP = 0.3;                   // u: keys this far apart are two parts of a half
const TURN = 95;                        // a half lies turned at most this much (degrees)
const REACH = 0.3, INSIDE = 0.8;        // u: a mark this near a key's middle is its own; a mark this near a key's edge is the half's
export const KEYS_HELD = 0.93, MARKS_HELD = 0.95, RESIDUAL = 0.1;   // a half counts from here (shares; median u)
const DOUBT = 0.1;                      // another half's laying on the same marks is in its way from this much worse
const LOCAL = 64;                       // px per u of a half's own upright frame
const MISSING_SURE = 0.8, KEY_PX = 12;  // as readPassTwo's

// The halves: the groups the builder builds as bodies, left to right, as key indices. A block with no gap (an ortho
// board read split, which bodies() cuts beside its first column: all gaps are as wide) is cut in the middle, where it
// has no key across it.
export function splitHalves(keys) {
  if (bodies(keys).length === 1) {
    const mid = keys.map((k) => turnedCentre(k)[0]), cut = (Math.min(...mid) + Math.max(...mid)) / 2;
    if (keys.some((k, i) => Math.abs(mid[i] - cut) < (k.w ?? 1) / 2 - 0.05)) return [];
    return [keys.flatMap((_, i) => (mid[i] < cut ? [i] : [])), keys.flatMap((_, i) => (mid[i] < cut ? [] : [i]))];
  }
  return bodies(keys, { split: true });
}

// What is laid on the photo: each half's finger keys, apart from a thumb cluster that stands off them (the library
// draws ErgoDox's beside its board straight, the real ones are turned), as key indices. One part of a half, so a
// cluster too small to be sure of is never placed.
export function splitParts(keys) {
  return splitHalves(keys).map((g) => bodies(g.map((i) => keys[i]), { gap: PART_GAP }).map((p) => p.map((n) => g[n])).sort((p, q) => q.length - p.length)[0])
    .filter((p) => p.length >= MIN_KEYS);
}

const mul = (a, b) => a.map((row) => b[0].map((_, j) => row.reduce((s, v, k) => s + v * b[k][j], 0)));
const middle = (v) => { const s = [...v].sort((a, b) => a - b), n = s.length; return n % 2 ? s[(n - 1) / 2] : (s[n / 2 - 1] + s[n / 2]) / 2; };
const mean = (pts) => [0, 1].map((a) => pts.reduce((s, p) => s + p[a], 0) / pts.length);

// The mark nearest a place, within `reach` px (else -1): drawn once over the canvas, 2 px a cell.
function nearestMark(marks, reach) {
  const w = CANVAS[0] / 2, h = CANVAS[1] / 2, at = new Int16Array(w * h).fill(-1), far = new Float32Array(w * h).fill(reach);
  marks.forEach(([x, y], m) => {
    for (let j = Math.max(0, Math.floor((y - reach) / 2)); j <= Math.min(h - 1, (y + reach) / 2); j++) {
      for (let i = Math.max(0, Math.floor((x - reach) / 2)); i <= Math.min(w - 1, (x + reach) / 2); i++) {
        const d = Math.hypot(2 * i + 1 - x, 2 * j + 1 - y);
        if (d < far[j * w + i]) { far[j * w + i] = d; at[j * w + i] = m; }
      }
    }
  });
  return (x, y) => (x >= 0 && y >= 0 && x < CANVAS[0] && y < CANVAS[1] ? at[(y >> 1) * w + (x >> 1)] : -1);
}

// The least-squares turn, scale and shift (no mirroring) laying src on dst, as a 3 × 3.
function similarity(src, dst) {
  const a = mean(src), b = mean(dst);
  let re = 0, im = 0, n = 0;
  src.forEach(([x, y], i) => {
    const u = x - a[0], v = y - a[1], p = dst[i][0] - b[0], q = dst[i][1] - b[1];
    re += u * p + v * q; im += u * q - v * p; n += u * u + v * v;
  });
  const c = re / n, s = im / n;
  return [[c, -s, b[0] - c * a[0] + s * a[1]], [s, c, b[1] - s * a[0] - c * a[1]], [0, 0, 1]];
}

// What g (u -> px) says of a half: each key's mark (one mark one key, nearest first), the share of keys with one, the
// share of the marks inside the half's reach that are a key's, and how far off they are (median, u).
export function judge(g, keys, marks) {
  const back = inverse(g), inU = apply(back, marks), pairs = [];
  keys.forEach((k, i) => inU.forEach(([x, y], m) => {
    const d = Math.hypot(x - k.centreU[0], y - k.centreU[1]);
    if (d < REACH) pairs.push([d, i, m]);
  }));
  pairs.sort((p, q) => p[0] - q[0]);
  const mark = new Array(keys.length).fill(-1), used = new Set(), off = [];
  for (const [d, i, m] of pairs) if (mark[i] < 0 && !used.has(m)) { mark[i] = m; used.add(m); off.push(d); }
  const inside = inU.flatMap(([x, y], m) => (keys.some((k) => Math.abs(x - k.centreU[0]) < k.u[2] / 2 + INSIDE && Math.abs(y - k.centreU[1]) < k.u[3] / 2 + INSIDE) ? [m] : []));
  return { mark, keysHeld: used.size / keys.length, marksHeld: inside.length ? used.size / inside.length : 0, residual: off.length ? middle(off) : Infinity };
}

// One half's keys (keyEntries) on the marks: { g (u -> px), mark, keysHeld, marksHeld, residual } of the best layings,
// best first, or [] when none holds six keys. Every pair of far-apart keys is tried on every pair of marks as far
// apart (the pitch the marks' spacing gives, a quarter either way), then the best are refined on the keys they hold.
export function layHalf(marks, keys, { turn = TURN, keep = 24 } = {}) {
  if (marks.length < 6 || keys.length < MIN_KEYS) return [];
  const gaps = marks.map((m, i) => Math.min(...marks.map((n, j) => (i === j ? Infinity : Math.hypot(m[0] - n[0], m[1] - n[1])))));
  const pitch = middle(gaps), near = nearestMark(marks, 0.4 * pitch), off = (m, x, y) => Math.hypot(marks[m][0] - x, marks[m][1] - y);
  const c = keys.map((k) => k.centreU), all = [];
  for (let i = 0; i < c.length; i++) {
    for (let j = i + 1; j < c.length; j++) {
      const d = Math.hypot(c[j][0] - c[i][0], c[j][1] - c[i][1]);
      if (d >= 2.6 && d <= 4.6) all.push([i, j, d]);
    }
  }
  const step = Math.max(1, Math.floor(all.length / 36)), tried = all.filter((_, n) => n % step === 0), found = [];
  const limit = (turn * Math.PI) / 180;
  for (const [i, j, d] of tried) {
    const ang = Math.atan2(c[j][1] - c[i][1], c[j][0] - c[i][0]);
    for (let a = 0; a < marks.length; a++) {
      for (let b = 0; b < marks.length; b++) {
        if (a === b) continue;
        const dx = marks[b][0] - marks[a][0], dy = marks[b][1] - marks[a][1], len = Math.hypot(dx, dy), s = len / d;
        if (s < 0.75 * pitch || s > 1.35 * pitch) continue;
        let th = Math.atan2(dy, dx) - ang;
        th = Math.atan2(Math.sin(th), Math.cos(th));
        if (Math.abs(th) > limit) continue;
        const cos = s * Math.cos(th), sin = s * Math.sin(th);
        let held = 0;
        for (let k = 0; k < c.length; k++) {
          const u = c[k][0] - c[i][0], v = c[k][1] - c[i][1];
          const x = marks[a][0] + cos * u - sin * v, y = marks[a][1] + sin * u + cos * v;
          const m = near(x, y);
          if (m >= 0 && off(m, x, y) < 0.3 * s) held++;
        }
        if (held >= Math.max(5, 0.4 * c.length)) found.push([held, [[cos, -sin, marks[a][0] - cos * c[i][0] + sin * c[i][1]], [sin, cos, marks[a][1] - sin * c[i][0] - cos * c[i][1]], [0, 0, 1]]]);
      }
    }
  }
  found.sort((p, q) => q[0] - p[0]);
  // The best starts, each place once.
  const starts = [], seen = new Set(), heart = [mean(c)];
  for (const [, g] of found) {
    const [[x, y]] = apply(g, heart), name = [x / (pitch / 3), y / (pitch / 3), Math.atan2(g[1][0], g[0][0]) * 12].map(Math.round).join(",");
    if (seen.has(name)) continue;
    seen.add(name);
    if (starts.push(g) === keep * 2) break;
  }
  const out = [];
  for (const start of starts) {
    let g = start;
    const size = Math.hypot(g[0][0], g[1][0]);
    for (const [kind, reach] of [[similarity, 0.4], [similarity, 0.35], [homography, 0.35], [homography, 0.3], [homography, 0.3]]) {
      const s = [], d = [], used = new Set();
      apply(g, c).forEach(([x, y], k) => { const m = near(x, y); if (m >= 0 && off(m, x, y) < reach * size && !used.has(m)) { used.add(m); s.push(c[k]); d.push(marks[m]); } });
      if (s.length < 6) { g = null; break; }
      if (kind === homography && s.length < 8) continue;
      g = kind(s, d);
      if (!g.flat().every(Number.isFinite)) { g = null; break; }
    }
    if (!g) continue;
    const told = { g, ...judge(g, keys, marks) };
    if (told.keysHeld >= 0.4 && !out.some((o) => o.mark.every((m, n) => m === told.mark[n]))) out.push(told);
  }
  const worth = (o) => o.keysHeld + o.marksHeld - o.residual;
  return out.sort((p, q) => worth(q) - worth(p));
}

// The halves laid so no mark is two halves' and the halves lie left to right as in the layout: per half its laying,
// or null where it does not count.
export function laySplit(marks, halves) {
  const all = halves.map((keys) => layHalf(marks, keys));
  const options = all.map((list) => list.filter((o) => o.keysHeld >= KEYS_HELD && o.marksHeld >= MARKS_HELD && o.residual <= RESIDUAL));
  const at = (o, keys) => mean(apply(o.g, keys.map((k) => k.centreU)))[0];
  let best = [0, halves.map(() => null)];
  const walk = (n, taken, left, score, chosen) => {
    if (n === halves.length) { if (score > best[0]) best = [score, chosen]; return; }
    for (const o of options[n].slice(0, 6)) {
      const x = at(o, halves[n]);
      if (x <= left || o.mark.some((m) => m >= 0 && taken.has(m))) continue;
      walk(n + 1, new Set([...taken, ...o.mark.filter((m) => m >= 0)]), x, score + o.keysHeld + o.marksHeld - o.residual, [...chosen, o]);
    }
    walk(n + 1, taken, left, score, [...chosen, null]);
  };
  walk(0, new Set(), -Infinity, 0, []);
  // A half alone on marks another half could as well lie on (two like halves, one of them not marked) is neither's.
  return best[1].map((o, h) => (o && best[1].some((p, n) => !p && all[n].some((q) => q.keysHeld + q.marksHeld >= o.keysHeld + o.marksHeld - 2 * DOUBT
    && q.mark.filter((m) => m >= 0 && o.mark.includes(m)).length > halves[h].length / 2)) ? null : o));
}

// The photo as the aligner sees it: cut round the board's corners, no straightening (the halves lie turned), and the
// board straightened through them (a tilted camera). Each: hu (photo px -> canvas px) and its size.
export function splitViews(cornersPx, [W, H], caseMm) {
  const xs = cornersPx.map((p) => p[0]), ys = cornersPx.map((p) => p[1]);
  const mx = (Math.max(...xs) - Math.min(...xs)) * 0.06, my = (Math.max(...ys) - Math.min(...ys)) * 0.06;
  const x0 = Math.max(0, Math.min(...xs) - mx), y0 = Math.max(0, Math.min(...ys) - my);
  const w = Math.min(W, Math.max(...xs) + mx) - x0, h = Math.min(H, Math.max(...ys) + my) - y0;
  const s = Math.min(CANVAS[0] / w, CANVAS[1] / h);
  const cut = { hu: [[s, 0, -x0 * s], [0, s, -y0 * s], [0, 0, 1]], size: [Math.max(1, Math.round(w * s)), Math.max(1, Math.round(h * s))] };
  const { hu, size } = boardFrame(cornersPx, caseMm);
  return [cut, { hu, size }];
}

// A half's caps in its own upright frame (LOCAL px per u): `back` (frame px -> photo px) and each key's box, snapped
// to its mark where it has one.
export function halfFrame(laid, keys, marks, huBack) {
  const back = mul(mul(huBack, laid.g), [[1 / LOCAL, 0, 0], [0, 1 / LOCAL, 0], [0, 0, 1]]);
  const inU = apply(inverse(laid.g), marks), g = [[LOCAL, 0, 0], [0, LOCAL, 0], [0, 0, 1]];
  const boxes = keys.map((k, i) => {
    const [cx, cy] = k.centreU, m = laid.mark[i];
    return capBox(g, [cx - k.u[2] / 2, cy - k.u[3] / 2, k.u[2], k.u[3]], m < 0 ? [0, 0] : [(inU[m][0] - cx) * LOCAL, (inU[m][1] - cy) * LOCAL]);
  });
  return { back: back.map((r) => r.map((v) => v / back[2][2])), boxes };
}

// --- the caps' colours --------------------------------------------------------------------------

const CROP = 96, ALPHA = new Set(["alpha", "digit", "punctuation"]);
const rgb01 = (hex) => [1, 3, 5].map((i) => parseInt(hex.slice(i, i + 2), 16) / 255);
const apart = (a, b) => (Math.abs(a[0] - b[0]) + Math.abs(a[1] - b[1]) + Math.abs(a[2] - b[2])) / 3;

// A cut cap's own colour as the photo shows it, the median of its middle: null for a cap of no one colour (a sculpted
// novelty, a picture), whose median is no colour of it. Its legend and highlights are the rest (PLAIN).
const PLAIN = 0.6, PLAIN_NEAR = 0.08;   // plain caps in the photos 0.81 and up, two novelties 0.37 and under
export function shown(crop) {
  const lo = Math.round(CROP * 0.25), hi = CROP - lo, at = [];
  for (let y = lo; y < hi; y += 2) for (let x = lo; x < hi; x += 2) at.push(y * CROP + x);
  const own = [0, 1, 2].map((c) => middle(at.map((i) => crop[c * CROP * CROP + i])));
  const near = at.filter((i) => apart([crop[i], crop[CROP * CROP + i], crop[2 * CROP * CROP + i]], own) < PLAIN_NEAR);
  return near.length >= PLAIN * at.length ? own : null;
}

// The caps coloured apart from their group: personalColours' on the key reader's colours, each kept only when the
// photo's own pixels say the same (the cap's middle is SEEN_APART from its group's, and lies toward the colour it
// is given): the key reader answers a dark grey cap lighter or darker from key to key. capReads: the reader's #rrggbb
// per key; seen: shown() per key. The shade is the photo's own (the key reader darkens an orange cap), in the light pass
// 1's alpha colour is as much brighter or darker than the photo's alpha caps; caps of one colour share it. A set whose
// modifiers are read another colour than pass 1's is coloured key by key; pass 1's alpha colour stays (nothing here
// recolours the board).
const SEEN_APART = 0.1, GAIN = [0.8, 1.25];
const hexOf = (v) => "#" + v.map((x) => Math.round(Math.min(Math.max(x, 0), 1) * 255).toString(16).padStart(2, "0")).join("");
const lumOf = ([r, g, b]) => 0.2126 * r + 0.7152 * g + 0.0722 * b;
export function splitCaps(capReads, seen, entries, alphaCap, modCap) {
  const told = personalColours(capReads, {}, entries, alphaCap, modCap), caps = { ...told.caps }, out = {};
  const group = (k) => (ALPHA.has(k.role) ? "alpha" : "other"), of = new Map(entries.map((k) => [k.index, k]));
  const read = Object.keys(capReads).map(Number), bases = {};
  if (told.refinedMod) for (const i of read) if (group(of.get(i)) === "other" && !caps[i]) caps[i] = told.refinedMod;
  for (const name of ["alpha", "other"]) {
    const own = read.filter((i) => group(of.get(i)) === name && seen[i]), plain = own.filter((i) => !caps[i]), pool = plain.length >= 4 ? plain : own;
    bases[name] = pool.length ? [0, 1, 2].map((c) => middle(pool.map((i) => seen[i][c]))) : null;
  }
  for (const [i, hex] of Object.entries(caps)) {
    const name = group(of.get(Number(i)));
    if (name === "alpha" && told.refinedAlpha) continue;
    const base = (told.refinedMod ? bases.alpha : bases[name]) ?? bases.alpha, here = seen[i], want = rgb01(hex);
    if (!base || !here || apart(here, base) < SEEN_APART) continue;
    if (apart(here, want) >= apart(base, want)) continue;
    out[i] = hex;
  }
  const gain = bases.alpha ? Math.min(Math.max(lumOf(rgb01(alphaCap)) / Math.max(lumOf(bases.alpha), 0.02), GAIN[0]), GAIN[1]) : 1;
  for (const hex of new Set(Object.values(out))) {
    const same = Object.keys(out).filter((i) => out[i] === hex);
    const shade = hexOf([0, 1, 2].map((c) => gain * middle(same.map((i) => seen[i][c]))));
    for (const i of same) out[i] = shade;
  }
  return out;
}

const softmaxTop = (logits, names) => {
  let best = 0, sum = 0;
  for (let i = 1; i < logits.length; i++) if (logits[i] > logits[best]) best = i;
  for (const v of logits) sum += Math.exp(v - logits[best]);
  return [names[best], 1 / sum];
};

// Pass 2 on a split board: readPassTwo's answer with only accents, missing and stemColour in it (all empty when no
// half counts). image, corners, keys, caseMm and the colours as readPassTwo's.
export async function readSplit(nets, image, { corners, keys, caseMm, alphaCap = null, modCap = null }) {
  const started = performance.now();
  const said = { language: null, letters: [], accents: {}, legendColours: {}, isRainbowRgb: false, refinedAlpha: null, refinedMod: null, refinedLegend: null, personal: {}, controls: [],
    mediaIcons: {}, missing: {}, stemColour: null, caseColour: null, extraBezelMm: null, caseDecals: [], halfRow: null, camera: null, marks: 0, share: 0, times: {}, halves: [] };
  const entries = keyEntries(keys), halves = splitParts(keys).map((g) => g.map((i) => entries[i]).filter((k) => k.state !== "empty"));
  if (nets.backend !== "webgpu" || halves.length < 2) return said;
  const picture = { width: image.width, height: image.height, data: image.data, step: 4 };
  let best = null;
  for (const view of splitViews(corners.map(([x, y]) => [x * image.width, y * image.height]), [image.width, image.height], caseMm)) {
    const marks = peaks(await nets.heat(boardCanvas(picture, view))), laid = laySplit(marks, halves);
    const held = laid.reduce((s, o, h) => s + (o ? o.keysHeld * halves[h].length : 0), 0);
    if (!best || held > best.held) best = { view, marks, laid, held };
    if (laid.every(Boolean)) break;
  }
  const { view, marks, laid, held } = best;
  Object.assign(said, { marks: marks.length, share: held / entries.length,
    halves: laid.map((o) => o && { keysHeld: +o.keysHeld.toFixed(3), marksHeld: +o.marksHeld.toFixed(3), residual: +o.residual.toFixed(3) }) });
  let small = null;
  const half = () => (small ??= halved(picture)), capReads = {}, seen = {}, huBack = inverse(view.hu);
  for (const [h, o] of laid.entries()) {
    if (!o) continue;
    const { back, boxes } = halfFrame(o, halves[h], marks, huBack);
    for (const [i, k] of halves[h].entries()) {
      const [x0, y0, x1, y1] = boxes[i], q = apply(back, [[x0, y0], [x1, y0], [x1, y1], [x0, y1]]);
      if (Math.min(Math.hypot(q[1][0] - q[0][0], q[1][1] - q[0][1]), Math.hypot(q[3][0] - q[0][0], q[3][1] - q[0][1])) < KEY_PX) continue;
      const crop = cutKey(picture, back, boxes[i], half), res = await nets.readAll(crop);
      if (o.mark[i] >= 0 && res.cap) { capReads[k.index] = res.cap; const own = shown(crop); if (own) seen[k.index] = own; }
      if (o.mark[i] < 0 && res.state) {                      // a missing cap: no cap marked there, and a bare switch read
        const [state, p] = softmaxTop(res.state, nets.keys.stateNames);
        if (state === "cap-missing" && p >= MISSING_SURE) {
          said.missing[k.index] = state;
          said.stemColour ??= sampleStemColour(crop);
        }
      }
    }
  }
  said.accents = splitCaps(capReads, seen, entries, alphaCap, modCap);
  said.reads = capReads;
  said.times.split = Math.round(performance.now() - started);
  return said;
}

// readSplit's answer on a description, as applyPassTwo's: the caps coloured (the legend too where it would vanish on
// its cap) and the missing ones, and nothing else of the board (applyPassTwo also mends the whole set's legends).
export function applySplit(description, { accents = {}, missing = {}, stemColour = null }, expandFn, library) {
  const nAcc = Object.keys(accents).length, nMiss = Object.keys(missing).length;
  if (!nAcc && !nMiss) return { description, changed: false, needsPhoto: false, summary: "" };
  const next = JSON.parse(JSON.stringify(expandFn(description, library)[0])), way = next.keycaps?.colourway ?? {};
  const lum = (hex) => lumOf(rgb01(hex));
  for (const [i, cap] of Object.entries(accents)) {
    const k = next.keys[Number(i)];
    if (!k) continue;
    k.colour = { ...(k.colour ?? {}), cap };
    const legend = k.colour.legend ?? (ALPHA.has(k.role ?? "other") ? way.alpha?.legend : (way.modifier?.legend ?? way.alpha?.legend));
    if (/^#[0-9a-f]{6}$/i.test(legend ?? "") && Math.abs(lum(cap) - lum(legend)) < 0.28) k.colour.legend = lum(cap) >= 0.5 ? "#1e2022" : "#f2f2f0";
  }
  for (const [i, state] of Object.entries(missing)) if (next.keys[Number(i)]) next.keys[Number(i)].state = state;
  if (nMiss && stemColour) next.switches = { ...(next.switches ?? {}), stemColour };
  const bits = [];
  if (nMiss) bits.push(nMiss === 1 ? "1 saknad tangent" : `${nMiss} saknade tangenter`);
  if (nAcc) bits.push(nAcc === 1 ? "1 egen färg" : `${nAcc} egna färger`);
  return { description: next, changed: true, needsPhoto: false, summary: bits.join(" · ") };
}
