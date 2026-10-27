// The reference model as GLB (glTF 2.0, binary): one primitive per glaze region, each with
// its own material, smooth normals, Y up. The mesh is in units of the mug's height; the node
// scales it to its real size in metres (the measured or assumed height).

const FINISH = {
  gloss: { metallicFactor: 0, roughnessFactor: 0.18 },
  satin: { metallicFactor: 0, roughnessFactor: 0.45 },
  matte: { metallicFactor: 0, roughnessFactor: 0.8 },
  enamel: { metallicFactor: 0, roughnessFactor: 0.12 },
  metal: { metallicFactor: 1, roughnessFactor: 0.3 },
};

export const srgbToLinear = (c) => (c <= 0.04045 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4);
export const hexRgb = (hex) => [1, 3, 5].map((i) => parseInt(hex.slice(i, i + 2), 16) / 255);

export function regionColour(ref, region) {
  if (region.startsWith("band")) return ref.surface.bands[Number(region.slice(4))].colour;
  return ref.surface[region] ?? ref.surface.outside;
}

export function toGlb(model, ref) {
  const { positions, normals, indices, regions } = model;
  const keys = [...new Set(regions)].sort();
  const chunks = [], views = [], accessors = [], primitives = [], materials = [];
  let offset = 0;
  const addView = (bytes, target) => {
    const pad = (4 - (bytes.byteLength % 4)) % 4;
    chunks.push(new Uint8Array(bytes.buffer, bytes.byteOffset, bytes.byteLength), new Uint8Array(pad));
    views.push({ buffer: 0, byteOffset: offset, byteLength: bytes.byteLength, target });
    offset += bytes.byteLength + pad;
    return views.length - 1;
  };
  for (const key of keys) {
    const remap = new Map(), pos = [], nrm = [], idx = [];
    for (let t = 0; t < regions.length; t++) {
      if (regions[t] !== key) continue;
      for (let k = 0; k < 3; k++) {
        const v = indices[t * 3 + k];
        if (!remap.has(v)) { remap.set(v, pos.length / 3); pos.push(positions[v * 3], positions[v * 3 + 1], positions[v * 3 + 2]); nrm.push(normals[v * 3], normals[v * 3 + 1], normals[v * 3 + 2]); }
        idx.push(remap.get(v));
      }
    }
    const P = Float32Array.from(pos), N = Float32Array.from(nrm);
    const I = P.length / 3 < 65536 ? Uint16Array.from(idx) : Uint32Array.from(idx);
    const lo = [Infinity, Infinity, Infinity], hi = [-Infinity, -Infinity, -Infinity];
    for (let i = 0; i < P.length; i += 3) for (let k = 0; k < 3; k++) { lo[k] = Math.min(lo[k], P[i + k]); hi[k] = Math.max(hi[k], P[i + k]); }
    const pa = accessors.push({ bufferView: addView(P, 34962), componentType: 5126, count: P.length / 3, type: "VEC3", min: lo, max: hi }) - 1;
    const na = accessors.push({ bufferView: addView(N, 34962), componentType: 5126, count: N.length / 3, type: "VEC3" }) - 1;
    const ia = accessors.push({ bufferView: addView(I, 34963), componentType: I instanceof Uint16Array ? 5123 : 5125, count: I.length, type: "SCALAR" }) - 1;
    const finish = key === "base" ? FINISH.matte : FINISH[ref.surface.finish ?? "gloss"];
    const [r, g, b] = hexRgb(regionColour(ref, key)).map(srgbToLinear);
    materials.push({ name: key, pbrMetallicRoughness: { baseColorFactor: [r, g, b, 1], ...finish } });
    primitives.push({ attributes: { POSITION: pa, NORMAL: na }, indices: ia, material: materials.length - 1 });
  }
  const metres = (ref.realSize?.heightMm ?? 100) / 1000;
  const json = {
    asset: { version: "2.0", generator: "mug-from-photo eval/handmade (mug-ref/1)" },
    scene: 0, scenes: [{ nodes: [0] }],
    nodes: [{ mesh: 0, name: ref.id, scale: [metres, metres, metres] }],
    meshes: [{ name: ref.id, primitives }],
    materials, accessors, bufferViews: views,
    buffers: [{ byteLength: offset }],
  };
  const enc = new TextEncoder();
  let jsonBytes = enc.encode(JSON.stringify(json));
  const jpad = (4 - (jsonBytes.length % 4)) % 4;
  jsonBytes = Uint8Array.from([...jsonBytes, ...new Array(jpad).fill(0x20)]);
  const bin = new Uint8Array(offset);
  let o = 0;
  for (const c of chunks) { bin.set(c, o); o += c.length; }
  const total = 12 + 8 + jsonBytes.length + 8 + bin.length;
  const out = new Uint8Array(total), dv = new DataView(out.buffer);
  dv.setUint32(0, 0x46546c67, true); dv.setUint32(4, 2, true); dv.setUint32(8, total, true);
  dv.setUint32(12, jsonBytes.length, true); dv.setUint32(16, 0x4e4f534a, true); out.set(jsonBytes, 20);
  const b0 = 20 + jsonBytes.length;
  dv.setUint32(b0, bin.length, true); dv.setUint32(b0 + 4, 0x004e4942, true); out.set(bin, b0 + 8);
  return out;
}
