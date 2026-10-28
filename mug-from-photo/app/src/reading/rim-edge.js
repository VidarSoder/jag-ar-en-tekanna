// The rim's front edge: where the lip, seen from above, crosses in front of the inside.
//
// The outline alone hardly tells a tall mug seen nearly level from a squat one seen from
// higher up: the tilt and the rim's row trade height for width with almost no change to the
// silhouette. Inside the outline the rim shows as an ellipse, though: its back is the
// outline's top, and its front is a colour edge (lip against the inside) further down by
// twice the ellipse's half-height b = rimR·sin(tilt). That pins the tilt at the rim.
//
// Searched: b alone. The ellipse's back is the outline's top row on the axis and its half-width
// the rim's seen radius, so each b gives the front arc y(u) = top + b·(1 + √(1 − u²)) over the
// rim's middle (|u| ≤ 0.8 of the radius); its score is the mean colour step across the arc.
// Decorations, bands and coffee also make edges, so the answer comes with its contrast (the
// best score against the median one) and body-fit.js only uses a clear one.

const SPAN = 0.8, COLUMNS = 33, STEP = 2;

// lab: CIELAB per pixel (3 floats each); m: the mug's mask; tilts: [lowest, highest] tilt in
// radians to look within (the learned tilt's window), or null for any. Returns { row, b,
// contrast } with row the front edge's row on the axis, or null when there is no room to look.
export function rimFront(lab, m, W, H, { axis, top, rimR, tilts = null }) {
  const inside = (x, y) => x >= 0 && x < W && y >= 0 && y < H && m[y * W + x];
  // The colour step across row y at column x: from STEP rows above to STEP rows below.
  const step = (x, y) => {
    const a = ((y - STEP) * W + x) * 3, c = ((y + STEP) * W + x) * 3;
    return Math.hypot(lab[a] - lab[c], lab[a + 1] - lab[c + 1], lab[a + 2] - lab[c + 2]);
  };
  const us = Array.from({ length: COLUMNS }, (_, k) => -SPAN + (2 * SPAN * k) / (COLUMNS - 1));
  const score = (b) => {
    let s = 0, n = 0;
    for (const u of us) {
      const x = Math.round(axis + u * rimR), y = Math.round(top + b * (1 + Math.sqrt(1 - u * u)));
      if (!inside(x, y - STEP - 1) || !inside(x, y + STEP + 1)) continue;
      s += Math.max(step(x, y - 1), step(x, y), step(x, y + 1));
      n++;
    }
    return n >= COLUMNS / 2 ? s / n : 0;
  };
  // From just clear of the outline's top (the background's edge is no lip) to a rim seen from
  // straight above, or within the tilts asked for.
  const lo = Math.max(STEP + 2, tilts ? rimR * Math.sin(Math.max(tilts[0], 0)) : 0), hi = Math.min(0.95 * rimR, tilts ? rimR * Math.sin(tilts[1]) : Infinity);
  if (hi <= lo + 2) return null;
  const tried = [];
  for (let b = lo; b <= hi; b += 0.5) tried.push([b, score(b)]);
  const best = tried.reduce((a, c) => (c[1] > a[1] ? c : a));
  const median = tried.map((t) => t[1]).sort((a, c) => a - c)[Math.floor(tried.length / 2)];
  return { row: top + 2 * best[0], b: best[0], contrast: median > 0 ? best[1] / median : 0 };
}
