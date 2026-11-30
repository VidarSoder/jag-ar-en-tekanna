// The keyboard builder: a keyboard/1 description -> the animated 3D keyboard (on the desk), as GLB
// bytes. The one builder: the page runs it in the browser, and everything else (the references,
// the examples, the standard keyboard, the synthetic photos, reading a photo, the tests) through
// building/cli.mjs in Node. toRef -> build -> legend atlas -> toGlb -> mergeSetting, deterministic:
// a description builds the same bytes wherever it runs.
//
//   const kit = await loadKit();                              // the page: tables, fonts, desk
//   const bytes = await buildKeyboard(description, kit);      // GLB, ready for showModel
//
// The kit holds what the builder reads besides the description: description/keycap-profiles.json,
// description/mechanisms.json and the layout library (description/layouts/: layouts.json,
// legends.json, and products.json, 1.8 MB, fetched only for a description that names a product),
// copies under data/ that the tests check against the originals; the legend fonts (data/fonts/) and
// the desk (scene/setting.glb). Without fonts the legends are left off; without a setting the
// keyboard comes alone. The custom caps' typefaces and icon fonts (data/fonts/sources.json, 1.5 MB)
// are fetched only for a description that names a font or an icon.

import { toRef } from "./from-description.js";
import { toGlb } from "./glb.js";
import { toStl } from "./stl.js";
import { internalsOf } from "./internals.js";
import { loadExtra, loadFonts, paintAtlas } from "./legends.js";
import { mergeSetting } from "./merge-setting.js";
import { build } from "./model.js";
import { encodePng } from "./png-encoding.js";

export const FONT_FILES = ["NotoSans-SemiBold.ttf", "NotoSansSymbols2-Regular.ttf", "NotoSansMath-Regular.ttf"];
// keyboard/1's font families (legend.font, glyph.font) other than sans, and the icon fonts (icons.json).
export const FAMILY_FILES = { serif: "DMSerifDisplay-Regular.ttf", mono: "SpaceMono-Bold.ttf", rounded: "VarelaRound-Regular.ttf",
  condensed: "BebasNeue-Regular.ttf", script: "Pacifico-Regular.ttf", pixel: "PressStart2P-Regular.ttf",
  blackletter: "UnifrakturMaguntia-Book.ttf", hand: "GochiHand-Regular.ttf" };
export const ICON_FILES = { solid: "fa-solid-900.ttf", brands: "fa-brands-400.ttf" };
// Kana and the kanji Japanese boards print (英数, 変換 ...): a last fallback after the three, 9.6 MB, so the page
// fetches it only for a board that needs it (a JIS layout, ja-JP legends, or Japanese in the description).
export const JAPANESE_FILE = "NotoSansJP-VariableFont_wght.ttf";
export const JAPANESE_AXES = { wght: 500 };                 // Medium: the file's default master is Thin

// Whether a description names a typeface or an icon (so needs the extra fonts).
const needsExtra = (description) => /"(font|icon)":/.test(JSON.stringify(description));
// Whether a description's legends need the Japanese font.
const needsJapanese = (description) => /_jis"|"ja(-JP)?"|[\u3000-\u30ff\u4e00-\u9fff\uff00-\uffef]/.test(JSON.stringify(description));

