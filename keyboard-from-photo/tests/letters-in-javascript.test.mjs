// Pass 2's letters in the browser (app/src/reading/letters.js) do what Python's do: the aligner's heat map and the
// key reader's main legend give PyTorch's answer on fixed inputs (tests/fixtures/pass-two-reference.json, written by
// training/keys/export-js.py); and on the gold photos traced there (pass-two-gold.json, from r7-t15's readings) the
// description expands to the same keys and builds the same case, the layout fits the aligner's marks where Python's
// fit put it, the same letter keys are picked and their reads name the same language. Whether the page's marks and
// reads on the photos themselves match Python's is checked in a browser (Node decodes no JPEG; docs/handoff.md).
// The fit's GPU pass (place-gpu.js) is stood in for by the same separable blur in float32 here (Node has no WebGPU):
// the fit it leads to is Python's.
//
//   node --test keyboard-from-photo/tests/

import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { dirname, join } from "node:path";
import { test } from "node:test";
import { fileURLToPath } from "node:url";
import { buildAll, makeKit, planPassTwo } from "../app/src/building/build-keyboard.js";
import { expand } from "../app/src/building/from-description.js";
import { clearGlints } from "../app/src/building/photo-print.js";
import { accentColours, alignerNet, apply, applyPassTwo, boardCanvas, boardFrame, CANVAS, capBox, cutKey, detectCaseDecals, detectGapDecals, fit, halved, inverse, keyEntries, keysInStrip, keysNet, languageFromLetters, letterKeys, macLayout, mediaRowIcons, peaks, personalColours, sampleStemColour, snap, STRIDE, topRow } from "../app/src/reading/letters.js";
import { modelWeights } from "../app/src/reading/reader-net.js";

const PART = join(dirname(fileURLToPath(import.meta.url)), "..");
const json = (path) => JSON.parse(readFileSync(path, "utf8"));
const MODELS = join(PART, "app", "models", "pass-two");
const load = (name) => {
  const graph = json(join(MODELS, `${name}.json`)), bin = readFileSync(join(MODELS, `${name}.bin`));
  return [graph, modelWeights(graph, bin.buffer.slice(bin.byteOffset, bin.byteOffset + bin.length))];
};
const reference = json(join(PART, "tests", "fixtures", "pass-two-reference.json"));
const gold = json(join(PART, "tests", "fixtures", "pass-two-gold.json"));
const floats = (b64) => new Float32Array(Uint8Array.from(Buffer.from(b64, "base64")).buffer);

test("the aligner gives PyTorch's heat map", () => {
  const [graph, weights] = load("aligner");
  assert.equal(graph.run, reference.aligner.run);
  const [, h, w] = reference.aligner.shape;
  const heat = alignerNet(graph, weights).forward(floats(reference.aligner.input), h, w), want = floats(reference.aligner.heat);
  assert.deepEqual([heat.h, heat.w], reference.aligner.heatShape);
  const worst = Math.max(...want.map((v, i) => Math.abs(v - heat.data[i])));
  assert.ok(worst < 0.05, `heat logits off by ${worst}`);
});

test("the key reader gives PyTorch's main legend", () => {
  const [graph, weights] = load("keys");
  assert.equal(graph.run, reference.keys.run);
  const got = keysNet(graph, weights).forward(floats(reference.keys.input)), want = floats(reference.keys.main);
  assert.equal(got.length, want.length);
  const best = (a) => a.reduce((b, v, i) => (v > a[b] ? i : b), 0);
  assert.equal(best(got), best(want));
  const worst = Math.max(...want.map((v, i) => Math.abs(v - got[i])));
  assert.ok(worst < 0.1, `logits off by ${worst}`);
});

test("a key cut from the half-size copy made round it alone is the one cut from the whole copy", () => {
  let seed = 7;
  const W = 1501, H = 1003, data = Uint8ClampedArray.from({ length: W * H * 4 }, () => ((seed = (seed * 1103515245 + 12345) % 2 ** 31) >> 16) & 255);
  const picture = { width: W, height: H, data, step: 4 };
  const back = [[2.6, 0.1, 40], [-0.05, 2.4, 25], [0.0001, 0, 1]];         // board px -> photo px, a little turned
  const lazy = halved(picture), whole = halved(picture).whole();
  for (const box of [[100, 80, 180, 150], [300, 200, 420, 300], [10, 330, 90, 400]]) {
    assert.deepEqual(cutKey(picture, back, box, () => lazy), cutKey(picture, back, box, () => whole));
  }
  assert.ok(lazy.data.some((v, i) => v !== whole.data[i]), "the lazy copy was made whole");
});

