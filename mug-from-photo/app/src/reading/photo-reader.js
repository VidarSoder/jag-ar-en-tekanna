// Photo -> mug/1, without machine learning: the baseline the trained model must beat.
//
// Works on a side view of an upright mug against a background that differs from it in
// colour. Steps: learn the background's colours from the image border, cut the mug out,
// find its axis and which side the handle is on, measure the camera's angle from how much
// the rim and base curve, then read the profile, the handle and the colours.
// Never throws: the result says "mug", "reject" or "error", with a reason.

import { validate } from "../description/mug.js";
import { drawOutline, fitBody, riseAt } from "./body-fit.js";
import { fitHandle, handleCurve } from "./handle-fit.js";
import { rimFront } from "./rim-edge.js";

const WORK_SIZE = 512;  // longest side the photo is read at

// options: { onProgress(fraction 0–1), trace }
export function readPhoto(image, { onProgress = () => {}, trace = null } = {}) {
  const started = performance.now();
  try {
    const result = read(image, trace, onProgress);
    result.readMs = performance.now() - started;
    return result;
  } catch (err) {
    console.error(err);
    return { status: "error", message: "kunde inte läsa fotot", detail: err.message, readMs: performance.now() - started };
  }
}

// How badly the best fitted mug may explain the outline (RMS, as a share of the mug's
// height) before the photo is turned away as not a side view of one mug.
const MAX_FIT_RMS = 0.02;
// A reading near the learned tilt that misses only that gate, and by no more than this, still wins
// over a free search that lands far from the learned tilt (more than TILT_TRUST): there the free
// fit buys its lower error by turning the wall in at the top, which reads as a vase (the faceted
// hexagonal cup: 21° and a flaring wall at 2.2 %, or 3° and a vase at 1.1 %; the learned tilt 27°).
const NEAR_MISS_FIT_RMS = 0.03, TILT_TRUST = (12 * Math.PI) / 180;
// The ways of finding the axis that readWithCutout tries: the middles of the rows near the rim
// and the base, and the body's run beside the handle's hole (holeAxis).
const AXES = ["ends", "hole"];
// With the cut-out model's handle output (cutout-net.js cutOutParts), a third: the body alone,
// the cut-out without the handle's pixels, read from both sides of every row the body fills.
const axesFor = (handle) => (handle ? [...AXES, "body"] : AXES);
// The widest radius a side view may have, relative to the height (mugs here: 0.25–0.6).
const MAX_WIDTH = 0.72;
// When the learned reading has seen a side view (it turns views from above away itself), wide
// low cups are allowed: latte and cappuccino cups, teacups, café-au-lait bowls, down to a
// height of half the rim (catalog/types.json).
const MAX_WIDTH_SIDE_VIEW = 1.0;
// No cup is more than this much wider at the base than at the rim; a fit that says so has
// read something else (a bowl upside down, a lamp, a table edge).
const MAX_TAPER = 2.2, PROFILE_POINTS_LAST = 15;
// The reader's own colour and edge cut-outs are only tried when the trained cut-out found
// something this big (a share of the photo): with less, there is most likely no cup, and they
// would find a "cup" in anything (a quarter of the cup-free background photos).
export const MIN_CUTOUT_FOR_OWN = 0.05;
// The learned reading's tilt above which a photo counts as taken from above (radians). On
// the YCB rig photos it reads side views at 9–44°, the borderline ones at 59–64° and those
// from above at 69–74°.
const FROM_ABOVE = (65 * Math.PI) / 180;
// A reading model with tilt bins (reading-r6 on) says how sure it is instead: a photo counts as
// taken from above when at least this share of its tilt lies above FROM_ABOVE. (reading-r7 on
// the scored sets: the views from above 0.995 and up, the steepest side view read today 0.83.)
const ABOVE_SURE = 0.95;
// And whether the photo shows a cup at all: under this, it is turned away as something else
// (a teapot, a jug, a vase, a bowl, a jar), which the fit alone would read as a cup. (reading-r7:
// no scored cup under 0.69; 21 of the 27 things that are not cups under 0.3.)
const CUP_SURE = 0.3;
// Straight walls (straightWalls): how close the camera may be (1 / its distance in mug
// heights: far away, 4, 2.2 and 1.5 heights; a phone close-up is ~1.5–2), and how much
// worse the outline may fit for a straight wall (as a share of the free fit's RMS error).
const STRAIGHT_CLOSENESS = [0, 0.25, 0.45, 0.65], STRAIGHT_COST = 1.35;

function read(image, trace, onProgress) {
  const { width: W, height: Hh, data } = image;
  const lab = toLab(data, W * Hh);
  const background = borderClusters(lab, W, Hh);
  const distance = new Float32Array(W * Hh);
  for (let i = 0; i < W * Hh; i++) distance[i] = nearest(lab, i, background);
  const threshold = Math.max(otsu(distance), 7);

  // Two ways to cut the mug out, each read in full; the reading whose fitted mug explains
  // its outline best wins. By colour: what differs from the background's colours. By
  // edges: flood the background in from the border until it meets an edge, which also
  // works for a white mug on a white table.
  const candidates = [
    ["colour", () => {
      const fg = new Uint8Array(W * Hh);
      for (let i = 0; i < W * Hh; i++) fg[i] = distance[i] > threshold ? 1 : 0;
      return { fg, holes: [] };
    }],
    ["edges", () => floodBackground(lab, distance, threshold, W, Hh)],
  ];
  const results = [];
  for (const [n, [method, cut]] of candidates.entries()) {
    const share = (f) => onProgress((n + f) / candidates.length);
    share(0.05);
    const { fg, holes } = cut();
    share(0.15);
    const r = interpret({ fg, holes, data, W, Hh, trace, onFit: (f) => share(0.15 + 0.85 * f) });
    r.method = method;
    results.push(r);
  }
  return choose(results);
}

// Read from a cut-out made elsewhere (a trained segmenter, or the gold mask in the
// harness): the same reading and gates, without the colour and edge cut-outs.
// `hint`: the learned reading's tilt ({ tilt, window }): a photo it sees from above is
// turned away, otherwise the body fit only polishes around that tilt (body-fit.js).
// `camera`: what the photo's own data says (load-photo.js trustedCamera): read with it first;
// if that finds no mug, the reading goes on as without it.
export function readWithCutout(image, mask, { onProgress = () => {}, hint = null, camera = null, handle = null, opening = null } = {}) {
  const started = performance.now();
  try {
    if (notCup(hint)) return { ...reject(NOT_CUP), notCup: true, readMs: performance.now() - started };
    if (aboveBy(hint, camera, mask, image)) return { ...reject("fotot verkar vara taget uppifrån: ta det från sidan, så att koppens profil syns"), fromAbove: true, readMs: performance.now() - started };
    // Read once per way of finding the axis (AXES); the reading that fits best is kept.
    const read = (h, cam = null, open = opening, smoothing = undefined) => {
      const rs = axesFor(handle).map((axisFrom) => interpret({ fg: Uint8Array.from(mask), holes: [], data: image.data, W: image.width, Hh: image.height, trace: null, onFit: onProgress, hint: h, camera: cam, axisFrom, handleMask: handle, openingMask: open, smoothing }));
      for (const r of rs) r.method = cam ? "camera" : h ? "hinted" : "given";
      return choose(byAxis(rs), { sideView: !!(hint || cam) }); // a hint here is a side view: one from above was turned away
    };
    // A polish that finds no mug (the best tilt lay outside the window) gets the full search.
    // All of it once more without the model's opening, if that was used: an opening the model
    // marked wrongly pins the rim's front edge where it is not (pink-floral, 2026-10-29).
    let result, near = null;
    for (const open of opening ? [opening, null] : [null]) {
      result = camera ? read(hint, camera, open) : { status: "reject" };
      if (result.status !== "mug") result = read(hint, null, open);
      if (hint && result.status !== "mug") result = mugOr(read(heldTo(hint), null, open), result);
      if (hint && result.status !== "mug") result = trustHint(result, read(null, null, open), hint);
      if (result.status === "mug") break;
      near ??= result.nearMiss;
    }
    if (result.status !== "mug") result.nearMiss ??= near;
    if (result.status !== "mug" && result.nearMiss) result = looser(result, read(hint, camera, opening, LOOSE_SMOOTHING));
    result.readMs = performance.now() - started;
    return result;
  } catch (err) {
    console.error(err);
    return { status: "error", message: "kunde inte läsa fotot", detail: err.message, readMs: performance.now() - started };
  }
}

