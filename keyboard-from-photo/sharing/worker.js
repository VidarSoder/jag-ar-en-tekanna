// SeeTangent's server side, on Cloudflare Pages: publishing/build.mjs bundles this file as the site's
// _worker.js, and _routes.json sends it only /api/*, / and /delade; every other request is the static site. Shared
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
import { base64Bytes, cleanReading, MAX_PHOTO, MAX_SIDE, NAME } from "./share-input.js";

const MAX_BODY = 360 * 1024; // bytes (photo JPEG + optional 3D render printscreen JPEG + reading JSON)
const PER_HOUR = 6, PER_DAY = 250; // tries per sender, and for the site
const PAGE = 24, REPORTS_TO_HIDE = 3, LIST_SECONDS = 15;

export default {
  async fetch(request, env, ctx) {
    const url = new URL(request.url);
    if (!url.pathname.startsWith("/api/")) {
      if (url.pathname === "/delade" && request.method === "GET") return galleryPage(request, env, ctx, url);
      const delad = url.pathname === "/" && request.method === "GET" ? url.searchParams.get("delad") : null;
      if (delad && ID.test(delad)) return sharedPage(request, env, ctx, url, delad);
      return env.ASSETS.fetch(request);
    }
    try {
      return (await route(request, env, ctx, url)) ?? json({ error: "not found" }, 404);
    } catch (err) {
      console.error(err);
      return json({ error: "server" }, 500);
    }
  },
};

// The gallery with its first page of shares written into it and their photos asked for at once, so the tiles come with the
// page instead of after it. The page itself is sent before the list is read, so a list that has to be fetched never holds
// up what is drawn first; without a list the page is the plain one, and gallery.js asks for it.
async function galleryPage(request, env, ctx, url) {
  const listUrl = new Request(new URL("/api/delade", url.origin).toString(), { method: "GET" });
  const reading = cached(listUrl, ctx, () => list(env, null)).then((r) => (r.ok ? r.json() : null)).catch(() => null);
  const asset = await env.ASSETS.fetch(request);
  if (asset.status !== 200) return asset;
  const html = await asset.text(), at = html.lastIndexOf("</main>");
  const firstPage = (page) => !page ? "" : page.items.slice(0, 6).map(({ id }) => `<link rel="preload" as="image" href="api/delade/${id}/bild" fetchpriority="high">`).join("")
    + `<script type="application/json" id="first-page">${JSON.stringify(page).replace(/</g, "\\u003c")}</script>`;
  const { readable, writable } = new TransformStream(), out = writable.getWriter(), bytes = new TextEncoder();
  const send = (async () => {
    await out.write(bytes.encode(html.slice(0, at)));
    await out.write(bytes.encode("</main>" + firstPage(await reading) + html.slice(at + "</main>".length)));
    await out.close();
  })().catch(() => {});
  ctx?.waitUntil?.(send);
  const headers = new Headers(asset.headers);
  for (const h of ["content-length", "etag", "last-modified"]) headers.delete(h);
  return new Response(readable, { status: 200, headers });
}

// Rewrite Open Graph / Twitter image tags on /?delad=<id> so pasted links show the shared keyboard photo.
async function sharedPage(request, env, ctx, url, id) {
  const [asset, metaRes] = await Promise.all([
    env.ASSETS.fetch(request),
    env.DELADE.getWithMetadata(`delad/${id}`, "arrayBuffer").catch(() => ({ metadata: null })),
  ]);
  const meta = metaRes?.metadata;
  if (!asset.ok || !visible(meta)) return asset;
  const imgUrl = `${url.origin}/api/delade/${id}/bild`;
  const pageUrl = `${url.origin}/?delad=${id}`;
  const html = (await asset.text())
    .replace(/<meta property="og:url" content="[^"]*">/, `<meta property="og:url" content="${pageUrl}">`)
    .replace(/<meta property="og:title" content="[^"]*">/, `<meta property="og:title" content="Delat tangentbord – SeeTangent">`)
    .replace(/<meta property="og:image" content="[^"]*">/, `<meta property="og:image" content="${imgUrl}">`)
    .replace(/<meta property="og:image:secure_url" content="[^"]*">/, `<meta property="og:image:secure_url" content="${imgUrl}">`)
    .replace(/<meta property="og:image:width" content="[^"]*">/, `<meta property="og:image:width" content="${meta.w || 768}">`)
    .replace(/<meta property="og:image:height" content="[^"]*">/, `<meta property="og:image:height" content="${meta.h || 576}">`)
    .replace(/<meta name="twitter:title" content="[^"]*">/, `<meta name="twitter:title" content="Delat tangentbord – SeeTangent">`)
    .replace(/<meta name="twitter:image" content="[^"]*">/, `<meta name="twitter:image" content="${imgUrl}">`);
  const headers = new Headers(asset.headers);
  headers.delete("content-length");
  return new Response(html, { status: asset.status, headers });
}

