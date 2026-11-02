// Fit the body to the photo's outline by analysis-by-synthesis.
//
// Seen from a camera tilted down by φ, each height z of the body is an ellipse centred on
// row baseY − z·H·cos φ, with half-axes r(z) and r(z)·sin φ. The outline is the union of
// those ellipses, so a row's edge is not simply the radius at one height: on a tapered or
// bellied mug, wider ellipses above reach down past narrower ones. This module draws the
// outline a guess would make, compares it with the photo's, and corrects the guess.
//
// Perspective: a camera close to the mug looks down more steeply at the base than at the
// rim, and the parts nearer the lens look bigger and further apart. drawOutline models both:
// the tilt varying with height, φ(z) = φ + persp·(½ − z), and a pinhole's magnification of
// each slice (nearScale, riseAt). The free search leaves them at 0 (they made no outline
// better); the straight-wall search sets both from how close the camera is (shape.closeness).

import { PROFILE_POINTS, radiusAt } from "../description/mug.js";

const SLICES = 64;
// The rim's front edge in the search (evaluate): its weight per squared pixel, the contrast
// a found edge needs to count, and half the wall (mug/1's usual 0.04 of the height).
const FRONT_WEIGHT = 0.2, FRONT_CONTRAST = 1.5, WALL = 0.02;

// What the outline of a guess looks like: half-width per row, and the lowest and highest
// outline point per column offset (in pixels from the axis).
// `rows` are evenly spaced (consecutive, or every n-th row for the coarse search).
export const tiltAt = (tilt, persp, z) => tilt + (persp || 0) * (0.5 - z);
// A close camera (near: the mug's height / the camera's distance), looking down by tilt: a
// slice at height z is nearer the lens by (z − ½)·sin tilt mug heights, so it is magnified
// by this much, in its width and in its distance from the base row (a pinhole camera).
export const nearScale = (tilt, near, z) => (near ? 1 / (1 - near * (z - 0.5) * Math.sin(tilt)) : 1);
// Where height z lands, in rows above the base row.
export const riseAt = (tilt, near, heightPx, z) => heightPx * Math.cos(tilt) * ((z - 0.5) * nearScale(tilt, near, z) + 0.5 * nearScale(tilt, near, 0));

// owners: also say which slice draws each row's edge (owner, the slice's index; -1 for none).
export function drawOutline({ tilt, persp = 0, near = 0, baseY, heightPx, profile }, rows, columns, owners = false) {
  const cos = Math.cos(tilt);
  const width = new Float64Array(rows.length), owner = owners ? new Int16Array(rows.length).fill(-1) : null;
  const bottom = new Float64Array(columns.length).fill(-Infinity);
  const top = new Float64Array(columns.length).fill(Infinity);
  const first = rows[0], stride = rows.length > 1 ? rows[1] - rows[0] : 1;
  for (let k = 0; k <= SLICES; k++) {
    const z = k / SLICES, m = nearScale(tilt, near, z), r = radiusAt(profile, z) * heightPx * m;
    const yc = baseY - riseAt(tilt, near, heightPx, z), b = r * Math.sin(tiltAt(tilt, persp, z));
    // Each slice also covers the rows halfway to the next, so no row falls between slices.
    const gap = (heightPx * cos * m) / SLICES / 2;
    const reach = Math.max(b, 0.5 * stride, gap);
    const lo = Math.max(Math.ceil((yc - reach - first) / stride), 0), hi = Math.min(Math.floor((yc + reach - first) / stride), rows.length - 1);
    for (let i = lo; i <= hi; i++) {
      const d = rows[i] - yc;
      const w = Math.abs(d) <= Math.max(gap, 0.5 * stride) || b < 0.5 * stride ? r : r * Math.sqrt(Math.max(1 - (d / b) ** 2, 0));
      if (w > width[i]) { width[i] = w; if (owner) owner[i] = k; }
    }
    for (let i = 0; i < columns.length; i++) {
      const x = columns[i];
      if (Math.abs(x) <= r) {
        const s = b * Math.sqrt(1 - (x / r) ** 2);
        if (yc + s > bottom[i]) bottom[i] = yc + s;
        if (yc - s < top[i]) top[i] = yc - s;
      }
    }
  }
  return { width, bottom, top, owner };
}

