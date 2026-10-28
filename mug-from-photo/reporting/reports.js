// Error reports: a failed reading's report (no photo), and its photo only if the person sends
// it. Both deleted after 90 days. The app's side is app/src/reporting/report.js.
//
//   POST /api/fel             the report (JSON)                      -> { id, token }
//   POST /api/fel/<id>/foto   its photo (JPEG, header x-token), within 30 minutes, once

import { DAY, HOUR, ID, TOKEN, bounded, dayFull, jpegSize, json, newId, overLimit, sha256, hex } from "./guards.js";

const REPORT_DAYS = 90, PHOTO_DAYS = 90; // as the privacy text says (app/licenser.html)
const MAX_REPORT = 16 * 1024, MAX_PHOTO = 2 * 1024 * 1024; // bytes
const PHOTO_WINDOW = 30 * 60 * 1000; // ms after its report that a photo may still come
const PER_HOUR = { report: 20, photo: 4 }; // per sender
const PHOTOS_PER_DAY = 25; // the whole site: 90 days of them stay within KV's free 1 GB

export async function reports(request, env, path) {
  if (path === "/api/fel") return report(request, env);
  const photo = path.match(/^\/api\/fel\/([^/]+)\/foto$/);
  if (photo && ID.test(photo[1])) return savePhoto(request, env, photo[1]);
  return null;
}

// The fields the app sends, each with the longest it may be.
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
  if (await overLimit(request, env, "report", PER_HOUR.report)) return json({ error: "slow down" }, 429, { "retry-after": String(HOUR) });
  const id = newId(), token = hex(16);
  const record = { ...body, id, received: new Date().toISOString(), photoSent: false }; // ours last: a sender cannot set them
  await env.REPORTS.put(`fel/${id}`, JSON.stringify(record), { expirationTtl: REPORT_DAYS * DAY, metadata: { token: await sha256(token) } });
  return json({ id, token, photoDays: PHOTO_DAYS });
}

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
  if (await overLimit(request, env, "photo", PER_HOUR.photo)) return json({ error: "slow down" }, 429, { "retry-after": String(HOUR) });
  if (await dayFull(env, "foto", PHOTOS_PER_DAY)) return json({ error: "full today" }, 503, { "retry-after": String(DAY) });
  await env.REPORTS.put(`foto/${id}`, bytes, { expirationTtl: PHOTO_DAYS * DAY, metadata: { type: "image/jpeg" } });
  await env.REPORTS.put(`fel/${id}`, JSON.stringify({ ...stored, photoSent: true }), { expirationTtl: REPORT_DAYS * DAY, metadata: { token: "used" } });
  return json({ ok: true, deletedAfterDays: PHOTO_DAYS });
}
