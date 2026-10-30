// How a keyboard assembles when it appears: an anatomy, then the build (v5). One timing for every
// viewer: the GLB carries it as an animation ("build"), as a table per part (the nodes' extras) and
// per beat (the scene's extras), so a page can narrate it.
//
//   1. Plan: the board's plan drawn on the mat in cyan lines, from the middle out.
//   2. Extrude: the parts grow out of nothing, each at its height in an exploded stack over the plan,
//      bottom first: the case, the mechanism's layers (a PCB populated on the spot: its traces printed
//      left to right, its pads and diodes a row at a time from the back, its controller and USB port
//      set down), every switch (and stabilizer) in a wave, every cap in a wave above those.
//   3. Anatomy: the stack holds, every level breathing a little out of step with the next.
//   4. Assemble, bottom up: each layer drops into place (falling, a click, settling); the switches
//      drop in a wave from F and J out; then the caps, each pressing its switch with a cyan contact
//      frame flashing out from it. The space bar comes last.
//   5. Power on: a band of light sweeps under the caps left to right, each key lifting as it passes.
//   6. Type: the board types SEETANGENT (and on the desk the words appear on the monitor).
//   7. With a photo and special caps: their print laid on, behind a second pass of the light.
//
// Parts move only straight up and down and grow only upward. All times in seconds, lengths in
// millimetres, the board's frame (x right, y back, z up).

import { dist, pyMod, sin } from "./python-numbers.js";

export const PLAN = [0.0, 0.7];   // the plan draws on, from the middle out
export const EXTRUDE_AT = 0.45;   // the case starts to grow
export const EXTRUDE = 0.34;      // one part's growth
export const LAYER_EVERY = 0.2;   // between one layer's growth and the next
export const WAVE = 0.5;          // a wave of switches or caps growing, middle out
export const GAP_MM = 34.0;       // between levels of the exploded stack
export const CAP_GAP_MM = 12.0;   // extra air over the switches, for the caps
export const SHEET_GAP_MM = 16.0; // between a membrane board's thin sheets
const SHEETS = ["layer:membrane-bottom", "layer:spacer", "layer:membrane-top"];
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
export const TRACE_SWEEP = 0.75;  // the copper traces printed across the board, left to right
export const ROW_EVERY = 0.07;    // between one row of pads and diodes and the next
export const PLACE = 0.32;        // the controller and its port, dropped in
export const POP = 0.22;          // a row's parts popping up
export const SCAN = 0.8;          // the power-on light, across the board
export const BUMP_MM = 0.9;       // each key's lift as the light passes under it
export const SKIN_SWEEP = 1.1;    // the photo laid onto the model, across the board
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
const jitter = (i) => (pyMod(sin(i * 12.9898) * 43758.5453, 1.0) - 0.5) * 0.03;
const label = (k) => k.legend.trim().toUpperCase();