// observed (plain data, so a fit can run in another worker): { rows, edge (half-width per row,
//           0 where empty), columns, bottom (per column), tops (the outline's top row per image
//           column) with axis and plainSide (topAt below reads it at a distance from the axis),
//             top (the outline's highest row), lowest (its lowest point on the axis), rimR, baseR (first guesses) }
//
// Searched: the tilt, and how far below the outline's top the rim's centre row sits
// (`drop`, as a share of the rim ellipse's half-height). The rim row is searched rather
// than derived, because a narrow rim over a wide belly misleads any estimate from the
// top rows. Coarse grid first, then refined around the best.
//
// With a hint (the learned reading's tilt, in radians, and its window), the tilts near it are
// tried finer and every tilt's error is weighed by how far it lies from the hint (PULL).
//
// shape.straight: the wall is held to a straight line (with a small rounding at the base).
// shape.focal: the lens's focal length in pixels, when the photo says it (camera data): the
// closeness is then measured, not tried. shape.closeness: 1 / the camera's distance in mug heights; a close camera looking down
// by φ sees the tilt steepen toward the base (persp ≈ closeness·cos φ) and the rim, nearer
// the lens, magnified (nearScale). photo-reader.js tries these beside the free shape.
const HINT_STEP = 2; // degrees between the tilts first tried inside a hint's window
const FREE_STEP = 4, FREE_TOP = 60; // the free search's grid, also tried around a hint
// How hard the hint pulls: a tilt one sd (half the window) from it must fit 1 + PULL times
// better, in squared outline error, to win; two sd, 1 + 4·PULL. Tuned on the examples and the
// hand-made references with reading-r8 (0.25: tilt off by 5.1°, 0.5: 4.9°, 1: 4.9° but
// white-from-above held at 22° by a guess 25° low).
const PULL = 0.5;
const FRONT_TRUST = 1.3; // how much worse (squared outline error) the rim's front edge may make the fit
// The base and rim rows follow the base and rim radii (times sin φ), and the height follows
// them (over cos φ): seen from above, a step's correction overshoots and the steps swing or
// collapse. Each step moves the radii only DAMPING / tan φ of the way (all of it up to ~31°);
// where it is damped, the best of the last KEEP_LAST steps is kept, and on a free wall each row's
// error corrects the slice that draws it (correctProfile). (top-down-sun, 56°: undamped, the
// outline error jumped 1.3–3.9 % between tilts 2° apart; damped, it falls steadily to 0.8 % at
// 58°.) A straight wall is fitted by a line through the points corrected around their own rows,
// as before: through the points corrected per slice it tapered the HKliving tumbler, seen from
// 49°, to 0.43 of its rim (tape: 0.65).
const DAMPING = 0.6, KEEP_LAST = 4;
const OPEN_FLOOR = 0.85; // the narrowest rim a seen opening allows, as a share of the rim it implies
export function fitBody(observed, trace = null, onProgress = () => {}, hint = null, shape = {}) {
  const straight = !!shape.straight, focal = shape.focal ?? 0;
  const evaluate = (tilt, drop, perspGiven, obs = observed, steps = 8, useFront = true) => {
    // shape.focal (the lens's focal length in pixels, from the photo's own data): closeness is
    // then no guess but the mug's height over it, worked out again as the height settles.
    let C = focal ? Math.min((obs.lowest - obs.top) / Math.max(Math.cos(tilt), 0.3) / focal, 1) : shape.closeness ?? 0;
    const cos = Math.cos(tilt);
    let near, scale, persp, sinBase, sinRim;
    const camera = () => {
      near = C; scale = (z) => nearScale(tilt, near, z); persp = perspGiven ?? C * cos;
      sinBase = Math.sin(tiltAt(tilt, persp, 0)); sinRim = Math.sin(tiltAt(tilt, persp, 1));
    };
    camera();
    // The base and rim rows depend on the base and rim radii, which the profile corrections
    // change, so all of them are updated together on every step until they settle (DAMPING).
    const damp = Math.min(1, DAMPING / Math.tan(Math.max(tilt, 1e-3)));
    let baseR = obs.baseR, rimR = obs.rimR, guess = null, kept = null;
    // Where the opening was seen (photo-reader.js openingFront), its width is the rim's inside, a
    // whole wall inside the rim: the corrections may not close the rim below OPEN_FLOOR of it.
    // Corrected from the outline alone, a rim pinched shut over a wide belly draws an egg whose
    // outline fits about as well as the cup at any tilt.
    // (Not held to it exactly: the model's opening runs a few pixels over the lip, on top-down-sun
    // 7 % wider than the rim that fits the outline.)
    const opening = useFront && obs.front?.halfWidth && obs.front.contrast >= FRONT_CONTRAST ? obs.front.halfWidth : 0;
    for (let step = 0; step < steps; step++) {
      const baseY = obs.lowest - baseR * sinBase;
      const rimY = obs.top + drop * rimR * sinRim;
      const heightPx = Math.max((baseY - rimY) / (cos * (scale(1) + scale(0)) / 2), 5);
      const start = () => initialProfile(obs, baseY, rimY, heightPx).map((r, i) => r / scale(i / (PROFILE_POINTS - 1)));
      guess = correctProfile({ tilt, persp, near, baseY, heightPx, profile: guess ? guess.profile : start() }, obs, shape.smoothing ?? SMOOTHING, damp < 1 && !straight);
      if (straight) guess.profile = straightProfile(guess.profile);
      if (opening) guess.profile[PROFILE_POINTS - 1] = Math.max(guess.profile[PROFILE_POINTS - 1], OPEN_FLOOR * (opening / (heightPx * scale(1)) + 2 * WALL));
      baseR += damp * (guess.profile[0] * heightPx * scale(0) - baseR); // as seen
      rimR += damp * (guess.profile[PROFILE_POINTS - 1] * heightPx * scale(1) - rimR);
      if (focal) { C = Math.min(heightPx / focal, 1); camera(); }
      if (step === steps - 1 || (damp < 1 && step >= steps - KEEP_LAST)) { const e = outlineError(guess, obs); if (!kept || e < kept.outline) kept = { outline: e, guess, rimR: guess.profile[PROFILE_POINTS - 1] * heightPx * scale(1) }; }
    }
    ({ guess, rimR } = kept);
    const outline = kept.outline;
    // The rim's front edge, where the photo shows it (rim-edge.js): the lip's inner edge, half a
    // wall inside the rim, crosses the axis below the rim's centre. Tilt and rim row trade
    // height for width with hardly any change to the outline; this settles the trade. It moves
    // the search only: the gates read the outline's own error.
    const f = useFront && obs.front && obs.front.contrast >= FRONT_CONTRAST ? obs.front : null;
    const front = f ? FRONT_WEIGHT * (obs.top + (1 + drop) * rimR * sinRim - WALL * guess.heightPx * sinRim - f.row) ** 2 : 0;
    const error = outline + front;
    if (trace) trace.push([(tilt * 180) / Math.PI, drop, error, persp]);
    return { guess, error, outline, tilt, drop, persp };
  };
  // For a tilt, the best rim row (golden-section search over `drop`); then the best tilt,
  // on a coarse grid and refined the same way around the winner. (Cheaper searches, on a
  // thinned outline or with fewer correction steps, picked worse tilts on the gold set.)
  const atTilt = (deg, persp, tolerance = 0.01, useFront = true) => golden((drop) => evaluate((deg * Math.PI) / 180, drop, persp, observed, 8, useFront), 0, 1.3, tolerance);
  if (hint) {
    // The learned tilt pulls rather than fences. On the outline alone, every tilt the free search
    // tries is scored, and every HINT_STEP degrees across the window, each by its error times a
    // penalty that grows with the distance from the hint in the hint's own spread (window = 2 sd):
    // a wrong guess the outline clearly disagrees with is overruled (white-tall-wood, guessed
    // 18.5° by reading-r8, fits 27.5° four times better), near ties go the guess's way.
    // (clamped: a hint above 60° would pull past the 60° the fit goes to)
    const deg = Math.min(Math.max((hint.tilt * 180) / Math.PI, 0), 60), window = hint.window ?? 8;
    const sd = window / 2, pull = hint.pull ?? PULL;
    const lo = Math.max(deg - window, 0), hi = Math.min(deg + window, 60);
    const penalty = (d) => (Number.isFinite(pull) ? 1 + pull * ((d - deg) / sd) ** 2 : 1);
    const inWindow = [], tried = new Set();
    for (let d = lo; d <= hi + 1e-9; d += HINT_STEP) { inWindow.push(d); tried.add(+d.toFixed(3)); }
    if (Number.isFinite(pull)) for (let d = 0; d <= FREE_TOP; d += FREE_STEP) if (d < lo - FREE_STEP / 2 || d > hi + FREE_STEP / 2) tried.add(d);
    // pull: Infinity holds the tilt to the window, as before the pull, with the rim row placed by the
    // front edge in both searches; otherwise the outline's own search leaves the rim row free too,
    // since an edge searched for around a wrong guess would pull it at every tilt. An opening the
    // cut-out model saw was not searched for around the guess: it places the rim at every tilt,
    // and the search within the window has nothing to add.
    const seenFront = !!observed.front?.fromOpening;
    const plain = (d) => { const t = atTilt(d, undefined, 0.01, !Number.isFinite(pull) || seenFront); return { ...t, deg: d, score: (seenFront ? t.error : t.outline) * penalty(d) }; };
    const edged = (d) => { const t = atTilt(d); return { ...t, deg: d, score: t.error * penalty(d) }; };
    const search = (tilts, at, step, from, to) => {
      let best = null;
      for (const d of tilts) { const r = at(d); if (!best || r.score < best.score) best = r; }
      const r = golden((d) => { const t = at(d); return { ...t, error: t.score }; }, Math.max(best.deg - step(best.deg), from), Math.min(best.deg + step(best.deg), to), hint.tolerance ?? 0.08);
      return r.score < best.score ? r : best;
    };
    // Refined between the neighbours tried: HINT_STEP apart inside the window, FREE_STEP outside.
    const outline = search([...tried].sort((a, b) => a - b), plain, (d) => (d >= lo && d <= hi ? HINT_STEP : FREE_STEP), 0, 60);
    onProgress(0.6);
    // The rim's front edge (found within the window: a logo or a coffee line makes edges too) only
    // settles near-ties: where following it fits the outline clearly worse than the outline's own
    // best, the edge found is not the rim's (a mug at eye level shows none, a stripe or the
    // background passed for it, or the guess was wrong and the edge searched for in the wrong
    // place), and the outline decides.
    const front = !seenFront && observed.front && observed.front.contrast >= FRONT_CONTRAST ? search(inWindow, edged, () => HINT_STEP, lo, hi) : null;
    onProgress(1);
    const winner = front && front.outline <= FRONT_TRUST * outline.outline ? front : outline;
    return { ...winner.guess, error: winner.outline };
  }
  let best = null;
  for (let deg = 0; deg <= FREE_TOP; deg += FREE_STEP) {
    onProgress((deg / FREE_TOP) * 0.7);
    const r = atTilt(deg);
    if (!best || r.error < best.error) best = { ...r, deg };
  }
  const consider = (r) => { if (r.error < best.error) best = r; };
  consider(golden((deg) => ({ ...atTilt(deg), deg }), Math.max(best.deg - FREE_STEP, 0), Math.min(best.deg + FREE_STEP, FREE_TOP), 0.08));
  onProgress(1);
  return { ...best.guess, error: best.outline };
}

