// SeeKopp's error reports, on Cloudflare Pages: publishing/build.mjs bundles this file as the
// site's _worker.js, and _routes.json sends it only /api/*; every other request is the static
// site as before. Reports and photos go to Workers KV (the REPORTS binding on the Pages project,
// namespace "seekopp-fel"), which deletes each entry by itself when its time is up.
//
//   POST /api/fel             a report of a failed reading (JSON, no photo)   -> { id, token }
//   POST /api/fel/<id>/foto   its photo, if the person chose to send it (JPEG, header x-token)
//
// Built to be useless for abuse:
//   - nothing can be read back: there is no way to download anything here (only the owner,
//     with reporting/download.mjs), so it cannot host or pass on anything;
//   - only the site's own pages can send (Origin and Sec-Fetch-Site), only the fields the app
//     sends are kept, each to a set length, and a report is at most 16 kB;
//   - a photo must be a whole JPEG of a sane size, and needs the one-time token its report got,
//     within 30 minutes, once;
//   - each sender gets a few reports and photos an hour, counted under a salted hash of the
//     address that is itself deleted after the hour, and the site takes a set number of photos
//     a day in all;
//   - nothing identifies the sender: no address, cookie or location is stored.

const DAY = 24 * 60 * 60, HOUR = 60 * 60;
const REPORT_DAYS = 90, PHOTO_DAYS = 90; // as the privacy text says (app/licenser.html)
const MAX_REPORT = 16 * 1024, MAX_PHOTO = 2 * 1024 * 1024, MIN_PHOTO = 2 * 1024; // bytes
const MAX_SIDE = 2400; // px: the app sends at most 1600
const PHOTO_WINDOW = 30 * 60 * 1000; // ms after its report that a photo may still come
const PER_HOUR = { report: 20, photo: 4 }; // per sender
const PHOTOS_PER_DAY = 25; // the whole site: 90 days of them stay within KV's free 1 GB
const ID = /^[0-9]{8}-[0-9]{6}-[a-f0-9]{12}$/, TOKEN = /^[a-f0-9]{32}$/;

export default {
  async fetch(request, env) {
    const url = new URL(request.url);
    if (!url.pathname.startsWith("/api/")) return env.ASSETS.fetch(request);
    try {
      if (request.method !== "POST") return json({ error: "method" }, 405, { allow: "POST" });
      if (!sameSite(request, url)) return json({ error: "origin" }, 403);
      if (url.pathname === "/api/fel") return await report(request, env);
      const photo = url.pathname.match(/^\/api\/fel\/([^/]+)\/foto$/);
      if (photo && ID.test(photo[1])) return await savePhoto(request, env, photo[1]);
      return json({ error: "not found" }, 404);
    } catch (err) {
      console.error(err);
      return json({ error: "server" }, 500);
    }
  },
};

// A browser says where a request comes from, and scripts cannot change these headers.
function sameSite(request, url) {
  const origin = request.headers.get("origin"), site = request.headers.get("sec-fetch-site");
  if (!origin || new URL(origin).host !== url.host) return false;
  return !site || site === "same-origin";
}

// --- reports --------------------------------------------------------------------------------

// The fields the app sends (app/src/reporting/report.js), each with the longest it may be.
const KINDS = new Set(["inte-kopp", "fel", "oppnas-inte"]);
const TEXT = { message: 400, detail: 2000, app: 64, browser: 400, language: 32 };
const NESTED = { models: 400, reading: 6000, photo: 400, timing: 400 };

function clean(body) {
  if (!body || typeof body !== "object" || Array.isArray(body) || !KINDS.has(body.kind)) return null;
  const out = { kind: body.kind };
  for (const [k, max] of Object.entries(TEXT)) if (typeof body[k] === "string") out[k] = body[k].slice(0, max);
  for (const [k, max] of Object.entries(NESTED)) {
    const v = body[k];
    if (v && typeof v === "object" && JSON.stringify(v).length <= max) out[k] = v;
  }
  return out;
}

async function report(request, env) {
  if (!(request.headers.get("content-type") ?? "").startsWith("application/json")) return json({ error: "json only" }, 415);
  const text = await bounded(request, MAX_REPORT);
  if (text === null) return json({ error: "too large" }, 413);
  let body;
  try { body = clean(JSON.parse(new TextDecoder().decode(text))); } catch { body = null; }
  if (!body) return json({ error: "not a report" }, 400);
  if (await overLimit(request, env, "report")) return json({ error: "slow down" }, 429, { "retry-after": String(HOUR) });
  const now = new Date();
  const id = `${now.toISOString().slice(0, 19).replace(/[-:]/g, "").replace("T", "-")}-${hex(6)}`;
  const token = hex(16);
  const record = { ...body, id, received: now.toISOString(), photoSent: false }; // ours last: a sender cannot set them
  await env.REPORTS.put(`fel/${id}`, JSON.stringify(record), { expirationTtl: REPORT_DAYS * DAY, metadata: { token: await sha256(token) } });
  return json({ id, token, photoDays: PHOTO_DAYS });
}

