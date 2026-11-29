// What people put on their own keyboards (training/synth/personalise.py) is drawn by the builder from
// keyboard/1 alone: a custom legend in another typeface and an icon change the cap's cell in the atlas
// (and only with the custom caps' fonts loaded; without them the board still builds), a sticker with
// a picture differs from a plain one, a case sticker is drawn on its paper, an artisan stands taller
// than the caps round it, a cap from another set takes that set's profile, and every name the fonts'
// icon table lists is a glyph its font has. The fonts' record names every font file there is.
//
//   node --test keyboard-from-photo/tests/personal-things.test.mjs

import { capTop, keycapL, lShape } from "../app/src/building/model.js";
import { facePxPerMm, layoutAtlas, PAD, PX_PER_MM } from "../app/src/building/legends.js";
import { holeEdges, Mesh, strips } from "../app/src/building/shapes.js";
import assert from "node:assert/strict";
import { readdirSync, readFileSync } from "node:fs";
import { dirname, join } from "node:path";
import { test } from "node:test";
import { fileURLToPath } from "node:url";
import { buildAll, FAMILY_FILES, FONT_FILES, ICON_FILES, makeKit } from "../app/src/building/build-keyboard.js";
import { readFont } from "../app/src/building/raster.js";

const PART = join(dirname(fileURLToPath(import.meta.url)), "..");
const FONTS = join(PART, "app", "src", "building", "data", "fonts");
const LAYOUTS = join(PART, "description", "layouts");
const json = (path) => JSON.parse(readFileSync(path, "utf8"));
const bytes = (path) => { const b = readFileSync(path); return b.buffer.slice(b.byteOffset, b.byteOffset + b.length); };
const tables = { profiles: json(join(PART, "description", "keycap-profiles.json")), mechanisms: json(join(PART, "description", "mechanisms.json")),
  layouts: json(join(LAYOUTS, "layouts.json")), legends: json(join(LAYOUTS, "legends.json")) };
const fonts = () => FONT_FILES.map((f) => bytes(join(FONTS, f)));
const files = (o) => Object.fromEntries(Object.entries(o).map(([k, f]) => [k, bytes(join(FONTS, f))]));
const extra = () => ({ families: files(FAMILY_FILES), icons: files(ICON_FILES), names: json(join(FONTS, "icons.json")) });

const board = (keys, decals = []) => ({ schema: "keyboard/1", id: "personal", layout: { standard: "iso", ref: "qmk:60_iso" },
  keycaps: { profile: "cherry", legends: { language: "sv-SE" } }, case: { colour: "#303030", decals }, keysMode: "patch", keys });

test("custom legends, icons and stickers change the cap's print; without the extra fonts it still builds", async () => {
  const kit = await makeKit({ ...tables, fonts: fonts(), extra: extra() });
  const plain = await buildAll(board([]), kit, { desk: false });
  const custom = board([{ iso: "D01", legend: { main: "", shift: "", glyphs: [{ text: "GG", font: "script", size: "large" }] }, capSwap: { kind: "other-set" } },
    { iso: "D02", legend: { main: "", glyphs: [{ icon: "skull", size: "large" }] } },
    { iso: "C01", legend: { glyphs: [{ icon: "heart", pos: "bottom-right", size: "small", colour: "#e02020" }] } },
    { iso: "C02", marks: [{ kind: "sticker", icon: "rocket", colour: "#ffffff", ink: "#c02020", size: 0.8, shape: "round" }] },
    { iso: "C03", legend: { font: "pixel" } }],
  [{ kind: "sticker", atMm: [40, 6], sizeMm: [16, 10], icon: "cat", background: "#f0c020" }]);
  const drawn = await buildAll(custom, kit, { desk: false });
  assert.notDeepEqual(Buffer.from(drawn.atlasPng), Buffer.from(plain.atlasPng), "the personal print shows in the atlas");
  assert.equal(drawn.built.atlas.faces.filter((f) => f.decal).length, 1, "the case sticker has its cell");
  const without = await buildAll(custom, await makeKit({ ...tables, fonts: fonts() }), { desk: false });
  assert.notDeepEqual(Buffer.from(without.atlasPng), Buffer.from(drawn.atlasPng), "without the extra fonts the icons are left out");
  assert.equal(without.built.mesh.count, drawn.built.mesh.count, "the same triangles either way");
});