// The straight wall nearest a profile: a least-squares line through the wall above the
// bottom third, and below it a rounded heel: a quarter ellipse that leaves the line without a
// kink and turns in towards the base, as high (up to HEEL_HIGH of the height) and as deep (up
// to HEEL_DEEP of the radius) as fits the profile best. A diner mug rounds over its bottom
// quarter; a Teema mug is 8 cm across at the rim and 7 at the foot, most of that in the
// rounding. (A stepped heel over the bottom two points drew a foot no such mug has.)
const HEEL_HIGH = 0.4, HEEL_DEEP = 0.35, WALL_FROM = 5;
function straightProfile(profile) {
  const n = profile.length - 1, wall = profile.slice(WALL_FROM), zs = wall.map((_, k) => (k + WALL_FROM) / n);
  const mz = zs.reduce((a, b) => a + b) / zs.length, mr = wall.reduce((a, b) => a + b) / wall.length;
  let num = 0, den = 0;
  zs.forEach((z, k) => { num += (z - mz) * (wall[k] - mr); den += (z - mz) ** 2; });
  const line = (z) => mr + (num / den) * (z - mz);
  const heel = (z, high, deep) => (z >= high ? 0 : deep * (1 - Math.sqrt(1 - ((high - z) / high) ** 2)));
  let best = { error: Infinity, high: 1 / n, deep: 0 };
  for (let h = 1; h <= Math.round(HEEL_HIGH * n); h++) for (let d = 0; d <= 20; d++) {
    const high = h / n, deep = (d / 20) * HEEL_DEEP * line(0);
    let error = 0;
    for (let i = 0; i < WALL_FROM + 2; i++) error += (line(i / n) - heel(i / n, high, deep) - profile[i]) ** 2;
    if (error < best.error) best = { error, high, deep };
  }
  return profile.map((_, i) => line(i / n) - heel(i / n, best.high, best.deep));
}

