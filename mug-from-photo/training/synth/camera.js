// The synthetic camera, shared by the renderer (render.js) and the reading targets
// (targets.mjs), so both use exactly the same projection. Column-major 4×4 matrices.

// Where the camera stands for a scene's camera settings, a mug H tall and `radius` wide.
export function cameraOf(c, H, radius) {
  const centre = [0, 0, H * 0.48];
  const dist = (H * 0.62) / (c.fill * Math.tan(c.fov / 2)) + radius;
  const eye = [centre[0] + dist * Math.sin(c.azimuth) * Math.cos(c.tilt), centre[1] - dist * Math.cos(c.azimuth) * Math.cos(c.tilt), centre[2] + dist * Math.sin(c.tilt)];
  const vp = multiply(multiply(shifted(perspective(c.fov, 1, dist * 0.05, dist * 8), c.shift), rollZ(c.roll)), lookAt(eye, centre));
  return { eye, centre, vp };
}

// A point -> its place in a square image, as fractions (0..1) from the left and the top.
export function project(vp, [x, y, z]) {
  const X = vp[0] * x + vp[4] * y + vp[8] * z + vp[12], Y = vp[1] * x + vp[5] * y + vp[9] * z + vp[13], W = vp[3] * x + vp[7] * y + vp[11] * z + vp[15];
  return [(X / W) * 0.5 + 0.5, 0.5 - (Y / W) * 0.5];
}

export const normalize = (v) => { const l = Math.hypot(...v); return v.map((x) => x / l); };
export const identity = () => new Float32Array([1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1]);
export const place = ([x, y], s, turn) => new Float32Array([s * Math.cos(turn), s * Math.sin(turn), 0, 0, -s * Math.sin(turn), s * Math.cos(turn), 0, 0, 0, 0, s, 0, x, y, 0, 1]);
const rollZ = (a) => new Float32Array([Math.cos(a), Math.sin(a), 0, 0, -Math.sin(a), Math.cos(a), 0, 0, 0, 0, 1, 0, 0, 0, 0, 1]);

function perspective(fovy, aspect, near, far) {
  const f = 1 / Math.tan(fovy / 2), nf = 1 / (near - far);
  return new Float32Array([f / aspect, 0, 0, 0, 0, f, 0, 0, 0, 0, (far + near) * nf, -1, 0, 0, 2 * far * near * nf, 0]);
}

// A lens shift: moves the whole picture (and so the mug) off the centre, as framing does.
function shifted(m, [sx, sy]) {
  const out = new Float32Array(m);
  out[8] = -sx * 2; out[9] = -sy * 2;
  return out;
}

function lookAt(eye, target) {
  const sub = (a, b) => a.map((v, i) => v - b[i]), cross = (a, b) => [a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0]];
  const dot = (a, b) => a[0] * b[0] + a[1] * b[1] + a[2] * b[2];
  const z = normalize(sub(eye, target)), x = normalize(cross([0, 0, 1], z)), y = cross(z, x);
  return new Float32Array([x[0], y[0], z[0], 0, x[1], y[1], z[1], 0, x[2], y[2], z[2], 0, -dot(x, eye), -dot(y, eye), -dot(z, eye), 1]);
}

function multiply(a, b) {
  const out = new Float32Array(16);
  for (let c = 0; c < 4; c++) for (let r = 0; r < 4; r++) { let s = 0; for (let k = 0; k < 4; k++) s += a[k * 4 + r] * b[c * 4 + k]; out[c * 4 + r] = s; }
  return out;
}
