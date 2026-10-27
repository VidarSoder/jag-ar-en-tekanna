// The mug catalog (catalog/): every file passes its schema and the cross-checks.
import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { check, validate } from "../catalog/validate.mjs";

test("the catalog has no errors", () => {
  const r = validate();
  assert.deepEqual(r.errors, []);
  assert.ok(r.counts.types >= 60);
});

test("the schema check catches a wrong entry", () => {
  const good = JSON.parse(readFileSync(new URL("../catalog/types.json", import.meta.url), "utf8")).types[0];
  assert.deepEqual(check(good, { $ref: "type.schema.json" }, "type.schema.json"), []);
  const bad = { ...good, rim: ["wavy"], extra: 1, profile: { ...good.profile, heightToRim: [1] } };
  const errors = check(bad, { $ref: "type.schema.json" }, "type.schema.json");
  assert.ok(errors.some((e) => e.includes("wavy")));
  assert.ok(errors.some((e) => e.includes("unknown field extra")));
  assert.ok(errors.some((e) => e.includes("heightToRim") && e.includes("fewer than 2")));
});