// Minimise f over [lo, hi] (f returns { error, ... }); assumes one valley in the interval.
function golden(f, lo, hi, tolerance) {
  const ratio = (Math.sqrt(5) - 1) / 2;
  let a = lo, b = hi, c = b - ratio * (b - a), d = a + ratio * (b - a);
  let fc = f(c), fd = f(d), best = fc.error < fd.error ? fc : fd;
  while (b - a > tolerance) {
    if (fc.error < fd.error) { b = d; d = c; fd = fc; c = b - ratio * (b - a); fc = f(c); }
    else { a = c; c = d; fc = fd; d = a + ratio * (b - a); fd = f(d); }
    for (const r of [fc, fd]) if (r.error < best.error) best = r;
  }
  return best;
}

function initialProfile(observed, baseY, rimY, heightPx) {
  return Array.from({ length: PROFILE_POINTS }, (_, i) => {
    const y = baseY - (i / (PROFILE_POINTS - 1)) * (baseY - rimY);
    return Math.max(lookup(observed.rows, observed.edge, y) / heightPx, 0.05);
  });
}

// Scale each profile point by how much too wide or narrow the drawn outline is around it (a
// median over several rows, so a ragged cut-out doesn't jolt it), then smooth the profile: real
// mug walls don't zigzag between 16 points. From the side, the rows around a point are its own
// slice's (`band` rows around its row). Seen from above (bySlice), a row's edge is drawn by the
// widest ellipse reaching it, often not the slice at that row's height: the rim's ellipse draws
// most of a squat cup's side. Scaling the slice at the row changed nothing there, and the points
// below the rim grew to the cap; so each row corrects the slice that draws it instead.
function correctProfile(guess, observed, lambda = SMOOTHING, bySlice = false) {
  const { width, owner } = drawOutline(guess, observed.rows, [], bySlice);
  const seen = (i) => width[i] > 0.5 && observed.edge[i] > 0.5 && !observed.hidden?.[i];
  const ratios = guess.profile.map(() => []);
  if (bySlice) {
    observed.rows.forEach((_, i) => { if (owner[i] >= 0 && seen(i)) ratios[Math.round((owner[i] / SLICES) * (PROFILE_POINTS - 1))].push(observed.edge[i] / width[i]); });
  } else {
    const cos = Math.cos(guess.tilt), stride = observed.rows.length > 1 ? observed.rows[1] - observed.rows[0] : 1;
    const band = Math.max(1, Math.round((guess.heightPx * cos) / (PROFILE_POINTS - 1) / 3));
    guess.profile.forEach((_, k) => {
      const y = guess.baseY - riseAt(guess.tilt, guess.near, guess.heightPx, k / (PROFILE_POINTS - 1));
      for (let dy = -band; dy <= band; dy++) {
        const i = Math.round((y + dy - observed.rows[0]) / stride);
        if (i >= 0 && i < observed.rows.length && seen(i)) ratios[k].push(observed.edge[i] / width[i]);
      }
    });
  }
  const scaled = guess.profile.map((p, k) => (ratios[k].length ? Math.min(Math.max(p * median(ratios[k]), 0.05), 1.2) : p));
  return { ...guess, profile: smooth(scaled, lambda) };
}

