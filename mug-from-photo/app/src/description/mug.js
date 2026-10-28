// mug/1: a mug described as data. Readers (code fit, the small model) produce it;
// building/ turns it into a printable solid. All lengths are relative to the mug's
// height (height = 1); the print size is chosen at build time.
//
// {
//   schema: "mug/1",
//   body: {
//     profile: [16 numbers],  outer radius at 16 evenly spaced heights, base (0) to rim (1)
//     wall: number,           wall thickness, measured square to the wall
//     floor: number,          floor thickness
//     lip: "flat" | "rounded",
//     foot: { recess, ring }  underside recess depth, and foot ring width as a share of the base radius
//   },
//   handle: null | {
//     kind: "c" | "d" | "ear" | "loop" | "square",
//     path: [[out, h], ...],  4-8 points from the top attachment to the bottom one; `out` is the
//                             distance from the body's outer surface at height h; first and last have out = 0
//     thickness: number,      in the handle's plane (how thick it looks from the side)
//     width: number           across the handle plane (how wide it looks from the front)
//     thicknessAlong?: [number, ...]  optional: the thickness at each path point (thicker at the joints,
//                                    thinner on the loop); the tube follows it, `thickness` is its median
//   },
//   surface: { outside, inside, rim, handle: "#rrggbb", print: null | { image, wrap } }
// }

export const SCHEMA = "mug/1";
export const PROFILE_POINTS = 16;
export const LIPS = ["flat", "rounded"];
export const HANDLE_KINDS = ["c", "d", "ear", "loop", "square"];

// What a real mug can be, relative to its height. Wider than any mug we expect, but
// tight enough to catch nonsense from a reader.
export const RANGES = {
  radius: [0.05, 1.2],
  wall: [0.01, 0.15],
  floor: [0.015, 0.25],
  footRecess: [0, 0.08],
  footRing: [0.05, 1],
  handleOut: [0, 1.2],
  handleThickness: [0.02, 0.3],
  handleWidth: [0.03, 0.4],
};

const HEX = /^#[0-9a-f]{6}$/i;

function inRange(errors, path, value, [lo, hi]) {
  if (typeof value !== "number" || !Number.isFinite(value)) errors.push(`${path} must be a number`);
  else if (value < lo || value > hi) errors.push(`${path} is ${value}, outside ${lo}–${hi}`);
}

export function validate(mug) {
  const errors = [];
  if (!mug || mug.schema !== SCHEMA) return [`schema must be "${SCHEMA}"`];
  const body = mug.body || {};
  if (!Array.isArray(body.profile) || body.profile.length !== PROFILE_POINTS) {
    errors.push(`body.profile must have ${PROFILE_POINTS} radii`);
  } else {
    body.profile.forEach((r, i) => inRange(errors, `body.profile[${i}]`, r, RANGES.radius));
  }
  inRange(errors, "body.wall", body.wall, RANGES.wall);
  inRange(errors, "body.floor", body.floor, RANGES.floor);
  if (!LIPS.includes(body.lip)) errors.push(`body.lip must be one of ${LIPS.join(", ")}`);
  inRange(errors, "body.foot.recess", body.foot?.recess, RANGES.footRecess);
  inRange(errors, "body.foot.ring", body.foot?.ring, RANGES.footRing);
  if (!errors.length && Math.min(...body.profile) <= body.wall * 1.5) errors.push("body.wall is too thick for the narrowest radius");

  const h = mug.handle;
  if (h !== null) {
    if (!h || !HANDLE_KINDS.includes(h.kind)) errors.push(`handle.kind must be one of ${HANDLE_KINDS.join(", ")}`);
    if (!Array.isArray(h?.path) || h.path.length < 4 || h.path.length > 8) {
      errors.push("handle.path must have 4–8 points");
    } else {
      h.path.forEach(([out, y], i) => {
        inRange(errors, `handle.path[${i}].out`, out, RANGES.handleOut);
        inRange(errors, `handle.path[${i}].h`, y, [0.02, 0.98]);
      });
      const last = h.path.length - 1;
      if (h.path[0][0] !== 0 || h.path[last][0] !== 0) errors.push("handle.path must start and end on the body (out = 0)");
      if (h.path[0][1] <= h.path[last][1]) errors.push("handle.path must run from the top attachment down to the bottom one");
    }
    inRange(errors, "handle.thickness", h?.thickness, RANGES.handleThickness);
    inRange(errors, "handle.width", h?.width, RANGES.handleWidth);
    if (h?.thicknessAlong !== undefined) {
      if (!Array.isArray(h.thicknessAlong) || h.thicknessAlong.length !== h.path?.length) errors.push("handle.thicknessAlong must have one value per path point");
      else h.thicknessAlong.forEach((t, i) => inRange(errors, `handle.thicknessAlong[${i}]`, t, RANGES.handleThickness));
    }
  }

  const s = mug.surface || {};
  for (const key of ["outside", "inside", "rim", "handle"]) {
    if (!HEX.test(s[key] || "")) errors.push(`surface.${key} must be a #rrggbb colour`);
  }
  return errors;
}

// Outer radius at height t (0 base … 1 rim): a Catmull-Rom curve through the 16 radii.
export function radiusAt(profile, t) {
  const n = profile.length - 1;
  const x = Math.min(Math.max(t, 0), 1) * n;
  const i = Math.min(Math.floor(x), n - 1);
  const u = x - i;
  const p = (k) => profile[Math.min(Math.max(k, 0), n)];
  const [p0, p1, p2, p3] = [p(i - 1), p(i), p(i + 1), p(i + 2)];
  return 0.5 * (2 * p1 + (-p0 + p2) * u + (2 * p0 - 5 * p1 + 4 * p2 - p3) * u * u + (-p0 + 3 * p1 - 3 * p2 + p3) * u * u * u);
}

// The furthest a handle reaches beyond the body's axis, relative to the height.
export function handleReach(mug) {
  if (!mug.handle) return 0;
  return Math.max(...mug.handle.path.map(([out, y]) => radiusAt(mug.body.profile, y) + out)) + mug.handle.thickness / 2;
}
