// A split board's halves laid on the aligner's marks (app/src/reading/split-letters.js): each half is found where it
// lies, turned as it is, on marks with some missing, some moved and others from the desk round it; a half whose
// layout is a column short of the board, or with too few marks, counts for nothing; and the keys are grouped into
// halves as the builder groups them.
//
//   node --test keyboard-from-photo/tests/

import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { dirname, join } from "node:path";
import { test } from "node:test";
import { fileURLToPath } from "node:url";
import { expand } from "../app/src/building/from-description.js";
import { apply, keyEntries } from "../app/src/reading/letters.js";
import { applySplit, halfFrame, layHalf, laySplit, shown, splitCaps, splitHalves, splitParts, splitViews } from "../app/src/reading/split-letters.js";

const LAYOUTS = join(dirname(fileURLToPath(import.meta.url)), "..", "description", "layouts");
const products = JSON.parse(readFileSync(join(LAYOUTS, "products.json"), "utf8")), layouts = JSON.parse(readFileSync(join(LAYOUTS, "layouts.json"), "utf8"));
const keysOf = (ref) => (products.layouts ?? products)[ref]?.keys ?? (layouts.layouts ?? layouts)[ref];
const halvesOf = (keys) => { const e = keyEntries(keys); return splitParts(keys).map((g) => g.map((i) => e[i])); };

const turned = (deg, s, x, y) => { const a = (deg * Math.PI) / 180, c = s * Math.cos(a), n = s * Math.sin(a); return [[c, -n, x], [n, c, y], [0, 0, 1]]; };
function noise(seed) { let v = seed; return () => ((v = (v * 1103515245 + 12345) % 2 ** 31) / 2 ** 31) - 0.5; }
// The halves' key middles in the picture at their own turns, moved a little, as marks.
function marksOf(halves, places, rnd, wobble = 4) {
  return halves.flatMap((h, i) => apply(places[i], h.map((k) => k.centreU)).map(([x, y]) => [x + rnd() * wobble, y + rnd() * wobble]));
}

test("the builder's halves: ErgoDox, Kinesis and an ortho board cut in two", () => {
  for (const [ref, want] of [["kle:preset/ErgoDox", [38, 38]], ["catalog:kinesis-advantage-360", [38, 38]], ["qmk:ortho_4x12", [24, 24]], ["qmk:split_3x5_3", [18, 18]], ["catalog:corne", [21, 21]]]) {
    assert.deepEqual(splitHalves(keysOf(ref)).map((g) => g.length), want, ref);
  }
  assert.deepEqual(splitParts(keysOf("kle:preset/ErgoDox")).map((g) => g.length), [32, 32], "ErgoDox without its thumb clusters");
});

test("each half is found where it lies, however it is turned", () => {
  const rnd = noise(5);
  for (const [ref, a, b] of [["catalog:corne", -12, 60], ["kle:preset/ErgoDox", 8, -27], ["qmk:split_3x5_3", 30, -30], ["catalog:kinesis-advantage-360", 0, 12]]) {
    const halves = halvesOf(keysOf(ref)), places = [turned(a, 42, 120, 160), turned(b, 40, 620, 200)];
    // The right half round its own first key, so its place in the layout does not matter.
    const [x0, y0] = halves[1][0].centreU;
    places[1] = turned(b, 40, 0, 0);
    const [[px, py]] = apply(places[1], [[x0, y0]]);
    places[1][0][2] = 640 - px;
    places[1][1][2] = 180 - py;
    const marks = marksOf(halves, places, rnd), laid = laySplit(marks, halves);
    laid.forEach((o, h) => {
      assert.ok(o, `${ref}'s half ${h} does not count`);
      const want = apply(places[h], halves[h].map((k) => k.centreU));
      apply(o.g, halves[h].map((k) => k.centreU)).forEach(([x, y], i) => assert.ok(Math.hypot(x - want[i][0], y - want[i][1]) < 6, `${ref} key ${i} of half ${h}`));
      assert.ok(o.mark.every((m, i) => m === i + (h ? halves[0].length : 0)), `${ref}'s half ${h}'s marks`);
    });
  }
});

test("a missing mark and stray marks on the desk change nothing", () => {
  const rnd = noise(9), halves = halvesOf(keysOf("qmk:ortho_4x12"));
  const all = marksOf(halves, [turned(3, 44, 60, 200), turned(-4, 44, 130, 240)], rnd);
  const laid = laySplit(all.filter((_, i) => i !== 10).concat([[30, 30], [980, 60], [500, 700], [520, 40]]), halves);
  assert.ok(laid.every(Boolean));
  assert.equal(laid[0].mark[10], -1);
});

test("a half without its marks counts for nothing, and one on marks either half could lie on is neither's", () => {
  const rnd = noise(4);
  for (const [ref, want] of [["catalog:kinesis-advantage-360", [false, true]], ["qmk:ortho_4x12", [false, false]]]) {
    const halves = halvesOf(keysOf(ref)), n = halves[0].length;
    const all = marksOf(halves, [turned(3, 44, 60, 200), turned(-4, 44, 150, 240)], rnd);
    assert.deepEqual(laySplit(all.filter((_, i) => i >= n || i % 2), halves).map(Boolean), want, ref);
  }
});

