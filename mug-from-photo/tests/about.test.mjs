// The "Hur funkar det" page must say what the records say: its numbers are recomputed here
// and compared with the ones published in app/hur-funkar-det.html (CLAUDE.md). It may lag
// the records by up to MAX_AGE, so it is not remade on every commit while work goes on.
// When this fails, run `node mug-from-photo/publishing/make-about.mjs` and commit the page.

import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";
import { compute } from "../publishing/make-about.mjs";

const APP = join(dirname(fileURLToPath(import.meta.url)), "..", "app");
const MAX_AGE = 12 * 60 * 60 * 1000;

test("the Hur funkar det page states the current numbers", () => {
  const page = readFileSync(join(APP, "hur-funkar-det.html"), "utf8");
  const [, made, json] = page.match(/<script type="application\/json" id="numbers"(?: data-made="([^"]+)")?>(.*?)<\/script>/s);
  const age = made ? Date.now() - Date.parse(made) : Infinity;
  if (age < MAX_AGE) return; // made less than twelve hours ago: allowed to be behind
  assert.deepEqual(JSON.parse(json), JSON.parse(JSON.stringify(compute())), `the page is ${Math.round(age / 60000)} min old and out of date`);
});

test("both pages have the same footer", () => {
  // Every page takes the shared footer (web-shell's, filled from app/site.json).
  for (const page of ["index.html", "hur-funkar-det.html", "licenser.html"]) assert.match(readFileSync(join(APP, page), "utf8"), /<!--shell:foot [a-z-]+-->/, page);
});