// A reading with the learned tilt that finds no mug is read once more held to the tilt's window,
// trusting the rim's front edge there (body-fit.js, pull: Infinity): the outline alone, free to
// pinch the rim, can fit a silhouette at a wrong tilt better than any mug does (top-down-sun).
const heldTo = (hint) => ({ ...hint, pull: Infinity });
const mugOr = (reading, otherwise) => (reading.status === "mug" ? reading : otherwise);

// A reading turned away that only just missed the fit gate (nearMiss) is read once more with a
// looser wall (LOOSE_SMOOTHING), which can follow a stemmed foot the usual smoothing rounds off
// (a handmade goblet missed by 2.6 %, then fitted to 0.5 %). It must still pass every gate;
// readings that pass today never get here, so none of them changes.
const LOOSE_SMOOTHING = 0.3;
const looser = (turnedAway, loose) => (loose.status === "mug" ? { ...loose, looseWall: true } : turnedAway);

// The free search's reading, unless it lands far from the learned tilt while the hinted one only
// just missed the fit gate (NEAR_MISS_FIT_RMS): then the hinted one, whose tilt the learned
// reading backs. Both are cups either way, so what is turned away stays turned away.
function trustHint(hinted, free, hint) {
  if (free.status !== "mug") return { ...free, nearMiss: hinted.nearMiss ?? free.nearMiss }; // the hinted near miss first
  if (!hinted.nearMiss) return free;
  return Math.abs(Math.asin(free.camera.sinTilt) - hint.tilt) > TILT_TRUST ? hinted.nearMiss : free;
}

// After a model reading that was turned away, the reader's own colour and edge cut-outs get a
// try (read-mug.js, the worker). Where they find a cup but the model's reading only just missed
// the fit gate (nearMiss), the model's reading is the better cup: the colour cut-out reads a white
// cup with coffee in it as an hourglass (a shared cup, 2026-10-30). Where they find none, the
// photo stays turned away, so nothing turned away today is let through.
export const preferNearMiss = (byModel, own) => (own.status === "mug" && byModel.nearMiss ? byModel.nearMiss : own);

// readWithCutout with the fits run by fitAll (jobs -> a promise of their results, in order),
// e.g. in parallel workers. The same reading as readWithCutout.
export async function readWithCutoutAsync(image, mask, fitAll, { hint = null, camera = null, handle = null, opening = null } = {}) {
  const started = performance.now();
  try {
    if (notCup(hint)) return { ...reject(NOT_CUP), notCup: true, readMs: performance.now() - started };
    if (aboveBy(hint, camera, mask, image)) return { ...reject("fotot verkar vara taget uppifrån: ta det från sidan, så att koppens profil syns"), fromAbove: true, readMs: performance.now() - started };
    // The readings per axis run side by side: their fit jobs go to fitAll together.
    const read = async (h, cam = null, open = opening, smoothing = undefined) => {
      const readings = axesFor(handle).map((axisFrom) => interpretSteps({ fg: Uint8Array.from(mask), holes: [], data: image.data, W: image.width, Hh: image.height, trace: null, onFit: () => {}, hint: h, camera: cam, axisFrom, handleMask: handle, openingMask: open, smoothing }));
      let steps = readings.map((r) => r.next());
      while (steps.some((s) => !s.done)) {
        const jobs = steps.map((s) => (s.done ? [] : s.value)), fits = await fitAll(jobs.flat());
        let k = 0;
        steps = steps.map((s, i) => (s.done ? s : readings[i].next(fits.slice(k, (k += jobs[i].length)))));
      }
      const rs = steps.map((s) => s.value);
      for (const r of rs) r.method = cam ? "camera" : h ? "hinted" : "given";
      return choose(byAxis(rs), { sideView: !!(hint || cam) }); // a hint here is a side view: one from above was turned away
    };
    let result, near = null;
    for (const open of opening ? [opening, null] : [null]) { // as readWithCutout: once more without the opening
      result = camera ? await read(hint, camera, open) : { status: "reject" };
      if (result.status !== "mug") result = await read(hint, null, open);
      if (hint && result.status !== "mug") result = mugOr(await read(heldTo(hint), null, open), result);
      if (hint && result.status !== "mug") result = trustHint(result, await read(null, null, open), hint);
      if (result.status === "mug") break;
      near ??= result.nearMiss;
    }
    if (result.status !== "mug") result.nearMiss ??= near;
    if (result.status !== "mug" && result.nearMiss) result = looser(result, await read(hint, camera, opening, LOOSE_SMOOTHING));
    result.readMs = performance.now() - started;
    return result;
  } catch (err) {
    console.error(err);
    return { status: "error", message: "kunde inte läsa fotot", detail: err.message, readMs: performance.now() - started };
  }
}

// The readings per axis (AXES), for choose: one that spills clearly more onto background than
// the least spilling one is round a wrong axis, even if the outline's error says otherwise
// (that error looks at the side without the handle, which a wrong axis widens). Any way round:
// the hole's rows can also mislead, where the handle's arms hug the body (pale-blue-table).
function byAxis(readings) {
  const mugs = readings.filter((r) => r.status === "mug");
  if (mugs.length < 2) return readings;
  const least = Math.min(...mugs.map((r) => r.spill));
  return readings.filter((r) => r.status !== "mug" || !(r.spill > 0.02 && least < 0.5 * r.spill));
}

// Pick the best of the readings, then the gates: too wide to be a side view, or no mug
// shape that explains the outline well enough.
function choose(results, { sideView = false } = {}) {
  const mugs = results.filter((r) => r.status === "mug").sort((a, b) => a.fitRms - b.fitRms);
  if (!mugs.length) return results.find((r) => r.mask) ?? results[0];
  // The body fit doesn't look at the handle, so among readings that fit about as well,
  // one that found a handle wins: the other cut most likely lost it.
  const close = mugs.filter((r) => r.fitRms <= mugs[0].fitRms * 1.3);
  const best = close.find((r) => r.mug.handle) ?? mugs[0];
  best.candidates = results.map((r) => ({ method: r.method, status: r.status, fitRms: r.fitRms, spill: r.spill, axis: r.camera?.axis, handleSide: r.camera?.handleSide, lead: r.handleLead, message: r.message }));
  const p = best.mug.body.profile;
  if (p[0] > MAX_TAPER * p[PROFILE_POINTS_LAST]) {
    return { ...reject("det här ser inte ut som en kopp: botten blir mycket bredare än kanten"), mask: best.mask };
  }
  if (Math.max(...p) > (sideView ? MAX_WIDTH_SIDE_VIEW : MAX_WIDTH)) {
    return { ...reject("det här ser för brett och platt ut för en kopp sedd från sidan: är fotot taget uppifrån?"), mask: best.mask };
  }
  if (best.fitRms > MAX_FIT_RMS) {
    return { ...reject(`det här ser inte ut som en kopp sedd från sidan (närmaste koppform missar konturen med ${(100 * best.fitRms).toLocaleString("sv-SE", { maximumFractionDigits: 1 })} % av höjden)`), mask: best.mask, nearMiss: best.fitRms <= NEAR_MISS_FIT_RMS ? best : null };
  }
  return best;
}

