// What every upload to SeeTangent goes through (sharing/worker.js), taken from SeeKopp's
// (mug-from-photo/reporting/guards.js): only from the site's own pages, bodies read no further than
// their limit, whole JPEGs of a sane size, a few requests per sender and hour (under a salted hash of
// the address that expires with the hour), one-time tokens kept only as their hash, plain JSON answers.

export const DAY = 24 * 60 * 60, HOUR = 60 * 60;

// A browser says where a request comes from, and scripts cannot change these headers.
export function sameSite(request, url) {
  const origin = request.headers.get("origin"), site = request.headers.get("sec-fetch-site");
  if (!origin || new URL(origin).host !== url.host) return false;
  return !site || site === "same-origin";
}

// The body, read no further than `max` bytes (a longer one is cut off and refused: null).
export async function bounded(request, max) {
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

// A whole baseline or progressive JPEG (start and end markers, a frame header no bigger than
// maxSide either way); anything else is turned away. Returns [width, height] or null.
export function jpegSize(bytes, { minBytes = 2 * 1024, maxSide = 2400 } = {}) {
  const b = new Uint8Array(bytes), n = b.length;
  if (n < minBytes || b[0] !== 0xff || b[1] !== 0xd8 || b[n - 2] !== 0xff || b[n - 1] !== 0xd9) return null;
  for (let i = 2; i + 9 < n;) {
    if (b[i] !== 0xff) return null;
    const marker = b[i + 1], length = (b[i + 2] << 8) | b[i + 3];
    if (marker === 0xc0 || marker === 0xc2) {
      const h = (b[i + 5] << 8) | b[i + 6], w = (b[i + 7] << 8) | b[i + 8];
      return w > 0 && h > 0 && w <= maxSide && h <= maxSide ? [w, h] : null;
    }
    if (marker === 0xda || length < 2) return null; // the picture data began before any frame header
    i += 2 + length;
  }
  return null;
}

// Requests per sender and hour for `what`, under a hash of the address with a secret salt
// (RATE_SALT on the Pages project "tangent") and the hour: the count is deleted with the hour, the address
// never stored. True when this one is over the limit.
export async function overLimit(request, env, what, perHour) {
  const hour = Math.floor(Date.now() / (HOUR * 1000));
  const who = await sha256(`${env.RATE_SALT ?? ""}|${request.headers.get("cf-connecting-ip") ?? ""}|${hour}`);
  const key = `antal/${what}/${who.slice(0, 32)}`;
  const count = Number((await env.DELADE.get(key)) ?? 0);
  if (count >= perHour) return true;
  await env.DELADE.put(key, String(count + 1), { expirationTtl: HOUR });
  return false;
}

// A count for the whole site and day (KV is eventually consistent: a cap, not an exact count).
// True when the day is full; otherwise counts this one.
export async function dayFull(env, what, perDay) {
  const key = `antal/${what}/${new Date().toISOString().slice(0, 10)}`;
  const today = Number((await env.DELADE.get(key)) ?? 0);
  if (today >= perDay) return true;
  await env.DELADE.put(key, String(today + 1), { expirationTtl: 2 * DAY });
  return false;
}

// An id that sorts newest first (KV lists keys in order): the milliseconds left to 10^13, then random.
export const newId = () => `${String(1e13 - Date.now()).padStart(13, "0")}-${hex(6)}`;
export const ID = /^[0-9]{13}-[a-f0-9]{12}$/, TOKEN = /^[a-f0-9]{32}$/;
export const hex = (bytes) => [...crypto.getRandomValues(new Uint8Array(bytes))].map((v) => v.toString(16).padStart(2, "0")).join("");
export async function sha256(text) {
  const d = await crypto.subtle.digest("SHA-256", new TextEncoder().encode(text));
  return [...new Uint8Array(d)].map((v) => v.toString(16).padStart(2, "0")).join("");
}

export function json(value, status = 200, extra = {}) {
  return new Response(JSON.stringify(value), {
    status,
    headers: { "content-type": "application/json", "cache-control": "no-store", "x-content-type-options": "nosniff", ...extra },
  });
}
