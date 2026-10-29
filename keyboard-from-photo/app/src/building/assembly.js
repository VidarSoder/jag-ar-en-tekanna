// How a keyboard assembles when it appears: an anatomy, then the build (v4, "anatomy"). The twin
// of eval/references/building/assembly.py, the reference, which describes the five beats (plan,
// extrude, anatomy, assemble, type). Parts move only straight up and down and grow only upward.
// All times in seconds, lengths in millimetres, the board's frame (x right, y back, z up).

import { pyMod } from "./python-numbers.js";

export const PLAN = [0.0, 0.7];   // the plan draws on, from the middle out
export const EXTRUDE_AT = 0.45;   // the case starts to grow
export const EXTRUDE = 0.34;      // one part's growth
export const LAYER_EVERY = 0.2;   // between one layer's growth and the next
export const WAVE = 0.5;          // a wave of switches or caps growing, middle out
export const GAP_MM = 34.0;       // between levels of the exploded stack
export const CAP_GAP_MM = 12.0;   // extra air over the switches, for the caps
export const HOLD = 0.9;          // the anatomy, held
export const BREATH_MM = 1.2;     // each level's float while held
export const FALL_MM_S2 = 6000.0; // a drop's acceleration (about 0.6 g)
export const SEAT_MM = 0.5;       // a layer's or switch's click below its place, then back
export const TRAVEL_MM = 1.2;     // a cap's press into its switch as it lands
export const SETTLE = 0.16;
export const SWITCH_GAP = 0.08;   // after the last layer seats, before the first switch drops
export const SWITCH_WAVE = 0.6;
export const CAP_LEAD = 0.42;     // the first cap drops this long after the first switch
export const CAP_WAVE = 0.95;
export const FLASH = 0.24;        // a contact frame's flash
export const TYPE_GAP = 0.3;      // after the last cap, before typing
export const TYPE_EVERY = 0.15;
export const TYPE_DOWN = 0.045, TYPE_HOLD = 0.03, TYPE_UP = 0.07;
export const TYPE_MM = 3.2;       // a typed key goes all the way down
export const WORD = "SEETANGENT";
const STARTS = ["F", "J"];        // the middle of the waves (the middle of the board if neither)

export const easeOut = (f) => 1 - (1 - f) ** 3;
export function smooth(f) {
  f = Math.min(Math.max(f, 0.0), 1.0);
  return f * f * (3 - 2 * f);
}

// How long a part takes to fall h millimetres from rest.
export const fallTime = (h) => (h > 0 ? Math.sqrt(2 * h / FALL_MM_S2) : 0.0);

// A small, fixed per-part offset, so a wave does not move as one.
const jitter = (i) => (pyMod(Math.sin(i * 12.9898) * 43758.5453, 1.0) - 0.5) * 0.03;
const dist = (p, q) => Math.hypot(p[0] - q[0], p[1] - q[1]);
const label = (k) => k.legend.trim().toUpperCase();

