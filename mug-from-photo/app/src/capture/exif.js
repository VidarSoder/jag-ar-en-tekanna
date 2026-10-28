// What a photo's own metadata says about the camera, when it says it reliably: the lens's
// focal length (35 mm equivalent), the size the camera took the picture at, the orientation,
// and on iPhones the acceleration vector from Apple's maker note (where gravity pointed, so how
// far the phone was tipped down). Read straight from the file's bytes (JPEG or HEIC); anything
// missing, odd or unparseable gives null for that field, never an error: the reading works
// without any of it.

const SCAN = 1 << 20; // the EXIF block sits near the start of a phone's JPEG or HEIC

export function readCamera(bytes) {
  try {
    const tiff = findTiff(bytes);
    return tiff ? parse(bytes, tiff) : null;
  } catch {
    return null;
  }
}

// "Exif\0\0" followed by a TIFF header ("MM\0*" or "II*\0"), in JPEG's APP1 or HEIC's Exif item.
function findTiff(b) {
  const end = Math.min(b.length - 12, SCAN);
  for (let i = 0; i < end; i++) {
    if (b[i] === 0x45 && b[i + 1] === 0x78 && b[i + 2] === 0x69 && b[i + 3] === 0x66 && b[i + 4] === 0 && b[i + 5] === 0) {
      const t = i + 6;
      if ((b[t] === 0x4d && b[t + 1] === 0x4d && b[t + 3] === 0x2a) || (b[t] === 0x49 && b[t + 1] === 0x49 && b[t + 2] === 0x2a)) return t;
    }
  }
  return null;
}

function parse(b, tiff) {
  const little = b[tiff] === 0x49;
  const u16 = (o) => (little ? b[o] | (b[o + 1] << 8) : (b[o] << 8) | b[o + 1]);
  const u32 = (o) => (little ? (b[o] | (b[o + 1] << 8) | (b[o + 2] << 16) | (b[o + 3] << 24)) >>> 0 : ((b[o] << 24) | (b[o + 1] << 16) | (b[o + 2] << 8) | b[o + 3]) >>> 0);
  const s32 = (o) => u32(o) | 0;
  // An IFD's entries as { tag: [type, count, value offset] }; offsets relative to `base`.
  const ifd = (at, base, read16 = u16, read32 = u32) => {
    const out = {}, n = read16(at);
    if (n > 500) return out;
    for (let k = 0; k < n; k++) {
      const e = at + 2 + 12 * k;
      out[read16(e)] = [read16(e + 2), read32(e + 4), e + 8];
    }
    return { entries: out, base, read16, read32 };
  };
  const value = ({ entries, base, read16, read32 }, tag) => {
    const e = entries[tag];
    if (!e) return null;
    const [type, count, at] = e;
    const size = { 1: 1, 2: 1, 3: 2, 4: 4, 5: 8, 7: 1, 9: 4, 10: 8 }[type] ?? 1;
    const data = size * count > 4 ? base + read32(at) : at;
    if (type === 3) return count === 1 ? read16(data) : Array.from({ length: count }, (_, k) => read16(data + 2 * k));
    if (type === 4) return read32(data);
    if (type === 2) return String.fromCharCode(...b.subarray(data, data + count)).replace(/\0.*$/, "");
    if (type === 5 || type === 10) return Array.from({ length: count }, (_, k) => {
      const num = type === 5 ? read32(data + 8 * k) : read32(data + 8 * k) | 0, den = type === 5 ? read32(data + 8 * k + 4) : read32(data + 8 * k + 4) | 0;
      return den ? num / den : null;
    });
    if (type === 7) return { at: data, length: count };
    return null;
  };

  const ifd0 = ifd(tiff + u32(tiff + 4), tiff);
  const camera = { make: value(ifd0, 0x010f), model: value(ifd0, 0x0110), orientation: value(ifd0, 0x0112) ?? 1, focal35: null, width: null, height: null, gravity: null };
  const exifAt = value(ifd0, 0x8769);
  if (exifAt) {
    const exif = ifd(tiff + exifAt, tiff);
    camera.focal35 = value(exif, 0xa405) || null;
    camera.width = value(exif, 0xa002);
    camera.height = value(exif, 0xa003);
    const note = value(exif, 0x927c);
    if (note && /^Apple/.test(camera.make ?? "")) camera.gravity = appleGravity(b, note.at, s32);
  }
  return camera;
}

// Apple's maker note: "Apple iOS\0", a version, its own byte order ("MM"), then an IFD whose
// offsets count from the note's start. Tag 0x0008 is the acceleration vector, three signed
// rationals in g (x towards the phone's left, y towards its top, z out of its screen, as
// seen from the front).
function appleGravity(b, at, _s32) {
  if (String.fromCharCode(...b.subarray(at, at + 9)) !== "Apple iOS") return null;
  const big = b[at + 12] === 0x4d;
  const u16 = (o) => (big ? (b[o] << 8) | b[o + 1] : b[o] | (b[o + 1] << 8));
  const u32 = (o) => (big ? ((b[o] << 24) | (b[o + 1] << 16) | (b[o + 2] << 8) | b[o + 3]) >>> 0 : (b[o] | (b[o + 1] << 8) | (b[o + 2] << 16) | (b[o + 3] << 24)) >>> 0);
  const n = u16(at + 14);
  if (n > 200) return null;
  for (let k = 0; k < n; k++) {
    const e = at + 16 + 12 * k;
    if (u16(e) !== 0x0008 || u16(e + 2) !== 10 || u32(e + 4) !== 3) continue;
    const data = at + u32(e + 8);
    const v = [0, 1, 2].map((i) => { const num = u32(data + 8 * i) | 0, den = u32(data + 8 * i + 4) | 0; return den ? num / den : NaN; });
    const g = Math.hypot(...v);
    return v.every(Number.isFinite) && g > 0.7 && g < 1.3 ? v : null; // a phone held still: close to 1 g
  }
  return null;
}