// The reading, in two halves around the body fit: interpretSteps yields the fit jobs (the free
// shape and the straight walls, independent of each other) and goes on with their results.
// interpret runs the jobs here, one after another; readWithCutoutAsync can run them in
// parallel elsewhere (the worker's fit pool). Same jobs, same answers.
export const fitJobs = (observed, hint, smoothing) => [{ observed, hint, shape: smoothing ? { smoothing } : {} }, ...STRAIGHT_CLOSENESS.map((closeness) => ({ observed, hint, shape: { straight: true, closeness } }))];
const runFits = (jobs, trace, onFit) => jobs.map((j, k) => fitBody(j.observed, trace, k ? () => {} : onFit, j.hint, j.shape));

function interpret(args) {
  const steps = interpretSteps(args);
  let step = steps.next();
  while (!step.done) step = steps.next(runFits(step.value, args.trace, args.onFit));
  return step.value;
}

function* interpretSteps({ fg, holes, data, W, Hh, trace, onFit, hint = null, camera = null, axisFrom = "ends", handleMask = null, openingMask = null, smoothing = undefined }) {
  const mug = mainComponent(close3(fg, W, Hh), W, Hh);
  if (!mug) return reject("ingen kopp hittades: inget sticker ut från bakgrunden");
  fillSmallHoles(mug.mask, W, Hh, mug.area * 0.003);
  if (mug.area < W * Hh * 0.02) return reject("ingen kopp hittades: det största föremålet är för litet");
  if (mug.bordersTouched >= 3) return reject("kunde inte skilja koppen från bakgrunden: prova en enklare bakgrund");

  const m = mug.mask;
  const rows = [];
  for (let y = 0; y < Hh; y++) {
    let left = -1, right = -1;
    for (let x = 0; x < W; x++) if (m[y * W + x]) { if (left < 0) left = x; right = x; }
    rows.push(left < 0 ? null : [left, right]);
  }
  const top = rows.findIndex(Boolean), bottom = Hh - 1 - [...rows].reverse().findIndex(Boolean);
  const tall = bottom - top;
  if (tall < 40) return reject("koppen är för liten i fotot");

  // Axis: the middle of the silhouette just under the rim and just above the base, where handles don't reach.
  const mids = [];
  for (const [a, b] of [[0.04, 0.12], [0.86, 0.95]]) {
    for (let y = Math.round(top + a * tall); y <= top + b * tall; y++) if (rows[y]) mids.push((rows[y][0] + rows[y][1]) / 2);
  }
  // A handle that reaches the rim and the base rows too (a square one) pulls those middles
  // toward it. Where a row crosses the hole through the handle, the body is the run on the
  // far side of the hole: with axisFrom "hole", those rows place the axis instead, and the
  // reading is skipped when they show no hole or agree with the ends anyway.
  const ends = median(mids), other = axisFrom === "hole" ? holeAxis(m, W, rows, top, tall) : axisFrom === "body" ? bodyAxis(m, handleMask, W, rows, top, tall) : null;
  if (axisFrom !== "ends" && (other === null || Math.abs(other - ends) < 0.005 * tall)) return { status: "same" };
  const axis = axisFrom === "ends" ? ends : other;

  // Handle side: the side that clearly sticks out further than the other over a good
  // stretch of rows (a thin wire handle covers too few rows to move a median).
  const diffs = [];
  for (let y = Math.round(top + 0.15 * tall); y <= top + 0.85 * tall; y++) {
    if (rows[y]) diffs.push((rows[y][1] - axis) - (axis - rows[y][0]));
  }
  diffs.sort((a, b) => a - b);
  const outRight = diffs[Math.floor(0.85 * (diffs.length - 1))], outLeft = -diffs[Math.floor(0.15 * (diffs.length - 1))];
  const lead = outRight > outLeft ? outRight : -outLeft;
  const handleSide = Math.abs(lead) < 0.06 * tall ? 0 : Math.sign(lead); // +1 right, -1 left, 0 none seen
  const plainSide = handleSide === 1 ? -1 : 1;
  const edges = Float32Array.from(rows, (r) => (r ? (plainSide === 1 ? r[1] - axis : axis - r[0]) : 0));
  const edge = (y) => edges[Math.round(y)] ?? 0;
  // Background enclosed by the mug (the edge cut fills it in): beside the body, it is the
  // hole through the handle, so it goes back to being background.
  for (const hole of holes) {
    if (handleSide && handleSide * (hole.cx - axis) > edge(hole.cy)) for (const i of hole.pixels) m[i] = 0;
  }

  // The camera's tilt, from the base. Seen from above, the base is the lower half of an
  // ellipse, bottom(x) = baseY + b·√(1 − x²/R²), and the bottom outline is always solid,
  // so a least-squares line through many columns gives baseY and b precisely. (The rim is
  // less reliable: a light inside is often cut away with a light background.)
  const columnTop = (x) => { for (let y = top; y <= bottom; y++) if (m[y * W + Math.round(x)]) return y; return top; };
  const columnBottom = (x) => { for (let y = bottom; y >= top; y--) if (m[y * W + Math.round(x)]) return y; return bottom; };
  const rimR = median(range(top + 0.03 * tall, top + 0.08 * tall).map(edge));
  const baseR = median(range(bottom - 0.08 * tall, bottom - 0.03 * tall).map(edge));
  // Then fit the body to the whole outline (body-fit.js): the profile and the tilt together.
  // Pixel edges sit half a pixel outside the pixel centres.
  // Rows a little below the outline are compared too (as empty), so a guess that draws
  // where there is nothing is penalised. Not above it: with a light inside cut away, the
  // back of the rim can be missing from the outline even though the mug is there.
  const margin = Math.round(0.1 * tall);
  const observed = { rows: range(top, bottom + margin), columns: [], bottom: [] };
  observed.edge = observed.rows.map((y) => (y >= 0 && y < Hh && rows[y] ? edge(y) + 0.5 : 0));
  observed.hidden = hiddenRows(observed, top, tall);
  // The widest the body gets, from the rows left after hidden ones: something in front that
  // juts out sideways must not stretch the bottom's columns past the mug.
  const widest = Math.max(...observed.edge) - 0.5;
  for (let x = 0; x <= 0.95 * widest; x += 1) {
    observed.columns.push(x); observed.bottom.push(columnBottom(axis + plainSide * x) + 0.5);
  }
  observed.hiddenColumns = hiddenColumns(observed, tall);
  // Where the mug runs out of the photo, its outline there is the photo's edge, not the mug's:
  // those rows (the side without the handle) and bottom columns are left out of the fit too.
  observed.rows.forEach((y, i) => { if (rows[y] && (plainSide === 1 ? rows[y][1] >= W - 2 : rows[y][0] <= 1)) observed.hidden[i] = 1; });
  observed.bottom.forEach((b, i) => { if (b >= Hh - 1.5) observed.hiddenColumns[i] = 1; });
  // A first guess at the rim's radius from rows just under it; the fit corrects it.
  const rimGuess = Math.max(...range(top + 0.06 * tall, top + 0.16 * tall).map(edge));
  Object.assign(observed, {
    tops: Float32Array.from({ length: W }, (_, x) => columnTop(x) - 0.5), axis, plainSide,
    top: Math.min(...range(0, 20).map((i) => columnTop(axis + plainSide * (i / 20) * rimGuess))) - 0.5,
    lowest: observed.bottom[0], baseR: baseR + 0.5, rimR: rimGuess + 0.5,
  });
  // With the camera's own data the closeness is known (the focal length) and, from an iPhone,
  // the tilt to a few degrees: one straight wall instead of four guessed distances, searched
  // near the camera's tilt where there is one (else near the learned guess, or everywhere).
  let focal = 0;
  if (camera) {
    focal = camera.focal * Math.hypot(W, Hh);
    if (camera.pitch !== null) hint = { tilt: cameraTilt(camera, (observed.top + observed.lowest) / 2, W, Hh), window: CAMERA_WINDOW };
  }

  // The rim's front edge inside the outline (rim-edge.js): it pins the tilt at the rim.
  // A logo or a coffee line makes edges too, so it is only looked for within the learned
  // tilt's window (a search over every tilt found the signature on white-signature).
  const span = ((hint?.window ?? 8) * Math.PI) / 180;
  // From a cut-out model that marks the opening (what is seen through the rim), the front edge is
  // the opening's lower edge on the axis, seen rather than searched for; in a view from the side
  // there is no opening, and the colour edge is looked for as before.
  const front = (openingMask && openingFront(openingMask, W, Hh, axis, rimGuess, observed.top + 0.5, observed.lowest))
    ?? (hint ? rimFront(toLab(data, W * Hh), m, W, Hh, { axis, top: observed.top + 0.5, rimR: rimGuess, tilts: [hint.tilt - span, hint.tilt + span] }) : null);
  if (front) observed.front = { ...front, rimR: rimGuess };
  if (trace) trace.observed = observed;
  const fit = straightWalls(yield (camera ? [{ observed, hint, shape: { focal, smoothing } }, { observed, hint, shape: { straight: true, focal } }] : fitJobs(observed, hint, smoothing)));
  const sinTilt = Math.sin(fit.tilt), cosTilt = Math.cos(fit.tilt);
  const { baseY, heightPx } = fit;
  const rimY = baseY - riseAt(fit.tilt, fit.near, heightPx, 1);
  const rimB = rimR * sinTilt;
  const rowAt = (h) => baseY - h * (baseY - rimY);
  const profile = fit.profile.map(round);

  // The fitted body's own outline per row: what sticks out beyond it on the handle side is
  // the handle (the raw edge is too narrow near the rim and base, where ellipses taper).
  const fitted = drawOutline(fit, range(0, Hh - 1), []).width;
  const bodyWidth = (y) => fitted[Math.min(Math.max(Math.round(y), 0), Hh - 1)];
  // How much of the fitted body lies on background: a body drawn round a wrong axis swallows
  // the hole through the handle, which the outline's error (one side only) cannot see.
  let drawn = 0, off = 0;
  for (let y = 0; y < Hh; y++) {
    for (let x = Math.max(0, Math.ceil(axis - fitted[y])); fitted[y] > 0 && x <= Math.min(W - 1, Math.floor(axis + fitted[y])); x++) { drawn++; if (!m[y * W + x]) off++; }
  }
  const handle = handleSide ? readHandle({ m, data, W, Hh, rows, axis, handleSide, bodyWidth, rimY, baseY, heightPx, sinTilt, handleMask }) : null;
  const colours = readColours({ data, m, W, axis, plainSide, edge, rimY, rimB, rimR, top, tall, handlePixels: handle?.pixels, handleColour: handle?.colour });

  const description = {
    schema: "mug/1",
    body: { profile, wall: 0.04, floor: 0.07, lip: "rounded", foot: { recess: 0, ring: 1 } },
    handle: handle?.description ?? null,
    surface: { ...colours, print: null },
  };
  const errors = validate(description);
  if (errors.length) return { ...reject("kunde inte tolka det här som en kopp"), detail: errors[0], mask: m };
  return {
    status: "mug",
    fitRms: Math.sqrt(fit.error) / heightPx,
    spill: off / Math.max(drawn, 1),
    message: handleSide ? `handtaget till ${handleSide > 0 ? "höger" : "vänster"}` : "inget handtag syns från den här sidan",
    mug: description,
    camera: { axis, rimY, baseY, heightPx, sinTilt, cosTilt, persp: fit.persp, near: fit.near || 0, handleSide, width: W, height: Hh, front: observed.front ? { ...observed.front, top: observed.top + 0.5 } : null },
    handleLead: lead / tall,
    mask: m,
  };
}

