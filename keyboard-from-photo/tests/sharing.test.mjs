// The sharing server (sharing/worker.js) against a stand-in KV and classifier: what it takes, what it
// turns away, and that a share can be listed, read, reported away and taken back
// (`node --test keyboard-from-photo/tests/`).
import { test } from "node:test";
import assert from "node:assert/strict";
import worker from "../sharing/worker.js";
import { base64Bytes, cleanReading } from "../sharing/share-input.js";
import { keyboardScore, THRESHOLD } from "../sharing/keyboard-check.js";

// A minimal whole baseline JPEG header of w×h, padded to `bytes`.
function jpeg(w, h, bytes = 4096) {
  const b = new Uint8Array(bytes);
  b.set([0xff, 0xd8, 0xff, 0xc0, 0x00, 0x11, 0x08, h >> 8, h & 255, w >> 8, w & 255, 0x03]);
  b.set([0xff, 0xd9], bytes - 2);
  return b;
}
const b64 = (u8) => Buffer.from(u8).toString("base64");

function fakeEnv(labels = [{ label: "COMPUTER KEYBOARD", score: 0.9 }]) {
  const store = new Map();
  const kv = {
    async get(k) { return store.get(k)?.value ?? null; },
    async getWithMetadata(k) { const e = store.get(k); return { value: e?.value ?? null, metadata: e?.metadata ?? null }; },
    async put(k, value, opts = {}) { store.set(k, { value, metadata: opts.metadata ?? null }); },
    async delete(k) { store.delete(k); },
    async list({ prefix }) {
      const keys = [...store.keys()].filter((k) => k.startsWith(prefix)).sort().map((name) => ({ name, metadata: store.get(name).metadata }));
      return { keys, list_complete: true };
    },
  };
  return { store, DELADE: kv, RATE_SALT: "test", AI: { run: async () => labels }, ASSETS: { fetch: async () => new Response("static") } };
}
const SITE = "https://tangent.example";
const post = (path, body, headers = {}) => new Request(SITE + path, { method: "POST", body: typeof body === "string" ? body : JSON.stringify(body),
  headers: { "content-type": "application/json", origin: SITE, "sec-fetch-site": "same-origin", "cf-connecting-ip": "1.2.3.4", ...headers } });
const READING = { picked: { ref: "iso-tkl", language: "sv-SE", split: "whole" }, colours: { case: "#112233", alphaCap: "#ffffff" } };

test("a reading keeps only the reader's names, colours and optional normalised corners", () => {
  assert.deepEqual(cleanReading({ ...READING, extra: "x" }), READING);
  assert.equal(cleanReading({ picked: { ref: "<b>hi</b>" }, colours: {} }), null);
  assert.equal(cleanReading({ picked: { ref: "iso" }, colours: { case: "red" } }), null);
  assert.equal(cleanReading({ picked: {}, colours: {} }), null);
  assert.deepEqual(cleanReading({ picked: { ref: "iso", note: "free text" }, colours: {} }), { picked: { ref: "iso" }, colours: {} });
  const corners = [[0.123456, 0.2], [0.9, 0.2], [0.9, 0.8], [0.1, 0.8]];
  assert.deepEqual(cleanReading({ ...READING, corners }), { ...READING, corners: [[0.1235, 0.2], [0.9, 0.2], [0.9, 0.8], [0.1, 0.8]] });
  assert.equal(cleanReading({ ...READING, corners: [[0, 0], [1, 1]] }), null);
  assert.equal(cleanReading({ ...READING, corners: [[5, 0], [1, 0], [1, 1], [0, 1]] }), null);
});

test("base64 that is not base64 is turned away, not thrown", () => {
  assert.equal(base64Bytes("abc$"), null);
  assert.equal(base64Bytes("a"), null);
  assert.deepEqual([...base64Bytes(b64(new Uint8Array([1, 2, 3])))], [1, 2, 3]);
});

