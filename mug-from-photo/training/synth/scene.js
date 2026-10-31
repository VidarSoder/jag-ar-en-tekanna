// Random scenes for synthetic training photos, all from a seed: one mug in the middle (the
// one the cut-out must find), and around it the things real photos have — other mugs off
// to the side, glasses, boxes, fruit, plates — some of them in front of it. Pure data:
// render.js draws it.

import { PROFILE_POINTS, RANGES, validate } from "../../app/src/description/mug.js";
import KINDS from "./kinds-v3.json" with { type: "json" };
import BANK from "./profile-bank.json" with { type: "json" };

// Toys4K's walls are not distributed (its README asks so): the committed bank keeps their slots
// with an id only, and the machines that train have them in training/data/profile-bank-local.json,
// merged in here. Without that file a seed drawn as one of those walls keeps its kind's own.
const LOCAL = await import("../data/profile-bank-local.json", { with: { type: "json" } }).then((m) => m.default.profiles).catch(() => ({}));
for (const [i, p] of BANK.profiles.entries()) if (p.local && LOCAL[p.id]) BANK.profiles[i] = LOCAL[p.id];
const BANK_BEFORE = 302; // the bank's length before the Sketchfab cups were added
const SKETCHFAB = BANK.profiles.flatMap((p, i) => (p.source === "sketchfab" ? [i] : []));

export function rng(seed) {
  let a = seed >>> 0;
  const next = () => { a = (a + 0x6d2b79f5) >>> 0; let t = a; t = Math.imul(t ^ (t >>> 15), t | 1); t ^= t + Math.imul(t ^ (t >>> 7), t | 61); return ((t ^ (t >>> 14)) >>> 0) / 4294967296; };
  const r = { next, range: (lo, hi) => lo + (hi - lo) * next(), int: (lo, hi) => Math.floor(lo + (hi - lo + 1) * next()), pick: (list) => list[Math.floor(next() * list.length)], chance: (p) => next() < p };
  return r;
}

const hex = (rgb) => "#" + rgb.map((v) => Math.round(Math.min(Math.max(v, 0), 1) * 255).toString(16).padStart(2, "0")).join("");

// A glaze colour: mostly whites, creams, blacks and muted colours, sometimes bright.
function glaze(r) {
  const kind = r.next();
  if (kind < 0.3) { const v = r.range(0.85, 0.98); return hex([v, v * r.range(0.97, 1), v * r.range(0.92, 1)]); }
  if (kind < 0.42) { const v = r.range(0.05, 0.2); return hex([v, v, v * r.range(0.9, 1.1)]); }
  const h = r.next(), s = kind < 0.85 ? r.range(0.15, 0.55) : r.range(0.6, 0.9), l = r.range(0.25, 0.75);
  const f = (n) => { const k = (n + h * 12) % 12; return l - s * Math.min(l, 1 - l) * Math.max(-1, Math.min(k - 3, 9 - k, 1)); };
  return hex([f(0), f(8), f(4)]);
}

// A mug/1 body and handle across the shapes mugs come in.
// version 2 (scenes from seed 6000 on) adds conical, tulip, espresso, tankard and wide (soup)
// mugs; version 1 stays exactly as it was, so earlier scenes rebuild the same.
const FAMILIES = {
  1: ["straight", "straight", "tapered", "flared", "bellied", "footed", "short", "tall", "barrel"],
  2: ["straight", "tapered", "flared", "bellied", "footed", "short", "tall", "barrel", "conical", "tulip", "espresso", "tankard", "wide"],
};