// parts: the builder's (keys, switches, stabs, layers, case). Returns the levels' heights, every
// part's growth and landing time (Maps by key index), the typing, the beats and the duration.
export function schedule(parts) {
  const { keys, case: c } = parts;
  const W = c.widthMm, D = c.depthMm;
  const layers = parts.layers ?? [];
  const lift = { case: 0.0 };
  let h = 0.0;
  for (const l of layers) {                                 // thin sheets sit closer together than boards
    h += SHEETS.includes(l) ? SHEET_GAP_MM : GAP_MM;
    lift[l] = h;
  }
  lift.switch = h + GAP_MM;
  lift.key = h + 2 * GAP_MM + CAP_GAP_MM;
  let starts = keys.filter((k) => STARTS.includes(label(k))).map((k) => k.pivotMm.slice(0, 2));
  if (!starts.length) starts = [[W / 2, D / 2]];
  let far = -Infinity;
  for (const p of [[0, 0], [W, 0], [0, D], [W, D]]) for (const s of starts) far = Math.max(far, dist(p, s));
  const reach = (xy) => Math.min(...starts.map((s) => dist(xy, s))) / far;   // 0 at F/J .. 1 at the far corner

  const grow = { case: EXTRUDE_AT }, subs = new Map();
  let t = EXTRUDE_AT;
  for (const l of layers) {
    t += LAYER_EVERY;
    grow[l] = t;
    const mine = (parts.subs ?? []).filter((p) => p.parent === l);
    if (mine.length) {                                      // a board populated on the spot: traces, rows, chip
      let at = t + EXTRUDE * 0.7;
      for (const p of mine) {
        if (p.kind === "traces") {
          subs.set(p.label, at);
          at += TRACE_SWEEP * 0.45;
        } else if (p.kind === "row") {
          subs.set(p.label, at);
          at += ROW_EVERY;
        } else {
          subs.set(p.label, at + 0.1);
          at += 0.1 + PLACE;
        }
      }
      t = at - LAYER_EVERY * 0.4;
    }
  }
  const firstSwitch = t + LAYER_EVERY;
  const switches = new Map((parts.switches ?? []).map((s) => [s.index, s]));
  const growSwitch = new Map([...switches].map(([i, s]) => [i, firstSwitch + WAVE * reach(s.pivotMm) + jitter(i)]));
  const firstCap = firstSwitch + WAVE * 0.55;
  const growKey = new Map(keys.map((k) => [k.index, firstCap + WAVE * reach(k.pivotMm) + jitter(k.index + 7)]));
  const grown = Math.max(EXTRUDE_AT, ...Object.values(grow), ...growSwitch.values(), ...growKey.values()) + EXTRUDE;

  const holdFrom = grown, assemble = grown + HOLD;
  const land = {};
  t = assemble;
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
  let built = (landKey.size ? Math.max(...landKey.values()) : capFrom) + SETTLE;
  const power = built + 0.15;                               // the power-on scan, left to right
  const scanKey = new Map(keys.map((k) => [k.index, power + SCAN * Math.min(Math.max(k.pivotMm[0] / W, 0), 1)]));
  built = power + SCAN + 0.2;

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
  let done = (typed.length ? typed[typed.length - 1][1] + TYPE_DOWN + TYPE_HOLD + TYPE_UP : built) + 0.15;
  let texture = null;
  if (parts.skins?.length) {                                // the photo laid on, left to right, behind a second light
    texture = done + 0.2;
    done = texture + SKIN_SWEEP + POP + 0.3;
  }

  const beats = [{ part: "plan", at: PLAN[0] }, { part: "case", at: grow.case }];
  for (const l of layers) {
    beats.push({ part: l, at: grow[l] });
    for (const p of parts.subs ?? []) {
      if (p.parent === l && (p.kind === "traces" || p.kind === "controller")) beats.push({ part: p.kind, at: subs.get(p.label) });
      else if (p.parent === l && p.kind === "row" && p.row === 0) {
        beats.push({ part: "components", at: subs.get(p.label), count: parts.subs.filter((q) => q.kind === "row").length });
      }
    }
  }
  if (switches.size) beats.push({ part: "switches", at: firstSwitch, count: switches.size });
  if (parts.stabs?.length) beats.push({ part: "stabs", at: firstSwitch + 0.12, count: parts.stabs.length });
  beats.push({ part: "keys", at: firstCap, count: keys.length });
  beats.push({ part: "anatomy", at: holdFrom });
  beats.push({ part: "assemble", at: assemble });
  beats.push({ part: "power", at: power });
  if (typed.length) beats.push({ part: "type", at: built + TYPE_GAP });
  if (texture !== null) beats.push({ part: "texture", at: texture });
  beats.push({ part: "done", at: done });
  beats.sort((a, b) => a.at - b.at);
  const skin = new Map(texture !== null ? (parts.skins ?? []).map((p) => [p.label, texture + SKIN_SWEEP * p.at]) : []);
  return { lift, grow, subs, power, texture, skin, scanKey, growSwitch, growKey, hold: [holdFrom, assemble], land, landSwitch, landStab,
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

// How far the traces are printed (0..1) at time t, from the left.
export const sweep = (t, start) => smooth((t - start) / TRACE_SWEEP);

// A row of small parts appearing: from nothing to a little past full size and back.
export function pop(t, start) {
  const f = (t - start) / POP;
  if (f <= 0) return 0.0;
  if (f >= 1) return 1.0;
  return easeOut(f) * (1 + 0.25 * Math.sin(f * Math.PI));
}

// A part set down from height (mm) onto its place.
export const placed = (t, start, height = 18.0) => drop(t, start + PLACE, height, 0.2);

// A key's small lift (mm) as the power-on light passes under it.
export function bump(t, at) {
  const f = (t - at) / 0.22;
  return 0 < f && f < 1 ? BUMP_MM * Math.sin(f * Math.PI) : 0.0;
}

// The light's place across the board (mm from the left), or null when it is off: the power-on
// sweep, and again as the photo is laid on.
export function scanX(t, power, width, texture = null) {
  for (const [start, span] of [[power, SCAN], [texture, SKIN_SWEEP]]) {
    if (start === null) continue;
    const f = (t - start) / span;
    if (-0.05 <= f && f <= 1.05) return -0.1 * width + 1.2 * width * Math.min(Math.max(f, 0), 1);
  }
  return null;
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
