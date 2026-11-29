// Sharing a keyboard to the site's gallery (the server is keyboard-from-photo/sharing/worker.js): the photo
// cropped cleanly around the keyboard, shrunk to at most 768 px and drawn into a fresh JPEG (so none of
// the photo file's metadata, no location), plus what the reader read from it (names, colours, corners).
// Only when the person presses share; takeBack undoes it with the token kept in this browser.

export const SIDE = 768, MAX_BYTES = 120 * 1024;   // the server takes at most 768 px and 128 kB
const KEPT = "seetangent-delade";                  // localStorage: { id: token } of this browser's shares
const LIST_CACHE = "seetangent-delade-list";       // sessionStorage: ordered list of shared records for instant nav
const prefetched = new Map();                      // id -> Promise<{ ...share, blob, bitmap } | null>

// Smart crop rectangle around the 4 normalised corners [0..1] when the keyboard fills < 72% of the photo
// (e.g. wide desk shots), keeping ~14% margin so the server's keyboard check and gallery tiles stay crisp.
function cropBox(w, h, corners) {
  if (!Array.isArray(corners) || corners.length !== 4) return { sx: 0, sy: 0, sw: w, sh: h, corners: null };
  let x0 = Infinity, y0 = Infinity, x1 = -Infinity, y1 = -Infinity;
  for (const [cx, cy] of corners) {
    if (!Number.isFinite(cx) || !Number.isFinite(cy)) return { sx: 0, sy: 0, sw: w, sh: h, corners: null };
    x0 = Math.min(x0, cx); y0 = Math.min(y0, cy);
    x1 = Math.max(x1, cx); y1 = Math.max(y1, cy);
  }
  const bw = x1 - x0, bh = y1 - y0;
  if (bw < 0.08 || bh < 0.05 || bw * bh >= 0.72) {
    return { sx: 0, sy: 0, sw: w, sh: h, corners: corners.map(([x, y]) => [Math.round(x * 1e4) / 1e4, Math.round(y * 1e4) / 1e4]) };
  }
  const padX = Math.max(bw * 0.14, 0.04), padY = Math.max(bh * 0.18, 0.05);
  const cx0 = Math.max(0, x0 - padX), cy0 = Math.max(0, y0 - padY);
  const cx1 = Math.min(1, x1 + padX), cy1 = Math.min(1, y1 + padY);
  const sx = Math.floor(cx0 * w), sy = Math.floor(cy0 * h);
  const sw = Math.max(1, Math.min(w - sx, Math.ceil((cx1 - cx0) * w)));
  const sh = Math.max(1, Math.min(h - sy, Math.ceil((cy1 - cy0) * h)));
  const mapped = corners.map(([x, y]) => [
    Math.round(((x * w - sx) / sw) * 1e4) / 1e4,
    Math.round(((y * h - sy) / sh) * 1e4) / 1e4,
  ]);
  return { sx, sy, sw, sh, corners: mapped };
}

// A JPEG of the bitmap (optionally smart-cropped around corners) at most SIDE px on its longest side
// and under MAX_BYTES, as { photo: base64, corners }.
export async function smallJpeg(bitmap, corners = null) {
  const box = cropBox(bitmap.width, bitmap.height, corners);
  const s = Math.min(1, SIDE / Math.max(box.sw, box.sh));
  const canvas = new OffscreenCanvas(Math.max(1, Math.round(box.sw * s)), Math.max(1, Math.round(box.sh * s)));
  canvas.getContext("2d").drawImage(bitmap, box.sx, box.sy, box.sw, box.sh, 0, 0, canvas.width, canvas.height);
  for (const quality of [0.82, 0.74, 0.64, 0.54, 0.44]) {
    const blob = await canvas.convertToBlob({ type: "image/jpeg", quality });
    if (blob.size <= MAX_BYTES) {
      const bytes = new Uint8Array(await blob.arrayBuffer());
      let bin = "";
      for (let i = 0; i < bytes.length; i += 0x8000) bin += String.fromCharCode(...bytes.subarray(i, i + 0x8000));
      return { photo: btoa(bin), corners: box.corners };
    }
  }
  return null;
}