// The camera's tilt where it sees a row: how far the phone was tipped down, plus how far below
// the picture's centre the row is, as an angle through the lens (a whole picture, so the
// centre is the lens's).
const CAMERA_WINDOW = 5; // degrees either side: the phone's sensor and the mug's middle are that good
const cameraTilt = (camera, row, W, Hh) => camera.pitch + Math.atan((row - Hh / 2) / (camera.focal * Math.hypot(W, Hh)));

// A photo from above is turned away: by the camera's own data where there is some, as it is
// better than the learned guess, else by the learned reading's tilt.
function aboveBy(hint, camera, mask, { width: W, height: Hh }) {
  if (camera?.pitch != null) {
    let first = -1, last = -1;
    for (let y = 0; y < Hh; y++) for (let x = 0; x < W; x++) if (mask[y * W + x]) { if (first < 0) first = y; last = y; break; }
    return first >= 0 && cameraTilt(camera, (first + last) / 2, W, Hh) > FROM_ABOVE;
  }
  return !!hint && (hint.above != null ? hint.above >= ABOVE_SURE : hint.tilt > FROM_ABOVE);
}

// The reading model's call that the photo shows something else than a cup.
const notCup = (hint) => hint?.cup != null && hint.cup < CUP_SURE;
const NOT_CUP = "det här ser inte ut som en kopp: fotografera en kopp från sidan";

// Most mugs have straight walls, but a fit that may shape the wall freely bends it inward
// at the base (a V where the mug is a straight cone or cylinder): from a close camera the
// base ellipse looks rounder than the rim's, and narrowing the base is the free fit's way
// to draw that. So a straight wall is fitted too, from a few camera distances (perspective:
// the tilt steepening toward the base, the rim nearer the lens looking bigger), and wins when
// it explains the outline nearly as well.
// Bellied, tulip and barrel mugs fit clearly worse straight and keep their free shape.
// fits: the free fit, then a straight wall per camera distance (fitJobs).
function straightWalls([free, ...straight]) {
  const best = straight.reduce((a, b) => (b.error < a.error ? b : a));
  // ...and while it still passes the gate (a straight wall must never turn a mug away).
  return best.error <= free.error * STRAIGHT_COST ** 2 && Math.sqrt(best.error) / best.heightPx < MAX_FIT_RMS * 0.9 ? best : free;
}

function reject(message) {
  return { status: "reject", message };
}

// --- the handle -------------------------------------------------------------------------

function readHandle({ m, data, W, Hh, rows, axis, handleSide, bodyWidth, rimY, baseY, heightPx, sinTilt = 0, handleMask = null }) {
  // Handle pixels: mug pixels on the handle side beyond the fitted body at that row.
  const bodyR = bodyWidth;
  const pixels = new Uint8Array(W * Hh);
  let count = 0;
  for (let y = 0; y < Hh; y++) {
    if (!rows[y]) continue;
    const limit = axis + handleSide * (bodyR(y) + 2);
    for (let x = 0; x < W; x++) {
      if (m[y * W + x] && (handleSide > 0 ? x > limit : x < limit)) { pixels[y * W + x] = 1; count++; }
    }
  }
  if (count < 30) return null;

  // A first guess from the pixels: where they meet the body, how far they reach.
  const hOf = (y) => (baseY - y) / (baseY - rimY);
  let joinTop = Infinity, joinBottom = -Infinity, top = Infinity, bottom = -Infinity, reachPx = 0;
  for (let i = 0; i < W * Hh; i++) if (pixels[i]) {
    const x = i % W, y = (i - x) / W, out = handleSide * (x - axis) - bodyR(y);
    top = Math.min(top, y); bottom = Math.max(bottom, y); reachPx = Math.max(reachPx, out);
    if (out < 5) { joinTop = Math.min(joinTop, y); joinBottom = Math.max(joinBottom, y); }
  }
  const start = {
    top: clamp(hOf(Number.isFinite(joinTop) ? joinTop : top), 0.15, 0.97), bottom: clamp(hOf(Number.isFinite(joinBottom) ? joinBottom : bottom), 0.03, 0.85),
    reach: reachPx / heightPx * 0.85, square: 0.3, lean: 0, thick: 0.06,
  };
  const { params, mismatch } = fitHandle({
    pixels, W, H: Hh, scale: heightPx, start,
    toImage: ([out, h]) => { const y = baseY - h * (baseY - rimY); return [axis + handleSide * (bodyR(y) + out * heightPx), y]; },
    inBody: (x, y) => handleSide * (x - axis) <= bodyR(y) + 2,
  });
  if (mismatch > 0.85) return null; // nothing handle-like on that side

  const colour = handleColour({ data, W, Hh, pixels, curve: handleCurve(params, 40).slice(4, -4), toImage: ([out, h]) => { const y = baseY - h * (baseY - rimY); return [axis + handleSide * (bodyR(y) + out * heightPx), y]; }, r: (params.thick * heightPx) / 2 });
  // Eight points, the most a mug/1 path holds: with fewer the 3D tube lost the handle's corners and lean.
  const path = handleCurve(params, 7).map(([out, h], i, all) => [i === 0 || i === all.length - 1 ? 0 : round(out), round(clamp(h, 0.03, 0.97))]);
  const along = thicknessAlong({ pixels: handleOnly(pixels, handleMask, W, Hh), W, Hh, params, heightPx, sinTilt, toImage: ([out, h]) => { const y = baseY - h * (baseY - rimY); return [axis + handleSide * (bodyR(y) + out * heightPx), y]; } });
  return {
    pixels,
    fit: { ...params, mismatch },
    colour,
    description: {
      kind: params.square > 0.6 ? "d" : params.reach < 0.22 ? "ear" : "c",
      path,
      thickness: round(along ? median(along) : params.thick),
      width: round(clamp((along ? median(along) : params.thick) * 1.35, 0.04, 0.35)),
      ...(along ? { thicknessAlong: along.map(round) } : {}),
    },
  };
}

