// What a share may carry, checked on the server (worker.js): the photo as base64 of at most MAX_PHOTO
// bytes and MAX_SIDE px, and the reading as only the reader's names and #rrggbb colours. (Apart from
// worker.js because a Worker's main module may export only its handler.)

export const MAX_PHOTO = 128 * 1024; // bytes (a 768 px JPEG is about 35-85 kB)
export const MAX_SIDE = 768; // px: sharp enough for pass 2 key reading & photo-printed novelties, still tiny
const PICKED = ["ref", "language", "standard", "size", "split", "profile", "build", "exposure", "model"];
const COLOURS = ["case", "alphaCap", "alphaLegend", "modifierCap", "accentCap"];
export const NAME = /^[A-Za-z0-9:_.+-]{1,64}$/;
const HEX = /^#[0-9a-f]{6}$/;

// The reading as the reader gives it: names, #rrggbb colours, and optional 4 normalised corners [0..1]
// so recipients can run pass 2 directly on the shared photo without re-running pass 1.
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
  if (!picked.ref) return null;
  const out = { picked, colours };
  if (r.corners !== undefined) {
    if (!Array.isArray(r.corners) || r.corners.length !== 4) return null;
    const corners = [];
    for (const pt of r.corners) {
      if (!Array.isArray(pt) || pt.length !== 2) return null;
      const [x, y] = pt;
      if (typeof x !== "number" || typeof y !== "number" || !Number.isFinite(x) || !Number.isFinite(y)) return null;
      if (x < -0.25 || x > 1.25 || y < -0.25 || y > 1.25) return null;
      corners.push([Math.round(x * 1e4) / 1e4, Math.round(y * 1e4) / 1e4]);
    }
    out.corners = corners;
  }
  return out;
}

export function base64Bytes(text) {
  if (typeof text !== "string" || text.length > Math.ceil(MAX_PHOTO / 3) * 4 || !/^[A-Za-z0-9+/]+={0,2}$/.test(text)) return null;
  let bin;
  try { bin = atob(text); } catch { return null; }
  const out = new Uint8Array(bin.length);
  for (let i = 0; i < bin.length; i++) out[i] = bin.charCodeAt(i);
  return out;
}
