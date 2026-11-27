// What a share may carry, checked on the server (worker.js): the photo as base64 of at most MAX_PHOTO
// bytes and MAX_SIDE px, and the reading as only the reader's names and #rrggbb colours. (Apart from
// worker.js because a Worker's main module may export only its handler.)

export const MAX_PHOTO = 64 * 1024; // bytes (a 384 px JPEG is about 20-40 kB)
export const MAX_SIDE = 384; // px: the reader's own input, so the photo is as small as it can be and still read
const PICKED = ["ref", "language", "standard", "size", "split", "profile", "build", "exposure", "model"];
const COLOURS = ["case", "alphaCap", "alphaLegend", "modifierCap", "accentCap"];
export const NAME = /^[A-Za-z0-9:_.+-]{1,64}$/;
const HEX = /^#[0-9a-f]{6}$/;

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