// Penalised least squares: the profile closest to `values` with small second differences,
// (I + λ·DᵀD) p = values, solved directly (16 unknowns). shape.smoothing gives a looser wall
// (photo-reader.js LOOSE_SMOOTHING, for a stemmed foot the usual λ rounds off).
const SMOOTHING = 0.6;
const smoothers = new Map();
function smooth(values, lambda) {
  if (!smoothers.has(lambda)) smoothers.set(lambda, smoothingMatrix(values.length, lambda));
  return smoothers.get(lambda).map((row) => row.reduce((s, m, j) => s + m * values[j], 0));
}

// The inverse of (I + λ·DᵀD), computed once: every smoothing is then one product.
function smoothingMatrix(n, lambda) {
  return Array.from({ length: n }, (_, j) => solve(n, lambda, Array.from({ length: n }, (_, i) => (i === j ? 1 : 0))))
    .reduce((rows, column, j) => { column.forEach((v, i) => { (rows[i] ??= [])[j] = v; }); return rows; }, []);
}

function solve(n, lambda, values) {
  const A = Array.from({ length: n }, (_, i) => Array.from({ length: n }, (_, j) => (i === j ? 1 : 0)));
  for (let k = 1; k < n - 1; k++) {
    const d = { [k - 1]: 1, [k]: -2, [k + 1]: 1 };
    for (const i of [k - 1, k, k + 1]) for (const j of [k - 1, k, k + 1]) A[i][j] += lambda * d[i] * d[j];
  }
  const b = values.slice();
  for (let c = 0; c < n; c++) {
    let pivot = c;
    for (let r = c + 1; r < n; r++) if (Math.abs(A[r][c]) > Math.abs(A[pivot][c])) pivot = r;
    [A[c], A[pivot]] = [A[pivot], A[c]]; [b[c], b[pivot]] = [b[pivot], b[c]];
    for (let r = c + 1; r < n; r++) {
      const f = A[r][c] / A[c][c];
      for (let k = c; k < n; k++) A[r][k] -= f * A[c][k];
      b[r] -= f * b[c];
    }
  }
  const p = new Array(n);
  for (let r = n - 1; r >= 0; r--) {
    let s = b[r];
    for (let k = r + 1; k < n; k++) s -= A[r][k] * p[k];
    p[r] = s / A[r][r];
  }
  return p;
}