// warp (scenes from seed 90000 on): a smooth change to the wall's radius, so no two mugs share
// a shape even when drawn from the same kind or real cup: [{ k, a, phase }], radius times
// 1 + Σ a·sin(kπt + phase). A warp the mug would fail validation with is left out.
export function randomMug(r, version = 1, bank = null, warp = null) {
  const mug = plainMug(r, version, bank);
  if (!warp) return mug;
  const warped = structuredClone(mug), last = warped.body.profile.length - 1;
  warped.body.profile = warped.body.profile.map((v, i) => +Math.min(Math.max(v * (1 + warp.reduce((sum, w) => sum + w.a * Math.sin(w.k * Math.PI * (i / last) + w.phase), 0)), RANGES.radius[0] + 0.01), RANGES.radius[1]).toFixed(4));
  warped.body.wall = +Math.min(warped.body.wall, Math.min(...warped.body.profile) / 1.6).toFixed(4);
  return validate(warped).length ? mug : warped;
}

function plainMug(r, version, bank) {
  if (version >= 3) return kindMug(r, bank);
  const family = r.pick(FAMILIES[version]);
  const base = family === "tall" ? r.range(0.24, 0.34) : family === "short" ? r.range(0.48, 0.66) : family === "conical" ? r.range(0.26, 0.36)
    : family === "espresso" ? r.range(0.45, 0.6) : family === "wide" ? r.range(0.55, 0.75) : family === "tankard" ? r.range(0.36, 0.46) : r.range(0.34, 0.5);
  // Every entry draws, in this order, so version 1 makes exactly the draws it always did.
  const tops = { straight: base * r.range(0.97, 1.04), tapered: base * r.range(0.82, 0.94), flared: base * r.range(1.1, 1.35), bellied: base, footed: base * r.range(1.05, 1.3), short: base * r.range(0.95, 1.15), tall: base * r.range(0.95, 1.1), barrel: base * r.range(0.9, 1) };
  if (version >= 2) Object.assign(tops, { conical: base * r.range(1.4, 1.8), tulip: base * r.range(1.2, 1.4), espresso: base * r.range(1, 1.2), tankard: base * r.range(0.95, 1), wide: base * r.range(1.05, 1.2) });
  const top = tops[family];
  const belly = family === "bellied" ? r.range(0.06, 0.14) : family === "barrel" ? r.range(0.04, 0.08) : family === "tulip" ? r.range(0.05, 0.1) : 0;
  const profile = Array.from({ length: PROFILE_POINTS }, (_, i) => {
    const t = i / (PROFILE_POINTS - 1);
    const rise = family === "tulip" ? t ** 1.6 : t;
    let radius = base + (top - base) * rise + belly * Math.sin(Math.PI * t);
    if (family === "footed" && t < 0.15) radius *= 0.72 + 0.28 * (t / 0.15);
    if (i === 0) radius -= r.range(0.005, 0.03); // the softened base edge
    return +radius.toFixed(4);
  });
  const kind = r.pick(["c", "c", "d", "ear", "loop", "square"]);
  const path = handlePath(r, kind);
  const outside = glaze(r);
  const mug = {
    schema: "mug/1",
    body: { profile, wall: +r.range(0.025, 0.06).toFixed(4), floor: +r.range(0.04, 0.09).toFixed(4), lip: r.pick(["flat", "rounded"]), foot: { recess: 0, ring: 1 } },
    handle: r.chance(0.94) ? { kind, path, thickness: +(family === "tankard" ? r.range(0.09, 0.14) : r.range(0.05, 0.11)).toFixed(4), width: +r.range(0.07, 0.14).toFixed(4) } : null,
    surface: { outside, inside: r.chance(0.6) ? glaze(r) : outside, rim: r.chance(0.2) ? glaze(r) : outside, handle: r.chance(0.85) ? outside : glaze(r), print: null },
  };
  const errors = validate(mug);
  if (errors.length) throw new Error(errors.join("; "));
  return mug;
}

