// What people put on their own keyboards (training/synth/personalise.py) is drawn by the builder from
// keyboard/1 alone: a custom legend in another typeface and an icon change the cap's cell in the atlas
// (and only with the custom caps' fonts loaded; without them the board still builds), a sticker with
// a picture differs from a plain one, a case sticker is drawn on its paper, an artisan stands taller
// than the caps round it, a cap from another set takes that set's profile, and every name the fonts'
// icon table lists is a glyph its font has. The fonts' record names every font file there is.
//
//   node --test keyboard-from-photo/tests/personal-things.test.mjs

import { strips } from "../app/src/building/shapes.js";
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