// The outline's top at a distance x from the axis, on the side without the handle.
const topAt = (o, x) => o.tops[Math.min(Math.max(Math.round(o.axis + o.plainSide * x), 0), o.tops.length - 1)];

// Mean squared distance between the drawn and the seen outline: side edges per row, the
// bottom per column, and the top near the rim's sides (where the rim ellipse shows).
function outlineError(guess, observed) {
  const rimR = guess.profile[PROFILE_POINTS - 1] * guess.heightPx * nearScale(guess.tilt, guess.near, 1);
  const sides = [0.86, 0.9, 0.94, 0.98].map((f) => f * rimR);
  const { width, bottom, top } = drawOutline(guess, observed.rows, [...observed.columns, ...sides]);
  let e = 0, n = 0;
  observed.rows.forEach((_, i) => { if (!observed.hidden?.[i]) { e += (width[i] - observed.edge[i]) ** 2; n++; } });
  observed.columns.forEach((_, i) => {
    if (observed.hiddenColumns?.[i]) return;
    if (Number.isFinite(bottom[i])) { e += (bottom[i] - observed.bottom[i]) ** 2; n++; } else { e += 100; n++; }
  });
  sides.forEach((x, j) => {
    const i = observed.columns.length + j;
    if (Number.isFinite(top[i])) { e += 4 * (top[i] - topAt(observed, x)) ** 2; n += 4; }
  });
  return e / Math.max(n, 1);
}

// The middle value (the upper of the two for an even count). An insertion sort on a copy:
// the lists are short, and this runs thousands of times per fit.
function median(values) {
  const s = values.slice();
  for (let i = 1; i < s.length; i++) {
    const v = s[i];
    let j = i - 1;
    while (j >= 0 && s[j] > v) { s[j + 1] = s[j]; j--; }
    s[j + 1] = v;
  }
  return s[Math.floor(s.length / 2)];
}

function lookup(rows, values, y) {
  const stride = rows.length > 1 ? rows[1] - rows[0] : 1;
  const i = Math.round((y - rows[0]) / stride);
  return i >= 0 && i < rows.length ? values[i] : 0;
}
