// SeeTangent's server side, on Cloudflare Pages: publishing/build.mjs bundles this file as the site's
// _worker.js, and _routes.json sends it only /api/*; every other request is the static site. Shared
// keyboards are kept in Workers KV (the DELADE binding, publishing/wrangler.toml); whether a photo
// shows a keyboard is decided here by Workers AI (the AI binding, keyboard-check.js).
//
//   POST /api/delade                 { photo: base64 JPEG, reading: { picked, colours }, run } -> { id, token }
//   GET  /api/delade[?cursor=..]     the public shares, newest first -> { items: [{ id, shared, w, h }], cursor }
//   GET  /api/delade/<id>            one share's reading -> { id, shared, reading, run }
//   GET  /api/delade/<id>/bild       its photo (JPEG, at most 384 px)
//   POST /api/delade/<id>/anmal      a report; at REPORTS_TO_HIDE reports it leaves the list
//   POST /api/delade/<id>/ta-bort    the sharer's undo, with the token (header x-token)
//
// Built to be hard to abuse: only the site's own pages can send; a photo is public only when the
// classifier sees a keyboard in it; nothing a sender types is ever shown (no names, no text: the
// reading is names from the reader's vocabulary and #rrggbb colours, each checked); photos are small
// whole JPEGs re-encoded in the browser (no metadata, no location); a few tries per sender and hour,
// under a salted hash of the address that expires with the hour; a cap per day on tries for the whole
// site, counted before the classifier runs, so its cost is bounded too.
//
// One KV key per share, `delad/<id>`: the value is the JPEG, the metadata (at most 1 kB) the reading,
// when it was shared, its size, its reports and its token's hash. So a share is one write, the list is
// one list call that carries everything a tile needs, and the free plan's daily KV writes (about
// 1,000 for the account, shared with SeeKopp) hold PER_DAY: a try costs at most 3 (hour count, day
// count, the share). The list and the photos are kept in Cloudflare's edge cache, so views cost no
// list calls or reads beyond the first per minute and place.

import { bounded, dayFull, hex, ID, json, jpegSize, newId, overLimit, sameSite, sha256, TOKEN } from "./guards.js";
import { checkKeyboard } from "./keyboard-check.js";

export const MAX_BODY = 96 * 1024, MAX_PHOTO = 64 * 1024; // bytes (a 384 px JPEG is about 20-40 kB)
export const MAX_SIDE = 384; // px: the reader's own input, so the photo is as small as it can be and still read
const PER_HOUR = 6, PER_DAY = 250; // tries per sender, and for the site
const PAGE = 24, REPORTS_TO_HIDE = 3, LIST_SECONDS = 60;
const PICKED = ["ref", "language", "standard", "size", "split", "profile", "build", "exposure", "model"];
const COLOURS = ["case", "alphaCap", "alphaLegend", "modifierCap", "accentCap"];
const NAME = /^[A-Za-z0-9:_.+-]{1,64}$/, HEX = /^#[0-9a-f]{6}$/;

export default {
  async fetch(request, env, ctx) {
    const url = new URL(request.url);
    if (!url.pathname.startsWith("/api/")) return env.ASSETS.fetch(request);
    try {
      return (await route(request, env, ctx, url)) ?? json({ error: "not found" }, 404);
    } catch (err) {
      console.error(err);
      return json({ error: "server" }, 500);
    }
  },
};

async function route(request, env, ctx, url) {
  const path = url.pathname;
  if (path === "/api/delade") {
    if (request.method === "GET") return cached(request, ctx, () => list(env, url.searchParams.get("cursor")));
    if (request.method !== "POST") return json({ error: "method" }, 405, { allow: "GET, POST" });
    if (!safeSameSite(request, url)) return json({ error: "origin" }, 403);
    return share(request, env);
  }
  const part = path.match(/^\/api\/delade\/([^/]+)(?:\/(bild|anmal|ta-bort))?$/);
  if (!part || !ID.test(part[1])) return null;
  const [, id, what] = part;
  if (!what || what === "bild") {
    if (request.method !== "GET") return json({ error: "method" }, 405, { allow: "GET" });
    return what ? cached(request, ctx, () => photo(env, id)) : one(env, id);
  }
  if (request.method !== "POST") return json({ error: "method" }, 405, { allow: "POST" });
  if (!safeSameSite(request, url)) return json({ error: "origin" }, 403);
  return what === "anmal" ? report(request, env, id) : undo(request, env, id);
}

// sameSite, with an unreadable Origin (e.g. "null") a refusal rather than an error.
function safeSameSite(request, url) {
  try { return sameSite(request, url); } catch { return false; }
}

// A GET answered from Cloudflare's edge cache when it is there; the answer is put there when it may be
// kept (its Cache-Control says public). Where the cache is unavailable, the answer is simply made.
async function cached(request, ctx, make) {
  const cache = globalThis.caches?.default;
  const key = new Request(new URL(request.url).toString(), { method: "GET" });
  const hit = cache && (await cache.match(key).catch(() => null));
  if (hit) return hit;
  const response = await make();
  if (cache && response.ok && /public/.test(response.headers.get("cache-control") ?? "")) {
    const put = cache.put(key, response.clone()).catch(() => {});
    if (ctx?.waitUntil) ctx.waitUntil(put); else await put;
  }
  return response;
}