// Captures a crisp 3D printscreen JPEG (<= SIDE px, <= MAX_BYTES) directly from <model-viewer>,
// snapping to the finished rest frame if an optional prepareFrame() hook is given, and center-cropping
// wide viewports to ~4:3 around the keyboard so it pairs cleanly beside the photo.
export async function captureRenderJpeg(mv, prepareFrame = null) {
  if (!mv || typeof mv.toBlob !== "function") return null;
  let restore = null;
  try {
    if (typeof prepareFrame === "function") restore = await prepareFrame();
    const raw = await mv.toBlob({ mimeType: "image/png", idealAspect: false });
    if (!raw) return null;
    const bmp = await createImageBitmap(raw);
    try {
      const targetAr = 4 / 3;
      let sx = 0, sy = 0, sw = bmp.width, sh = bmp.height;
      if (sw / sh > targetAr * 1.12) {
        sw = Math.round(sh * targetAr);
        sx = Math.round((bmp.width - sw) / 2);
      } else if (sh / sw > 1.25) {
        sh = Math.round(sw / targetAr);
        sy = Math.round((bmp.height - sh) / 2);
      }
      const s = Math.min(1, SIDE / Math.max(sw, sh));
      const canvas = new OffscreenCanvas(Math.max(1, Math.round(sw * s)), Math.max(1, Math.round(sh * s)));
      canvas.getContext("2d").drawImage(bmp, sx, sy, sw, sh, 0, 0, canvas.width, canvas.height);
      for (const quality of [0.84, 0.74, 0.64, 0.54]) {
        const blob = await canvas.convertToBlob({ type: "image/jpeg", quality });
        if (blob.size <= MAX_BYTES) {
          const bytes = new Uint8Array(await blob.arrayBuffer());
          let bin = "";
          for (let i = 0; i < bytes.length; i += 0x8000) bin += String.fromCharCode(...bytes.subarray(i, i + 0x8000));
          return btoa(bin);
        }
      }
      return null;
    } finally {
      bmp.close?.();
    }
  } catch {
    return null;
  } finally {
    restore?.();
  }
}

// Pre-encodes both the cropped photo JPEG and the 3D render printscreen while the confirmation dialog is open.
export async function prepareShare(file, corners = null, viewer = null, prepareFrame = null) {
  const photoJob = createImageBitmap(file).then(async (bitmap) => {
    try { return await smallJpeg(bitmap, corners); }
    finally { bitmap.close?.(); }
  });
  const renderJob = viewer ? captureRenderJpeg(viewer, prepareFrame) : Promise.resolve(null);
  const [encoded, render] = await Promise.all([photoJob, renderJob]);
  return encoded ? { ...encoded, render } : null;
}

// Resolves to { id } when shared, or { error } with why not: "keyboard" (the check saw none), "busy"
// (too many tries; try later), "failed" (anything else).
export async function shareKeyboard({ bitmap, prepared = null, reading, run, keys = null }) {
  try {
    const encoded = prepared ?? (await smallJpeg(bitmap, reading.corners));
    if (!encoded?.photo) return { error: "failed" };
    const payload = { picked: reading.picked, colours: reading.colours };
    if (encoded.corners) payload.corners = encoded.corners;
    const body = { photo: encoded.photo, reading: payload, run };
    if (encoded.render) body.render = encoded.render;
    if (Number.isInteger(keys) && keys > 0) body.keys = keys;
    const res = await fetch("api/delade", { method: "POST", headers: { "content-type": "application/json" },
      body: JSON.stringify(body) });
    if (res.status === 422) return { error: "keyboard" };
    if (res.status === 429 || res.status === 503) return { error: "busy" };
    if (!res.ok) { console.warn("share refused:", res.status, await res.text()); return { error: "failed" }; }
    const { id, token } = await res.json();
    keep(id, token);
    clearCachedList();
    return { id };
  } catch (err) {
    console.warn("share failed:", err);
    return { error: "failed" };
  }
}

