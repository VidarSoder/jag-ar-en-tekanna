import { test } from "node:test";
import assert from "node:assert/strict";

import { EXAMPLES } from "../app/src/description/examples.js";
import { radiusAt } from "../app/src/description/mug.js";
import { readPhoto, readWithCutout, readWithCutoutAsync } from "../app/src/reading/photo-reader.js";
import { fitBody } from "../app/src/reading/body-fit.js";

// Draws a mug the way a camera tilted down by `tiltDeg` sees it (orthographic), on a plain background.
// persp: how much steeper (radians) the camera looks at the base than at the rim (a close camera).
export function draw(mug, { tiltDeg, side = 1, persp = 0, W = 420, H = 420, heightPx = 230 }) {
  const data = new Uint8ClampedArray(W * H * 4);
  for (let i = 0; i < W * H; i++) data.set([232, 230, 226, 255], i * 4);
  const sin = Math.sin((tiltDeg * Math.PI) / 180), cos = Math.cos((tiltDeg * Math.PI) / 180);
  const axis = W / 2 - side * 30, baseY = H / 2 + (heightPx * cos) / 2;
  const put = (x, y, rgb) => { if (x >= 0 && y >= 0 && x < W && y < H) data.set(rgb, (y * W + x) * 4); };
  const ellipse = (cy, a, b, rgb) => {
    for (let y = Math.floor(cy - b) - 1; y <= cy + b + 1; y++) for (let x = Math.floor(axis - a) - 1; x <= axis + a + 1; x++) {
      if (((x - axis) / a) ** 2 + ((y - cy) / Math.max(b, 0.5)) ** 2 <= 1) put(x, y, rgb);
    }
  };
  const R = (h) => radiusAt(mug.body.profile, h) * heightPx;
  const sinAt = (h) => Math.sin((tiltDeg * Math.PI) / 180 + persp * (0.5 - h));
  for (let i = 0; i <= 600; i++) { const h = i / 600; ellipse(baseY - h * heightPx * cos, R(h), R(h) * sinAt(h), [48, 96, 160, 255]); }
  ellipse(baseY - heightPx * cos, R(1) * 0.92, R(1) * 0.92 * sinAt(1), [250, 248, 240, 255]); // the inside, seen over the rim
  if (mug.handle) {
    const pts = mug.handle.path.map(([out, h]) => [axis + side * (R(h) + out * heightPx), baseY - h * heightPx * cos]);
    const rad = (mug.handle.thickness * heightPx) / 2;
    for (let s = 0; s < pts.length - 1; s++) for (let t = 0; t <= 1; t += 0.02) {
      const x = pts[s][0] + (pts[s + 1][0] - pts[s][0]) * t, y = pts[s][1] + (pts[s + 1][1] - pts[s][1]) * t;
      for (let dy = -rad; dy <= rad; dy++) for (let dx = -rad; dx <= rad; dx++) if (dx * dx + dy * dy <= rad * rad) put(Math.round(x + dx), Math.round(y + dy), [48, 96, 160, 255]);
    }
  }
  return { width: W, height: H, data };
}

const cases = [
  ["latte", 0, 1], ["latte", 20, -1], ["bellied", 12, 1], ["tapered-tall", 25, -1],
  ["espresso", 15, 1], ["moomin-0.3l", 18, -1], ["footed", 10, 1], ["beaker", 15, 1],
];
// Not yet: a close camera, the base seen ~14° more steeply than the rim. The fit doesn't
// model perspective yet; these are the cases it has to pass when it does.
// ["moomin-0.3l", 15, 1, 0.25], ["latte", 18, -1, 0.25], ["bellied", 16, 1, 0.2]

