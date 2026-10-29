// A keyboard/1 description -> the animated 3D keyboard on the desk, as GLB bytes, in the browser
// (or in Node). The chain is the Python builder's (eval/references/building/, the reference):
// toRef -> build -> legend atlas -> toGlb -> mergeSetting. Everything after the description is
// deterministic, so the reading model's output builds the keyboard the examples show.
//
//   const kit = await loadKit();                              // the page: tables, fonts, desk
//   const bytes = await buildKeyboard(description, kit);      // GLB, ready for showModel
//
// The kit holds what the builder reads besides the description: description/keycap-profiles.json
// and description/mechanisms.json (copies under data/, checked equal by the tests), the legend
// fonts (data/fonts/, the Python builder's) and the desk (scene/setting.glb). Without fonts the
// legends are left off; without a setting the keyboard comes alone (the Python model.glb).

import { toRef } from "./from-description.js";
import { toGlb } from "./glb.js";
import { internalsOf } from "./internals.js";
import { loadFonts, paintAtlas } from "./legends.js";
import { mergeSetting } from "./merge-setting.js";
import { build } from "./model.js";

export const FONT_FILES = ["NotoSans-SemiBold.ttf", "NotoSansSymbols2-Regular.ttf", "NotoSansMath-Regular.ttf"];

// The kit from its raw parts: { profiles, mechanisms } (parsed JSON), fonts (ArrayBuffers in
// FONT_FILES' order, or null), setting (setting.glb's bytes, or null).
export async function makeKit({ profiles, mechanisms, fonts = null, setting = null }) {
  return { profiles: profiles.profiles ?? profiles, internals: internalsOf(mechanisms),
    fonts: fonts ? await loadFonts(fonts) : null, setting };
}

// The page's kit, fetched once, relative to the page (app/ and the built site alike).
let pageKit = null;
export function loadKit(base = "") {
  pageKit ??= (async () => {
    const get = (path) => fetch(`${base}${path}`).then((r) => {
      if (!r.ok) throw new Error(`${path}: ${r.status}`);
      return r;
    });
    const [profiles, mechanisms, setting, ...fonts] = await Promise.all([
      get("src/building/data/keycap-profiles.json").then((r) => r.json()),
      get("src/building/data/mechanisms.json").then((r) => r.json()),
      get("scene/setting.glb").then((r) => r.arrayBuffer()),
      ...FONT_FILES.map((f) => get(`src/building/data/fonts/${f}`).then((r) => r.arrayBuffer())),
    ]);
    return makeKit({ profiles, mechanisms, fonts, setting: new Uint8Array(setting) });
  })();
  pageKit.catch(() => { pageKit = null; });
  return pageKit;
}

// The description's keyboard, built: GLB bytes (on the desk when the kit has the setting).
export async function buildKeyboard(description, kit) {
  const built = build(toRef(description), kit);
  const atlasPng = await paintAtlas(built.atlas.layout, built.atlas.faces, kit.fonts);
  const c = description.case ?? {};
  const glb = toGlb(built, { caseColour: c.colour ?? "#808080", caseFinish: c.finish ?? "matte", atlasPng });
  return kit.setting ? mergeSetting(glb, kit.setting) : glb;
}
