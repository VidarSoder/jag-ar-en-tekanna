// The footer says the example cups were never used in training: no example's photo may appear
// in any of the training data's manifests or label lists (by its source's file name or photo
// id, and by its own id), so the examples are a fair test of what the model learned.

import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync, readdirSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";

const PART = join(dirname(fileURLToPath(import.meta.url)), "..");
const TRAINING = join(PART, "training");
const examples = JSON.parse(readFileSync(join(PART, "app", "examples", "manifest.json"), "utf8"));
const lists = readdirSync(TRAINING).filter((f) => /\.(json|jsonl)$/.test(f) && f !== "backbone.json" && f !== "photo-queries.json" && f !== "synth-made.json");
const training = lists.map((f) => [f, readFileSync(join(TRAINING, f), "utf8")]);

// What names a photo, or the cup in it: its file name on Wikimedia Commons (with spaces or
// underscores, and without "cropped", since a crop is the same photo), a Flickr photo id (in a
// URL or inside a file name), a museum's object number (another view of the same cup counts:
// AM_2007.78.7-1 and -3 are one mug), or the owner's own photo number (IMG_8024, own-8024).
const marks = (e) => {
  const out = [];
  const tail = decodeURIComponent((e.source ?? "").replace(/\/+$/, "").split("/").pop() ?? "").replace(/^File:/, "");
  if (/\.(jpe?g|png|webp|tiff?)$/i.test(tail)) {
    const stem = tail.replace(/\.[a-z]+$/i, ""), uncropped = stem.replace(/[_ ]cropped$/i, "");
    out.push(tail, tail.replaceAll(" ", "_"), tail.replaceAll("_", " "));
    // Without the extension only when long enough to name one photo ("Coffee mug" names many).
    for (const bare of [stem, uncropped]) if (bare.length >= 12) out.push(bare, bare.replaceAll("_", " "));
    for (const m of stem.matchAll(/(?<!\d)(\d{8,12})(?!\d)/g)) out.push(m[1]);
    for (const m of stem.matchAll(/\(([A-Z]{1,6}[ _][\d.]+?)(?:-\d+)?\)/g)) out.push(`(${m[1]}-`, `(${m[1].replace("_", " ")}-`);
  }
  for (const m of (e.source ?? "").matchAll(/flickr\.com\/photos\/[^/]+\/(\d+)/g)) out.push(m[1]);
  for (const m of JSON.stringify(e).matchAll(/IMG_(\d{4})/g)) out.push(`IMG_${m[1]}`, `"own-${m[1]}"`);
  return [...new Set(out.filter((m) => m.length >= 6))];
};

for (const e of examples) {
  test(`example ${e.id} was never used in training`, () => {
    for (const mark of marks(e)) {
      // A whole name: not part of a longer one ("Coffee_mug.jpg" is not "Old_Coffee_mug.jpg").
      // An object number ("(AM_2007.78.7-") is matched as it is; a name must stand whole.
      const whole = new RegExp(`(^|[^A-Za-z0-9_.-])${mark.replace(/[.*+?^${}()|[\]\\]/g, "\\$&")}($|[^A-Za-z0-9_-])`);
      const found = training.filter(([, text]) => (mark.startsWith("(") ? text.includes(mark) : whole.test(text))).map(([f]) => f);
      assert.deepEqual(found, [], `${e.id}: "${mark}" is in ${found.join(", ")}`);
    }
  });
}