// How thick the handle is along its length, from its own pixels: at each of the path's eight
// points, the run of handle pixels across the fitted centre line, at right angles to it (the
// ends measured a little way out from the body, where the pixels start). A handle is usually
// thicker where it meets the body and thinner out on the loop; one thickness drew a uniform
// tube. Where the line runs level (the loop's top and bottom), a camera looking down sees the
// handle's top too, so that run is thickness and some of the width: it is taken back by the
// tilt (width as 1.35 thicknesses, as the description has it). Null when too few runs are clean.
const ALONG_ENDS = 0.07; // how far in from each end (a share of the curve) the end runs are taken
// How much thicker or thinner than its own median the handle may read anywhere along it: a handle
// swells a little at the joints, not to twice its loop (the black LADC mug read 0.18 at the bottom
// and 0.07-0.10 above, its grey shadow in the cut-out counted as handle).
const ALONG_SPREAD = [0.7, 1.35];

// The handle's pixels for measuring its thickness: where the cut-out model marks the handle itself
// (its handle output, grown by two pixels), the cut-out's other pixels beyond the body (a shadow,
// the table seen through the loop) are left out. As they were when there is no such output, or it
// covers too little of them.
function handleOnly(pixels, handleMask, W, Hh) {
  if (!handleMask) return pixels;
  const out = new Uint8Array(W * Hh);
  let kept = 0, all = 0;
  for (let y = 0; y < Hh; y++) for (let x = 0; x < W; x++) {
    const i = y * W + x;
    if (!pixels[i]) continue;
    all++;
    near: for (let dy = -2; dy <= 2; dy++) for (let dx = -2; dx <= 2; dx++) {
      const yy = y + dy, xx = x + dx;
      if (yy >= 0 && xx >= 0 && yy < Hh && xx < W && handleMask[yy * W + xx]) { out[i] = 1; kept++; break near; }
    }
  }
  return kept >= 0.5 * all ? out : pixels;
}
function thicknessAlong({ pixels, W, Hh, params, heightPx, sinTilt, toImage }) {
  const fine = handleCurve(params, 70).map(toImage), n = fine.length - 1, cosTilt = Math.sqrt(1 - sinTilt * sinTilt);
  const r = params.thick * heightPx, at = (x, y) => { const xi = Math.round(x), yi = Math.round(y); return xi >= 0 && yi >= 0 && xi < W && yi < Hh && pixels[yi * W + xi]; };
  const runs = Array.from({ length: 8 }, (_, k) => {
    const t = Math.min(Math.max(k / 7, ALONG_ENDS), 1 - ALONG_ENDS), i = Math.round(t * n);
    const [x, y] = fine[i], [x0, y0] = fine[Math.max(i - 2, 0)], [x1, y1] = fine[Math.min(i + 2, n)];
    const len = Math.hypot(x1 - x0, y1 - y0) || 1, nx = -(y1 - y0) / len, ny = (x1 - x0) / len;
    // The centre may sit a little off the pixels: start from the nearest handle pixel across.
    let c = null;
    for (let d = 0; d <= r && c === null; d += 0.5) for (const sgn of [1, -1]) if (c === null && at(x + sgn * d * nx, y + sgn * d * ny)) c = sgn * d;
    if (c === null) return null;
    let lo = c, hi = c;
    while (hi - c < 2.5 * r && at(x + (hi + 0.5) * nx, y + (hi + 0.5) * ny)) hi += 0.5;
    while (c - lo < 2.5 * r && at(x + (lo - 0.5) * nx, y + (lo - 0.5) * ny)) lo -= 0.5;
    const seen = (hi - lo + 1) / heightPx;
    const level = ny * ny; // 1 where the scan runs straight up and down (the line is level)
    return seen / (1 + level * (cosTilt + 1.35 * Math.abs(sinTilt) - 1));
  });
  if (runs.filter((v) => v !== null).length < 6) return null;
  const known = runs.map((v, k) => v ?? runs.find((w, j) => w !== null && Math.abs(j - k) === 1) ?? params.thick);
  // A median of three against a stray run, kept within half to twice the fit's thickness, then
  // within ALONG_SPREAD of the runs' own median.
  const smooth = known.map((v, k) => clamp(median(known.slice(Math.max(k - 1, 0), k + 2)), params.thick * 0.5, params.thick * 2));
  const mid = median(smooth);
  return smooth.map((v) => clamp(clamp(v, mid * ALONG_SPREAD[0], mid * ALONG_SPREAD[1]), 0.02, 0.3));
}

// The handle's colour: from the cut-out's pixels inside the fitted handle (not the table or
// background a ragged cut-out adds around it), and from their lit part. A glazed handle's
// underside is in shade and mirrors the table, and its top has highlights: the band from
// the middle to the 85th percentile of brightness is the glaze itself.
function handleColour({ data, W, Hh, pixels, curve, toImage, r }) {
  const seen = new Set();
  const reach = Math.max(r * 0.8, 1);
  for (const point of curve) {
    const [cx, cy] = toImage(point);
    for (let y = Math.floor(cy - reach); y <= cy + reach; y++) for (let x = Math.floor(cx - reach); x <= cx + reach; x++) {
      if (x >= 0 && y >= 0 && x < W && y < Hh && pixels[y * W + x] && (x - cx) ** 2 + (y - cy) ** 2 <= reach * reach) seen.add(y * W + x);
    }
  }
  if (seen.size < 12) return null;
  const lit = [...seen].map((i) => [data[i * 4], data[i * 4 + 1], data[i * 4 + 2]])
    .sort((a, b) => a[0] * 0.3 + a[1] * 0.59 + a[2] * 0.11 - (b[0] * 0.3 + b[1] * 0.59 + b[2] * 0.11));
  const band = lit.slice(Math.floor(lit.length * 0.5), Math.ceil(lit.length * 0.85));
  return hex(...[0, 1, 2].map((k) => median(band.map((c) => c[k]))));
}

// --- colours ----------------------------------------------------------------------------