// A handle's path for its kind: attachments, reach, and the curve between them.
function handlePath(r, kind, reachRange = [0.14, 0.34]) {
  const hiAt = r.range(0.72, 0.9), loAt = r.range(0.15, 0.4), reach = r.range(...reachRange);
  const n = r.int(4, 6), path = [];
  for (let i = 0; i < n; i++) {
    const t = i / (n - 1), h = hiAt + (loAt - hiAt) * t;
    const shape = kind === "square" ? Math.min(1, Math.sin(Math.PI * t) * 1.6) : kind === "d" ? Math.sin(Math.PI * t) ** 0.6 : kind === "ear" ? Math.sin(Math.PI * t ** 0.8) : Math.sin(Math.PI * t);
    path.push([i === 0 || i === n - 1 ? 0 : +(reach * shape).toFixed(4), +h.toFixed(4)]);
  }
  return path;
}

// Version 3 (scenes from seed 18000 on): the mug is a kind from the catalog (catalog/types.json,
// frozen in kinds-v3.json), drawn at that kind's proportions: height to rim, rim to base, where it
// is widest, its rim, base, walls and handle. Its first draw is the kind (kindOf), so the
// targets can name it. Kinds flatter than mug/1 allows (a radius over RANGES.radius of the
// height: hira chawan, sierra cups) are drawn as flat as allowed.
export const kindOf = (r) => r.pick(KINDS.kinds);
const MUG1_HANDLE = { c: "c", d: "d", ear: "ear", ring: "loop", square: "square", knuckle: "c", wire: "c", "folding-wire": "c", "finger-hole": "ear", holder: "d" };
const WALL = { thin: [0.012, 0.025], medium: [0.025, 0.05], thick: [0.05, 0.08], double: [0.05, 0.08] };