test("the keyboard score sums the keyboard classes only", () => {
  assert.ok(keyboardScore([{ label: "SPACE BAR", score: 0.15 }, { label: "COMPUTER KEYBOARD", score: 0.1 }]) >= THRESHOLD);
  assert.ok(keyboardScore([{ label: "NOTEBOOK", score: 0.9 }, { label: "DESKTOP COMPUTER", score: 0.9 }]) < THRESHOLD);
  assert.equal(keyboardScore([{ label: "COFFEE MUG", score: 1 }]), 0);
});

test("share, list, read, photo, report away, take back", async () => {
  const env = fakeEnv();
  const r = await worker.fetch(post("/api/delade", { photo: b64(jpeg(384, 256)), reading: READING, run: "r3" }), env);
  assert.equal(r.status, 200);
  const { id, token } = await r.json();
  assert.match(id, /^[0-9]{13}-[a-f0-9]{12}$/);
  assert.match(token, /^[a-f0-9]{32}$/);
  const stored = env.store.get(`delad/${id}`);
  assert.equal(stored.metadata.token.length, 64);                       // only the token's hash is kept
  assert.notEqual(stored.metadata.token, token);

  const list = await (await worker.fetch(new Request(`${SITE}/api/delade`), env)).json();
  assert.deepEqual(list.items.map((i) => i.id), [id]);
  assert.deepEqual(Object.keys(list.items[0]).sort(), ["h", "id", "shared", "w"]);
  const one = await (await worker.fetch(new Request(`${SITE}/api/delade/${id}`), env)).json();
  assert.deepEqual(one.reading, READING);
  assert.equal(one.token, undefined);
  const img = await worker.fetch(new Request(`${SITE}/api/delade/${id}/bild`), env);
  assert.equal(img.headers.get("content-type"), "image/jpeg");

  // three reports from three senders hide it; a sender's second report does not count
  for (const ip of ["9.9.9.1", "9.9.9.1", "9.9.9.2", "9.9.9.3"]) await worker.fetch(post(`/api/delade/${id}/anmal`, "{}", { "cf-connecting-ip": ip }), env);
  assert.equal((await worker.fetch(new Request(`${SITE}/api/delade/${id}`), env)).status, 404);
  assert.equal((await (await worker.fetch(new Request(`${SITE}/api/delade`), env)).json()).items.length, 0);

  assert.equal((await worker.fetch(post(`/api/delade/${id}/ta-bort`, "{}", { "x-token": "0".repeat(32) }), env)).status, 403);
  assert.equal((await worker.fetch(post(`/api/delade/${id}/ta-bort`, "{}", { "x-token": token }), env)).status, 200);
  assert.equal(env.store.has(`delad/${id}`), false);
});

test("share with 3D render printscreen serves /modell, reports keys & render flag, and deletes both on take back", async () => {
  const env = fakeEnv();
  const r = await worker.fetch(post("/api/delade", { photo: b64(jpeg(768, 512)), render: b64(jpeg(768, 576)), reading: READING, run: "r8-msoup1", keys: 87 }), env);
  assert.equal(r.status, 200);
  const { id, token } = await r.json();
  const list = await (await worker.fetch(new Request(`${SITE}/api/delade`), env)).json();
  assert.equal(list.items[0].render, true);
  const one = await (await worker.fetch(new Request(`${SITE}/api/delade/${id}`), env)).json();
  assert.equal(one.render, true);
  assert.equal(one.keys, 87);
  const modell = await worker.fetch(new Request(`${SITE}/api/delade/${id}/modell`), env);
  assert.equal(modell.status, 200);
  assert.equal(modell.headers.get("content-type"), "image/jpeg");
  assert.equal((await worker.fetch(post(`/api/delade/${id}/ta-bort`, "{}", { "x-token": token }), env)).status, 200);
  assert.equal(env.store.has(`delad/${id}`), false);
  assert.equal(env.store.has(`render/${id}`), false);
});

