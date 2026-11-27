// Sharing a keyboard to the site's gallery (the server is keyboard-from-photo/sharing/worker.js): the photo
// shrunk to the reader's own 384 px and drawn into a fresh JPEG (so none of the photo file's metadata, no
// location), and what the reader read from it (names and colours). Only when the person presses share;
// takeBack undoes it with the token kept in this browser.

export const SIDE = 384, MAX_BYTES = 60 * 1024;   // the server takes at most 384 px and 64 kB
const KEPT = "seetangent-delade";                  // localStorage: { id: token } of this browser's shares

// A JPEG of the bitmap at most SIDE px on its longest side and under MAX_BYTES, as base64.
export async function smallJpeg(bitmap) {
  const s = Math.min(1, SIDE / Math.max(bitmap.width, bitmap.height));
  const canvas = new OffscreenCanvas(Math.max(1, Math.round(bitmap.width * s)), Math.max(1, Math.round(bitmap.height * s)));
  canvas.getContext("2d").drawImage(bitmap, 0, 0, canvas.width, canvas.height);
  for (const quality of [0.78, 0.68, 0.58, 0.48]) {
    const blob = await canvas.convertToBlob({ type: "image/jpeg", quality });
    if (blob.size <= MAX_BYTES) {
      const bytes = new Uint8Array(await blob.arrayBuffer());
      let bin = "";
      for (let i = 0; i < bytes.length; i += 0x8000) bin += String.fromCharCode(...bytes.subarray(i, i + 0x8000));
      return btoa(bin);
    }
  }
  return null;
}

// Resolves to { id } when shared, or { error } with why not: "keyboard" (the check saw none), "busy"
// (too many tries; try later), "failed" (anything else).
export async function shareKeyboard({ bitmap, reading, run }) {
  try {
    const photo = await smallJpeg(bitmap);
    if (!photo) return { error: "failed" };
    const res = await fetch("api/delade", { method: "POST", headers: { "content-type": "application/json" },
      body: JSON.stringify({ photo, reading: { picked: reading.picked, colours: reading.colours }, run }) });
    if (res.status === 422) return { error: "keyboard" };
    if (res.status === 429 || res.status === 503) return { error: "busy" };
    if (!res.ok) { console.warn("share refused:", res.status, await res.text()); return { error: "failed" }; }
    const { id, token } = await res.json();
    keep(id, token);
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
    if (ok) { const all = kept(); delete all[id]; save(all); }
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

// A shared keyboard: its reading and photo, or null when it is gone.
export async function loadShared(id) {
  if (!/^[0-9]{13}-[a-f0-9]{12}$/.test(id)) return null;
  try {
    const res = await fetch(`api/delade/${id}`);
    if (!res.ok) return null;
    const share = await res.json();
    const bitmap = await fetch(`api/delade/${id}/bild`).then((r) => (r.ok ? r.blob() : Promise.reject(r.status))).then(createImageBitmap);
    return { ...share, bitmap };
  } catch {
    return null;
  }
}

export async function report(id) {
  try { return (await fetch(`api/delade/${encodeURIComponent(id)}/anmal`, { method: "POST" })).ok; } catch { return false; }
}