// The kit from its raw parts: profiles and mechanisms (parsed JSON), the layout library's layouts,
// legends and products (parsed, or products as a function that fetches them), fonts (ArrayBuffers
// in FONT_FILES' order, or null), extra (the custom caps' fonts: { families, icons } of ArrayBuffers
// by FAMILY_FILES' and ICON_FILES' names and names, icons.json parsed; or a function that fetches
// them; or null: drawn in the three, icons left out), japanese (JAPANESE_FILE's bytes, or a function that fetches
// them, or null: no kana drawn), setting (setting.glb's bytes, or null).
export async function makeKit({ profiles, mechanisms, layouts, legends, products = null, fonts = null, extra = null, japanese = null, setting = null }) {
  const read = fonts ? await loadFonts(fonts) : null;
  if (read && japanese && typeof japanese !== "function") read.push(...await loadFonts([japanese], JAPANESE_AXES));
  return { profiles: profiles.profiles ?? profiles, internals: internalsOf(mechanisms),
    library: { layouts: layouts.layouts ?? layouts, legends, products: typeof products === "function" ? null : products?.layouts ?? products },
    fetchProducts: typeof products === "function" ? products : null,
    fonts: read, extra: extra && typeof extra !== "function" ? await loadExtra(extra) : null,
    fetchExtra: typeof extra === "function" ? extra : null, fetchJapanese: typeof japanese === "function" ? japanese : null, setting };
}

// The page's kit, fetched once, relative to the page (app/ and the built site alike).
let pageKit = null;
export function loadKit(base = "") {
  const get = async (path) => {
    for (let attempt = 0; attempt < 2; attempt++) {
      try {
        const r = await fetch(`${base}${path}`);
        if (!r.ok) throw new Error(`${path}: ${r.status}`);
        return r;
      } catch (err) {
        if (attempt === 1) throw err;
        await new Promise((res) => setTimeout(res, 150));
      }
    }
  };
  pageKit ??= (async () => {
    const data = "src/building/data/";
    const [profiles, mechanisms, layouts, legends, setting, ...fonts] = await Promise.all([
      get(`${data}keycap-profiles.json`).then((r) => r.json()),
      get(`${data}mechanisms.json`).then((r) => r.json()),
      get(`${data}layouts/layouts.json`).then((r) => r.json()),
      get(`${data}layouts/legends.json`).then((r) => r.json()),
      get("scene/setting.glb").then((r) => r.arrayBuffer()),
      ...FONT_FILES.map((f) => get(`${data}fonts/${f}`).then((r) => r.arrayBuffer())),
    ]);
    const buffers = (files) => Promise.all(Object.entries(files).map(async ([k, f]) => [k, await get(`${data}fonts/${f}`).then((r) => r.arrayBuffer())]))
      .then(Object.fromEntries);
    const extra = async () => ({ families: await buffers(FAMILY_FILES), icons: await buffers(ICON_FILES), names: await get(`${data}fonts/icons.json`).then((r) => r.json()) });
    return makeKit({ profiles, mechanisms, layouts, legends, products: () => get(`${data}layouts/products.json`).then((r) => r.json()),
      fonts, extra, japanese: () => get(`${data}fonts/${JAPANESE_FILE}`).then((r) => r.arrayBuffer()), setting: new Uint8Array(setting) });
  })();
  pageKit.catch(() => { pageKit = null; });
  return pageKit;
}

// The description's keyboard, built: GLB bytes (on the desk when the kit has the setting).
// caseFinish: the case's finish, else the description's (make-standard.py and read-photo.py leave
// it to the default, "matte"). photo (RGB pixels: photo-print.js) and camera (fitted to it): decals
// and special caps from the photo.
export async function buildKeyboard(description, kit, options = {}) {
  return (await buildAll(description, kit, options)).glb;
}

// Fast metadata-only layout plan for pass 2 (avoids building a throwaway first GLB/atlas just to get caseMm/extentU).
// alternatives: the same for layouts the reader has no name for that the photo's caps may tell (letters.js macLayout):
// Apple's full-size board, which it reads as the PC one.
export async function planPassTwo(description, kit) {
  const refName = description.layout?.ref;
  const own = description.keys?.length && (description.keysMode ?? "complete") === "complete";
  if (!own && refName != null && !Object.hasOwn(kit.library.layouts, refName) && !kit.library.products && kit.fetchProducts) {
    const products = await kit.fetchProducts();
    kit.library.products = products.layouts ?? products;
  }
  const planOf = (d) => {
    const input = toRef(d, kit.library), [l, b, r, f] = input.case.extentU;
    return { keys: input.keyboard.keys, extentU: input.case.extentU, caseMm: [(r - l) * input.pitchMm, (f - b) * input.pitchMm] };
  };
  const standard = own ? null : /^qmk:fullsize_(ansi|iso)$/.exec(refName ?? "")?.[1];
  const refs = standard ? ["magic-keyboard", "aluminium", "white"].map((name) => `catalog:apple-${name}-numpad-${standard}`) : [];
  return {
    ...planOf(description),
    alternatives: refs.filter((ref) => Object.hasOwn(kit.library.layouts, ref))
      .map((ref) => ({ ref, ...planOf({ ...description, layout: { ...description.layout, ref } }) })),
  };
}

