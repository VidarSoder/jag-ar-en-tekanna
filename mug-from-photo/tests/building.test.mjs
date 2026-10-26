import { test } from "node:test";
import assert from "node:assert/strict";
import { createHash } from "node:crypto";

import Module from "../app/vendor/manifold-3d@3.5.4/manifold.js";
import { EXAMPLES } from "../app/src/description/examples.js";
import { validate } from "../app/src/description/mug.js";
import { buildSolid } from "../app/src/building/solid.js";
import { to3mf, toStl } from "../app/src/building/export.js";

const wasm = await Module();
wasm.setup();

for (const [name, mug] of Object.entries(EXAMPLES)) {
  test(`${name}: valid, watertight, one piece, printable, deterministic`, () => {
    assert.deepEqual(validate(mug), []);
    const a = buildSolid(wasm, mug);
    const b = buildSolid(wasm, mug);
    const failed = a.report.checks.filter((c) => c.level === "fail");
    assert.deepEqual(failed, [], JSON.stringify(failed));
    assert.ok(a.report.volumeMm3 > 0);
    const longest = Math.max(a.report.sizeMm.x, a.report.sizeMm.y, a.report.sizeMm.z);
    assert.ok(Math.abs(longest - 80) < 0.5, `longest side ${longest} mm, expected 80`);
    const hash = (bytes) => createHash("sha256").update(bytes).digest("hex");
    assert.equal(hash(to3mf(a, mug)), hash(to3mf(b, mug)), "3MF differs between builds");
    assert.equal(hash(toStl(a)), hash(toStl(b)), "STL differs between builds");
    console.log(`${name.padEnd(13)} ${a.report.triangles} tris  ${a.report.buildMs.toFixed(0)} ms  ` +
      a.report.checks.filter((c) => c.level !== "ok").map((c) => `[${c.id}] ${c.detail}`).join("; ") +
      (a.report.adjustments.length ? `  adjusted: ${a.report.adjustments.join("; ")}` : ""));
  });
}

test("invalid descriptions are refused with the reason", () => {
  const bad = structuredClone(EXAMPLES.latte);
  bad.body.profile[3] = 5;
  assert.throws(() => buildSolid(wasm, bad), /profile\[3\]/);
});