// The reading as the reader gives it, only its names and colours, each checked.
export function cleanReading(r) {
  if (!r || typeof r !== "object" || !r.picked || typeof r.picked !== "object" || !r.colours || typeof r.colours !== "object") return null;
  const picked = {}, colours = {};
  for (const k of PICKED) {
    const v = r.picked[k];
    if (v === undefined) continue;
    if (typeof v !== "string" || !NAME.test(v)) return null;
    picked[k] = v;
  }
  for (const k of COLOURS) {
    const v = r.colours[k];
    if (v === undefined) continue;
    if (typeof v !== "string" || !HEX.test(v)) return null;
    colours[k] = v;
  }
  return picked.ref ? { picked, colours } : null;
}

export function base64Bytes(text) {
  if (typeof text !== "string" || text.length > Math.ceil(MAX_PHOTO / 3) * 4 || !/^[A-Za-z0-9+/]+={0,2}$/.test(text)) return null;
  let bin;
  try { bin = atob(text); } catch { return null; }
  const out = new Uint8Array(bin.length);
  for (let i = 0; i < bin.length; i++) out[i] = bin.charCodeAt(i);
  return out;
}

async function share(request, env) {
  if (!(request.headers.get("content-type") ?? "").startsWith("application/json")) return json({ error: "json only" }, 415);
  const text = await bounded(request, MAX_BODY);
  if (text === null) return json({ error: "too large" }, 413);
  let body;
  try { body = JSON.parse(new TextDecoder().decode(text)); } catch { body = null; }
  const reading = cleanReading(body?.reading);
  const bytes = base64Bytes(body?.photo);
  const run = typeof body?.run === "string" && NAME.test(body.run) ? body.run : null;
  if (!reading || !bytes || bytes.length > MAX_PHOTO) return json({ error: "not a share" }, 400);
  const size = jpegSize(bytes, { minBytes: 1024, maxSide: MAX_SIDE });
  if (!size) return json({ error: "not a picture" }, 400);
  if (await overLimit(request, env, "delade", PER_HOUR)) return json({ error: "slow down" }, 429, { "retry-after": "3600" });
  if (await dayFull(env, "delade", PER_DAY)) return json({ error: "full today" }, 503);
  const check = await checkKeyboard(env, bytes);
  if (!check.keyboard) return json({ error: "not a keyboard" }, 422);
  const id = newId(), token = hex(16), shared = new Date().toISOString();
  const metadata = { shared, reading, run, w: size[0], h: size[1], score: check.score, reports: 0, token: await sha256(token) };
  if (JSON.stringify(metadata).length > 1000) return json({ error: "not a share" }, 400);
  await env.DELADE.put(`delad/${id}`, bytes, { metadata });
  return json({ id, token });
}

const visible = (metadata) => metadata && (metadata.reports ?? 0) < REPORTS_TO_HIDE;

async function list(env, cursor) {
  const page = await env.DELADE.list({ prefix: "delad/", limit: PAGE, cursor: cursor && cursor.length < 512 ? cursor : undefined });
  const items = page.keys.filter((k) => visible(k.metadata))
    .map((k) => ({ id: k.name.slice(6), shared: k.metadata.shared, w: k.metadata.w, h: k.metadata.h }));
  return json({ items, cursor: page.list_complete ? null : page.cursor }, 200, { "cache-control": `public, max-age=${LIST_SECONDS}` });
}

async function one(env, id) {
  const { metadata } = await env.DELADE.getWithMetadata(`delad/${id}`, "arrayBuffer");
  if (!visible(metadata)) return json({ error: "not found" }, 404);
  const { shared, reading, run } = metadata;
  return json({ id, shared, reading, run }, 200, { "cache-control": "public, max-age=300" });
}

async function photo(env, id) {
  const { value, metadata } = await env.DELADE.getWithMetadata(`delad/${id}`, "arrayBuffer");
  if (!value || !visible(metadata)) return json({ error: "not found" }, 404);
  return new Response(value, { headers: { "content-type": "image/jpeg", "cache-control": "public, max-age=600", "x-content-type-options": "nosniff" } });
}

// One report per sender and share (under the hour's salted hash, as the try limit), counted in the
// share's metadata; at REPORTS_TO_HIDE it leaves the list and its pages (kept for the owner to look at).
async function report(request, env, id) {
  const { value, metadata } = await env.DELADE.getWithMetadata(`delad/${id}`, "arrayBuffer");
  if (!value || !metadata) return json({ error: "not found" }, 404);
  if (await overLimit(request, env, `anmal/${id}`, 1)) return json({ ok: true });
  const reports = (metadata.reports ?? 0) + 1;
  await env.DELADE.put(`delad/${id}`, value, { metadata: { ...metadata, reports } });
  return json({ ok: true, hidden: reports >= REPORTS_TO_HIDE });
}

async function undo(request, env, id) {
  const token = request.headers.get("x-token") ?? "";
  if (!TOKEN.test(token)) return json({ error: "token" }, 403);
  const { metadata } = await env.DELADE.getWithMetadata(`delad/${id}`, "arrayBuffer");
  if (!metadata || metadata.token !== (await sha256(token))) return json({ error: "token" }, 403);
  await env.DELADE.delete(`delad/${id}`);
  return json({ ok: true, deleted: true });
}