for (const [name, tilt, side, persp = 0] of cases) {
  test(`${name}, tilted ${tilt}°${persp ? `, perspective ${persp}` : ""}, handle ${side > 0 ? "right" : "left"}: profile and camera recovered`, () => {
    const truth = EXAMPLES[name];
    const result = readPhoto(draw(truth, { tiltDeg: tilt, side, persp }));
    assert.equal(result.status, "mug", result.message);
    const rim = truth.body.profile[15];
    const errors = truth.body.profile.map((r, i) => Math.abs(result.mug.body.profile[i] - r) / rim);
    const mean = errors.reduce((a, b) => a + b, 0) / errors.length;
    const tiltRead = (Math.asin(result.camera.sinTilt) * 180) / Math.PI;
    console.log(`${name.padEnd(13)} tilt ${tilt}° -> ${tiltRead.toFixed(1)}° persp ${persp} -> ${result.camera.persp.toFixed(2)}  profile error mean ${(100 * mean).toFixed(1)}%  max ${(100 * Math.max(...errors)).toFixed(1)}%  ` +
      `handle ${result.mug.handle ? result.mug.handle.path.map(([o, h]) => `${o.toFixed(2)}@${h.toFixed(2)}`).join(" ") : "none"}  ${result.readMs.toFixed(0)} ms`);
    assert.ok(mean < 0.04, `mean profile error ${(100 * mean).toFixed(1)}% of the rim radius`);
    assert.ok(Math.abs(tiltRead - tilt) < 5, `tilt read as ${tiltRead.toFixed(1)}°, drawn at ${tilt}°`);
    assert.equal(!!result.mug.handle, !!truth.handle, "handle found / not found");
    if (truth.handle) {
      const [top, bottom] = [truth.handle.path[0][1], truth.handle.path.at(-1)[1]];
      const [rTop, rBottom] = [result.mug.handle.path[0][1], result.mug.handle.path.at(-1)[1]];
      assert.ok(Math.abs(rTop - top) < 0.1 && Math.abs(rBottom - bottom) < 0.1, `handle attaches at ${rTop}/${rBottom}, drawn at ${top}/${bottom}`);
    }
  });
}

test("a learned tilt steeper than the fit searches, not seen as from above, is read, not a crash", () => {
  // Koppkik r6 read a half-covered mug at 70°+ while its tilt bins said "not from above"; the
  // fit's window around the hint was then empty and the reading threw.
  const image = draw(EXAMPLES.latte, { tiltDeg: 40, side: 1 });
  const mask = new Uint8Array(image.width * image.height);
  for (let i = 0; i < mask.length; i++) mask[i] = image.data[i * 4] !== 232 ? 1 : 0;
  const result = readWithCutout(image, mask, { hint: { tilt: (75 * Math.PI) / 180, above: 0 } });
  assert.notEqual(result.message, "kunde inte läsa fotot", "the reading threw");
});

test("a learned tilt wrong by more than its window: the outline overrules it, in the page's reader too", async () => {
  // reading-r8 guessed white-tall-wood at 18.5° (±8°); held within the window, the fit ended at
  // 10.5° with five times the error the fit finds at 27.5° (the truth 28°). The guess pulls
  // (body-fit.js PULL) rather than fences.
  const image = draw(EXAMPLES.latte, { tiltDeg: 30, side: 1 });
  const mask = new Uint8Array(image.width * image.height);
  for (let i = 0; i < mask.length; i++) mask[i] = image.data[i * 4] !== 232 ? 1 : 0;
  const hint = { tilt: (10 * Math.PI) / 180, window: 8, above: 0 };
  const deg = (r) => (Math.asin(r.camera.sinTilt) * 180) / Math.PI;
  const sync = readWithCutout(image, mask, { hint });
  assert.equal(sync.status, "mug", sync.message);
  assert.ok(Math.abs(deg(sync) - 30) < 5, `tilt read as ${deg(sync).toFixed(1)}°, drawn at 30°`);
  const fitAll = async (jobs) => jobs.map((j) => fitBody(j.observed, null, () => {}, j.hint, j.shape));
  const page = await readWithCutoutAsync(image, mask, fitAll, { hint });
  assert.equal(page.status, "mug", page.message);
  assert.ok(Math.abs(deg(page) - deg(sync)) < 0.01, `the page's reader: ${deg(page).toFixed(1)}°, readWithCutout: ${deg(sync).toFixed(1)}°`);
});

test("a blank photo is rejected with a reason", () => {
  const W = 200, data = new Uint8ClampedArray(W * W * 4).fill(200);
  const result = readPhoto({ width: W, height: W, data });
  assert.equal(result.status, "reject");
  assert.match(result.message, /ingen kopp/);
});