// --- photos ---------------------------------------------------------------------------------

async function savePhoto(request, env, id) {
  if (request.headers.get("content-type") !== "image/jpeg") return json({ error: "jpeg only" }, 415);
  const token = request.headers.get("x-token") ?? "";
  if (!TOKEN.test(token)) return json({ error: "token" }, 403);
  const { value: stored, metadata } = await env.REPORTS.getWithMetadata(`fel/${id}`, "json");
  if (!stored || !metadata?.token || metadata.token !== (await sha256(token))) return json({ error: "token" }, 403);
  if (stored.photoSent || Date.now() - Date.parse(stored.received) > PHOTO_WINDOW) return json({ error: "closed" }, 409);
  const bytes = await bounded(request, MAX_PHOTO);
  if (bytes === null) return json({ error: "too large" }, 413);
  if (!jpegSize(bytes)) return json({ error: "not a photo" }, 400);
  if (await overLimit(request, env, "photo")) return json({ error: "slow down" }, 429, { "retry-after": String(HOUR) });
  // The day's count for the whole site (KV is eventually consistent: a cap, not an exact count).
  const dayKey = `antal/foto/${new Date().toISOString().slice(0, 10)}`;
  const today = Number((await env.REPORTS.get(dayKey)) ?? 0);
  if (today >= PHOTOS_PER_DAY) return json({ error: "full today" }, 503, { "retry-after": String(DAY) });
  await env.REPORTS.put(dayKey, String(today + 1), { expirationTtl: 2 * DAY });
  await env.REPORTS.put(`foto/${id}`, bytes, { expirationTtl: PHOTO_DAYS * DAY, metadata: { type: "image/jpeg" } });
  await env.REPORTS.put(`fel/${id}`, JSON.stringify({ ...stored, photoSent: true }), { expirationTtl: REPORT_DAYS * DAY, metadata: { token: "used" } });
  return json({ ok: true, deletedAfterDays: PHOTO_DAYS });
}

// A whole baseline or progressive JPEG (start and end markers, a frame header with a sane
// size); anything else is turned away. Returns [width, height] or null.
function jpegSize(bytes) {
  const b = new Uint8Array(bytes), n = b.length;
  if (n < MIN_PHOTO || b[0] !== 0xff || b[1] !== 0xd8 || b[n - 2] !== 0xff || b[n - 1] !== 0xd9) return null;
  for (let i = 2; i + 9 < n;) {
    if (b[i] !== 0xff) return null;
    const marker = b[i + 1], length = (b[i + 2] << 8) | b[i + 3];
    if (marker === 0xc0 || marker === 0xc2) {
      const h = (b[i + 5] << 8) | b[i + 6], w = (b[i + 7] << 8) | b[i + 8];
      return w > 0 && h > 0 && w <= MAX_SIDE && h <= MAX_SIDE ? [w, h] : null;
    }
    if (marker === 0xda || length < 2) return null; // the picture data began before any frame header
    i += 2 + length;
  }
  return null;
}

// --- limits ---------------------------------------------------------------------------------

// Requests per sender and hour, under a hash of the address with a secret salt (RATE_SALT on
// the Pages project) and the hour: the count is deleted with the hour, the address never stored.
async function overLimit(request, env, what) {
  const hour = Math.floor(Date.now() / (HOUR * 1000));
  const who = await sha256(`${env.RATE_SALT ?? ""}|${request.headers.get("cf-connecting-ip") ?? ""}|${hour}`);
  const key = `antal/${what}/${who.slice(0, 32)}`;
  const count = Number((await env.REPORTS.get(key)) ?? 0);
  if (count >= PER_HOUR[what]) return true;
  await env.REPORTS.put(key, String(count + 1), { expirationTtl: HOUR });
  return false;
}

// The body, read no further than `max` bytes (a longer one is cut off and refused).
async function bounded(request, max) {
  const declared = Number(request.headers.get("content-length") ?? 0);
  if (declared > max) return null;
  const reader = request.body?.getReader();
  if (!reader) return new Uint8Array();
  const parts = [];
  let size = 0;
  for (;;) {
    const { done, value } = await reader.read();
    if (done) break;
    size += value.length;
    if (size > max) { reader.cancel(); return null; }
    parts.push(value);
  }
  const out = new Uint8Array(size);
  let at = 0;
  for (const p of parts) { out.set(p, at); at += p.length; }
  return out;
}

const hex = (bytes) => [...crypto.getRandomValues(new Uint8Array(bytes))].map((v) => v.toString(16).padStart(2, "0")).join("");
async function sha256(text) {
  const d = await crypto.subtle.digest("SHA-256", new TextEncoder().encode(text));
  return [...new Uint8Array(d)].map((v) => v.toString(16).padStart(2, "0")).join("");
}

function json(value, status = 200, extra = {}) {
  return new Response(JSON.stringify(value), {
    status,
    headers: { "content-type": "application/json", "cache-control": "no-store", "x-content-type-options": "nosniff", ...extra },
  });
}