test("an artisan stands above its neighbours, and a cap from another set has its profile", async () => {
  const kit = await makeKit({ ...tables, fonts: null });
  const top = (built, i) => Math.max(...built.mesh.p.filter((_, n) => n % 3 === 2 && built.mesh.k[Math.floor(n / 9)] === i));
  for (const shape of ["dome", "block", "cylinder", "gem"]) {
    const { built, ref } = await buildAll(board([{ iso: "D05", artisan: { shape }, colour: { cap: "#30a0d0" }, capSwap: { kind: "artisan" } }]), kit, { desk: false });
    const at = (iso) => ref.keyboard.keys.findIndex((k) => k.iso === iso);
    assert.ok(top(built, at("D05")) > top(built, at("D04")) + 2, `${shape}: taller than the cap beside it`);
  }
  const { built, ref } = await buildAll(board([{ iso: "D05", profile: "sa" }]), kit, { desk: false });
  const at = (iso) => ref.keyboard.keys.findIndex((k) => k.iso === iso);
  assert.ok(top(built, at("D05")) > top(built, at("D04")) + 1, "an SA cap on a Cherry board stands taller");
});

test("every icon name is a glyph of its font, and the fonts' record lists every font file", () => {
  const icons = json(join(FONTS, "icons.json")).icons;
  const read = Object.fromEntries(Object.entries(ICON_FILES).map(([k, f]) => [k, readFont(bytes(join(FONTS, f)))]));
  const text = FONT_FILES.map((f) => readFont(bytes(join(FONTS, f))));
  for (const [name, [font, cp]] of Object.entries(icons)) {
    assert.ok(font === "text" ? text.some((f) => f.chars.has(cp)) : read[font].chars.has(cp), `${name}: no glyph in ${font}`);
  }
  const listed = json(join(FONTS, "sources.json")).fonts.map((f) => f.file).sort();
  assert.deepEqual(listed, readdirSync(FONTS).filter((f) => f.endsWith(".ttf")).sort());
  for (const f of Object.values(FAMILY_FILES)) assert.ok(listed.includes(f), f);
});

test("a turned key's hole in the case lies inside its turned outline", () => {
  const turn = (a) => ([x, y]) => [x * Math.cos(a) - y * Math.sin(a), x * Math.sin(a) + y * Math.cos(a)];
  for (const deg of [0, 5, 15, -30, 45]) {
    const ring = [[-9, -18], [9, -18], [9, 18], [-9, 18]].map(turn(deg * Math.PI / 180));
    const inside = (x, y) => { const [lx, ly] = turn(-deg * Math.PI / 180)([x, y]); return Math.abs(lx) <= 9 + 1e-6 && Math.abs(ly) <= 18 + 1e-6; };
    let area = 0;
    for (const [x0, y0, x1, y1] of strips(ring, 1.2)) {
      for (const [x, y] of [[x0, y0], [x1, y0], [x1, y1], [x0, y1]]) assert.ok(inside(x, y), `${deg} degrees: a corner outside the cap`);
      area += (x1 - x0) * (y1 - y0);
    }
    assert.ok(area > 0.9 * 18 * 36, `${deg} degrees: the hole is ${area.toFixed(0)} of ${18 * 36} mm2`);
  }
});

test("an ISO Enter's two rectangles are one L, another pair of rectangles is not", () => {
  const stem = [0, 0, 24, 38], bar = [-5, 19, 24, 38];
  assert.deepEqual(lShape(stem, bar), { stem, bar, back: true, left: true });
  assert.deepEqual(lShape(bar, stem), { stem, bar, back: true, left: true });
  assert.equal(lShape(stem, [-5, 10, 24, 28]), null);        // in the middle of the stem
  assert.equal(lShape(stem, [-5, 19, 29, 38]), null);        // out on both sides: a T
  assert.equal(lShape(stem, [30, 19, 50, 38]), null);        // apart from it
});