// place-gpu.js's shaders in float32: each scale's mark-key pairs counted on its wrapped grid, blurred along the
// rows, then the columns (wrapping), and each block of 256 cells' highest value.
const gpuInFloat32 = {
  calls: 0,
  async maxima([ny, nx], kernel, marks, scales) {
    this.calls++;
    const k = Float32Array.from(kernel), r = (k.length - 1) / 2, n = nx * ny;
    return scales.map((keys) => {
      const a = new Float32Array(n), b = new Float32Array(n);
      for (const [mx, my] of marks) for (const [kx, ky] of keys) a[(((my - ky) % ny + ny) % ny) * nx + (((mx - kx) % nx + nx) % nx)]++;
      for (let i = 0; i < n; i++) {
        const x = i % nx;
        let s = 0;
        for (let d = 0; d <= 2 * r; d++) s = Math.fround(s + Math.fround(a[i - x + ((x + nx + d - r) % nx)] * k[d]));
        b[i] = s;
      }
      const blocks = new Float32Array(n / 256);
      for (let i = 0; i < n; i++) {
        const y = Math.floor(i / nx), x = i % nx;
        let s = 0;
        for (let d = 0; d <= 2 * r; d++) s = Math.fround(s + Math.fround(b[((y + ny + d - r) % ny) * nx + x] * k[d]));
        if (s > blocks[i >> 8]) blocks[i >> 8] = s;
      }
      return blocks;
    });
  },
};

test("on the traced gold photos: the same keys, case, fit, letter keys and language", async () => {
  const L = join(PART, "description", "layouts");
  const kit = await makeKit({ profiles: json(join(PART, "description", "keycap-profiles.json")), mechanisms: json(join(PART, "description", "mechanisms.json")),
    layouts: json(join(L, "layouts.json")), legends: json(join(L, "legends.json")), products: json(join(L, "products.json")) });
  for (const p of gold.photos) {
    const [full] = expand(p.description, kit.library);
    const keys = keyEntries(full.keys);
    assert.deepEqual(keys.map((k) => [k.index, k.u, k.layoutMain, k.state]), p.keys.map((k) => [k.index, k.u, k.layoutMain, k.state]), p.photo);
    keys.forEach((k, i) => k.centreU.forEach((v, a) => assert.ok(Math.abs(v - p.keys[i].centreU[a]) < 1e-3, p.photo)));
    const { built } = await buildAll(p.description, kit, { desk: false });
    assert.deepEqual([built.parts.case.widthMm, built.parts.case.depthMm].map((v) => +v.toFixed(3)), p.case, p.photo);

    const cornersPx = p.corners.map(([x, y]) => [x * p.size[0], y * p.size[1]]);
    const frame = boardFrame(cornersPx, p.case), placed = keys.filter((k) => k.state !== "empty");
    const [g, share] = await fit(p.marks, placed.map((k) => k.centreU), frame.pxPerMm);
    assert.ok(g && p.fit, p.photo);
    const [onGpu, gpuShare] = await fit(p.marks, placed.map((k) => k.centreU), frame.pxPerMm, { gpu: gpuInFloat32 });
    assert.deepEqual([onGpu, gpuShare], [g, share], `${p.photo}: the fit through the GPU's pass`);
    const off = Math.max(...apply(g, placed.map((k) => k.centreU)).map((q, i) => Math.hypot(q[0] - apply(p.fit, [placed[i].centreU])[0][0], q[1] - apply(p.fit, [placed[i].centreU])[0][1])));
    assert.ok(off < 1, `${p.photo}: the fit is ${off.toFixed(2)} px from Python's`);
    assert.ok(Math.abs(share - p.share) < 1e-9, p.photo);

    const letters = letterKeys(keys), offsets = snap(g, placed.map((k) => k.centreU), p.marks, frame.pxPerMm), back = inverse(frame.hu);
    assert.deepEqual(letters.map((k) => k.index), p.letters.map((k) => k.index), p.photo);
    letters.forEach((k, n) => {
      const [x0, y0, x1, y1] = capBox(g, k.u, offsets[placed.indexOf(k)]);
      const quad = apply(back, [[x0, y0], [x1, y0], [x1, y1], [x0, y1]]);
      quad.forEach((q, c) => assert.ok(Math.hypot(q[0] - p.letters[n].fitQuad[c][0], q[1] - p.letters[n].fitQuad[c][1]) < 1, `${p.photo}: key ${k.layoutMain}`));
    });
    const read = letters.map((k, n) => ({ ...k, read: { main: p.letters[n].main } }));
    assert.equal(languageFromLetters(read), p.lettersSay, p.photo);
  }
  assert.equal(gpuInFloat32.calls, 2 * gold.photos.length);
});

