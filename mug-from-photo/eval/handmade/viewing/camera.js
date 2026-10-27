// The camera a reference mug is seen through: where it stands relative to the mug, and how
// the mug lands in the photo. Mug coordinates: height 1, Y up, the handle along +X.
//
// camera: {
//   elevationDeg   the camera's height angle above the horizontal, seen from the target point
//                  (the "tilt": 0 = level side view, 90 = straight down)
//   azimuthDeg     where the handle points: +90 = to the right in the photo, -90 = left,
//                  0 = straight at the camera
//   rollDeg        the photo's rotation (positive turns the mug's top to the right)
//   distance       from the target point, in mug heights; null = a distant (orthographic) camera
//   scale          pixels per unit (mug height) at the target's distance
//   target         [u, v]: where the target point lands in the photo, in pixels (pixel x spans
//                  [x, x+1)); the camera looks straight at it
//   targetHeight   the target point on the axis (default 0.5, mid-height)
//   principal      optional [u, v]: where the camera's optical axis meets the photo (a perspective
//                  camera only). Without it the camera looks straight at the target; with it the
//                  target sits off the optical axis, which skews ellipses as in a real off-centre
//                  shot (the photo uncropped: the image centre)
//   k1, k2         radial lens distortion (Brown), a perspective camera only: a point at
//                  normalised distance r from the optical axis (r = 1 is one focal length off
//                  axis) lands at r (1 + k1 r² + k2 r⁴). Both 0 (or absent): a pure pinhole.
//                  Negative k1 is barrel distortion (phone main cameras: |k1| below ~0.3)
// }

const rad = (d) => (d * Math.PI) / 180;

export function makeCamera(cam) {
  const el = rad(cam.elevationDeg), az = rad(cam.azimuthDeg ?? 90), roll = rad(cam.rollDeg ?? 0);
  const th = cam.targetHeight ?? 0.5;
  const toward = [Math.cos(az), 0, Math.sin(az)];                         // horizontal, mug -> camera
  const dir = [Math.cos(el) * toward[0], Math.sin(el), Math.cos(el) * toward[2]];
  const f = dir.map((v) => -v);                                           // camera looks along f
  let right = norm(cross(f, [0, 1, 0]));
  let up = cross(right, f);
  let fwd = f;
  const D0 = cam.distance ?? null;
  if (cam.principal && D0) {
    // Turn the camera about its centre so the target lands at `target` with the optical
    // axis through `principal`: the target's ray, in camera terms, is d; the rotation takes
    // the world vector with those components onto the true direction to the target (f).
    const F = cam.scale * D0;
    const d = norm([(cam.target[0] - cam.principal[0]) / F, -(cam.target[1] - cam.principal[1]) / F, 1]);
    const w = add(add(scale(right, d[0]), scale(up, d[1])), scale(f, d[2]));
    const rot = rotation(w, f);
    right = rot(right); up = rot(up); fwd = rot(f);
  }
  // Roll: positive turns the mug's top to the right in the photo, i.e. the camera turns left.
  const cr = Math.cos(roll), sr = Math.sin(roll);
  [right, up] = [add(scale(right, cr), scale(up, -sr)), add(scale(right, sr), scale(up, cr))];
  const pp = cam.principal && D0 ? cam.principal : cam.target;
  const D = cam.distance ?? null;
  const T = [0, th, 0];
  const C = D ? add(T, scale(dir, D)) : T;
  const [u0, v0] = pp, s = cam.scale;
  const k1 = cam.k1 ?? 0, k2 = cam.k2 ?? 0;
  const project = (x, y, z) => {
    const v = [x - C[0], y - C[1], z - C[2]];
    const xc = dot(v, right), yc = dot(v, up), zc = dot(v, fwd);
    if (!D) return [u0 + s * xc, v0 - s * yc, zc];
    const k = (s * D) / zc;
    if (!k1 && !k2) return [u0 + k * xc, v0 - k * yc, zc];
    const xn = xc / zc, yn = yc / zc, r2 = xn * xn + yn * yn, d = 1 + k1 * r2 + k2 * r2 * r2;
    return [u0 + k * xc * d, v0 - k * yc * d, zc];
  };
  return { project, right, up, forward: fwd, position: D ? C : null, view: dir, orthographic: !D, cam };
}

// The app's camera (photo-reader.js): a distant camera, tilted down by asin(sinTilt), the
// base's centre at (axis, baseY), heightPx pixels per unit of height, the handle on handleSide.
export function fromAppCamera(c) {
  return {
    elevationDeg: (Math.asin(c.sinTilt) * 180) / Math.PI,
    azimuthDeg: c.handleSide < 0 ? -90 : 90,
    rollDeg: 0, distance: null, scale: c.heightPx,
    // run-gold.mjs fills pixel x when x + 0.5 is within the outline (so the axis is already in
    // our coordinates) and tests row y at y itself (half a pixel up from ours).
    target: [c.axis, c.baseY + 0.5], targetHeight: 0,
  };
}

// The tilt the app would see: the angle between the camera's ray to the mug's middle and
// the mug's horizontal plane (for a distant camera, the elevation itself).
export function tiltDeg(cam) { return cam.elevationDeg; }

// The rotation taking unit vector a onto unit vector b (Rodrigues).
function rotation(a, b) {
  const k = cross(a, b), s = Math.hypot(...k), c = dot(a, b);
  if (s < 1e-12) return (v) => v;
  const u = k.map((x) => x / s);
  return (v) => add(add(scale(v, c), scale(cross(u, v), s)), scale(u, dot(u, v) * (1 - c)));
}

const dot = (a, b) => a[0] * b[0] + a[1] * b[1] + a[2] * b[2];
const cross = (a, b) => [a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0]];
const add = (a, b) => [a[0] + b[0], a[1] + b[1], a[2] + b[2]];
const scale = (a, k) => [a[0] * k, a[1] * k, a[2] * k];
const norm = (a) => { const l = Math.hypot(...a) || 1; return a.map((v) => v / l); };