function bustCache(url, ctx, paths) {
  const cache = globalThis.caches?.default;
  if (!cache) return;
  const work = Promise.all(paths.map((p) => cache.delete(new Request(new URL(p, url.origin).toString(), { method: "GET" })).catch(() => {})));
  if (ctx?.waitUntil) ctx.waitUntil(work);
}

async function route(request, env, ctx, url) {
  const path = url.pathname;
  if (path === "/api/delade") {
    if (request.method === "GET") return cached(request, ctx, () => list(env, url.searchParams.get("cursor")));
    if (request.method !== "POST") return json({ error: "method" }, 405, { allow: "GET, POST" });
    if (!safeSameSite(request, url)) return json({ error: "origin" }, 403);
    return share(request, env, ctx, url);
  }
  const part = path.match(/^\/api\/delade\/([^/]+)(?:\/(bild|modell|anmal|ta-bort))?$/);
  if (!part || !ID.test(part[1])) return null;
  const [, id, what] = part;
  if (!what || what === "bild" || what === "modell") {
    if (request.method !== "GET") return json({ error: "method" }, 405, { allow: "GET" });
    return what === "bild" ? cached(request, ctx, () => photo(env, id))
      : what === "modell" ? cached(request, ctx, () => renderPhoto(env, id))
      : cached(request, ctx, () => one(env, id));
  }
  if (request.method !== "POST") return json({ error: "method" }, 405, { allow: "POST" });
  if (!safeSameSite(request, url)) return json({ error: "origin" }, 403);
  return what === "anmal" ? report(request, env, ctx, url, id) : undo(request, env, ctx, url, id);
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

async function share(request, env, ctx, url) {
  if (!(request.headers.get("content-type") ?? "").startsWith("application/json")) return json({ error: "json only" }, 415);
  const text = await bounded(request, MAX_BODY);
  if (text === null) return json({ error: "too large" }, 413);
  let body;
  try { body = JSON.parse(new TextDecoder().decode(text)); } catch { body = null; }
  const reading = cleanReading(body?.reading);
  const bytes = base64Bytes(body?.photo);
  const renderBytes = body?.render !== undefined ? base64Bytes(body.render) : null;
  const run = typeof body?.run === "string" && NAME.test(body.run) ? body.run : null;
  const keys = Number.isInteger(body?.keys) && body.keys > 0 && body.keys <= 250 ? body.keys : undefined;
  if (!reading || !bytes || bytes.length > MAX_PHOTO) return json({ error: "not a share" }, 400);
  if (body?.render !== undefined && (!renderBytes || renderBytes.length > MAX_PHOTO || !jpegSize(renderBytes, { minBytes: 512, maxSide: MAX_SIDE }))) {
    return json({ error: "not a picture" }, 400);
  }
  const size = jpegSize(bytes, { minBytes: 1024, maxSide: MAX_SIDE });
  if (!size) return json({ error: "not a picture" }, 400);
  if (await overLimit(request, env, "delade", PER_HOUR)) return json({ error: "slow down" }, 429, { "retry-after": "3600" });
  if (await dayFull(env, "delade", PER_DAY)) return json({ error: "full today" }, 503);
  const check = await checkKeyboard(env, bytes);
  if (!check.keyboard) return json({ error: "not a keyboard" }, 422);
  const id = newId(), token = hex(16), shared = new Date().toISOString();
  const metadata = {
    shared, reading, run, w: size[0], h: size[1], score: check.score, reports: 0, token: await sha256(token),
    ...(renderBytes ? { hasRender: true } : {}),
    ...(keys ? { keys } : {}),
  };
  if (JSON.stringify(metadata).length > 1000) return json({ error: "not a share" }, 400);
  await Promise.all([
    env.DELADE.put(`delad/${id}`, bytes, { metadata }),
    ...(renderBytes ? [env.DELADE.put(`render/${id}`, renderBytes)] : []),
  ]);
  bustCache(url, ctx, ["/api/delade"]);
  return json({ id, token });
}

const visible = (metadata) => metadata && (metadata.reports ?? 0) < REPORTS_TO_HIDE;

async function list(env, cursor) {
  const page = await env.DELADE.list({ prefix: "delad/", limit: PAGE, cursor: cursor && cursor.length < 512 ? cursor : undefined });
  const items = page.keys.filter((k) => visible(k.metadata))
    .map((k) => ({ id: k.name.slice(6), shared: k.metadata.shared, w: k.metadata.w, h: k.metadata.h, ...(k.metadata.hasRender ? { render: true } : {}) }));
  return json({ items, cursor: page.list_complete ? null : page.cursor }, 200, { "cache-control": `public, max-age=${LIST_SECONDS}, stale-while-revalidate=60` });
}

async function one(env, id) {
  const { metadata } = await env.DELADE.getWithMetadata(`delad/${id}`, "arrayBuffer");
  if (!visible(metadata)) return json({ error: "not found" }, 404);
  const { shared, reading, run, hasRender, keys } = metadata;
  return json({ id, shared, reading, run, ...(hasRender ? { render: true } : {}), ...(keys ? { keys } : {}) }, 200, { "cache-control": "public, max-age=300, stale-while-revalidate=3600" });
}

async function photo(env, id) {
  const { value, metadata } = await env.DELADE.getWithMetadata(`delad/${id}`, "arrayBuffer");
  if (!value || !visible(metadata)) return json({ error: "not found" }, 404);
  return new Response(value, { headers: { "content-type": "image/jpeg", "cache-control": "public, max-age=3600, stale-while-revalidate=86400", "x-content-type-options": "nosniff" } });
}

async function renderPhoto(env, id) {
  const [{ metadata }, value] = await Promise.all([
    env.DELADE.getWithMetadata(`delad/${id}`, "arrayBuffer"),
    env.DELADE.get(`render/${id}`, "arrayBuffer"),
  ]);
  if (!value || !visible(metadata)) return json({ error: "not found" }, 404);
  return new Response(value, { headers: { "content-type": "image/jpeg", "cache-control": "public, max-age=3600, stale-while-revalidate=86400", "x-content-type-options": "nosniff" } });
}

// One report per sender and share (under the hour's salted hash, as the try limit), counted in the
// share's metadata; at REPORTS_TO_HIDE it leaves the list and its pages (kept for the owner to look at).
async function report(request, env, ctx, url, id) {
  const { value, metadata } = await env.DELADE.getWithMetadata(`delad/${id}`, "arrayBuffer");
  if (!value || !metadata) return json({ error: "not found" }, 404);
  if (await overLimit(request, env, `anmal/${id}`, 1)) return json({ ok: true });
  const reports = (metadata.reports ?? 0) + 1;
  await env.DELADE.put(`delad/${id}`, value, { metadata: { ...metadata, reports } });
  if (reports >= REPORTS_TO_HIDE) bustCache(url, ctx, ["/api/delade", `/api/delade/${id}`, `/api/delade/${id}/bild`, `/api/delade/${id}/modell`]);
  return json({ ok: true, hidden: reports >= REPORTS_TO_HIDE });
}

async function undo(request, env, ctx, url, id) {
  const token = request.headers.get("x-token") ?? "";
  if (!TOKEN.test(token)) return json({ error: "token" }, 403);
  const { metadata } = await env.DELADE.getWithMetadata(`delad/${id}`, "arrayBuffer");
  if (!metadata || metadata.token !== (await sha256(token))) return json({ error: "token" }, 403);
  await Promise.all([env.DELADE.delete(`delad/${id}`), env.DELADE.delete(`render/${id}`)]);
  bustCache(url, ctx, ["/api/delade", `/api/delade/${id}`, `/api/delade/${id}/bild`, `/api/delade/${id}/modell`]);
  return json({ ok: true, deleted: true });
}
