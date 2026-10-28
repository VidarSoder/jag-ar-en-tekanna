// The photo projected back onto the mug's outside, through the fitted camera: a texture
// for the viewer (u = angle around the mug, 0 at the handle; v = height). The back is the
// front mirrored. Near the outline the photo is too foreshortened to trust, and just
// beyond the fitted edge it shows the background and the handle's joints: there the print
// fades into the glaze colour (FADE), so no shade, background or handle is smeared on.
// Display only: print files carry the region colours.
// Plain pixels in and out, so it runs in the worker.

import { radiusAt } from "../description/mug.js";
import { drawOutline, nearScale, riseAt, tiltAt } from "../reading/body-fit.js";

const TEX_W = 1024, TEX_H = 512;
const SAFE = 0.35; // how far from the outline the photo is trusted, as |sin| of the angle from the handle's plane
const FADE = [0.22, 0.45]; // over this |sin| the print fades into the glaze (viewer.js does the same)
const smooth = (a, b, x) => { const t = Math.min(Math.max((x - a) / (b - a), 0), 1); return t * t * (3 - 2 * t); };

// Where the photo shows the handle, in the reading's pixels: its centre line from the top
// joint to the bottom one (closed back along the wall, so the gap inside the loop is in it
// too) and how wide a band around it. Turned towards the camera, a handle stands in front of
// the body: what the photo shows there is handle and its shade, not the body's print, so the
// print takes the other side of the mug there, mirrored.
export function handleZone({ mug, camera: c }) {
  if (!mug.handle) return null;
  const rimY = c.baseY - c.heightPx * c.cosTilt;
  const ys = mug.handle.path.map(([, h]) => c.baseY - h * (c.baseY - rimY));
  const { width } = drawOutline({ tilt: Math.asin(c.sinTilt), persp: c.persp, near: c.near || 0, baseY: c.baseY, heightPx: c.heightPx, profile: mug.body.profile }, ys, []);
  const points = mug.handle.path.map(([out], i) => [c.axis + c.handleSide * (width[i] + out * c.heightPx), ys[i]]);
  return { points, width: mug.handle.thickness * c.heightPx * 1.7 };
}

// Is (x, y) in the zone: inside the closed centre line, or within half its width of it?
export function inZone(zone, x, y) {
  const p = zone.points;
  let inside = false;
  for (let i = 0, j = p.length - 1; i < p.length; j = i++) {
    if ((p[i][1] > y) !== (p[j][1] > y) && x < ((p[j][0] - p[i][0]) * (y - p[i][1])) / (p[j][1] - p[i][1]) + p[i][0]) inside = !inside;
  }
  if (inside) return true;
  for (let i = 1; i < p.length; i++) {
    const [ax, ay] = p[i - 1], [bx, by] = p[i], dx = bx - ax, dy = by - ay;
    const t = Math.min(Math.max(((x - ax) * dx + (y - ay) * dy) / (dx * dx + dy * dy || 1), 0), 1);
    if (Math.hypot(x - ax - t * dx, y - ay - t * dy) < zone.width / 2) return true;
  }
  return false;
}

// photo: the full-size pixels { width, height, data }. Returns { width, height, data } (RGBA).
export function projectPrint(photo, reading) {
  const { mug, camera } = reading;
  const { axis, baseY, heightPx, sinTilt, cosTilt, handleSide, width: W } = camera;
  const k = photo.width / W;                     // reading pixels -> full-size pixels
  const facing = handleSide || 1;                 // which side of the mug faced the camera
  const fw = photo.width, fh = photo.height, src = photo.data;
  const out = { width: TEX_W, height: TEX_H, data: new Uint8Array(TEX_W * TEX_H * 4) };
  const base = hexToRgb(mug.surface.outside);
  const zone = handleZone(reading);

  for (let ty = 0; ty < TEX_H; ty++) {
    const z = 1 - (ty + 0.5) / TEX_H;
    const tilt = Math.asin(sinTilt), near = camera.near || 0;
    const r = radiusAt(mug.body.profile, z) * heightPx * nearScale(tilt, near, z); // as seen: nearer the lens, bigger
    const rise = riseAt(tilt, near, heightPx, z);
    const sinHere = Math.sin(tiltAt(Math.asin(sinTilt), camera.persp, z)); // perspective: steeper at the base
    for (let tx = 0; tx < TEX_W; tx++) {
      const a = ((tx + 0.5) / TEX_W) * 2 * Math.PI;
      // Only the side that faced the camera was photographed; the back gets the front
      // mirrored through the plane of the handle, so the print carries on around the mug.
      const toward = Math.abs(Math.sin(a)) * (Math.sign(-facing * Math.sin(a)) || 1);
      const seen = Math.abs(toward);               // 1 = facing the camera (or its mirror), 0 = at the outline
      let rgb = base, weight = 0;
      {
        const s = Math.max(seen, SAFE), cosA = (Math.sign(Math.cos(a)) || 1) * Math.sqrt(1 - s * s);
        const x = axis + facing * r * cosA;
        const y = baseY - rise + r * s * sinHere;
        // The fitted surface says where the mug is; the cut-out mask can miss parts of the
        // print that look like the background (a white figure against a pale wall).
        // In the handle's zone the other side of the mug, mirrored, stands in (main.js does the same).
        const sx = zone && inZone(zone, x, y) ? 2 * axis - x : x;
        if (sx >= 0 && y >= 0 && sx < W - 1 && y < reading.camera.height - 1) {
          rgb = sample(src, fw, fh, sx * k, y * k);
          weight = smooth(FADE[0], FADE[1], seen); // fades into the glaze near the outline, as the viewer does
        }
      }
      const o = (ty * TEX_W + tx) * 4;
      for (let c = 0; c < 3; c++) out.data[o + c] = base[c] + (rgb[c] - base[c]) * weight;
      out.data[o + 3] = 255;
    }
  }
  return out;
}

function sample(data, w, h, x, y) {
  const x0 = Math.min(Math.max(Math.floor(x), 0), w - 2), y0 = Math.min(Math.max(Math.floor(y), 0), h - 2);
  const fx = x - x0, fy = y - y0, out = [0, 0, 0];
  for (let c = 0; c < 3; c++) {
    const p = (yy, xx) => data[((y0 + yy) * w + x0 + xx) * 4 + c];
    out[c] = (p(0, 0) * (1 - fx) + p(0, 1) * fx) * (1 - fy) + (p(1, 0) * (1 - fx) + p(1, 1) * fx) * fy;
  }
  return out;
}

function hexToRgb(hex) {
  return [1, 3, 5].map((i) => parseInt(hex.slice(i, i + 2), 16));
}