function readColours({ data, m, W, axis, plainSide, edge, rimY, rimB, rimR, top, tall, handlePixels, handleColour }) {
  const pick = (test, mode = null) => {
    const rs = [], gs = [], bs = [];
    for (let y = Math.round(top); y < top + tall; y++) {
      for (let x = 0; x < W; x++) {
        const i = y * W + x;
        if (m[i] && test(x, y, i)) { rs.push(data[i * 4]); gs.push(data[i * 4 + 1]); bs.push(data[i * 4 + 2]); }
      }
    }
    if (rs.length <= 20) return null;
    return mode ? glazeOf(rs, gs, bs, mode === "inside") : hex(median(rs), median(gs), median(bs));
  };
  const outside = pick((x, y) => y > top + 0.2 * tall && y < top + 0.85 * tall && plainSide * (x - axis) > 0 && plainSide * (x - axis) < 0.8 * edge(y), "outside") ?? "#dddddd";
  // The inside: the inner wall just under the back of the lip (60-95 % of the way up from the
  // opening's centre), not the middle of the opening, where coffee or tea is; a dark lip there
  // is left out when there is enough lighter wall (glazeOf).
  // Most mugs are white or nearly so inside: that is the inside when the opening is not seen
  // (a level photo), or when all the band shows is near-black (coffee to the brim, a dark lip).
  const seenInside = rimB > 3 ? pick((x, y) => y < rimY - rimB * 0.6 && y > rimY - rimB * 0.95 && Math.abs(x - axis) < rimR * 0.5, "inside") : null;
  const inside = seenInside && lightness(seenInside) >= 30 ? seenInside : INSIDE_DEFAULT;
  const seen = handleColour ?? (handlePixels ? pick((x, y, i) => handlePixels[i]) ?? outside : outside);
  // A handle is nearly always glazed like the inside or the outside. A thin handle's few
  // pixels are easily shaded or mirror the table, so a colour near one of those glazes is
  // taken to be it; one far from both is the handle's own.
  const near = [inside, outside].map((c) => [c, colourDistance(c, seen)]).sort((a, b) => a[1] - b[1]);
  const handle = near[0][1] < GLAZE_NEAR && near[0][1] < 0.75 * near[1][1] ? near[0][0] : seen;
  // The lip is nearly always glazed like the inside, which carries over the rim.
  return { outside, inside, rim: inside, handle };
}

// A glaze's colour from the pixels sampled on it: its hue and strength from the median of all
// of them (a print's other colours do not take over), its lightness from the lit part of the
// pixels of that hue (their 70th percentile: a median of all is the glaze in shade too, which
// turns a white mug grey, and a white print must not pale a green glaze). For the inside,
// near-black (coffee, tea, a dark lip) is left out when at least a third is lighter.
function glazeOf(rs, gs, bs, inside) {
  let ks = rs.map((_, k) => k);
  const lab = rs.map((r, k) => toLab(Uint8ClampedArray.of(r, gs[k], bs[k], 255), 1));
  if (inside) {
    const light = ks.filter((k) => lab[k][0] >= 30);
    if (light.length >= ks.length / 3) ks = light;
  }
  const [Lm, am, bm] = toLab(Uint8ClampedArray.of(median(ks.map((k) => rs[k])), median(ks.map((k) => gs[k])), median(ks.map((k) => bs[k])), 255), 1);
  const alike = ks.filter((k) => Math.hypot(lab[k][1] - am, lab[k][2] - bm) < 12).map((k) => lab[k][0]).sort((x, y) => x - y);
  return fromLab(alike.length >= 20 ? Math.max(Lm, alike[Math.floor(0.7 * alike.length)]) : Lm, am, bm);
}

const INSIDE_DEFAULT = "#f1ede6"; // a warm off-white, the inside of most mugs
const lightness = (hexColour) => toLab(Uint8ClampedArray.of(...[1, 3, 5].map((i) => parseInt(hexColour.slice(i, i + 2), 16)), 255), 1)[0];

// CIELAB (D65) -> "#rrggbb".
function fromLab(L, A, B) {
  const fy = (L + 16) / 116, fx = fy + A / 500, fz = fy - B / 200;
  const inv = (t) => (t ** 3 > 0.008856 ? t ** 3 : (t - 16 / 116) / 7.787);
  const X = 0.9505 * inv(fx), Y = inv(fy), Z = 1.089 * inv(fz);
  const gamma = (c) => 255 * (c <= 0.0031308 ? 12.92 * c : 1.055 * c ** (1 / 2.4) - 0.055);
  return hex(...[3.2406 * X - 1.5372 * Y - 0.4986 * Z, -0.9689 * X + 1.8758 * Y + 0.0415 * Z, 0.0557 * X - 0.204 * Y + 1.057 * Z].map((c) => Math.min(255, Math.max(0, gamma(Math.max(c, 0))))));
}

// --- image helpers ----------------------------------------------------------------------

export function fitToWorkSize(width, height) {
  const s = Math.min(1, WORK_SIZE / Math.max(width, height));
  return [Math.round(width * s), Math.round(height * s)];
}

function toLab(data, n) {
  const lab = new Float32Array(n * 3);
  const lin = (c) => { c /= 255; return c <= 0.04045 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4; };
  const f = (t) => (t > 0.008856 ? Math.cbrt(t) : 7.787 * t + 16 / 116);
  for (let i = 0; i < n; i++) {
    const r = lin(data[i * 4]), g = lin(data[i * 4 + 1]), b = lin(data[i * 4 + 2]);
    const x = f((0.4124 * r + 0.3576 * g + 0.1805 * b) / 0.9505);
    const y = f(0.2126 * r + 0.7152 * g + 0.0722 * b);
    const z = f((0.0193 * r + 0.1192 * g + 0.9505 * b) / 1.089);
    lab[i * 3] = 116 * y - 16; lab[i * 3 + 1] = 500 * (x - y); lab[i * 3 + 2] = 200 * (y - z);
  }
  return lab;
}

// The background's main colours: k-means over a frame of border pixels.
function borderClusters(lab, W, H, k = 4) {
  const samples = [];
  const take = (x, y) => samples.push([lab[(y * W + x) * 3], lab[(y * W + x) * 3 + 1], lab[(y * W + x) * 3 + 2]]);
  const band = Math.max(2, Math.round(Math.min(W, H) * 0.02));
  for (let y = 0; y < H; y += 2) for (let x = 0; x < W; x += 2) {
    if (x < band || y < band || x >= W - band || y >= H - band) take(x, y);
  }
  samples.sort((a, b) => a[0] - b[0]);
  let centres = Array.from({ length: k }, (_, i) => samples[Math.floor(((i + 0.5) * samples.length) / k)].slice());
  for (let iter = 0; iter < 8; iter++) {
    const sums = centres.map(() => [0, 0, 0, 0]);
    for (const s of samples) {
      let best = 0, bd = Infinity;
      centres.forEach((c, j) => { const d = (s[0] - c[0]) ** 2 + (s[1] - c[1]) ** 2 + (s[2] - c[2]) ** 2; if (d < bd) { bd = d; best = j; } });
      const t = sums[best]; t[0] += s[0]; t[1] += s[1]; t[2] += s[2]; t[3]++;
    }
    centres = sums.map((t, j) => (t[3] ? [t[0] / t[3], t[1] / t[3], t[2] / t[3]] : centres[j]));
  }
  return centres;
}

// Rows where something in front of the mug (a tape measure, a spoon, a hand) bites into or
// bulges out of its outline: a mug's wall is smooth, so a row whose edge is far from the
// median of the rows around it is not the wall. Those rows get the median instead, and are
// marked so the fit leaves them out; the shape comes from the rows above and below. The rim
// and the base, where the edge rightly turns fast, are never marked.
// The axis from the rows through the handle's hole: each is [body][hole][handle] or mirrored,
// and the body's run is centred on the axis. Null unless a tenth of the mug's rows show such a
// hole, nearly all on one side.
// The rim's front edge from the opening, in rim-edge.js's form ({ row, contrast }), or null
// where the opening does not show clearly: too few pixels, or narrower than OPENING_WIDE of the
// rim (a sliver, or mostly hidden). The row: the median, over the columns within a fifth of the
// rim's radius of the axis, of the opening's lowest pixel (the lip's inner edge in front); and
// halfWidth, half the opening's width: the rim's inside (body-fit.js holds the rim to it).
const OPENING_WIDE = 0.45, OPENING_PIXELS = 150, OPENING_CONTRAST = 10, OPENING_HIGH = 0.4;
function openingFront(given, W, Hh, axis, rimR, top, lowest) {
  // Only its largest piece that starts in the mug's upper part, where the rim is: a speck the
  // model marks elsewhere (a glint near the base on white-on-white, a bigger one under the
  // sliver of opening on extra-espresso-cup-6) would be taken for the lip's lowest pixel.
  const opening = upperPiece(given, W, Hh, top + OPENING_HIGH * (lowest - top));
  if (!opening) return null;
  let count = 0, left = W, right = -1;
  for (let i = 0; i < W * Hh; i++) if (opening[i]) { count++; const x = i % W; if (x < left) left = x; if (x > right) right = x; }
  if (count < OPENING_PIXELS || right - left + 1 < OPENING_WIDE * 2 * rimR) return null;
  const rows = [];
  for (let x = Math.round(axis - 0.2 * rimR); x <= Math.round(axis + 0.2 * rimR); x++) {
    if (x < 0 || x >= W) continue;
    for (let y = Hh - 1; y >= 0; y--) if (opening[y * W + x]) { rows.push(y + 0.5); break; }
  }
  return rows.length ? { row: median(rows), contrast: OPENING_CONTRAST, fromOpening: true, halfWidth: (right - left + 1) / 2 } : null;
}

