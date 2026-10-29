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

// What names a photo: its file name on Wikimedia Commons, a Flickr photo id, or the
// owner's own photo number (IMG_8024, own-8024).
const marks = (e) => {
  const out = [e.id];
  const tail = decodeURIComponent((e.source ?? "").replace(/\/+$/, "").split("/").pop() ?? "").replace(/^File:/, "");
  if (/\.(jpe?g|png|webp|tiff?)$/i.test(tail)) out.push(tail, tail.replaceAll(" ", "_"));
  for (const m of (e.source ?? "").matchAll(/flickr\.com\/photos\/[^/]+\/(\d+)/g)) out.push(m[1]);
  for (const m of JSON.stringify(e).matchAll(/IMG_(\d{4})/g)) out.push(`IMG_${m[1]}`, `"own-${m[1]}"`);
  return [...new Set(out.filter((m) => m.length >= 6))];
};

for (const e of examples) {
  test(`example ${e.id} was never used in training`, () => {
    for (const mark of marks(e)) {
      // A whole name: not part of a longer one ("Coffee_mug.jpg" is not "Old_Coffee_mug.jpg").
      const whole = new RegExp(`(^|[^A-Za-z0-9_.-])${mark.replace(/[.*+?^${}()|[\]\\]/g, "\\$&")}($|[^A-Za-z0-9_-])`);
      const found = training.filter(([, text]) => whole.test(text)).map(([f]) => f);
      assert.deepEqual(found, [], `${e.id}: "${mark}" is in ${found.join(", ")}`);
    }
  });
}
