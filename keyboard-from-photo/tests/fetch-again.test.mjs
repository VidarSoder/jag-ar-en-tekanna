// app/src/fetch-again.js: a dropped file is asked for again, a missing one is not.
import assert from "node:assert/strict";
import { test } from "node:test";
import { asBytes, asJson, fetchAgain } from "../app/src/fetch-again.js";

const answers = (...list) => {
  const asked = [];
  globalThis.fetch = async (url) => {
    asked.push(url);
    const next = list[Math.min(asked.length - 1, list.length - 1)];
    if (next instanceof Error) throw next;
    return new Response(next.body, { status: next.status ?? 200 });
  };
  return asked;
};
const waits = [0, 0, 0], dropped = new TypeError("Failed to fetch");

test("a lost connection, a busy server and a body cut short are asked again", async () => {
  const asked = answers(dropped, { status: 503, body: "" }, { body: "{\"refF" }, { body: "{\"ok\":1}" });
  assert.deepEqual(await fetchAgain("model.json", asJson, { waits }), { ok: 1 });
  assert.equal(asked.length, 4);
});

test("a missing file fails at once, a dead network after the last try", async () => {
  const missing = answers({ status: 404, body: "" });
  await assert.rejects(fetchAgain("gone.json", asJson, { waits }), /404/);
  assert.equal(missing.length, 1);
  const dead = answers(dropped);
  await assert.rejects(fetchAgain("model.json", asJson, { waits }), /Failed to fetch/);
  assert.equal(dead.length, 4);
});

test("a page that answers in a file's place is no file, and is not asked for again", async () => {
  let asked = 0;
  globalThis.fetch = async () => { asked++; return new Response("<!doctype html>", { headers: { "content-type": "text/html; charset=utf-8" } }); };
  await assert.rejects(fetchAgain("weights.bin", asBytes, { waits }), /a page, not a file/);
  assert.equal(asked, 1);
});