function kindMug(r, bank = null) {
  const k = kindOf(r);
  const minHeightToRim = 1 / (2 * RANGES.radius[1] * 0.95);
  const heightToRim = Math.max(r.range(...k.heightToRim), minHeightToRim), rimToBase = r.range(...k.rimToBase);
  const top = 1 / (2 * heightToRim), base = top / rimToBase;
  const widest = k.widestAt ? r.range(...k.widestAt) : r.range(0.35, 0.55), bulge = r.range(0.05, 0.12) * top;
  const bump = (t) => Math.exp(-(((t - widest) / 0.28) ** 2)) - Math.exp(-((widest / 0.28) ** 2)) * (1 - t); // 0 at the base
  const shape = (t) => {
    const line = base + (top - base) * t;
    switch (k.family) {
      case "trumpet": return base + (top - base) * t * t;
      case "bell": case "bowl": case "footed-bowl": return base + (top - base) * (1 - (1 - t) ** 2.2);
      case "barrel": return line + bulge * Math.sin(Math.PI * t);
      case "belly": case "tulip": return line + bulge * 1.6 * bump(t);
      case "egg": return base + (top * 1.08 - base) * Math.sin((Math.min(t / 0.85, 1) * Math.PI) / 2) - top * 0.08 * Math.max(0, (t - 0.85) / 0.15) ** 2;
      case "waisted": return line - bulge * Math.sin(Math.PI * t);
      default: return line; // cylinder, can, flared, tapered, conical
    }
  };
  const softBase = k.family === "can" ? r.range(0.06, 0.12) : r.range(0.005, 0.03);
  const profile = Array.from({ length: PROFILE_POINTS }, (_, i) => {
    const t = i / (PROFILE_POINTS - 1);
    let radius = shape(t);
    if (k.family === "can" && t < 0.14) radius -= softBase * top * (1 - t / 0.14) ** 2;
    if (i === 0 && k.family !== "can") radius -= softBase;
    return +Math.min(Math.max(radius, RANGES.radius[0] + 0.01), RANGES.radius[1]).toFixed(4);
  });
  const narrowest = Math.min(...profile);
  const [w0, w1] = WALL[r.pick(k.wall)];
  const wall = +Math.min(r.range(w0, w1), narrowest / 1.6).toFixed(4);
  const baseKind = r.pick(k.base), rimKind = r.pick(k.rim);
  const foot = baseKind === "foot-ring" || baseKind === "stem" ? { recess: +r.range(0.02, 0.05).toFixed(4), ring: +r.range(0.55, 0.85).toFixed(4) }
    : baseKind === "recessed" ? { recess: +r.range(0.008, 0.025).toFixed(4), ring: +r.range(0.85, 1).toFixed(4) } : { recess: 0, ring: 1 };
  const handleKind = r.pick(k.handle.kinds), count = r.int(k.handle.count[0], k.handle.count[1]);
  const kind = MUG1_HANDLE[handleKind];
  const wire = ["wire", "folding-wire"].includes(handleKind);
  const path = kind ? handlePath(r, kind, handleKind === "ring" ? [0.08, 0.16] : [0.14, 0.34]) : null;
  const thickness = +(wire ? r.range(0.02, 0.035) : handleKind === "finger-hole" ? r.range(0.12, 0.2) : r.range(0.05, 0.11)).toFixed(4);
  const outside = glaze(r);
  const mug = {
    schema: "mug/1",
    body: { profile, wall, floor: +r.range(0.04, 0.09).toFixed(4), lip: ["rolled-bead", "lipped", "turned-in", "pinched"].includes(rimKind) ? "rounded" : r.pick(["flat", "rounded"]), foot },
    handle: kind && count > 0 ? { kind, path, thickness, width: +Math.max(r.range(0.07, 0.14), wire ? 0.03 : 0).toFixed(4) * (wire ? 0.4 : 1) } : null,
    surface: { outside, inside: r.chance(0.6) ? glaze(r) : outside, rim: r.chance(0.2) ? glaze(r) : outside, handle: r.chance(0.85) ? outside : glaze(r), print: null },
  };
  if (mug.handle) mug.handle.width = +Math.min(Math.max(mug.handle.width, RANGES.handleWidth[0]), RANGES.handleWidth[1]).toFixed(4);
  // A real cup's wall in place of the kind's (bank: an index into profile-bank.json): the
  // kind still gives the rest. A cup measured without a handle keeps none.
  if (bank !== null && BANK.profiles[bank].profile) {
    const real = BANK.profiles[bank];
    mug.body.profile = real.profile.map((v) => +Math.min(Math.max(v, RANGES.radius[0] + 0.01), RANGES.radius[1]).toFixed(4));
    mug.body.wall = +Math.min(mug.body.wall, Math.min(...mug.body.profile) / 1.6).toFixed(4);
    if (real.handle === "none") mug.handle = null;
  }
  const errors = validate(mug);
  if (errors.length) throw new Error(`${k.id}: ${errors.join("; ")}`);
  return mug;
}

// How the outside is decorated: plain, stripes, dots, a band, or a picture (a crop of a
// photo, like a printed motif).
export function randomDecoration(r) {
  return {
    kind: r.pick(["plain", "plain", "stripes", "dots", "band", "picture", "picture", "picture"]),
    colours: [glaze(r), glaze(r), glaze(r)],
    count: r.int(3, 12), angle: r.chance(0.3) ? r.range(-0.6, 0.6) : 0,
    photo: r.next(), crop: [r.next(), r.next(), r.range(0.3, 0.9)], // which photo, where, how much
    glossy: r.range(0.4, 1),
  };
}

