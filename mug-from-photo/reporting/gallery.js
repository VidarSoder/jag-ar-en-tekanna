// Cups shared to the gallery, when the person presses share: a smaller copy of the photo, a
// picture of the 3D cup, the cup's description (mug/1) and when it was made. Kept for a gallery
// to come; nothing is shown anywhere until then, and it can be undone at once with the token.
// The app's side is app/src/reporting/share.js.
//
//   POST /api/galleri                  the cup: { made, app, models, mug }   -> { id, token }
//   POST /api/galleri/<id>/foto        the photo (JPEG, at most 1024 px, header x-token), once
//   POST /api/galleri/<id>/bild        the picture of the 3D cup (the same), once
//   POST /api/galleri/<id>/ta-bort     undo: everything of it deleted (header x-token)

import { HOUR, ID, TOKEN, bounded, dayFull, jpegSize, json, newId, overLimit, sha256, hex } from "./guards.js";

const MAX_ENTRY = 32 * 1024, MAX_IMAGE = 400 * 1024; // bytes
const MAX_SIDE = 1024; // px
const UPLOAD_WINDOW = 30 * 60 * 1000; // ms after the share that its pictures may still come
const PER_HOUR = 6; // shares per sender
const PER_DAY = 100; // shares for the whole site (each about 0.2 MB: KV's free 1 GB holds about 5000)

export async function gallery(request, env, path) {
  if (path === "/api/galleri") return share(request, env);
  const part = path.match(/^\/api\/galleri\/([^/]+)\/(foto|bild|ta-bort)$/);
  if (!part || !ID.test(part[1])) return null;
  const [, id, what] = part;
  const token = request.headers.get("x-token") ?? "";
  if (!TOKEN.test(token)) return json({ error: "token" }, 403);
  const { value: stored, metadata } = await env.REPORTS.getWithMetadata(`galleri/${id}`, "json");
  if (!stored || metadata?.token !== (await sha256(token))) return json({ error: "token" }, 403);
  if (what === "ta-bort") {
    await Promise.all([`galleri/${id}`, `galleri-foto/${id}`, `galleri-bild/${id}`].map((k) => env.REPORTS.delete(k)));
    return json({ ok: true, deleted: true });
  }
  return image(request, env, id, stored, metadata, what);
}

// The fields the app sends: when the cup was made, the app's version, the models' runs and the
// cup's description (mug/1), each checked for type and size.
function clean(body) {
  if (!body || typeof body !== "object" || Array.isArray(body)) return null;
  const made = typeof body.made === "string" && !Number.isNaN(Date.parse(body.made)) ? new Date(body.made).toISOString() : null;
  const mug = body.mug && typeof body.mug === "object" && body.mug.schema === "mug/1" && JSON.stringify(body.mug).length <= 24 * 1024 ? body.mug : null;
  if (!made || !mug) return null;
  const models = body.models && typeof body.models === "object" && JSON.stringify(body.models).length <= 400 ? body.models : null;
  return { made, app: typeof body.app === "string" ? body.app.slice(0, 64) : null, models, mug };
}

async function share(request, env) {
  if (!(request.headers.get("content-type") ?? "").startsWith("application/json")) return json({ error: "json only" }, 415);
  const text = await bounded(request, MAX_ENTRY);
  if (text === null) return json({ error: "too large" }, 413);
  let body;
  try { body = clean(JSON.parse(new TextDecoder().decode(text))); } catch { body = null; }
  if (!body) return json({ error: "not a cup" }, 400);
  if (await overLimit(request, env, "galleri", PER_HOUR)) return json({ error: "slow down" }, 429, { "retry-after": String(HOUR) });
  if (await dayFull(env, "galleri", PER_DAY)) return json({ error: "full today" }, 503);
  const id = newId(), token = hex(16);
  const record = { ...body, id, shared: new Date().toISOString(), photo: false, picture: false }; // ours last
  await env.REPORTS.put(`galleri/${id}`, JSON.stringify(record), { metadata: { token: await sha256(token) } });
  return json({ id, token });
}

async function image(request, env, id, stored, metadata, what) {
  if (request.headers.get("content-type") !== "image/jpeg") return json({ error: "jpeg only" }, 415);
  const flag = what === "foto" ? "photo" : "picture";
  if (stored[flag] || Date.now() - Date.parse(stored.shared) > UPLOAD_WINDOW) return json({ error: "closed" }, 409);
  const bytes = await bounded(request, MAX_IMAGE);
  if (bytes === null) return json({ error: "too large" }, 413);
  if (!jpegSize(bytes, { maxSide: MAX_SIDE })) return json({ error: "not a picture" }, 400);
  await env.REPORTS.put(`galleri-${what}/${id}`, bytes, { metadata: { type: "image/jpeg" } });
  await env.REPORTS.put(`galleri/${id}`, JSON.stringify({ ...stored, [flag]: true }), { metadata });
  return json({ ok: true });
}