// The largest 4-connected piece of a mask whose highest pixel lies above row `above`, or null.
function upperPiece(mask, W, H, above) {
  const label = new Int32Array(W * H).fill(-1), stack = [];
  let best = null;
  for (let start = 0; start < W * H; start++) {
    if (!mask[start] || label[start] >= 0) continue;
    let area = 0, minY = H;
    stack.push(start); label[start] = start;
    while (stack.length) {
      const i = stack.pop(), x = i % W;
      area++; minY = Math.min(minY, (i - x) / W);
      for (const j of [i - 1, i + 1, i - W, i + W]) {
        if (j >= 0 && j < W * H && mask[j] && label[j] < 0 && Math.abs((j % W) - x) <= 1) { label[j] = start; stack.push(j); }
      }
    }
    if (minY <= above && (!best || area > best.area)) best = { id: start, area };
  }
  if (!best) return null;
  return Uint8Array.from(label, (l) => (l === best.id ? 1 : 0));
}

// The body's own axis: per row the widest run of cut-out pixels that are not handle, its middle,
// over the rows between a tenth and nine tenths down; the median. Rows where the handle's
// pixels touch that run are left out (the handle hides the body's edge there).
function bodyAxis(m, handle, W, rows, top, tall) {
  const mids = [];
  for (let y = Math.round(top + 0.1 * tall); y <= top + 0.9 * tall; y++) {
    if (!rows[y]) continue;
    let best = null, start = -1;
    for (let x = rows[y][0]; x <= rows[y][1] + 1; x++) {
      const on = x <= rows[y][1] && m[y * W + x] && !handle[y * W + x];
      if (on && start < 0) start = x;
      else if (!on && start >= 0) { if (!best || x - start > best[1] - best[0]) best = [start, x - 1]; start = -1; }
    }
    if (!best || best[1] - best[0] < 0.2 * tall) continue;
    const touches = (x) => x >= 0 && x < W && handle[y * W + x];
    if (touches(best[0] - 1) || touches(best[1] + 1)) continue;
    mids.push((best[0] + best[1]) / 2);
  }
  return mids.length >= 0.2 * tall ? median(mids) : null;
}

function holeAxis(m, W, rows, top, tall) {
  const sides = { left: [], right: [] };
  for (let y = Math.round(top + 0.1 * tall); y <= top + 0.9 * tall; y++) {
    if (!rows[y]) continue;
    const runs = [];
    let start = -1;
    for (let x = rows[y][0]; x <= rows[y][1] + 1; x++) {
      const on = x <= rows[y][1] && m[y * W + x];
      if (on && start < 0) start = x;
      else if (!on && start >= 0) { runs.push([start, x - 1]); start = -1; }
    }
    if (runs.length !== 2 || runs[1][0] - runs[0][1] < 3) continue;
    // The body is most of the row; a hole inside the opening (a light inside or coffee cut
    // away) leaves two thin walls instead.
    const [a, b] = runs.map(([x0, x1]) => x1 - x0), whole = rows[y][1] - rows[y][0];
    if (Math.max(a, b) < 0.55 * whole) continue;
    if (a > 1.5 * b) sides.left.push((runs[0][0] + runs[0][1]) / 2); // the body on the left, the handle right
    else if (b > 1.5 * a) sides.right.push((runs[1][0] + runs[1][1]) / 2);
  }
  const [mids, other] = sides.left.length >= sides.right.length ? [sides.left, sides.right] : [sides.right, sides.left];
  return mids.length >= 0.1 * tall && other.length <= 0.1 * mids.length ? median(mids) : null;
}

function hiddenRows(observed, top, tall) {
  const reach = Math.max(2, Math.round(0.1 * tall)), limit = 0.06 * tall;
  const hidden = new Uint8Array(observed.rows.length);
  const first = Math.round(0.08 * tall), last = Math.round(0.92 * tall);
  const near = (i) => observed.edge.slice(Math.max(first, i - reach), Math.min(last, i + reach) + 1);
  const medians = observed.rows.map((_, i) => (i >= first && i <= last ? median(near(i)) : 0));
  observed.rows.forEach((y, i) => {
    if (i >= first && i <= last && Math.abs(observed.edge[i] - medians[i]) > limit) hidden[i] = 1;
  });
  hidden.forEach((h, i) => { if (h) observed.edge[i] = medians[i]; });
  return hidden;
}

// The same for the bottom outline, column by column (from the axis outward). A cup's bottom
// is a smooth curve, so a column whose bottom is far from the median of the columns around
// it is a notch (the cut-out missed a patch of print there, or something stands in front)
// or a bulge (a shadow). And the base ellipse is lowest at the axis and only rises outward,
// so a column whose bottom is clearly higher than one further out is a notch too, however wide (a
// median cannot see one wider than its window). Such columns get the value they should
// have and are left out of the fit.
function hiddenColumns(observed, tall) {
  const n = observed.columns.length, reach = Math.max(2, Math.round(0.08 * n)), limit = 0.04 * tall;
  const hidden = new Uint8Array(n);
  const medians = observed.bottom.map((_, i) => median(observed.bottom.slice(Math.max(0, i - reach), Math.min(n, i + reach + 1))));
  observed.bottom.forEach((b, i) => { if (Math.abs(b - medians[i]) > limit) { hidden[i] = 1; observed.bottom[i] = medians[i]; } });
  let lowestOut = -Infinity;
  for (let i = n - 1; i >= 0; i--) {
    if (observed.bottom[i] < lowestOut - 0.015 * tall) { hidden[i] = 1; observed.bottom[i] = lowestOut; }
    lowestOut = Math.max(lowestOut, observed.bottom[i]);
  }
  return hidden;
}

// Distance to the nearest background colour; lightness counts half, so shadows stay background.
function nearest(lab, i, centres) {
  let best = Infinity;
  for (const c of centres) {
    const d = Math.hypot((lab[i * 3] - c[0]) * 0.5, lab[i * 3 + 1] - c[1], lab[i * 3 + 2] - c[2]);
    if (d < best) best = d;
  }
  return best;
}

function otsu(values) {
  const bins = 256, max = Math.min(Math.max(...sampleEvery(values, 7)), 120) || 1;
  const hist = new Float64Array(bins);
  for (const v of values) hist[Math.min(bins - 1, Math.floor((v / max) * (bins - 1)))]++;
  const total = values.length;
  let sum = 0;
  for (let i = 0; i < bins; i++) sum += i * hist[i];
  let sumB = 0, wB = 0, best = 0, threshold = 0;
  for (let i = 0; i < bins; i++) {
    wB += hist[i]; if (!wB) continue;
    const wF = total - wB; if (!wF) break;
    sumB += i * hist[i];
    const between = wB * wF * (sumB / wB - (sum - sumB) / wF) ** 2;
    if (between > best) { best = between; threshold = i; }
  }
  return (threshold / (bins - 1)) * max;
}

