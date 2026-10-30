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
// keyboard comes alone.

import { toRef } from "./from-description.js";
import { toGlb } from "./glb.js";
import { internalsOf } from "./internals.js";
import { loadFonts, paintAtlas } from "./legends.js";
import { mergeSetting } from "./merge-setting.js";
import { build } from "./model.js";
import { encodePng } from "./png-encoding.js";

export const FONT_FILES = ["NotoSans-SemiBold.ttf", "NotoSansSymbols2-Regular.ttf", "NotoSansMath-Regular.ttf"];

// The kit from its raw parts: profiles and mechanisms (parsed JSON), the layout library's layouts,
// legends and products (parsed, or products as a function that fetches them), fonts (ArrayBuffers
// in FONT_FILES' order, or null), setting (setting.glb's bytes, or null).
export async function makeKit({ profiles, mechanisms, layouts, legends, products = null, fonts = null, setting = null }) {
  return { profiles: profiles.profiles ?? profiles, internals: internalsOf(mechanisms),
    library: { layouts: layouts.layouts ?? layouts, legends, products: typeof products === "function" ? null : products?.layouts ?? products },
    fetchProducts: typeof products === "function" ? products : null,
    fonts: fonts ? await loadFonts(fonts) : null, setting };
}

// The page's kit, fetched once, relative to the page (app/ and the built site alike).
let pageKit = null;
export function loadKit(base = "") {
  const get = (path) => fetch(`${base}${path}`).then((r) => {
    if (!r.ok) throw new Error(`${path}: ${r.status}`);
    return r;
  });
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
    return makeKit({ profiles, mechanisms, layouts, legends, products: () => get(`${data}layouts/products.json`).then((r) => r.json()),
      fonts, setting: new Uint8Array(setting) });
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

// The same, with what went into it: the builder's input (ref), the build (mesh, atlas, parts) and
// the atlas as PNG. Options as buildKeyboard's, and: desk (false: never on the desk), metal (the
// case's shell metallic), keep (part-name prefixes: a static GLB of only those, glb.js toGlb).
export async function buildAll(description, kit, { caseFinish = null, photo = null, camera = null, desk = true, metal = false, keep = null } = {}) {
  const ref = description.layout?.ref;
  const own = description.keys?.length && (description.keysMode ?? "complete") === "complete";
  if (!own && ref != null && !Object.hasOwn(kit.library.layouts, ref) && !kit.library.products && kit.fetchProducts) {
    const products = await kit.fetchProducts();
    kit.library.products = products.layouts ?? products;
  }
  const input = toRef(description, kit.library, { photo, camera });
  const built = build(input, kit);
  const atlasPng = await paintAtlas(built.atlas.layout, built.atlas.faces, kit.fonts);
  const skin = built.parts.skinImage;
  const skinPng = skin ? await encodePng(skin.data, skin.width, skin.height) : null;
  const c = description.case ?? {};
  let glb = toGlb(built, { caseColour: c.colour ?? "#808080", caseFinish: caseFinish ?? c.finish ?? "matte", metal, atlasPng, skinPng, keep });
  if (kit.setting && desk && !keep) glb = await mergeSetting(glb, kit.setting, kit.fonts);
  return { ref: input, built, atlasPng, glb };
}