test("an ISO Enter's one cap is closed and faces up, on either part's legend and mirrored", () => {
  const profile = tables.profiles.profiles?.cherry ?? tables.profiles.cherry;
  for (const fx of [1, -1]) for (const fy of [1, -1]) for (const onBar of [true, false]) for (const nub of [4.76, 10]) {
    const flip = ([x0, y0, x1, y1]) => [Math.min(fx * x0, fx * x1), Math.min(fy * y0, fy * y1), Math.max(fx * x0, fx * x1), Math.max(fy * y0, fy * y1)];
    const shape = lShape(flip([0, 0, 24, 38]), flip([-nub, 19, 24, 38])), mesh = new Mesh();
    keycapL(mesh, shape, 0, profile, { heightMm: 9, topTiltDeg: 4 }, "keys", { rect: [0, 0, 1, 1], plain: [0, 0] }, onBar);
    const edges = new Map();
    let up = 0, down = 0;
    for (let t = 0; t < mesh.m.length; t++) {
      const c = [0, 1, 2].map((k) => mesh.p.slice(9 * t + 3 * k, 9 * t + 3 * k + 3));
      const area = ((c[1][0] - c[0][0]) * (c[2][1] - c[0][1]) - (c[2][0] - c[0][0]) * (c[1][1] - c[0][1])) / 2;
      if (c.every((p) => p[2] > 5)) { if (area < -1e-9) down++; else up += area; }
      if (Math.abs(area) < 1e-9 && c.every((p) => p[2] > 5)) continue;
      c.forEach((p, k) => {
        const e = [p, c[(k + 1) % 3]].map((q) => q.map((v) => Math.round(v * 1e4)).join(",")).sort().join(" ");
        edges.set(e, (edges.get(e) ?? 0) + 1);
      });
    }
    const top = capTop(...shape.stem, profile), bar = capTop(...shape.bar, profile);
    const own = (r) => (r[2] - r[0]) * (r[3] - r[1]), both = own([Math.max(top[0], bar[0]), Math.max(top[1], bar[1]), Math.min(top[2], bar[2]), Math.min(top[3], bar[3])]);
    assert.equal(down, 0);
    assert.ok(Math.abs(up - (own(top) + own(bar) - both)) < 6, `${fx} ${fy} ${onBar} ${nub}: ${up} mm2`);   // but for the round corners
    const lone = [...edges].filter(([e, n]) => n === 1 && e.split(" ").some((q) => +q.split(",")[2] > 50000)).length;
    assert.ok(lone <= 12, `${fx} ${fy} ${onBar} ${nub}: ${lone} open edges round the top`);   // where a cut meets the rim, and no inner ones
  }
});

test("hole lines inside another hole are not drawn", () => {
  const segs = [[[0, 0, 1], [10, 0, 1]], [[4, -5, 1], [4, 5, 1]]];
  assert.deepEqual(holeEdges(segs, [[2, -2, 6, 2]]), [[[0, 0, 1], [2, 0, 1]], [[6, 0, 1], [10, 0, 1]], [[4, -5, 1], [4, -2, 1]], [[4, 2, 1], [4, 5, 1]]]);
  assert.deepEqual(holeEdges(segs.slice(0, 1), [[0, 0, 10, 5]]), segs.slice(0, 1));   // a hole's own edge stays
});

test("a decal wider than the atlas is drawn smaller, not cut", () => {
  const faces = [{ wMm: 400, hMm: 20, decal: {} }, { wMm: 12, hMm: 12 }];
  const { side, sizes, places } = layoutAtlas(faces);
  sizes.forEach(([w, h], i) => assert.ok(places[i][0] + w + PAD <= side && places[i][1] + h + PAD <= side));
  assert.ok(facePxPerMm(400, 20) < PX_PER_MM && facePxPerMm(100, 20) === PX_PER_MM);
  assert.deepEqual(sizes[1], [144, 144]);
});