// The scene: the mug in the middle, things around and in front, the camera and the light.
export function randomScene(seed) {
  const r = rng(seed);
  // Mostly from the side, sometimes higher, now and then from (almost) straight above: the
  // cut-out must find the mug there too, and the reading must learn to turn those away.
  const tilt = r.chance(0.1) ? r.range(0.75, 1.45) : r.chance(0.13) ? r.range(0.45, 0.75) : r.range(0, 0.42);
  const scene = {
    seed,
    camera: { tilt, azimuth: r.range(0, 2 * Math.PI), fov: r.range(0.38, 0.95), fill: r.range(0.42, 0.85), shift: [r.range(-0.12, 0.12), r.range(-0.1, 0.1)], roll: r.range(-0.06, 0.06) },
    light: { azimuth: r.range(0, 2 * Math.PI), elevation: r.range(0.3, 1.2), strength: r.range(0.6, 1.6), warmth: r.range(-0.15, 0.2), ambient: r.range(0.35, 0.9), shadow: r.range(0.1, 0.45) },
    background: { photo: r.next(), crop: [r.next(), r.next(), r.range(0.25, 0.8)], blur: r.chance(0.5) ? r.range(1, 6) : 0, procedural: r.chance(0.25), colours: [glaze(r), glaze(r)] },
    mug: { seed: r.int(0, 1e9), version: seed >= 18000 ? 3 : seed >= 6000 ? 2 : 1, decoration: randomDecoration(r) },
    things: [],
    finish: { noise: r.range(0, 0.04), exposure: r.range(-0.35, 0.3), vignette: r.range(0, 0.35), jpeg: r.range(0.6, 0.95) },
  };
  // From seed 24000 on, a third are close phone shots: a wide lens, the mug nearly filling the
  // frame, the camera low. Perspective is strongest there, and the reading model (trained on
  // narrower, farther views) read such a photo of a level Moomin mug as seen from 33° above.
  // (Its own random stream, so earlier seeds stay as they were.)
  if (seed >= 24000) {
    const c = rng(seed ^ 0x51ed270b);
    if (c.chance(1 / 3)) {
      Object.assign(scene.camera, { tilt: c.range(0, 0.35), fov: c.range(0.95, 1.25), fill: c.range(0.85, 0.95), shift: [c.range(-0.04, 0.04), c.range(-0.03, 0.03)] });
      scene.close = true;
    }
  }
  // From seed 28000 on, half the mugs take their wall from a real cup (profile-bank.json,
  // measured on open-licence meshes): the kinds' made-up curves were all the reading model
  // had seen. (Its own random stream, so earlier seeds stay as they were.)
  // From seed 66000 on, half of those come from the cups measured on Sketchfab models (added
  // 2026-10-29, at the end of the bank); earlier seeds pick among the bank as it was before them
  // (BANK_BEFORE), so they still draw the scene their photo was made from.
  if (seed >= 28000) {
    const b = rng(seed ^ 0x2545f491);
    if (b.chance(0.5)) {
      if (seed < 66000) scene.mug.bank = b.int(0, BANK_BEFORE - 1);
      else scene.mug.bank = b.chance(0.5) ? SKETCHFAB[b.int(0, SKETCHFAB.length - 1)] : b.int(0, BANK.profiles.length - 1);
    }
  }
  // From seed 32000 on, dark and glossy things that are not the mug but touch it: in a third
  // of the scenes the mug's shadow on a wall behind it (a dark copy of its outline, further
  // back and higher, so it shows above the rim), in a third its reflection in a glossy table.
  // The cut-out took both for mug on the green Moomin photo. (Its own random stream, in mug
  // heights.)
  if (seed >= 32000) {
    const d = rng(seed ^ 0x27d4eb2f);
    if (d.chance(1 / 3)) scene.wallShadow = { back: d.range(0.3, 1.5), up: d.range(0.03, 0.3), side: d.range(-0.25, 0.25), size: d.range(0.95, 1.25), dark: d.range(0.5, 0.92) };
    if (d.chance(1 / 3)) scene.mirror = { strength: d.range(0.15, 0.5) };
  }
  // From seed 36000 on, what real cup photos have and the scenes did not: a saucer under the
  // cup (not cup), coffee or tea in it (inside the cup, so cup), a hand holding the handle (not
  // cup). Real photos' labels mixed up exactly these. (Its own random stream.) From seed 44000
  // on, saucers in most scenes: the wide gold set's cups on saucers read at 46–69 %, the saucer
  // cut out with the cup. (chance draws one number either way, so earlier seeds stay as they were.)
  if (seed >= 36000) {
    const e = rng(seed ^ 0x165667b1);
    if (e.chance(seed >= 44000 ? 0.6 : 0.25)) scene.saucer = { size: e.range(1.35, 1.9), colour: e.chance(0.6) ? hex([0.93, 0.92, 0.9].map((v) => v * e.range(0.9, 1.02))) : glaze(e), glossy: e.range(0.4, 0.95) };
    if (e.chance(0.45)) {
      const drink = e.pick([[0.17, 0.1, 0.06], [0.24, 0.14, 0.08], [0.45, 0.27, 0.12], [0.62, 0.44, 0.27], [0.78, 0.62, 0.42]]);
      scene.liquid = { level: e.range(0.55, 0.93), colour: hex(drink.map((v) => v * e.range(0.85, 1.15))) };
    }
    if (e.chance(0.2)) scene.hand = { skin: hex(e.pick([[0.96, 0.8, 0.69], [0.87, 0.66, 0.52], [0.72, 0.5, 0.36], [0.5, 0.33, 0.22], [0.33, 0.21, 0.14]]).map((v) => v * e.range(0.92, 1.05))), fingers: e.int(2, 4), grip: e.range(0.2, 0.8), arm: e.range(-0.6, 0.6) };
  }
  // From seed 4000 on, a quarter of the scenes are studio shots: a seamless white or pale
  // grey backdrop, usually with a white or pale mug: white on white is where the first
  // models lost the mug. (A separate random stream, so earlier seeds stay as they were.)
  if (seed >= 4000) {
    const s = rng(seed ^ 0x9e3779b9);
    if (s.chance(0.25)) {
      const paper = (lo, hi) => { const v = s.range(lo, hi); return hex([v, v * s.range(0.98, 1), v * s.range(0.95, 1)]); };
      Object.assign(scene.background, { procedural: true, blur: 0, colours: [paper(0.86, 1), paper(0.72, 0.92)] });
      scene.studio = true;
      if (s.chance(0.7)) scene.mug.pale = paper(0.84, 0.98);
      if (s.chance(0.6)) scene.mug.decoration.kind = "plain";
    }
  }
  // Beside and behind: other mugs (never the one to find), glasses, boxes, fruit, plates;
  // never in the sector between the camera and the mug (that is what "front" is for).
  const towardCamera = Math.atan2(-Math.cos(scene.camera.azimuth), Math.sin(scene.camera.azimuth));
  const around = r.int(0, 4);
  for (let i = 0; i < around; i++) {
    const a = towardCamera + Math.PI + r.range(-2.3, 2.3), d = r.range(1.1, 2.6); // in mug heights, from the middle mug's axis
    scene.things.push({ kind: r.pick(["mug", "mug", "glass", "box", "fruit", "plate", "bottle"]), at: [Math.cos(a) * d, Math.sin(a) * d], size: r.range(0.5, 1.3), seed: r.int(0, 1e9), decoration: randomDecoration(r), turn: r.range(0, 6.3) });
  }
  // In front: something partly covering the mug (a spoon, a glass, fruit, a box corner).
  if (r.chance(0.3)) {
    scene.things.push({ kind: r.pick(["glass", "fruit", "box", "bottle", "spoon"]), front: true, along: r.range(-0.7, 0.7), near: r.range(0.55, 1.1), size: r.range(0.35, 0.8), seed: r.int(0, 1e9), decoration: randomDecoration(r), turn: r.range(0, 6.3) });
  }
  // From seed 40000 on, a cupboard at arm's length (the owner's Le Creuset photos): in half the
  // scenes the camera is phone-close at any tilt up to about 40°, not only low, and two to four
  // other mugs stand right behind and beside the mug, overlapping it in the picture: the cut-out
  // must keep the one in front, and the reading see its rim against them. (Its own random
  // stream, so earlier seeds stay as they were.)
  if (seed >= 40000) {
    const k = rng(seed ^ 0x6c8e9cf5);
    if (k.chance(0.5)) {
      Object.assign(scene.camera, { tilt: k.range(0, 0.7), fov: k.range(0.95, 1.25), fill: k.range(0.6, 0.9), shift: [k.range(-0.08, 0.08), k.range(-0.06, 0.06)] });
      scene.close = true;
      const crowd = k.int(2, 4);
      for (let i = 0; i < crowd; i++) {
        const a = towardCamera + Math.PI + k.range(-1.7, 1.7), d = k.range(0.95, 1.4); // a mug's width apart: never inside it
        scene.things.push({ kind: k.chance(0.8) ? "mug" : k.pick(["glass", "bottle", "box"]), at: [Math.cos(a) * d, Math.sin(a) * d], size: k.range(0.7, 1.35), seed: k.int(0, 1e9), decoration: randomDecoration(k), turn: k.range(0, 6.3) });
      }
    }
  }
  // From seed 60000 on, a handle of its own colour in half the scenes, mostly dark (black, brown,
  // olive, deep glazes) on a lighter body: the handle-output models lost dark handles on real
  // mugs (mustard-tall, brown-square-handle). (Its own random stream.)
  if (seed >= 60000) {
    const t = rng(seed ^ 0x1b873593);
    if (t.chance(0.5)) {
      const dark = t.pick([[0.08, 0.08, 0.08], [0.25, 0.15, 0.08], [0.3, 0.28, 0.12], [0.12, 0.16, 0.3], [0.35, 0.1, 0.08], [0.45, 0.4, 0.3]]);
      scene.mug.handleColour = t.chance(0.8) ? hex(dark.map((v) => v * t.range(0.7, 1.2))) : glaze(t);
    }
  }
  // From seed 70000 on, what real photos are made of (make-assets.py): a real room's light in
  // every scene, glossy glazes reflecting its windows and walls; in most scenes outside the
  // studio a real surface under the mug (wood, stone, plaster, tiles, cloth) running off into the
  // photo behind; and in a third the room itself, blurred, as the backdrop. (Its own random
  // stream, so earlier seeds stay as they were.)
  if (seed >= 70000) {
    const v = rng(seed ^ 0x3c6ef372);
    scene.room = { i: v.next(), yaw: v.next(), gain: v.range(0.6, 1.3) };
    if (!scene.studio && v.chance(0.7)) scene.table = { i: v.next(), scale: v.range(2.5, 9), turn: v.range(0, 6.3), tint: v.range(0.75, 1.15), shift: [v.next(), v.next()] };
    if (!scene.studio && v.chance(0.35)) scene.roomBackdrop = { blur: v.range(0, 4) };
  }
  // From seed 90000 on, what the large cut-outs still lost on real photos (2026-10-29): a cup's
  // own shaded parts under hard, low side light with little fill (mustard-tall's handle, the
  // base in diner-dark's shadow), pale cups on near-white studio paper (pink-floral,
  // white-signature), a wall of no shape seen before (randomMug's warp), a phone held crooked,
  // and more views from part way above. (Its own random stream.)
  if (seed >= 90000) {
    const w = rng(seed ^ 0x85ebca6b);
    if (w.chance(0.5)) scene.mug.warp = [1, 2, 3].map((k) => ({ k, a: +(w.range(-0.07, 0.07) / k).toFixed(4), phase: +w.range(0, 2 * Math.PI).toFixed(3) }));
    if (w.chance(0.4)) Object.assign(scene.light, { ambient: w.range(0.08, 0.3), elevation: w.range(0.12, 0.55), strength: w.range(1.4, 2.2), shadow: w.range(0.35, 0.6) });
    if (scene.studio && w.chance(0.6)) {
      const v = w.range(0.9, 1);
      scene.background.colours = [hex([v, v, v * w.range(0.97, 1)]), hex([v * 0.92, v * 0.92, v * 0.9])];
      scene.mug.pale = hex([0, 0, 0].map(() => v * w.range(0.94, 1)));
    }
    if (w.chance(0.25)) scene.camera.roll = w.range(-0.25, 0.25);
    if (w.chance(0.12)) scene.camera.tilt = w.range(0.45, 0.95);
  }
  // From seed 100000 on, a sharp reflection under the mug (glass, a polished top): the large
  // cut-outs took YCB's glass turntable's mirror image of the cup for cup (ycb-n1-000: 87 -> 51 %).
  // The 32000 reflections were faint (0.15-0.5). Most often in studio shots. (Its own stream.)
  if (seed >= 100000) {
    const m = rng(seed ^ 0xc2b2ae35);
    if (m.chance(scene.studio ? 0.6 : 0.35)) scene.mirror = { strength: m.range(0.55, 0.9) };
  }
  // From seed 108000 on, a hand round the handle in about half the scenes (a fifth before): where
  // the large cut-outs still lose the outline round a visible handle is mostly where something
  // touches it, fingers first (2026-10-30). The renderer draws it only on a mug with a handle.
  // (Its own random stream.)
  if (seed >= 108000) {
    const g = rng(seed ^ 0x27d4eb2d);
    if (!scene.hand && g.chance(0.38)) scene.hand = { skin: hex(g.pick([[0.96, 0.8, 0.69], [0.87, 0.66, 0.52], [0.72, 0.5, 0.36], [0.5, 0.33, 0.22], [0.33, 0.21, 0.14]]).map((v) => v * g.range(0.92, 1.05))), fingers: g.int(2, 4), grip: g.range(0.2, 0.8), arm: g.range(-0.6, 0.6) };
  }
  // From seed 116000 on, in half the scenes, a photo rig like YCB's: a light, even backdrop, a glass
  // top under the cup showing its faint, clean mirror image (not cup), the camera part way above,
  // little else about. The large cut-outs took that ghost for cup, handle and all (ycb-n1-000:
  // 87 -> 51 %); the faint reflections from 32000 were on textured tables. (Its own stream.)
  if (seed >= 116000) {
    const y = rng(seed ^ 0x9e3779b1);
    if (y.chance(0.5)) {
      const v = y.range(0.72, 0.92), paper = () => hex([v, v * y.range(0.99, 1.01), v * y.range(0.99, 1.03)]);
      Object.assign(scene.background, { procedural: true, blur: 0, colours: [paper(), paper()] });
      scene.studio = true;
      delete scene.table; delete scene.roomBackdrop; delete scene.wallShadow; delete scene.saucer;
      scene.mirror = { strength: y.range(0.15, 0.45) };
      scene.camera.tilt = y.range(0.15, 0.7);
      scene.things = scene.things.filter(() => y.chance(0.25));
      scene.light.ambient = y.range(0.55, 0.9);
    }
  }
  // From seed 124000 on, printed cups in about two thirds of the scenes: decals (flowers with
  // leaves, sprigs, lettering, emblems, soft-edged photo patches) anywhere round the cup, beside
  // the handle too, or a small all-over print, mostly on white porcelain, often with gold or
  // silver lines at rim and foot (render.js decorationTexture). The "picture" decoration only
  // ever sat opposite the handle, and RepViT cut holes in a daffodil print beside one
  // (extra-cup-and-saucer-10, 2026-10-31). (Its own random stream.)
  if (seed >= 124000) {
    const p = rng(seed ^ 0x7feb352d);
    if (p.chance(0.66)) {
      scene.mug.decoration = { kind: p.chance(0.7) ? "decal" : "allover", seed: p.int(0, 1e9), photo: p.next(), glossy: p.range(0.55, 1), colours: [glaze(p), glaze(p), glaze(p)],
                               lines: p.chance(0.45) ? p.pick(["gold", "gold", "silver", "dark"]) : null };
      if (p.chance(0.6)) { const v = p.range(0.9, 0.99); scene.mug.pale = hex([v, v * p.range(0.98, 1), v * p.range(0.94, 1)]); }
    }
  }
  return scene;
}