test("not a keyboard, not from the site, not a picture, too many: turned away", async () => {
  const mug = fakeEnv([{ label: "COFFEE MUG", score: 0.95 }]);
  assert.equal((await worker.fetch(post("/api/delade", { photo: b64(jpeg(384, 256)), reading: READING }), mug)).status, 422);
  assert.equal([...mug.store.keys()].some((k) => k.startsWith("delad/")), false);

  const env = fakeEnv();
  const body = { photo: b64(jpeg(384, 256)), reading: READING };
  assert.equal((await worker.fetch(post("/api/delade", body, { origin: "https://elsewhere.example" }), env)).status, 403);
  assert.equal((await worker.fetch(post("/api/delade", body, { origin: "null" }), env)).status, 403);
  assert.equal((await worker.fetch(post("/api/delade", { ...body, photo: b64(jpeg(1200, 800)) }), env)).status, 400);
  assert.equal((await worker.fetch(post("/api/delade", { ...body, photo: "not base64!" }), env)).status, 400);
  assert.equal((await worker.fetch(post("/api/delade", "{"), env)).status, 400);
  const statuses = [];
  for (let i = 0; i < 8; i++) statuses.push((await worker.fetch(post("/api/delade", body), env)).status);
  assert.deepEqual(statuses.slice(-2), [429, 429]);
});

test("everything outside /api/ is the static site, with dynamic OG tags on /?delad=<id>", async () => {
  const html = '<meta property="og:url" content="https://x/"><meta property="og:title" content="SeeTangent"><meta property="og:image" content="https://x/og.jpg"><meta property="og:image:secure_url" content="https://x/og.jpg"><meta property="og:image:width" content="1200"><meta property="og:image:height" content="630"><meta name="twitter:title" content="SeeTangent"><meta name="twitter:image" content="https://x/og.jpg">';
  const env = fakeEnv();
  env.ASSETS = { fetch: async () => new Response(html, { headers: { "content-type": "text/html" } }) };
  assert.equal(await (await worker.fetch(new Request(`${SITE}/index.html`), env)).text(), html);
  const res = await worker.fetch(post("/api/delade", { photo: b64(jpeg(768, 512)), reading: READING, run: "r8-msoup1" }), env);
  assert.equal(res.status, 200);
  const { id } = await res.json();
  const page = await (await worker.fetch(new Request(`${SITE}/?delad=${id}`), env)).text();
  assert.ok(page.includes(`content="${SITE}/api/delade/${id}/bild"`));
  assert.ok(page.includes('content="768"'));
  assert.ok(page.includes('content="512"'));
});

test("the gallery comes with its first page written in, and plainly when the list fails", async () => {
  const env = fakeEnv();
  const { id } = await (await worker.fetch(post("/api/delade", { photo: b64(jpeg(768, 512)), reading: READING, run: "r8-msoup1" }), env)).json();
  env.ASSETS = { fetch: async () => new Response("<html><head></head><main></main></html>", { headers: { etag: "x", "content-type": "text/html" } }) };
  const res = await worker.fetch(new Request(`${SITE}/delade`), env), html = await res.text();
  assert.equal(res.headers.get("etag"), null);
  assert.ok(html.includes(`<link rel="preload" as="image" href="api/delade/${id}/bild"`));
  const data = JSON.parse(html.match(/id="first-page">(.*?)<\/script>/)[1]);
  assert.equal(data.items[0].id, id);
  env.DELADE.list = async () => { throw new Error("down"); };
  const plain = await worker.fetch(new Request(`${SITE}/delade`), env);
  assert.equal(await plain.text(), "<html><head></head><main></main></html>");
});

test("the gallery's page is sent before its list has been read", async () => {
  const env = fakeEnv();
  env.ASSETS = { fetch: async () => new Response("<html><main>tom</main></html>") };
  let answer; env.DELADE.list = () => new Promise((ok) => { answer = ok; });
  const res = await worker.fetch(new Request(`${SITE}/delade`), env), reader = res.body.getReader(), text = new TextDecoder();
  assert.equal(text.decode((await reader.read()).value), "<html><main>tom");
  answer({ keys: [], list_complete: true });
  let rest = ""; for (let r; !(r = await reader.read()).done;) rest += text.decode(r.value);
  assert.ok(rest.startsWith("</main><script type=\"application/json\" id=\"first-page\">") && rest.endsWith("</html>"));
});
