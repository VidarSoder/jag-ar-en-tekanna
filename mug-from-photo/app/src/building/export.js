// Print files from a built solid. Both are byte-for-byte the same for the same input:
// fixed number formatting, no timestamps.
//   3MF: the format for printing (keeps the solid watertight, millimetres, region colours)
//   STL: for slicers that still want it
//   GLB: for viewing elsewhere (glTF, metres, Y up), with the print as a texture

import { REGIONS } from "./solid.js";

const enc = new TextEncoder();
const n = (v) => (Math.abs(v) < 5e-5 ? "0" : v.toFixed(4));

export function to3mf(solid, mug) {
  const { positions: p, indices: t, regions } = solid;
  const verts = [];
  for (let i = 0; i < p.length; i += 3) verts.push(`<vertex x="${n(p[i])}" y="${n(p[i + 1])}" z="${n(p[i + 2])}"/>`);
  const tris = [];
  for (let i = 0; i < t.length; i += 3) tris.push(`<triangle v1="${t[i]}" v2="${t[i + 1]}" v3="${t[i + 2]}" pid="1" p1="${regions[i / 3]}"/>`);
  const colours = REGIONS.map((r) => `<base name="${r}" displaycolor="${mug.surface[r].toUpperCase()}FF"/>`).join("");
  const model = `<?xml version="1.0" encoding="UTF-8"?>
<model unit="millimeter" xml:lang="en-US" xmlns="http://schemas.microsoft.com/3dmanufacturing/core/2015/02">
<metadata name="Application">mug-from-photo</metadata>
<resources>
<basematerials id="1">${colours}</basematerials>
<object id="2" type="model" pid="1" pindex="0"><mesh><vertices>${verts.join("")}</vertices><triangles>${tris.join("")}</triangles></mesh></object>
</resources>
<build><item objectid="2"/></build>
</model>`;
  return zip([
    ["[Content_Types].xml", `<?xml version="1.0" encoding="UTF-8"?><Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types"><Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/><Default Extension="model" ContentType="application/vnd.ms-package.3dmanufacturing-3dmodel+xml"/></Types>`],
    ["_rels/.rels", `<?xml version="1.0" encoding="UTF-8"?><Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Target="/3D/3dmodel.model" Id="rel0" Type="http://schemas.microsoft.com/3dmanufacturing/2013/01/3dmodel"/></Relationships>`],
    ["3D/3dmodel.model", model],
  ]);
}

export function toStl(solid) {
  const { positions: p, indices: t } = solid;
  const count = t.length / 3;
  const buf = new ArrayBuffer(84 + count * 50);
  const view = new DataView(buf);
  enc.encodeInto("mug-from-photo mug/1 binary STL, millimetres".padEnd(80, " "), new Uint8Array(buf, 0, 80));
  view.setUint32(80, count, true);
  let o = 84;
  for (let i = 0; i < t.length; i += 3) {
    const [a, b, c] = [t[i] * 3, t[i + 1] * 3, t[i + 2] * 3];
    const ux = p[b] - p[a], uy = p[b + 1] - p[a + 1], uz = p[b + 2] - p[a + 2];
    const vx = p[c] - p[a], vy = p[c + 1] - p[a + 1], vz = p[c + 2] - p[a + 2];
    let nx = uy * vz - uz * vy, ny = uz * vx - ux * vz, nz = ux * vy - uy * vx;
    const len = Math.hypot(nx, ny, nz) || 1;
    for (const v of [nx / len, ny / len, nz / len]) { view.setFloat32(o, v, true); o += 4; }
    for (const v of [a, b, c]) for (let k = 0; k < 3; k++) { view.setFloat32(o, p[v + k], true); o += 4; }
    view.setUint16(o, 0, true); o += 2;
  }
  return new Uint8Array(buf);
}