test("a full-size Mac read as the PC board is told by where its caps lie; a PC board, also one that is nearly Apple's, is not", async () => {
  const L = join(PART, "description", "layouts");
  const kit = await makeKit({ profiles: json(join(PART, "description", "keycap-profiles.json")), mechanisms: json(join(PART, "description", "mechanisms.json")),
    layouts: json(join(L, "layouts.json")), legends: json(join(L, "legends.json")), products: json(join(L, "products.json")) });
  const [{ description: read }] = gold.photos;
  const described = { ...read, keys: undefined, keysMode: undefined, legends: { ...read.legends, language: "sv" },
    layout: { ...read.layout, ref: "qmk:fullsize_iso", standard: "iso", form: "fullsize" } };
  const plan = await planPassTwo(described, kit), placed = keyEntries(plan.keys).filter((k) => k.state !== "empty");
  assert.deepEqual(plan.alternatives.map((a) => a.ref), ["magic-keyboard", "aluminium", "white"].map((n) => `catalog:apple-${n}-numpad-iso`));
  assert.deepEqual((await planPassTwo({ ...described, layout: { ...described.layout, ref: "qmk:tkl_f13_iso" } }, kit)).alternatives, []);

  // a photo of a board: a light speck where the aligner would mark a cap, and a heat map that is its light
  const told = async (centresMm, caseMm, asked) => {
    const scale = 1600 / caseMm[0], W = 1640, H = Math.round(caseMm[1] * scale) + 40, data = new Uint8ClampedArray(W * H * 4).fill(128);
    for (const [cx, cy] of centresMm) {
      for (let y = -12; y <= 12; y++) for (let x = -12; x <= 12; x++) {
        const i = ((Math.round(cy * scale) + 20 + y) * W + Math.round(cx * scale) + 20 + x) * 4;
        data.fill(Math.max(128, 255 - 10 * Math.hypot(x, y)), i, i + 3);
      }
    }
    const picture = { width: W, height: H, data, step: 4 }, corners = [[20, 20], [W - 20, 20], [W - 20, H - 20], [20, H - 20]];
    const heat = async (tensor) => {
      const w = CANVAS[0] / STRIDE, h = CANVAS[1] / STRIDE, data = new Float32Array(w * h), grey = tensor[tensor.length / 3 - 1];
      for (let y = 0; y < h; y++) for (let x = 0; x < w; x++) {
        for (let j = 0; j < STRIDE; j++) for (let i = 0; i < STRIDE; i++) data[y * w + x] += tensor[(y * STRIDE + j) * CANVAS[0] + x * STRIDE + i] - grey;
      }
      const high = data.reduce((m, v) => Math.max(m, v), 0);
      return { w, h, data: data.map((v) => 12 * v / high - 6) };
    };
    const frame = boardFrame(corners, plan.caseMm), marks = peaks(await heat(boardCanvas(picture, frame)));
    const mm = frame.pxPerMm, g = [[19.05 * mm, 0, frame.rect[0][0] - plan.extentU[0] * 19.05 * mm], [0, 19.05 * mm, frame.rect[0][1] - plan.extentU[1] * 19.05 * mm], [0, 0, 1]];
    const at = apply(g, placed.map((k) => k.centreU)), share = at.filter((q) => marks.some((m) => Math.hypot(m[0] - q[0], m[1] - q[1]) < 0.3 * 19.05 * mm)).length / at.length;
    return [await macLayout({ heat, place: null }, picture, corners, frame, marks, [asked], placed, g, share), share];
  };
  const inMm = (p) => keyEntries(p.keys).filter((k) => k.state !== "empty").map((k) => ({ ...k, mm: [(k.centreU[0] - p.extentU[0]) * 19.05, (k.centreU[1] - p.extentU[1]) * 19.05] }));
  const [magic, aluminium] = plan.alternatives, centres = (p) => inMm(p).map((k) => k.mm);
  const [none, whole] = await told(centres(plan), plan.caseMm, aluminium);
  assert.ok(whole > 0.95, `the PC board's caps are found where they are (${whole})`);
  assert.equal(none, null, "the PC board");
  assert.equal((await told(centres(aluminium), aluminium.caseMm, aluminium))[0]?.ref, aluminium.ref);
  const pad = inMm(magic).filter((k) => k.role === "numpad" && /^[-+]$/.test(k.layoutMain)), one = [0, 1].map((a) => (pad[0].mm[a] + pad[1].mm[a]) / 2);
  assert.equal(pad.length, 2);
  const tall = inMm(magic).filter((k) => !pad.some((p) => p.index === k.index)).map((k) => k.mm);
  assert.equal((await told([...tall, one], magic.caseMm, magic))[0], null, "Apple's all but the numpad's plus");

  const { description: mac, changed } = applyPassTwo(described, { layoutRef: "catalog:apple-aluminium-numpad-iso" }, expand, kit.library);
  assert.ok(changed);
  const legends = expand(mac, kit.library)[0].keys.map((k) => k.legend?.main);
  for (const want of ["⌘", "⌥"]) assert.ok(legends.some((l) => l?.includes(want)), want);
  assert.ok(!legends.some((l) => /⊞|Alt Gr|Win/.test(l ?? "")));
});

