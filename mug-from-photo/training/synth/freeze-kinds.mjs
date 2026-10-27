// The catalog's kinds of mug (catalog/types.json), frozen for the synthetic generator's
// version 3: scenes are rebuilt from their seed, so the kinds they draw from must never
// change under them. Run once per new generator version, never to update an existing one.
// Kinds the app refuses, and those mug/1 cannot draw at all (stemmed, sculpted), are left out.
//
//   node mug-from-photo/training/synth/freeze-kinds.mjs > mug-from-photo/training/synth/kinds-v3.json

import { readFileSync } from "node:fs";

const { types } = JSON.parse(readFileSync(new URL("../../catalog/types.json", import.meta.url), "utf8"));
const kinds = types.filter((t) => t.scope !== "refuse" && !["stemmed", "sculpted"].includes(t.profile.family)).map((t) => ({
  id: t.id, family: t.profile.family, heightToRim: t.profile.heightToRim, rimToBase: t.profile.rimToBase, widestAt: t.profile.widestAt ?? null,
  rim: t.rim, base: t.base, handle: t.handle, wall: t.wall.kinds,
}));
console.log(JSON.stringify({ about: "catalog/types.json as of synthetic version 3 (freeze-kinds.mjs); never edited", kinds }, null, 1));