// The same, with what went into it: the builder's input (ref), the build (mesh, atlas, parts) and
// the atlas as PNG. Options as buildKeyboard's, and: desk (false: never on the desk), metal (the
// case's shell metallic), keep (part-name prefixes: a static GLB of only those, glb.js toGlb),
// cleanSides (a cap's sides in its plain colour, never its legend smeared
// down them, and an ISO Enter as one L-shaped cap).
export async function buildAll(description, kit, { caseFinish = null, photo = null, camera = null, desk = true, metal = false, keep = null, compact = false, cleanSides = compact } = {}) {
  const ref = description.layout?.ref;
  const own = description.keys?.length && (description.keysMode ?? "complete") === "complete";
  if (!own && ref != null && !Object.hasOwn(kit.library.layouts, ref) && !kit.library.products && kit.fetchProducts) {
    const products = await kit.fetchProducts();
    kit.library.products = products.layouts ?? products;
  }
  if (kit.fetchJapanese && kit.fonts && needsJapanese(description)) {
    const fetching = kit.fetchJapanese;
    kit.fetchJapanese = null;                                // fetched once
    await fetching().then((b) => loadFonts([b], JAPANESE_AXES)).then((read) => kit.fonts.push(...read)).catch((err) => {   // not reached: no kana, tried again next build
      console.warn("Japanese font:", err);
      kit.fetchJapanese = fetching;
    });
  }
  if (!kit.extra && kit.fetchExtra && kit.fonts && needsExtra(description)) {
    const fetching = kit.fetchExtra;
    kit.fetchExtra = null;                                   // fetched once
    kit.extra = await fetching().then(loadExtra).catch((err) => {   // not reached: drawn in the three, tried again next build
      console.warn("custom caps' fonts:", err);
      kit.fetchExtra = fetching;
      return null;
    });
  }
  const input = toRef(description, kit.library, { photo, camera });
  const built = build(input, { ...kit, cleanSides });
  const atlasPng = await paintAtlas(built.atlas.layout, built.atlas.faces, kit.fonts, kit.extra);
  const skin = built.parts.skinImage;
  const skinPng = skin ? await encodePng(skin.data, skin.width, skin.height) : null;
  const c = description.case ?? {};
  let glb = toGlb(built, { caseColour: c.colour ?? "#808080", caseFinish: caseFinish ?? c.finish ?? "matte", metal, atlasPng, skinPng, keep, compact });
  if (kit.setting && desk && !keep) glb = await mergeSetting(glb, kit.setting, kit.fonts);
  return { ref: input, built, atlasPng, glb };
}

// 1:1 mm binary STL for 3D printing / CAD (skips atlas painting and desk merge for speed).
export async function buildStl(description, kit) {
  const ref = description.layout?.ref;
  const own = description.keys?.length && (description.keysMode ?? "complete") === "complete";
  if (!own && ref != null && !Object.hasOwn(kit.library.layouts, ref) && !kit.library.products && kit.fetchProducts) {
    const products = await kit.fetchProducts();
    kit.library.products = products.layouts ?? products;
  }
  const input = toRef(description, kit.library);
  const built = build(input, { ...kit, cleanSides: true });
  return toStl(built);
}