test("a layout a column short of the board in the photo counts for nothing", () => {
  const rnd = noise(3), real = halvesOf(keysOf("catalog:corne")), named = halvesOf(keysOf("qmk:split_3x5_3"));
  const marks = marksOf(real, [turned(-12, 60, 60, 260), turned(10, 60, 100, 100)], rnd);
  assert.deepEqual(laySplit(marks, named), [null, null]);
});

test("a turned half's caps are cut upright, each on its mark", () => {
  const rnd = noise(2), halves = halvesOf(keysOf("catalog:corne")), place = turned(60, 50, 700, 100);
  const marks = marksOf([halves[0]], [place], rnd, 0), [o] = layHalf(marks, halves[0]);
  const huBack = [[2, 0, 10], [0, 2, 20], [0, 0, 1]], { back, boxes } = halfFrame(o, halves[0], marks, huBack);
  boxes.forEach(([x0, y0, x1, y1], i) => {
    const [[x, y]] = apply(back, [[(x0 + x1) / 2, (y0 + y1) / 2]]);
    assert.ok(Math.hypot(x - (2 * marks[i][0] + 10), y - (2 * marks[i][1] + 20)) < 0.5);
    const [p, q] = apply(back, [[x0, y0], [x1, y0]]), w = Math.hypot(q[0] - p[0], q[1] - p[1]);
    assert.ok(Math.abs(w - 0.65 * 50 * 2) < 2 && Math.abs(Math.atan2(q[1] - p[1], q[0] - p[0]) - Math.PI / 3) < 0.02);
  });
});

test("the photo is cut round the corners, inside the photo, at the aligner's size", () => {
  const [cut] = splitViews([[100, 200], [1800, 180], [1850, 1000], [50, 1010]], [1920, 1080], [400, 150]);
  assert.ok(cut.size[0] <= 1024 && cut.size[1] <= 768 && (cut.size[0] === 1024 || cut.size[1] === 768));
  apply(cut.hu, [[100, 200], [1850, 1000]]).forEach(([x, y]) => assert.ok(x > 0 && y > 0 && x < cut.size[0] && y < cut.size[1]));
});

test("a cap is coloured only where the photo's own pixels agree with the key reader", () => {
  const entries = keyEntries(keysOf("qmk:ortho_4x12")), reads = {}, seen = {};
  for (const k of entries) {
    const alpha = k.role === "alpha";
    reads[k.index] = alpha ? "#dcd9d4" : "#959690";
    seen[k.index] = alpha ? [0.86, 0.86, 0.85] : [0.33, 0.34, 0.35];
  }
  reads[36] = "#343331";                                     // the reader darker on one cap the photo shows as the others
  reads[41] = "#db7d1b";                                     // an orange cap, both agree
  seen[41] = [0.95, 0.58, 0.12];
  const caps = splitCaps(reads, seen, entries, "#dcd6d9", "#5c555a");
  assert.deepEqual(Object.keys(caps), ["41"]);
  const [r, g, b] = [1, 3, 5].map((i) => parseInt(caps[41].slice(i, i + 2), 16));
  assert.ok(r > 225 && g > 130 && g < 165 && b < 45, caps[41]);   // the shade the photo shows
  delete reads[41];
  assert.deepEqual(splitCaps(reads, seen, entries, "#dcd6d9", "#5c555a"), {});
});

test("a cap's shown colour is the median of its middle, and a cap of two colours has none", () => {
  const n = 96, cap = (edge) => { const c = new Float32Array(3 * n * n).fill(0.1); for (let y = 24; y < 72; y++) for (let x = 24; x < 72; x++) c[y * n + x] = x < edge ? 0.1 : 0.9; return c; };
  assert.deepEqual(shown(cap(34)).map((v) => +v.toFixed(2)), [0.9, 0.1, 0.1]);
  assert.equal(shown(cap(46)), null);
});

test("a reading with nothing on it leaves the description; else only the caps it names change", () => {
  const library = { layouts: layouts.layouts ?? layouts, legends: JSON.parse(readFileSync(join(LAYOUTS, "legends.json"), "utf8")) };
  const kb = { schema: "keyboard/1", form: { split: "split" }, split: {}, layout: { standard: "none", ref: "qmk:ortho_4x12" },
    keycaps: { colourway: { alpha: { cap: "#dcd6d9", legend: "#2b2c30" }, modifier: { cap: "#5c555a", legend: "#2b2c30" } } } };
  const none = applySplit(kb, { accents: {}, missing: {} }, expand, library);
  assert.equal(none.description, kb);
  assert.equal(none.changed, false);
  const some = applySplit(kb, { accents: { 41: "#db7821" }, missing: { 3: "cap-missing" } }, expand, library), [was] = expand(kb, library);
  assert.equal(some.summary, "1 saknad tangent · 1 egen färg");
  assert.deepEqual(some.description.keycaps, was.keycaps);                  // the set's legends as they were
  assert.deepEqual({ ...some.description, keys: 0 }, { ...JSON.parse(JSON.stringify(was)), keys: 0 });
  some.description.keys.forEach((k, i) => { if (i !== 41 && i !== 3) assert.deepEqual(k, was.keys[i]); });
  assert.equal(some.description.keys[41].colour.cap, "#db7821");
  assert.equal(some.description.keys[3].state, "cap-missing");
});
