// mug-ref/1 -> the closest mug/1 (app/src/description/mug.js), so the app's own reading can
// be scored against the reference in the app's terms. What mug/1 cannot hold is listed in
// `lost`, per mug (it goes into mugs/<id>/mug1.json beside the description).

import { RANGES, validate } from "../../../app/src/description/mug.js";
import { outerRadius, wallAt, along } from "./reference.js";
import { bodyMeridian } from "./meridian.js";
import { handleTube } from "./handle.js";

const clamp = (v, [lo, hi]) => Math.min(Math.max(v, lo), hi);
const round = (v) => Math.round(v * 10000) / 10000;

// The handle's centre line at s (0 top joint, 1 bottom joint), in [r from axis, h].
export function centreLine(ref) {
  const mer = bodyMeridian(ref.body, { tolerance: 1e-3 });
  const tube = handleTube(ref.handle, mer, { steps: 400, sides: 8 });
  const pts = tube.centre.map((p, i) => [tube.sOf(i), p]).filter(([s]) => s >= 0 && s <= 1);
  return { mer, at: (s) => { let best = pts[0]; for (const p of pts) if (Math.abs(p[0] - s) < Math.abs(best[0] - s)) best = p; return best[1]; }, pts };
}

export function toMug1(ref) {
  const R = outerRadius(ref.body), W = wallAt(ref.body);
  const lost = [];
  const profile = Array.from({ length: 16 }, (_, i) => round(clamp(R(i / 15), RANGES.radius)));
  if (ref.body.outer.length > 16) lost.push(`profile: ${ref.body.outer.length} measured points, kept as 16 evenly spaced radii`);
  let wall = 0;
  for (let i = 0; i <= 20; i++) wall += W(i / 20) / 21;
  if (ref.body.wall.some(([, t]) => Math.abs(t - wall) > 0.004)) lost.push("wall thickness varies with height; mug/1 has one value");
  if (wall < RANGES.wall[0]) lost.push(`wall ${wall.toFixed(4)} is thinner than mug/1 allows (${RANGES.wall[0]})`);
  const lip = ref.body.lip.shape === "rolled" ? "rounded" : (ref.body.lip.squareness ?? 2) > 3 ? "flat" : "rounded";
  if (ref.body.lip.shape === "rolled") lost.push("rolled bead rim (enamel): mug/1 has only flat or rounded lips");
  const base = ref.body.base ?? {};
  if (base.edge) lost.push(`base edge radius ${base.edge}: mug/1's builder uses a fixed chamfer`);
  const foot = { recess: round(clamp(base.recess ?? 0, RANGES.footRecess)), ring: round(clamp(base.footWidth ? base.footWidth / R(0) : 1, RANGES.footRing)) };
  const mug = {
    schema: "mug/1",
    body: { profile, wall: round(clamp(wall, RANGES.wall)), floor: round(clamp(ref.body.floor.height, RANGES.floor)), lip, foot },
    handle: null,
    surface: { outside: ref.surface.outside, inside: ref.surface.inside, rim: ref.surface.rim, handle: ref.surface.handle, print: null },
  };
  if (ref.surface.bands?.length) lost.push("colour bands (stripes): mug/1 has one outside colour");
  if (ref.surface.base !== ref.surface.outside) lost.push("unglazed base colour");
  if (ref.handle) {
    const { at } = centreLine(ref);
    const path = [0, 0.2, 0.4, 0.6, 0.8, 1].map((s, i, all) => {
      const [r, h] = at(s);
      return [i === 0 || i === all.length - 1 ? 0 : round(clamp(r - R(h), RANGES.handleOut)), round(clamp(h, [0.02, 0.98]))];
    });
    const mean = (name) => { let v = 0; for (let i = 0; i <= 12; i++) v += along(ref.handle.section, name)(0.2 + (0.6 * i) / 12) / 13; return v; };
    mug.handle = { kind: ref.handle.kind, path, thickness: round(clamp(mean("thickness"), RANGES.handleThickness)), width: round(clamp(mean("width"), RANGES.handleWidth)) };
    const sec = ref.handle.section;
    if (sec.some((k) => (k.outer ?? 2) !== 2 || (k.inner ?? 2) !== 2)) lost.push("handle cross-section shape (flattened or D-shaped faces): mug/1 sweeps an ellipse");
    if (new Set(sec.map((k) => k.thickness)).size > 1 || new Set(sec.map((k) => k.width)).size > 1) lost.push("handle thickness and width vary along the handle: mug/1 has one of each");
    if ((ref.handle.fillet?.top ?? 0) > 0 || (ref.handle.fillet?.bottom ?? 0) > 0) lost.push("handle fillets into the wall");
    if (ref.handle.path.length > 8) lost.push(`handle path: ${ref.handle.path.length} points, mug/1 holds 4-8 (resampled to 6)`);
    if (Math.abs(Math.abs(ref.camera.azimuthDeg) - 90) > 3) lost.push(`camera: the handle is turned ${Math.round(90 - Math.abs(ref.camera.azimuthDeg))}° toward the camera; the app assumes it is square to the view`);
  }
  if (ref.camera.distance) lost.push(`camera: perspective (distance ${ref.camera.distance.toFixed(1)} heights); the app assumes a distant camera`);
  const errors = validate(mug);
  if (errors.length) throw new Error(`${ref.id}: mug/1 not valid: ${errors.join("; ")}`);
  return { mug, lost };
}