// parts: the builder's (keys, switches, stabs, layers, case). Returns the levels' heights, every
// part's growth and landing time (Maps by key index), the typing, the beats and the duration.
export function schedule(parts) {
  const { keys, case: c } = parts;
  const W = c.widthMm, D = c.depthMm;
  const layers = parts.layers ?? [];
  const nl = layers.length;
  const lift = { case: 0.0 };
  layers.forEach((l, n) => { lift[l] = GAP_MM * (n + 1); });
  lift.switch = GAP_MM * (nl + 1);
  lift.key = GAP_MM * (nl + 2) + CAP_GAP_MM;
  let starts = keys.filter((k) => STARTS.includes(label(k))).map((k) => k.pivotMm.slice(0, 2));
  if (!starts.length) starts = [[W / 2, D / 2]];
  let far = -Infinity;
  for (const p of [[0, 0], [W, 0], [0, D], [W, D]]) for (const s of starts) far = Math.max(far, dist(p, s));
  const reach = (xy) => Math.min(...starts.map((s) => dist(xy, s))) / far;   // 0 at F/J .. 1 at the far corner

  const grow = { case: EXTRUDE_AT };
  layers.forEach((l, n) => { grow[l] = EXTRUDE_AT + LAYER_EVERY * (n + 1); });
  const firstSwitch = EXTRUDE_AT + LAYER_EVERY * (nl + 1);
  const switches = new Map((parts.switches ?? []).map((s) => [s.index, s]));
  const growSwitch = new Map([...switches].map(([i, s]) => [i, firstSwitch + WAVE * reach(s.pivotMm) + jitter(i)]));
  const firstCap = firstSwitch + WAVE * 0.55;
  const growKey = new Map(keys.map((k) => [k.index, firstCap + WAVE * reach(k.pivotMm) + jitter(k.index + 7)]));
  const grown = Math.max(EXTRUDE_AT, ...Object.values(grow), ...growSwitch.values(), ...growKey.values()) + EXTRUDE;

  const holdFrom = grown, assemble = grown + HOLD;
  const land = {};
  let t = assemble;
  for (const l of layers) {                                 // the layers, bottom first
    t += fallTime(lift[l]);
    land[l] = t;
    t += SETTLE * 0.6;
  }
  const switchFrom = t + SWITCH_GAP;
  const landSwitch = new Map([...switches].map(([i, s]) =>
    [i, switchFrom + SWITCH_WAVE * reach(s.pivotMm) + jitter(i) + fallTime(lift.switch)]));
  const landStab = new Map([...landSwitch].map(([i, t0]) => [i, t0 - 0.05]));
  const capFrom = switchFrom + CAP_LEAD;
  const landKey = new Map();
  for (const k of keys) {
    const t0 = capFrom + CAP_WAVE * reach(k.pivotMm) + jitter(k.index + 13) + fallTime(lift.key);
    landKey.set(k.index, Math.max(t0, (landSwitch.get(k.index) ?? 0.0) + 0.12));   // never before its switch
  }
  const spaces = keys.filter((k) => k.w >= 4).map((k) => k.index);
  const last = landKey.size ? Math.max(...landKey.values()) : capFrom;
  spaces.forEach((i, n) => landKey.set(i, last + 0.16 + 0.08 * n));
  const built = (landKey.size ? Math.max(...landKey.values()) : capFrom) + SETTLE;

  const typed = [];
  const byLetter = new Map();
  for (const k of keys) {
    if (!byLetter.has(label(k))) byLetter.set(label(k), []);
    byLetter.get(label(k)).push(k.index);
  }
  t = built + TYPE_GAP;
  for (const ch of WORD) {
    if (byLetter.get(ch)?.length) {
      typed.push([byLetter.get(ch)[0], t]);
      t += TYPE_EVERY;
    }
  }
  const done = (typed.length ? typed[typed.length - 1][1] + TYPE_DOWN + TYPE_HOLD + TYPE_UP : built) + 0.15;

  const beats = [{ part: "plan", at: PLAN[0] }, { part: "case", at: grow.case }];
  for (const l of layers) beats.push({ part: l, at: grow[l] });
  if (switches.size) beats.push({ part: "switches", at: firstSwitch, count: switches.size });
  if (parts.stabs?.length) beats.push({ part: "stabs", at: firstSwitch + 0.12, count: parts.stabs.length });
  beats.push({ part: "keys", at: firstCap, count: keys.length });
  beats.push({ part: "anatomy", at: holdFrom });
  beats.push({ part: "assemble", at: assemble });
  if (typed.length) beats.push({ part: "type", at: built + TYPE_GAP });
  beats.push({ part: "done", at: done });
  return { lift, grow, growSwitch, growKey, hold: [holdFrom, assemble], land, landSwitch, landStab,
    landKey, typed, built, beats, duration: done };
}

// How much of a part has grown (0..1) at time t: up from its base, slowing as it finishes.
export const growShare = (t, start) => easeOut(Math.min(Math.max((t - start) / EXTRUDE, 0.0), 1.0));

// A level's float (mm) while the anatomy is held: zero at the hold's start and end.
export function breath(t, [a, b], level) {
  if (!(a < t && t < b)) return 0.0;
  const f = (t - a) / (b - a);
  return BREATH_MM * Math.sin(f * Math.PI) * Math.sin(f * Math.PI * 1.5 + level * 0.9);
}

// Height over its place (mm) of a part dropped from `height` to land at `land`: still until it
// lets go, then falling to its place, a click `seat` below it, and settling back.
export function drop(t, land, height, seat = SEAT_MM) {
  const start = land - fallTime(height);
  if (t <= start) return height;
  if (t < land) {
    const f = (t - start) / (land - start);
    return height * (1 - f * f);
  }
  const f = (t - land) / SETTLE;
  if (f >= 1) return 0.0;
  return -seat * Math.sin(f * Math.PI) * Math.exp(-2.2 * f);
}

// A typed key's depth (mm, negative down) at time t, from its typing times.
export function press(t, typed) {
  let depth = 0.0;
  for (const t0 of typed) {
    const d = t - t0;
    if (0 <= d && d < TYPE_DOWN) depth = Math.min(depth, -TYPE_MM * smooth(d / TYPE_DOWN));
    else if (TYPE_DOWN <= d && d < TYPE_DOWN + TYPE_HOLD) depth = Math.min(depth, -TYPE_MM);
    else if (TYPE_DOWN + TYPE_HOLD <= d && d < TYPE_DOWN + TYPE_HOLD + TYPE_UP) {
      depth = Math.min(depth, -TYPE_MM * (1 - smooth((d - TYPE_DOWN - TYPE_HOLD) / TYPE_UP)));
    }
  }
  return depth;
}

// A contact frame's scale (0 hidden) at time t: out from the key, then gone.
export function flash(t, at) {
  const f = (t - at) / FLASH;
  if (f < 0 || f >= 1) return 0.0;
  return 1.0 + 0.32 * easeOut(f);
}

// How much of the plan is drawn (0..1): out from the middle, held, then folded away.
export function planShare(t, end) {
  if (t < PLAN[1]) return easeOut(Math.max(t - PLAN[0], 0.0) / (PLAN[1] - PLAN[0]));
  if (t < end) return 1.0;
  return Math.max(0.0, 1 - (t - end) / 0.3);
}