// Morphological closing (grow by a pixel, then shrink): joins a thin handle that the cut
// broke into pieces, without eating thin parts the way an opening would.
function close3(mask, W, H) {
  const pass = (src, keep) => {
    const out = new Uint8Array(W * H);
    for (let y = 1; y < H - 1; y++) for (let x = 1; x < W - 1; x++) {
      let n = 0;
      for (let dy = -1; dy <= 1; dy++) for (let dx = -1; dx <= 1; dx++) n += src[(y + dy) * W + x + dx];
      out[y * W + x] = keep(n) ? 1 : 0;
    }
    return out;
  };
  return pass(pass(mask, (n) => n > 0), (n) => n === 9);
}

// Flood the background in from the border through pixels that look like background and
// aren't on an edge. What the flood doesn't reach is the mug (and anything it encloses).
function floodBackground(lab, distance, threshold, W, H) {
  const grad = new Float32Array(W * H);
  for (let y = 1; y < H - 1; y++) for (let x = 1; x < W - 1; x++) {
    let g = 0;
    for (let c = 0; c < 3; c++) {
      const at = (dx, dy) => lab[((y + dy) * W + x + dx) * 3 + c];
      const gx = at(1, -1) + 2 * at(1, 0) + at(1, 1) - at(-1, -1) - 2 * at(-1, 0) - at(-1, 1);
      const gy = at(-1, 1) + 2 * at(0, 1) + at(1, 1) - at(-1, -1) - 2 * at(0, -1) - at(1, -1);
      g += (c === 0 ? 0.5 : 1) * Math.hypot(gx, gy);
    }
    grad[y * W + x] = g;
  }
  const edgeLimit = Math.max(12, percentile(grad, 0.8));
  const passable = (i) => distance[i] < threshold * 1.5 && grad[i] < edgeLimit;
  const reached = new Uint8Array(W * H), stack = [];
  for (let x = 0; x < W; x++) for (const y of [0, H - 1]) stack.push(y * W + x);
  for (let y = 0; y < H; y++) for (const x of [0, W - 1]) stack.push(y * W + x);
  while (stack.length) {
    const i = stack.pop();
    if (reached[i] || !passable(i)) continue;
    reached[i] = 1;
    const x = i % W;
    if (x > 0) stack.push(i - 1);
    if (x < W - 1) stack.push(i + 1);
    if (i >= W) stack.push(i - W);
    if (i < W * (H - 1)) stack.push(i + W);
  }
  const fg = new Uint8Array(W * H);
  for (let i = 0; i < W * H; i++) fg[i] = reached[i] ? 0 : 1;

  // Enclosed patches that look like background: candidates for the hole through a handle.
  const holes = [], seen = new Uint8Array(W * H);
  for (let start = 0; start < W * H; start++) {
    if (reached[start] || seen[start] || !passable(start)) continue;
    const pixels = [], s = [start];
    seen[start] = 1;
    while (s.length) {
      const i = s.pop(), x = i % W;
      pixels.push(i);
      for (const j of [x > 0 ? i - 1 : -1, x < W - 1 ? i + 1 : -1, i - W, i + W]) {
        if (j >= 0 && j < W * H && !reached[j] && !seen[j] && passable(j)) { seen[j] = 1; s.push(j); }
      }
    }
    if (pixels.length >= 30) {
      let cx = 0, cy = 0;
      for (const i of pixels) { cx += i % W; cy += Math.floor(i / W); }
      holes.push({ pixels, cx: cx / pixels.length, cy: cy / pixels.length });
    }
  }
  return { fg, holes };
}

function percentile(values, q) {
  const s = Float32Array.from(sampleEvery(values, 5)).sort();
  return s[Math.floor(q * (s.length - 1))];
}

// The connected object nearest the photo's centre, weighted by size.
// The largest connected part of a cut-out, as a share of the photo.
export function cutoutShare(mask, W, H) {
  const part = mainComponent(mask, W, H);
  return part ? part.area / (W * H) : 0;
}

function mainComponent(mask, W, H) {
  const label = new Int32Array(W * H).fill(-1);
  let best = null;
  const stack = [];
  for (let start = 0; start < W * H; start++) {
    if (!mask[start] || label[start] >= 0) continue;
    const id = start;
    let area = 0, central = 0, minX = W, maxX = 0, minY = H, maxY = 0;
    stack.push(start); label[start] = id;
    while (stack.length) {
      const i = stack.pop(), x = i % W, y = (i - x) / W;
      area++;
      if (x > W * 0.25 && x < W * 0.75 && y > H * 0.25 && y < H * 0.75) central++;
      minX = Math.min(minX, x); maxX = Math.max(maxX, x); minY = Math.min(minY, y); maxY = Math.max(maxY, y);
      for (const j of [i - 1, i + 1, i - W, i + W]) {
        if (j >= 0 && j < W * H && mask[j] && label[j] < 0 && Math.abs((j % W) - x) <= 1) { label[j] = id; stack.push(j); }
      }
    }
    const score = area + 3 * central;
    if (!best || score > best.score) {
      best = { id, area, score, bordersTouched: [minX <= 1, maxX >= W - 2, minY <= 1, maxY >= H - 2].filter(Boolean).length };
    }
  }
  if (!best) return null;
  const out = new Uint8Array(W * H);
  for (let i = 0; i < W * H; i++) if (label[i] === best.id) out[i] = 1;
  return { mask: out, area: best.area, bordersTouched: best.bordersTouched };
}

function fillSmallHoles(mask, W, H, maxArea) {
  const seen = new Uint8Array(W * H);
  for (let start = 0; start < W * H; start++) {
    if (mask[start] || seen[start]) continue;
    const region = [start], stack = [start];
    seen[start] = 1;
    let touchesBorder = false;
    while (stack.length) {
      const i = stack.pop(), x = i % W, y = (i - x) / W;
      if (x === 0 || y === 0 || x === W - 1 || y === H - 1) touchesBorder = true;
      for (const j of [i - 1, i + 1, i - W, i + W]) {
        if (j >= 0 && j < W * H && !mask[j] && !seen[j] && Math.abs((j % W) - x) <= 1) { seen[j] = 1; stack.push(j); region.push(j); }
      }
    }
    if (!touchesBorder && region.length <= maxArea) for (const i of region) mask[i] = 1;
  }
}

function range(a, b) {
  const out = [];
  for (let y = Math.round(a); y <= Math.round(b); y++) out.push(y);
  return out;
}

// Least-squares y = a + b·x; returns [a, b].
function fitLine(xs, ys) {
  const n = xs.length, mx = xs.reduce((s, v) => s + v, 0) / n, my = ys.reduce((s, v) => s + v, 0) / n;
  let sxy = 0, sxx = 0;
  for (let i = 0; i < n; i++) { sxy += (xs[i] - mx) * (ys[i] - my); sxx += (xs[i] - mx) ** 2; }
  const b = sxx ? sxy / sxx : 0;
  return [my - b * mx, b];
}

function median(values) {
  if (!values.length) return 0;
  const s = Float64Array.from(values).sort();
  return s[Math.floor(s.length / 2)];
}

function sampleEvery(values, step) {
  const out = [];
  for (let i = 0; i < values.length; i += step) out.push(values[i]);
  return out;
}

function pickEvenly(items, n) {
  if (items.length <= n) return items;
  return Array.from({ length: n }, (_, i) => items[Math.round((i * (items.length - 1)) / (n - 1))]);
}

const clamp = (v, lo, hi) => Math.min(Math.max(v, lo), hi);
const round = (v) => Math.round(v * 10000) / 10000;
// How far a handle's measured colour may be from a glaze (RGB distance, 0–441) and still be
// taken as that glaze: the Moomin handles' shaded white reads about 60 from the inside's.
const GLAZE_NEAR = 75;
const colourDistance = (a, b) => Math.hypot(...[1, 3, 5].map((i) => parseInt(a.slice(i, i + 2), 16) - parseInt(b.slice(i, i + 2), 16)));
const hex = (r, g, b) => "#" + [r, g, b].map((v) => Math.round(v).toString(16).padStart(2, "0")).join("");