// A ZIP with stored (uncompressed) entries and a fixed 1980-01-01 timestamp, so the
// same files always give the same bytes.
// mesh: from render-mesh.js; png: the print texture as PNG bytes, or null.
export function toGlb(mesh, mug, png) {
  const n = mesh.position.length / 3;
  const pos = new Float32Array(n * 3), nrm = new Float32Array(n * 3), col = new Float32Array(n * 3);
  const lo = [Infinity, Infinity, Infinity], hi = [-Infinity, -Infinity, -Infinity];
  for (let i = 0; i < n; i++) {
    const [x, y, z] = mesh.position.subarray(3 * i, 3 * i + 3), [a, b, c] = mesh.normal.subarray(3 * i, 3 * i + 3);
    const p = [x / 1000, z / 1000, -y / 1000]; // millimetres, Z up -> metres, Y up
    pos.set(p, 3 * i);
    nrm.set([a, c, -b], 3 * i);
    col.fill(mesh.light[i], 3 * i, 3 * i + 3); // the baked occlusion
    for (let k = 0; k < 3; k++) { lo[k] = Math.min(lo[k], p[k]); hi[k] = Math.max(hi[k], p[k]); }
  }
  // One primitive per region, each with its own index list.
  const lists = REGIONS.map(() => []);
  for (let i = 0; i < n; i++) lists[mesh.region[i]].push(i);
  const views = [], accessors = [];
  const add = (bytes, target) => { views.push({ bytes, target }); return views.length - 1; };
  accessors.push({ bufferView: add(pos, 34962), componentType: 5126, count: n, type: "VEC3", min: lo, max: hi });
  for (const [array, type] of [[nrm, "VEC3"], [mesh.uv, "VEC2"], [col, "VEC3"]]) accessors.push({ bufferView: add(array, 34962), componentType: 5126, count: n, type });
  const primitives = [];
  lists.forEach((list, r) => {
    if (!list.length) return;
    accessors.push({ bufferView: add(Uint32Array.from(list), 34963), componentType: 5125, count: list.length, type: "SCALAR" });
    primitives.push({ attributes: { POSITION: 0, NORMAL: 1, TEXCOORD_0: 2, COLOR_0: 3 }, indices: accessors.length - 1, material: r });
  });
  const linear = (hex) => [1, 3, 5].map((i) => (parseInt(hex.slice(i, i + 2), 16) / 255) ** 2.2).concat(1);
  const materials = REGIONS.map((r) => ({ name: r, pbrMetallicRoughness: { baseColorFactor: r === "outside" && png ? [1, 1, 1, 1] : linear(mug.surface[r]), metallicFactor: 0, roughnessFactor: 0.35 } }));
  const gltf = { asset: { version: "2.0", generator: "mug-from-photo" }, scene: 0, scenes: [{ nodes: [0] }], nodes: [{ mesh: 0 }], meshes: [{ primitives }], materials, accessors };
  if (png) {
    gltf.images = [{ bufferView: add(png, undefined), mimeType: "image/png" }];
    gltf.samplers = [{ wrapS: 10497, wrapT: 33071 }];
    gltf.textures = [{ source: 0, sampler: 0 }];
    materials[0].pbrMetallicRoughness.baseColorTexture = { index: 0 };
  }
  let offset = 0;
  gltf.bufferViews = views.map(({ bytes, target }) => {
    const view = { buffer: 0, byteOffset: offset, byteLength: bytes.byteLength, ...(target ? { target } : {}) };
    offset += Math.ceil(bytes.byteLength / 4) * 4;
    return view;
  });
  gltf.buffers = [{ byteLength: offset }];
  const text = JSON.stringify(gltf), json = enc.encode(text.padEnd(Math.ceil(text.length / 4) * 4, " "));
  const out = new Uint8Array(12 + 8 + json.length + 8 + offset), dv = new DataView(out.buffer);
  dv.setUint32(0, 0x46546c67, true); dv.setUint32(4, 2, true); dv.setUint32(8, out.length, true);
  dv.setUint32(12, json.length, true); dv.setUint32(16, 0x4e4f534a, true); out.set(json, 20);
  const bin = 20 + json.length;
  dv.setUint32(bin, offset, true); dv.setUint32(bin + 4, 0x004e4942, true);
  views.forEach(({ bytes }, i) => out.set(new Uint8Array(bytes.buffer, bytes.byteOffset, bytes.byteLength), bin + 8 + gltf.bufferViews[i].byteOffset));
  return out;
}

function zip(files) {
  const parts = [], central = [];
  let offset = 0;
  for (const [name, text] of files) {
    const data = enc.encode(text), nameBytes = enc.encode(name), crc = crc32(data);
    const local = new DataView(new ArrayBuffer(30));
    local.setUint32(0, 0x04034b50, true); local.setUint16(4, 20, true); local.setUint16(8, 0, true);
    local.setUint16(10, 0, true); local.setUint16(12, 0x21, true); local.setUint32(14, crc, true);
    local.setUint32(18, data.length, true); local.setUint32(22, data.length, true); local.setUint16(26, nameBytes.length, true);
    parts.push(new Uint8Array(local.buffer), nameBytes, data);
    const c = new DataView(new ArrayBuffer(46));
    c.setUint32(0, 0x02014b50, true); c.setUint16(4, 20, true); c.setUint16(6, 20, true); c.setUint16(14, 0x21, true);
    c.setUint32(16, crc, true); c.setUint32(20, data.length, true); c.setUint32(24, data.length, true);
    c.setUint16(28, nameBytes.length, true); c.setUint32(42, offset, true);
    central.push(new Uint8Array(c.buffer), nameBytes);
    offset += 30 + nameBytes.length + data.length;
  }
  const size = central.reduce((s, b) => s + b.length, 0);
  const end = new DataView(new ArrayBuffer(22));
  end.setUint32(0, 0x06054b50, true); end.setUint16(8, files.length, true); end.setUint16(10, files.length, true);
  end.setUint32(12, size, true); end.setUint32(16, offset, true);
  const all = [...parts, ...central, new Uint8Array(end.buffer)];
  const out = new Uint8Array(all.reduce((s, b) => s + b.length, 0));
  let o = 0;
  for (const b of all) { out.set(b, o); o += b.length; }
  return out;
}

const CRC_TABLE = Array.from({ length: 256 }, (_, i) => {
  let c = i;
  for (let k = 0; k < 8; k++) c = c & 1 ? 0xedb88320 ^ (c >>> 1) : c >>> 1;
  return c >>> 0;
});

function crc32(bytes) {
  let c = 0xffffffff;
  for (const b of bytes) c = CRC_TABLE[(c ^ b) & 0xff] ^ (c >>> 8);
  return (c ^ 0xffffffff) >>> 0;
}