test("exported keys model outputs all 6 personal heads and pass-2 magic builds stickers, personal colours, stem colour, decals and photo skin", async () => {
  const [graph, weights] = load("keys");
  const net = keysNet(graph, weights);
  const res = net.heads(net.features(floats(reference.keys.input)));
  assert.match(res.cap, /^#[0-9a-f]{6}$/);
  assert.match(res.legendColour, /^#[0-9a-f]{6}$/);
  assert.equal(res.state.length, 4);
  assert.equal(res.marks.length, 6);
  assert.equal(res.worn.length, 2);
  assert.equal(res.kind.length, 3);

  // Legacy accentColours still works
  const reads = Object.fromEntries([...Array(12).keys()].map((i) => [i, i < 2 ? "#d83020" : "#3a3d42"]));
  const acc = accentColours(reads, "#42454a");
  assert.deepEqual(Object.keys(acc), ["0", "1"]);
  assert.match(acc[0], /^#[0-9a-f]{6}$/);

  // personalColours detects single Esc accent + high-contrast white swap + custom legend ink (Oblivion style)
  const fakeEntries = [...Array(20).keys()].map((i) => ({ index: i, role: i < 12 ? "alpha" : "modifier" }));
  const capMap = Object.fromEntries(fakeEntries.map(({ index: i }) => [i, i === 0 ? "#e03020" : i === 1 ? "#f2f2f2" : "#222428"]));
  const legMap = Object.fromEntries(fakeEntries.map(({ index: i }) => [i, i === 12 ? "#35d050" : "#e8e8e8"]));
  const pc = personalColours(capMap, legMap, fakeEntries, "#222428", "#26282c");
  assert.ok(pc.caps[0], "single red Esc accent detected");
  assert.ok(pc.caps[1], "high-contrast white cap on black board detected");
  assert.equal(pc.caps[2], undefined, "normal alpha cap untouched");
  assert.ok(pc.legends[12], "vivid green modifier legend colour detected");

  // personalColours preserves bright pastel Pass-1 sets (e.g. mint Varmilo) & lifts low-contrast grey legends,
  // while still refining washed-out grey Pass-1 modifiers into vivid teal (e.g. Keychron Q6).
  const mintCaps = Object.fromEntries(fakeEntries.map(({ index: i }) => [i, i < 12 ? "#43b44e" : "#50c056"]));
  const mintLegs = Object.fromEntries(fakeEntries.map(({ index: i }) => [i, "#2b302e"]));
  const pcMint = personalColours(mintCaps, mintLegs, fakeEntries, "#99c8b1", "#7fbaa8", "#797b7f");
  assert.equal(pcMint.refinedAlpha, null, "bright pastel mint alpha preserved");
  assert.equal(pcMint.refinedMod, null, "bright pastel mint modifier preserved");
  assert.equal(pcMint.refinedLegend, "#2b302e", "low-contrast grey legend upgraded to readable dark legend");
  const tealCaps = Object.fromEntries(fakeEntries.map(({ index: i }) => [i, i < 12 ? "#222726" : "#26645a"]));
  const pcTeal = personalColours(tealCaps, mintLegs, fakeEntries, "#222726", "#444e50", "#e6e5e7");
  assert.equal(pcTeal.refinedMod, "#26645a", "washed-out grey modifier still refined to vivid teal");

  // Glare on black letters is no cap of its own (the other letters' lightness runs up to it); a lighter cap apart is.
  const dark = [...Array(40).keys()].map((i) => ({ index: i, role: "alpha", u: [i % 10, Math.floor(i / 10), 1, 1] }));
  const grey = (v) => `#${v.toString(16).padStart(2, "0").repeat(3)}`;
  const glare = Object.fromEntries(dark.map((k) => [k.index, grey(k.index < 20 ? 50 : 50 + (k.index - 19) * 7)]));
  assert.deepEqual(personalColours(glare, {}, dark, "#2c2c2e", "#2c2c2e").caps, {});
  assert.deepEqual(Object.keys(personalColours({ ...Object.fromEntries(dark.map((k) => [k.index, grey(50)])), 7: grey(225) }, {}, dark, "#2c2c2e", "#2c2c2e").caps), ["7"]);

  // Three keys whose faces are one strong colour in the photo become caps though the key reader saw them neutral
  // (orange caps under clear shells); two do not, and nothing changes without faces.
  const faceOf = (orange) => Object.fromEntries(dark.map((k) => [k.index, k.index < orange ? [0.9, 0.45, 0.1] : [0.2, 0.2, 0.2]]));
  const evenCaps = Object.fromEntries(dark.map((k) => [k.index, grey(50)]));
  const under = personalColours(evenCaps, {}, dark, "#323232", "#323232", null, faceOf(3)).caps;
  assert.deepEqual(Object.keys(under), ["0", "1", "2"]);
  assert.equal(under[0], "#e6731a");
  assert.deepEqual(personalColours(evenCaps, {}, dark, "#323232", "#323232", null, faceOf(2)).caps, {});

  // Two grey tones: the numpad's digits have one tone, told by their faces, also where the key reader splits them; a lamp
  // over half the board moves no key, and an F-row in two colours by turns stays so.
  const pad = [...Array(60).keys()].map((i) => i < 40 ? { index: i, role: "alpha", u: [1 + i % 10, 1 + Math.floor(i / 10), 1, 1], layoutMain: "x" }
    : i < 46 ? { index: i, role: "modifier", u: [i % 2 ? 11 : 0, 1 + (i - 40) / 2, 1, 1], layoutMain: "m" }
    : i < 50 ? { index: i, role: "function", u: [i - 44, 0, 1, 1], layoutMain: `F${i - 45}` } : { index: i, role: "numpad", u: [13 + i % 3, 1 + Math.floor((i - 50) / 3), 1, 1], layoutMain: String(i - 50) });
  const lamp = (k) => 0.6 + 0.03 * k.u[0], tone = (k, dark) => [0.8, 0.8, 0.78].map((v) => v * lamp(k) * (dark ? 0.6 : 1));
  const isDark = (k) => k.role === "modifier" || (k.role === "function" && k.index % 2 === 1);
  const padFaces = Object.fromEntries(pad.map((k) => [k.index, tone(k, isDark(k))]));
  const padReads = Object.fromEntries(pad.map((k) => [k.index, grey(isDark(k) || (k.role === "numpad" && k.index % 2) ? 140 : 215)]));
  const padCaps = personalColours(padReads, {}, pad, "#d7d7d7", "#8c8c8c", null, padFaces).caps;
  assert.deepEqual(Object.keys(padCaps).map(Number), [46, 48, ...Array(10).keys()].map((v, i) => i < 2 ? v : v + 50));
  assert.ok(Object.values(padCaps).every((hex) => hex === "#d7d7d7"));
  // Accents of nearly one colour are one colour.
  const cyan = personalColours(Object.fromEntries(fakeEntries.map(({ index: i }) => [i, i === 0 ? "#26a0b6" : i >= 14 && i < 18 ? "#50bfc7" : "#d8d8d8"])), {}, fakeEntries, "#d8d8d8", "#d8d8d8").caps;
  assert.equal(new Set(Object.values(cyan)).size, 1);

  // Modifiers the first reading left grey-blue, strong blue to the key reader and in the photo beside white letters.
  const twoTone = Object.fromEntries(fakeEntries.map(({ index: i }) => [i, i < 12 ? "#e8e8ea" : "#108ad4"]));
  const blueFaces = Object.fromEntries(fakeEntries.map(({ index: i }) => [i, i < 12 ? [0.9, 0.9, 0.91] : [0.1, 0.5, 0.8]]));
  assert.equal(personalColours(twoTone, {}, fakeEntries, "#dee5e8", "#80a7ba", null, blueFaces).refinedMod, "#108ad4");
  const greyFaces = Object.fromEntries(fakeEntries.map(({ index: i }) => [i, [0.9, 0.9, 0.91]]));
  assert.equal(personalColours(twoTone, {}, fakeEntries, "#dee5e8", "#80a7ba", null, greyFaces).refinedMod, null);

  // A space bar read between the groups whose face is the letters' takes their colour; a blue numpad read dark grey takes
  // its faces' blue, and the letters' colour where its faces are theirs.
  const three = [...[...Array(20).keys()].map(() => "alpha"), ...Array(6).fill("modifier"), "space", ...Array(8).fill("numpad")].map((role, index) => ({ index, role, u: [index % 10, Math.floor(index / 10), 1, 1] }));
  const q6Caps = Object.fromEntries(three.map((k) => [k.index, { alpha: "#252629", modifier: "#267979", space: "#3c3f51", numpad: "#36383e" }[k.role]]));
  const q6Faces = (numpad) => Object.fromEntries(three.map((k) => [k.index, { alpha: [0.18, 0.19, 0.27], modifier: [0.17, 0.5, 0.58], space: [0.19, 0.21, 0.3], numpad }[k.role]]));
  const q6 = personalColours(q6Caps, {}, three, "#222726", "#444e50", null, q6Faces([0.31, 0.4, 0.52])).caps;
  assert.equal(q6[26], "#222726");
  assert.deepEqual([27, 34].map((i) => q6[i]), ["#4f6685", "#4f6685"]);
  assert.equal(personalColours(q6Caps, {}, three, "#222726", "#444e50", null, q6Faces([0.18, 0.19, 0.27])).caps[27], "#222726");

  // A cap of its own that the photo contradicts is dropped (a white space bar read black); one it shows stays.
  const whites = [...[...Array(20).keys()].map(() => "alpha"), ...Array(8).fill("modifier"), "space"].map((role, index) => ({ index, role, u: [index % 10, Math.floor(index / 10), 1, 1] }));
  const spaceRead = Object.fromEntries(whites.map((k) => [k.index, k.role === "space" ? "#2a2a2c" : "#e6e6e6"]));
  const whiteFaces = (space) => Object.fromEntries(whites.map((k) => [k.index, k.role === "space" ? space : [0.88, 0.88, 0.88]]));
  assert.deepEqual(personalColours(spaceRead, {}, whites, "#e6e6e6", "#e6e6e6", null, whiteFaces([0.9, 0.9, 0.9])).caps, {});
  assert.deepEqual(Object.keys(personalColours(spaceRead, {}, whites, "#e6e6e6", "#e6e6e6", null, whiteFaces([0.17, 0.17, 0.18])).caps), ["28"]);

  // Real MX stem sampling on a missing-key crop
  const blueCrop = new Float32Array(3 * 96 * 96);
  for (let i = 0; i < 96 * 96; i++) { blueCrop[i] = 0.14; blueCrop[96 * 96 + i] = 0.46; blueCrop[2 * 96 * 96 + i] = 0.80; }
  assert.equal(sampleStemColour(blueCrop), "#2574c4");

  // Case bezel sticker detection
  const flatW = 200, flatH = 100, flat = new Uint8ClampedArray(flatW * flatH * 3);
  for (let i = 0; i < flatW * flatH; i++) { flat[i * 3] = 35; flat[i * 3 + 1] = 35; flat[i * 3 + 2] = 38; }
  for (let y = 10; y < 22; y++) for (let x = 20; x < 44; x++) { const p = (y * flatW + x) * 3; flat[p] = 240; flat[p + 1] = 200; flat[p + 2] = 40; }
  const decals = detectCaseDecals(flat, flatW, flatH, [[0, 0], [flatW, 0], [flatW, flatH], [0, flatH]], 1.0, [200, 100], [[10, 35, 190, 90]]);
  assert.equal(decals.length, 1);
  assert.equal(decals[0].kind, "sticker");

  // A print between the keys (two letters make one); ink that runs into a key is a shadow. 4 px per mm, keys to the left.
  const gapFlat = new Uint8ClampedArray(800 * 400 * 3).fill(225);
  const block = (x0, y0, x1, y1, v) => { for (let y = y0; y < y1; y++) gapFlat.fill(v, (y * 800 + x0) * 3, (y * 800 + x1) * 3); };
  for (let i = 0; i < 4; i++) block(580 + i * 20, 250, 592 + i * 20, 282, 60);
  block(500, 120, 540, 150, 60);
  const keyU = { u: [1, 1, 5, 3], index: 0 }, box = [[76, 76, 500, 324]];
  const prints = detectGapDecals(gapFlat, 800, 400, [[0, 0], [800, 0], [800, 400], [0, 400]], 4, [200, 100], box, [0, 0, 10.5, 5.25], [keyU], ([x, y]) => [x / 4 / 19.05, y / 4 / 19.05]);
  assert.equal(prints.length, 1, "one print, and no shadow beside the key");
  assert.equal(prints[0].kind, "logo");
  assert.ok(Math.abs(prints[0].atMm[0] - 154) < 1.5 && Math.abs(prints[0].atMm[1] - 33.5) < 1.5, `the print at ${prints[0].atMm}`);

  // Media row icons (port of media_row.py)
  const entries = [1, 2, 3].map((n, i) => ({ index: i, layoutMain: `F${n}` }));
  const media = mediaRowIcons(entries, { 0: { "☼": 0.25 }, 1: { "☀": 0.30 }, 2: {} });
  assert.equal(media[0], "☼");
  assert.equal(media[1], "☀");
  assert.equal(media[2], "⧉");

  // applyPassTwo + homography photoCamera + full-colour photoPatch skinning build a real textured GLB
  const L = join(PART, "description", "layouts");
  const kit = await makeKit({ profiles: json(join(PART, "description", "keycap-profiles.json")), mechanisms: json(join(PART, "description", "mechanisms.json")),
    layouts: json(join(L, "layouts.json")), legends: json(join(L, "legends.json")), products: json(join(L, "products.json")) });
  const base = { schema: "keyboard/1", layout: { ref: "qmk:75_iso", standard: "iso" }, keycaps: { profile: "cherry", legends: { language: "sv-SE" }, colourway: { alpha: { cap: "#3a3d42", legend: "#f0f0f0" } } } };
  const cam = { type: "homography", g: [[20, 0, 20], [0, 20, 20], [0, 0, 1]], back: [[1, 0, 0], [0, 1, 0], [0, 0, 1]], extentU: [-0.5, -0.5, 16.5, 6.5], pitchMm: 19.05, imagePx: [400, 200], keyOffsets: {} };
  const { description: patched, changed, needsPhoto, summary } = applyPassTwo(base, {
    accents: { 0: "#e05a2b", 6: "#e8d820" }, legendColours: { 3: "#35d050" },
    personal: { 4: { kind: "sticker", p: 0.9, photoPrint: "full" }, 5: { kind: "custom", p: 0.85, photoPrint: "full" } },
    mediaIcons: { 1: "☼" }, missing: { 2: "cap-missing" }, stemColour: "#2574c4",
    caseDecals: [{ kind: "sticker", atMm: [25, 120], sizeMm: [14, 10] }],
    halfRow: { y: 0, due: true }, camera: cam,
  }, expand, kit.library);
  assert.equal(changed, true);
  assert.equal(needsPhoto, true);
  assert.match(summary, /egna färg|klistermärke/);
  assert.equal(patched.keys[0].colour.cap, "#e05a2b");
  assert.equal(patched.keys[6].colour.cap, "#e8d820");
  assert.equal(patched.keys[6].colour.legend, "#1e2022", "bright yellow accent on dark board flips white legend to crisp dark");
  assert.equal(patched.keys[0].h, 0.5);
  assert.equal(patched.keys[1].legend.main, "☼");
  assert.equal(patched.keys[1].legend.layout, "fkey");
  assert.equal(patched.keys[2].state, "cap-missing");
  assert.equal(patched.switches.stemColour, "#2574c4");
  assert.equal(patched.keys[3].colour.legend, "#35d050");
  assert.equal(patched.keys[4].photoPrint, "full");
  assert.equal(patched.case.decals.length, 1);

  // Build real GLB with homography photoCamera and synthetic photo -> skinImage + photo material exist!
  const synPhoto = { width: 400, height: 200, data: new Uint8Array(400 * 200 * 3).fill(180) };
  const built = await buildAll(patched, kit, { desk: false, compact: true, photo: synPhoto, camera: cam });
  assert.ok(built.built.parts.skins.length >= 2, "full-colour photo skin created for sticker + custom cap");
  assert.ok(built.built.parts.skinImage, "skin atlas generated");
  assert.ok(built.glb.byteLength > 20000);

  // Hardcoded library keycap colours (e.g. brown catalog:commodore-64) yield to light-keycap photo
  // variants (Commodore SX-64), and unreadable dark-on-dark base colourways flip legend contrast.
  const sx64 = {
    schema: "keyboard/1",
    layout: { ref: "catalog:commodore-64", standard: "none" },
    keycaps: { profile: "oem", colourway: { alpha: { cap: "#e2e2df", legend: "#242424" }, modifier: { cap: "#a8a8a5", legend: "#242424" } } },
  };
  const { description: sxOut, changed: sxChanged } = applyPassTwo(sx64, {}, expand, kit.library);
  assert.equal(sxChanged, true);
  const alphaKey = sxOut.keys.find((k) => k.role === "alpha");
  const f1Key = sxOut.keys.find((k) => /^f\s*1$/i.test(k.legend?.main ?? ""));
  assert.ok(f1Key, "found f1 key in catalog:commodore-64");
  assert.equal(alphaKey.colour?.cap, undefined, "hardcoded brown C64 alpha cap stripped so white SX-64 colourway applies");
  assert.equal(f1Key.colour?.cap, undefined, "hardcoded tan C64 F-key stripped so grey SX-64 modifier colourway applies");

  const darkOnDark = {
    schema: "keyboard/1",
    layout: { ref: "qmk:60_ansi", standard: "ansi" },
    keycaps: { profile: "cherry", colourway: { alpha: { cap: "#28221c", legend: "#202020" } } },
  };
  const { description: contrastOut, changed: contrastChanged } = applyPassTwo(darkOnDark, {}, expand, kit.library);
  assert.equal(contrastChanged, true);
  assert.equal(contrastOut.keycaps.colourway.alpha.legend, "#f2f2f0", "dark-on-dark base colourway flips to readable light legend");
});

test("the photo's own F-row in a strip of case above the layout's is found, plain case and whole-strip print are not", () => {
  const spans = Array.from({ length: 13 }, (_, i) => [i * 1.1, i * 1.1 + 1]);
  // Case at 0.8, keys darker from v = -0.4 downwards (v downwards, the strip is -2 .. 0), with gaps between them.
  const keys = (u, v) => (v < -0.4 ? 0.8 : u - Math.floor(u / 1.1) * 1.1 <= 1 ? 0.3 : 0.8);
  const top = keysInStrip(keys, spans, -2, 0);
  assert.ok(top != null && Math.abs(top + 0.4) <= 0.06, `keys begin at ${top}`);
  assert.equal(keysInStrip(() => 0.8, spans, -2, 0), null, "plain case");
  assert.equal(keysInStrip(keys, spans.slice(0, 5), -2, 0), null, "too few keys to tell");
  const logo = (u, v) => (u > 1 && u < 3 && v > -0.6 ? 0.2 : 0.8);
  assert.equal(keysInStrip(logo, spans, -2, 0), null, "a logo is not a row of keys");
});

test("a rough case's glints are cleared from its print; a logo, lone lamps and dark text stay", () => {
  const w = 400, h = 100, k = 4, kase = [20, 20, 20];
  const picture = () => {
    const data = new Uint8ClampedArray(w * h * 4);
    const box = (x0, y0, x1, y1, v, a = 255) => { for (let y = y0; y < y1; y++) for (let x = x0; x < x1; x++) data.set([v, v, v, a], (y * w + x) * 4); };
    return { data, box, shown: (x0, y0, x1, y1) => { let n = 0; for (let y = y0; y < y1; y++) for (let x = x0; x < x1; x++) n += data[(y * w + x) * 4 + 3] > 0; return n; } };
  };
  const p = picture();
  p.box(20, 20, 80, 40, 220);                                              // a logo, 15 x 5 mm
  for (let i = 0; i < 8; i++) for (let j = 0; j < 5; j++) p.box(150 + i * 9, 20 + j * 9, 152 + i * 9, 22 + j * 9, 200);   // glitter
  p.box(380, 20, 383, 23, 240);                                            // one lamp far from it
  clearGlints(p.data, w, h, k, 10, kase);
  assert.equal(p.shown(20, 20, 80, 40), 60 * 20, "the logo is whole");
  assert.equal(p.shown(140, 10, 240, 70), 0, "the glitter is gone");
  assert.equal(p.shown(375, 15, 390, 30), 9, "the lamp stays");
  const q = picture();
  for (let i = 0; i < 8; i++) for (let j = 0; j < 5; j++) q.box(150 + i * 9, 20 + j * 9, 152 + i * 9, 22 + j * 9, 10);
  clearGlints(q.data, w, h, k, 10, [200, 200, 200]);
  assert.equal(q.shown(0, 0, w, h), 8 * 5 * 4, "small dark print on a light case stays");
  const r = picture();
  r.box(0, 96, 300, 100, 200);                                             // the edge of the keys' well, 1 mm along the front
  clearGlints(r.data, w, h, k, 10, kase);
  assert.equal(r.shown(0, 0, w, h), 0, "the rim is gone");
});

test("cream letters read white keep their cream beside cold modifiers, and a warm light makes none", () => {
  const keys = Array.from({ length: 40 }, (_, index) => ({ index, role: index < 28 ? "alpha" : "modifier" }));
  const caps = Object.fromEntries(keys.map(({ index: i }) => [i, i < 28 ? "#cfcac2" : "#3e5867"]));
  const facesOf = (alpha, mod) => Object.fromEntries(keys.map(({ index: i }) => [i, (i < 28 ? alpha : mod).map((v) => v / 255)]));
  const read = (alpha, mod) => personalColours(caps, {}, keys, "#e7e8e8", "#527488", null, facesOf(alpha, mod)).refinedAlpha;
  assert.equal(read([244, 237, 207], [161, 176, 192]), "#efe8cb");
  assert.equal(read([244, 237, 207], [176, 168, 150]), null);
});
