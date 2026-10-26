// The "Hur funkar det" page must say what the records say: its numbers are recomputed here
// and compared with the ones published in app/hur-funkar-det.html (CLAUDE.md). When this
// fails, run `node mug-from-photo/publishing/make-about.mjs` and commit the page.

import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";
import { compute, FOOTER } from "../publishing/make-about.mjs";

const APP = join(dirname(fileURLToPath(import.meta.url)), "..", "app");

test("the Hur funkar det page states the current numbers", () => {
  const page = readFileSync(join(APP, "hur-funkar-det.html"), "utf8");
  const published = JSON.parse(page.match(/<script type="application\/json" id="numbers">(.*?)<\/script>/s)[1]);
  assert.deepEqual(published, JSON.parse(JSON.stringify(compute())));
});

test("both pages have the same footer", () => {
  for (const page of ["index.html", "hur-funkar-det.html"]) assert.ok(readFileSync(join(APP, page), "utf8").includes(FOOTER), page);
});