export async function takeBack(id) {
  const token = kept()[id];
  if (!token) return false;
  try {
    const ok = (await fetch(`api/delade/${encodeURIComponent(id)}/ta-bort`, { method: "POST", headers: { "x-token": token } })).ok;
    if (ok) {
      const all = kept(); delete all[id]; save(all);
      prefetched.delete(id);
      clearCachedList();
    }
    return ok;
  } catch {
    return false;
  }
}

export const mine = (id) => Boolean(kept()[id]);
export const shareUrl = (id) => new URL(`./?delad=${encodeURIComponent(id)}`, document.baseURI).href;

function kept() {
  try { return JSON.parse(localStorage.getItem(KEPT) ?? "{}") ?? {}; } catch { return {}; }
}
function save(all) {
  try { localStorage.setItem(KEPT, JSON.stringify(all)); } catch { /* private window: the share stays, only undo is lost */ }
}
function keep(id, token) { save({ ...kept(), [id]: token }); }

export function saveSharedList(items, cursor = null) {
  try { sessionStorage.setItem(LIST_CACHE, JSON.stringify({ items, cursor, at: Date.now() })); } catch {}
}
export function readSharedList() {
  try {
    const raw = JSON.parse(sessionStorage.getItem(LIST_CACHE) ?? "null");
    if (raw && Array.isArray(raw.items) && Date.now() - (raw.at ?? 0) < 5 * 60 * 1000) return raw;
  } catch {}
  return null;
}
function clearCachedList() {
  try { sessionStorage.removeItem(LIST_CACHE); } catch {}
}

export async function listShared(cursor = null) {
  const res = await fetch(`api/delade${cursor ? `?cursor=${encodeURIComponent(cursor)}` : ""}`);
  if (!res.ok) throw new Error(`list ${res.status}`);
  return res.json();
}

const warmedImages = new Set();
export function warmSharedImages(id, hasRender = true) {
  if (!/^[0-9]{13}-[a-f0-9]{12}$/.test(id)) return;
  for (const kind of hasRender ? ["bild", "modell"] : ["bild"]) {
    const url = `api/delade/${id}/${kind}`;
    if (warmedImages.has(url)) continue;
    warmedImages.add(url);
    const img = new Image();
    img.decoding = "async";
    img.src = url;
  }
}

async function fetchShared(id) {
  if (!/^[0-9]{13}-[a-f0-9]{12}$/.test(id)) return null;
  try {
    const [metaRes, imgRes] = await Promise.all([fetch(`api/delade/${id}`), fetch(`api/delade/${id}/bild`)]);
    if (!metaRes.ok || !imgRes.ok) return null;
    const [share, blob] = await Promise.all([metaRes.json(), imgRes.blob()]);
    if (share.render) warmSharedImages(id, true);
    const bitmap = await createImageBitmap(blob);
    return { ...share, blob, bitmap };
  } catch {
    return null;
  }
}

// Prefetches a shared keyboard's metadata + JPEG in parallel so navigating to it feels instantaneous.
export function prefetchShared(id) {
  if (!/^[0-9]{13}-[a-f0-9]{12}$/.test(id) || prefetched.has(id)) return;
  if (prefetched.size >= 16) prefetched.delete(prefetched.keys().next().value);
  const p = fetchShared(id).then((r) => { if (!r) prefetched.delete(id); return r; });
  prefetched.set(id, p);
}

// A shared keyboard: its reading, JPEG blob and ImageBitmap, or null when it is gone.
// Returns a fresh ImageBitmap copy if reused from cache so transferring it to a canvas never empties the cache.
export async function loadShared(id) {
  if (!/^[0-9]{13}-[a-f0-9]{12}$/.test(id)) return null;
  let p = prefetched.get(id);
  if (!p) {
    p = fetchShared(id).then((r) => { if (!r) prefetched.delete(id); return r; });
    if (prefetched.size >= 16) prefetched.delete(prefetched.keys().next().value);
    prefetched.set(id, p);
  }
  const hit = await p;
  if (!hit) return null;
  const bitmap = await createImageBitmap(hit.blob);
  return { ...hit, bitmap };
}

export async function report(id) {
  try { return (await fetch(`api/delade/${encodeURIComponent(id)}/anmal`, { method: "POST" })).ok; } catch { return false; }
}
