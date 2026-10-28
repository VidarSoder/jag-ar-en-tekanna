// Sharing a cup to the gallery to come (the server side is mug-from-photo/reporting/gallery.js):
// the cup's description (mug/1) and when it was made, the app's and models' versions, a smaller
// copy of the photo and a picture of the 3D cup, each a fresh JPEG drawn from its pixels (so none
// of the photo file's metadata). Only when the person presses share; undoShare takes it all back.

const APP_VERSION = document.querySelector('meta[name="app-version"]')?.content ?? "dev";
const PHOTO_SIDE = 800, PICTURE_SIDE = 1024; // px, the longest side
const BACKDROP = "#ece4d9"; // the stage's colour behind the 3D cup (its canvas is transparent)

// Resolves to { id, token } (keep it to undo), or null when it could not be shared.
export async function shareCup({ mug, made, models, photo, picture }) {
  try {
    const res = await fetch("api/galleri", { method: "POST", headers: { "content-type": "application/json" }, body: JSON.stringify({ made, app: APP_VERSION, models, mug }) });
    if (!res.ok) return null;
    const ticket = await res.json();
    // One after the other: each marks itself in the share's record, and two at once would
    // overwrite each other's mark.
    const sent = (await send(`api/galleri/${ticket.id}/foto`, await jpeg(photo, PHOTO_SIDE), ticket.token))
      && (await send(`api/galleri/${ticket.id}/bild`, await jpeg(picture, PICTURE_SIDE, BACKDROP), ticket.token));
    if (sent) return ticket;
    await undoShare(ticket); // half a share is no share
    return null;
  } catch {
    return null;
  }
}

export async function undoShare({ id, token }) {
  try {
    return (await fetch(`api/galleri/${encodeURIComponent(id)}/ta-bort`, { method: "POST", headers: { "x-token": token } })).ok;
  } catch {
    return false;
  }
}

const send = async (url, body, token) => (await fetch(url, { method: "POST", headers: { "content-type": "image/jpeg", "x-token": token }, body })).ok;

async function jpeg(bitmap, side, backdrop = null) {
  const s = Math.min(1, side / Math.max(bitmap.width, bitmap.height));
  const canvas = new OffscreenCanvas(Math.round(bitmap.width * s), Math.round(bitmap.height * s));
  const ctx = canvas.getContext("2d");
  if (backdrop) { ctx.fillStyle = backdrop; ctx.fillRect(0, 0, canvas.width, canvas.height); }
  ctx.drawImage(bitmap, 0, 0, canvas.width, canvas.height);
  return canvas.convertToBlob({ type: "image/jpeg", quality: 0.85 });
}
