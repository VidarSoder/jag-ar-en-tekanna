// A built keyboard as GLB (glTF 2.0, binary): real size in metres, Y up, flat normals (each
// triangle its own corners, for crisp keycap edges). Every part is a node of its own at its pivot
// (the case and its footprint, each layer and the PCB's parts placed on it, each stabilizer, switch
// and key, each special cap's print from the photo), with its mesh, its circuit lines and its ink
// outline (LINES primitives: the edges where its faces meet sharply). The plan, a contact frame per
// key and the power-on light are line and glow parts. The "build" animation (assembly.js) moves
// them, and the scene's extras.assembly (version, beats, duration, stack heights, footprint,
// anatomy) is what the page reads. Materials: "case" and "deck" (the case colour and finish), "keys"
// (every cap, the legend atlas), "decal", "photo" (texture 1), "int:*" (the inside: INTERNALS, or a
// colour the description gives), "knob", "ink-*", "line:*", "fx-*".
//
//   const bytes = toGlb(built, { caseColour, caseFinish, atlasPng, skinPng });   // built: model.js build()
//   toGlb(built, { keep: ["case", "key:"] })   // a static GLB of those parts only (the synthetic photos)

import * as assembly from "./assembly.js";
import { cos, npMean, pyRound, radians, roundHalfEven } from "./python-numbers.js";
import { roundedRect } from "./shapes.js";

const FINISH = { matte: 0.75, satin: 0.5, glossy: 0.2, anodised: 0.45, "brushed-metal": 0.38, copper: 0.30 };

// What the inside is made of (colour, metallic, roughness, opacity).
export const INTERNALS = { knob: ["#b4b8be", 1.0, 0.32, 1.0], "knob-mark": ["#f2f2f2", 0.0, 0.5, 1.0],   // an aluminium knob, its pointer
  "int:copper": ["#c8963e", 1.0, 0.32, 1.0], "int:hole": ["#0b0c0d", 0.0, 0.8, 1.0],
  "int:chip": ["#151517", 0.0, 0.42, 1.0], "int:solder": ["#c2c6cb", 1.0, 0.3, 1.0],
  "int:pin": ["#d8b25c", 1.0, 0.28, 1.0], "int:usb": ["#b9bdc2", 1.0, 0.25, 1.0],
  "int:pet": ["#e6edf2", 0.0, 0.25, 0.55], "int:spacer": ["#d5dce2", 0.0, 0.35, 0.45],
  "int:silver": ["#c9ced4", 1.0, 0.35, 1.0], "int:led": ["#7ee08a", 0.0, 0.3, 1.0],
  "int:pcb": ["#1d4430", 0.0, 0.55, 1.0], "int:plate": ["#8a9097", 1.0, 0.38, 1.0],
  "int:housing": ["#232428", 0.0, 0.45, 1.0], "int:stem": ["#c42630", 0.0, 0.5, 1.0],
  "int:membrane": ["#dfe8ee", 0.0, 0.3, 0.6], "int:dome": ["#8a939b", 0.0, 0.6, 0.9],
  "int:backplate": ["#9aa1a8", 1.0, 0.42, 1.0], "int:stab": ["#ededed", 0.0, 0.45, 1.0],
  "int:wire": ["#c3c7cc", 1.0, 0.3, 1.0], "int:scissor": ["#f2f2f2", 0.0, 0.5, 1.0] };
const INK_RGBA = { "ink-dark": [[0.006, 0.007, 0.009], 0.78], "ink-light": [[0.55, 0.6, 0.68], 0.42] };
const LINE_RGB = { "fx-plan": [0.0, 0.55, 1.0], "fx-flash": [0.35, 0.95, 1.0],    // linear
  "line:copper": [0.85, 0.45, 0.12], "line:silver": [0.62, 0.66, 0.7] };

const srgbToLinear = (c) => (c <= 0.04045 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4);
const hexRgb = (h) => [1, 3, 5].map((i) => parseInt(h.slice(i, i + 2), 16) / 255);
const luminance = (hex) => {
  const [r, g, b] = hexRgb(hex).map(srgbToLinear);
  return 0.2126 * r + 0.7152 * g + 0.0722 * b;
};
// mm, z up -> metres, y up, -z toward the back.
export const toGl = (v) => [v[0] / 1000, v[2] / 1000, -v[1] / 1000];
const byName = (a, b) => (a < b ? -1 : a > b ? 1 : 0);

class Writer {
  constructor() {
    this.chunks = [];
    this.views = [];
    this.accessors = [];
    this.offset = 0;
  }

  view(bytes, target = null) {
    const pad = (4 - (bytes.length % 4)) % 4;
    const padded = new Uint8Array(bytes.length + pad);
    padded.set(bytes);
    this.chunks.push(padded);
    const v = { buffer: 0, byteOffset: this.offset, byteLength: bytes.length };
    if (target) v.target = target;
    this.views.push(v);
    this.offset += bytes.length + pad;
    return this.views.length - 1;
  }

  // data: a Float32Array or Uint32Array of `width` components per element.
  accessor(data, kind, width, target = null, minmax = false) {
    const a = { bufferView: this.view(new Uint8Array(data.buffer, data.byteOffset, data.byteLength), target),
      componentType: data instanceof Uint32Array ? 5125 : 5126, count: data.length / width, type: kind };
    if (minmax) {
      const lo = Array(width).fill(Infinity), hi = Array(width).fill(-Infinity);
      for (let i = 0; i < data.length; i++) {
        const c = i % width;
        if (data[i] < lo[c]) lo[c] = data[i];
        if (data[i] > hi[c]) hi[c] = data[i];
      }
      a.min = lo;
      a.max = hi;
    }
    this.accessors.push(a);
    return this.accessors.length - 1;
  }

  // Line segments (mm, [[a, b], ...], z up) as a LINES primitive, relative to origin.
  lines(segs, origin, material) {
    const pos = new Float32Array(segs.length * 6);
    segs.forEach((seg, s) => seg.forEach((q, e) => pos.set(toGl([q[0] - origin[0], q[1] - origin[1], q[2] - origin[2]]), s * 6 + e * 3)));
    return { attributes: { POSITION: this.accessor(pos, "VEC3", 3, 34962, true) }, mode: 1, material };
  }

  // The triangles `sel` (indices) of the mesh, relative to origin, as one primitive.
  primitive(mesh, sel, material, textured, origin = [0, 0, 0], compact = false) {
    const P = mesh.p, n = sel.length;
    const pos = new Float32Array(n * 9), nrm = new Float32Array(n * 9);
    const uv = textured ? new Float32Array(n * 6) : null;
    sel.forEach((t, j) => {
      const c = [];
      for (let k = 0; k < 3; k++) {
        const q = [P[9 * t + 3 * k] - origin[0], P[9 * t + 3 * k + 1] - origin[1], P[9 * t + 3 * k + 2] - origin[2]];
        c.push(q);
        pos.set(toGl(q), j * 9 + k * 3);
      }
      const e1 = [c[1][0] - c[0][0], c[1][1] - c[0][1], c[1][2] - c[0][2]];
      const e2 = [c[2][0] - c[0][0], c[2][1] - c[0][1], c[2][2] - c[0][2]];
      let x = e1[1] * e2[2] - e1[2] * e2[1], y = e1[2] * e2[0] - e1[0] * e2[2], z = e1[0] * e2[1] - e1[1] * e2[0];
      const len = Math.max(Math.sqrt(x * x + y * y + z * z), 1e-12);
      x /= len; y /= len; z /= len;
      for (let k = 0; k < 3; k++) nrm.set([x, z, -y], j * 9 + k * 3);
      if (uv) uv.set(mesh.uv.slice(6 * t, 6 * t + 6), j * 6);
    });
    const attributes = { POSITION: this.accessor(pos, "VEC3", 3, 34962, true), NORMAL: this.accessor(nrm, "VEC3", 3, 34962) };
    if (uv) attributes.TEXCOORD_0 = this.accessor(uv, "VEC2", 2, 34962);
    if (compact) return { attributes, material };
    const idx = new Uint32Array(n * 3).map((_, i) => i);
    return { attributes, indices: this.accessor(idx, "SCALAR", 1, 34963), material };
  }
}

// A part's outline: the edges (mm, [[a, b], ...]) where its faces meet at more than angleDeg, and
// its open edges. Corners are welded at 0.01 mm first, since every triangle has its own.
export function featureEdges(P, sel, angleDeg = 38.0) {
  if (!sel.length) return [];
  const corners = [];
  const seen = new Map();
  for (const t of sel) {
    for (let k = 0; k < 3; k++) {
      const q = [0, 1, 2].map((a) => roundHalfEven(P[9 * t + 3 * k + a] / 0.01));
      const key = q.join(",");
      if (!seen.has(key)) seen.set(key, q);
      corners.push(key);
    }
  }
  const keys = [...seen.values()].sort((a, b) => a[0] - b[0] || a[1] - b[1] || a[2] - b[2]);   // as np.unique
  const index = new Map(keys.map((q, i) => [q.join(","), i]));
  const faces = new Map();
  const normals = [];
  sel.forEach((t, j) => {
    const c = [0, 1, 2].map((k) => [P[9 * t + 3 * k], P[9 * t + 3 * k + 1], P[9 * t + 3 * k + 2]]);
    const e1 = [c[1][0] - c[0][0], c[1][1] - c[0][1], c[1][2] - c[0][2]];
    const e2 = [c[2][0] - c[0][0], c[2][1] - c[0][1], c[2][2] - c[0][2]];
    const n = [e1[1] * e2[2] - e1[2] * e2[1], e1[2] * e2[0] - e1[0] * e2[2], e1[0] * e2[1] - e1[1] * e2[0]];
    const size = Math.sqrt(n[0] * n[0] + n[1] * n[1] + n[2] * n[2]);
    const d = Math.max(size, 1e-12);
    normals.push([n[0] / d, n[1] / d, n[2] / d]);
    if (size < 1e-9) return;
    const [a, b, cc] = [0, 1, 2].map((k) => index.get(corners[3 * j + k]));
    for (const [u, v] of [[a, b], [b, cc], [cc, a]]) {
      if (u === v) continue;
      const edge = `${Math.min(u, v)},${Math.max(u, v)}`;
      if (!faces.has(edge)) faces.set(edge, [Math.min(u, v), Math.max(u, v), []]);
      faces.get(edge)[2].push(j);
    }
  });
  const limit = cos(radians(angleDeg));
  const out = [];
  for (const [u, v, ts] of faces.values()) {
    if (ts.length === 2) {
      const [p, q] = [normals[ts[0]], normals[ts[1]]];
      if (p[0] * q[0] + p[1] * q[1] + p[2] * q[2] >= limit) continue;
    }
    out.push([keys[u].map((x) => x * 0.01), keys[v].map((x) => x * 0.01)]);
  }
  return out;
}

const loop = (pts) => pts.map((p, i) => [p, pts[(i + 1) % pts.length]]);

// The board's plan on the mat (mm): the case's outline (each body's where they lie, when the build
// gives them), every key's outline, and dimension lines along the front and the right side with
// their ticks and extension lines.
function plan(parts, z = 0.35) {
  const c = parts.case;
  const W = c.widthMm, D = c.depthMm, r = c.cornerMm ?? 6.0;
  const flat = ([a, b]) => [[a[0], a[1], z], [b[0], b[1], z]];
  const segs = c.outlinesMm ? c.outlinesMm.flatMap((ring) => loop(ring).map(flat)) : loop(roundedRect(0, 0, W, D, r, 6)).map(flat);
  for (const k of parts.keys) {
    const [x, y] = k.pivotMm, [sx, sy] = k.sizeMm;
    segs.push(...loop(roundedRect(x - sx / 2 + 0.7, y - sy / 2 + 0.7, x + sx / 2 - 0.7, y + sy / 2 - 0.7, 1.2, 2)).map(flat));
  }
  const off = 16.0, tick = 4.0;
  segs.push([[0, -off, z], [W, -off, z]], [[0, -3, z], [0, -off - 3, z]], [[W, -3, z], [W, -off - 3, z]],
    [[-tick, -off - tick, z], [tick, -off + tick, z]], [[W - tick, -off - tick, z], [W + tick, -off + tick, z]]);
  segs.push([[W + off, 0, z], [W + off, D, z]], [[W + 3, 0, z], [W + off + 3, 0, z]], [[W + 3, D, z], [W + off + 3, D, z]],
    [[W + off - tick, -tick, z], [W + off + tick, tick, z]], [[W + off - tick, D - tick, z], [W + off + tick, D + tick, z]]);
  return segs;
}

// The built keyboard (model.js build) -> GLB bytes. With `keep` (part-name prefixes, e.g. "case",
// "key:"), a static GLB of only those parts: one node, a primitive per material, no outlines and no
// animation (what the synthetic photos are rendered from: training/synth).
export function toGlb(built, { caseColour = "#808080", caseFinish = "matte", metal = false, atlasPng = null, skinPng = null, keep = null, compact = false } = {}) {
  const { mesh, parts: builtParts } = built;
  const w = new Writer();
  const mats = mesh.m;
  const kept = keep ? mesh.g.map((g, t) => (keep.some((k) => g.startsWith(k)) ? t : -1)).filter((t) => t >= 0) : null;
  const names = [...new Set(kept ? kept.map((t) => mats[t]) : mats)].sort(byName);
  const texturedOk = atlasPng !== null;
  const materials = [];
  for (const name of names) {
    if (INTERNALS[name] || name.startsWith("int:#")) {      // a colour the description gives: plastic
      const [colour, metallic, rough, alpha] = INTERNALS[name] ?? [name.slice(4), 0.0, 0.45, 1.0];
      const m = { name, pbrMetallicRoughness: { baseColorFactor: [...hexRgb(colour).map(srgbToLinear), alpha], metallicFactor: metallic, roughnessFactor: rough } };
      if (alpha < 1) Object.assign(m, { alphaMode: "BLEND", doubleSided: true });
      materials.push(m);
      continue;
    }
    const shell = name === "case" || name === "deck";      // the deck is the case's top between the keys
    const colour = shell ? caseColour : name.startsWith("key:") ? name.split(":")[1] : "#ffffff";
    const rough = shell ? FINISH[caseFinish] ?? 0.6 : 0.55;
    const pbr = { baseColorFactor: [...hexRgb(colour).map(srgbToLinear), 1.0], metallicFactor: metal && shell ? 1.0 : 0.0, roughnessFactor: rough };
    if ((name === "keys" || name === "decal") && texturedOk) pbr.baseColorTexture = { index: 0 };
    if (name === "photo") {                                  // the caps' print from the photo, lit like the caps (texture 1)
      pbr.baseColorTexture = { index: 1 };
      pbr.baseColorFactor = [1, 1, 1, 1];
    }
    if (name === "decal") {                                  // print on the case, clear round it
      Object.assign(pbr, { metallicFactor: 0.0, roughnessFactor: 0.6 });
      materials.push({ name, alphaMode: "BLEND", pbrMetallicRoughness: pbr });
      continue;
    }
    materials.push({ name, pbrMetallicRoughness: pbr });
  }
  const gltf = { asset: { version: "2.0", generator: "keyboard-from-photo reference builder" }, scene: 0, materials };
  if (kept) {
    const prims = names.map((n, i) => w.primitive(mesh, kept.filter((t) => mats[t] === n), i, ["keys", "decal", "photo"].includes(n) && texturedOk));
    Object.assign(gltf, { scenes: [{ nodes: [0] }], nodes: [{ mesh: 0 }], meshes: [{ primitives: prims }] });
    return finish(gltf, w, texturedOk ? atlasPng : null, skinPng);
  }
  const group = mesh.g;
  const parts = { ...builtParts, stabs: builtParts.stabs ?? [] };
  const S = assembly.schedule(parts);
  const W = parts.case.widthMm, D = parts.case.depthMm;
  const ink = {};
  for (const [name, [rgb, alpha]] of Object.entries(INK_RGBA)) {
    materials.push({ name, alphaMode: "BLEND", pbrMetallicRoughness: { baseColorFactor: [...rgb, alpha], metallicFactor: 0.0, roughnessFactor: 1.0 } });
    ink[name] = materials.length - 1;
  }
  const meshes = [], nodes = [], children = [], at = {}, pivots = {};
  const keys = new Map(parts.keys.map((k) => [k.index, k]));
  const byGroup = new Map();
  group.forEach((g, t) => { if (!byGroup.has(g)) byGroup.set(g, []); byGroup.get(g).push(t); });
  const selOf = (label) => byGroup.get(label) ?? [];
  const lum = (label, sel) => {
    if (label.startsWith("key:")) return luminance(keys.get(Number(label.slice(4))).cap);
    const counts = new Map();
    for (const t of sel) counts.set(mats[t], (counts.get(mats[t]) ?? 0) + 1);
    let most = null;
    for (const n of [...counts.keys()].sort(byName)) if (most === null || counts.get(n) > counts.get(most)) most = n;   // ties break the same every run
    const base = materials[names.indexOf(most)].pbrMetallicRoughness.baseColorFactor;
    return 0.2126 * base[0] + 0.7152 * base[1] + 0.0722 * base[2];
  };
  const lineMat = (name) => {
    if (!materials.some((m) => m.name === name)) {
      materials.push({ name, pbrMetallicRoughness: { baseColorFactor: [...LINE_RGB[name], 1.0], metallicFactor: 0.0, roughnessFactor: 1.0 } });
    }
    return materials.findIndex((m) => m.name === name);
  };
  const textures = ["keys", "decal", "photo"];
  const sharedMeshes = new Map();
  const meshSig = (sel, pivot) => {
    const P = mesh.p;
    const out = [sel.length];
    for (const t of sel) {
      out.push(mats[t]);
      for (let k = 0; k < 9; k++) out.push(Math.round((P[9 * t + k] - pivot[k % 3]) * 100));
    }
    return out.join(",");
  };
  const part = (label, sel, pivot, extras = null, parent = null) => {
    const shareable = compact && (label.startsWith("switch:") || label.startsWith("stab:"))
      && !((parts.ink ?? {})[label]?.length) && !((parts.lines?.get(label))?.length);
    const sig = shareable ? meshSig(sel, pivot) : null;
    let meshIdx = sig !== null ? sharedMeshes.get(sig) : undefined;
    if (meshIdx === undefined) {
      const own = [...new Set(sel.map((t) => mats[t]))].sort(byName);
      const prims = own.map((n) => w.primitive(mesh, sel.filter((t) => mats[t] === n), names.indexOf(n), textures.includes(n) && texturedOk, pivot, compact));
      let segs = featureEdges(mesh.p, sel.filter((t) => mats[t] !== "deck" && mats[t] !== "decal"));   // the deck's outline: its holes
      const extra = (parts.ink ?? {})[label];
      if (extra?.length) segs = segs.concat(extra);
      for (const [matName, wires] of parts.lines?.get(label) ?? []) prims.push(w.lines(wires, pivot, lineMat(matName)));   // traces, printed circuits
      if (segs.length && sel.length) prims.push(w.lines(segs, pivot, lum(label, sel) < 0.03 ? ink["ink-light"] : ink["ink-dark"]));
      meshes.push({ name: label.replaceAll(":", "-"), primitives: prims });
      meshIdx = meshes.length - 1;
      if (sig !== null) sharedMeshes.set(sig, meshIdx);
    }
    const node = { name: label.replaceAll(":", "-"), mesh: meshIdx, translation: toGl(pivot) };
    if (extras) node.extras = extras;
    nodes.push(node);
    if (parent === null) children.push(nodes.length - 1);
    else {                                                   // moves with its parent: placed relative to it
      const a = toGl(pivot), b = toGl(pivots[parent]);
      node.translation = [a[0] - b[0], a[1] - b[1], a[2] - b[2]];
      (nodes[at[parent]].children ??= []).push(nodes.length - 1);
    }
    at[label] = nodes.length - 1;
    pivots[label] = pivot;
  };
  const footing = (sel) => {
    const lo = [Infinity, Infinity, Infinity], hi = [-Infinity, -Infinity, -Infinity];
    for (const t of sel) {
      for (let k = 0; k < 9; k++) {
        const v = mesh.p[9 * t + k], a = k % 3;
        if (v < lo[a]) lo[a] = v;
        if (v > hi[a]) hi[a] = v;
      }
    }
    return [(lo[0] + hi[0]) / 2, (lo[1] + hi[1]) / 2, lo[2]];
  };
  part("case", selOf("case"), [W / 2, D / 2, 0.0], { growS: pyRound(S.grow.case, 4) });
  nodes.push({ name: "case-footprint", translation: toGl([W / 2, D / 2, 0.0]) });
  children.push(nodes.length - 1);
  at["case-footprint"] = nodes.length - 1;
  for (const label of parts.layers) {
    const sel = selOf(label);
    part(label, sel, footing(sel), { growS: pyRound(S.grow[label], 4), landS: pyRound(S.land[label], 4) });
    for (const sub of (parts.subs ?? []).filter((p) => p.parent === label)) {   // its parts placed on the spot
      const own = selOf(sub.label);
      let pivot;
      if (own.length) pivot = footing(own);
      else if (parts.lines?.get(sub.label)?.length) {        // lines only (the traces): from their left end
        const pts = parts.lines.get(sub.label).flatMap(([, wires]) => wires.flat());
        const lo = [0, 1, 2].map((a) => Math.min(...pts.map((p) => p[a]))), hi = [0, 1, 2].map((a) => Math.max(...pts.map((p) => p[a])));
        pivot = [lo[0], (lo[1] + hi[1]) / 2, lo[2]];
      } else continue;                                       // nothing to place (a one-key board has no traces)
      part(sub.label, own, pivot, { placedS: pyRound(S.subs.get(sub.label), 4), kind: sub.kind }, label);
    }
  }
  for (const [kind, grow, land] of [["stab", S.growSwitch, S.landStab], ["switch", S.growSwitch, S.landSwitch]]) {
    for (const i of [...land.keys()].sort((a, b) => a - b)) {
      const sel = selOf(`${kind}:${i}`);
      if (sel.length) part(`${kind}:${i}`, sel, footing(sel), { key: i, growS: pyRound(grow.get(i), 4), landS: pyRound(land.get(i), 4) });
    }
  }
  const typed = new Map();
  for (const [i, t0] of S.typed) { if (!typed.has(i)) typed.set(i, []); typed.get(i).push(t0); }
  for (const [i, k] of keys) {
    part(`key:${i}`, selOf(`key:${i}`), k.pivotMm,
      { key: i, legend: k.legend, u: k.u, growS: pyRound(S.growKey.get(i), 4), landS: pyRound(S.landKey.get(i), 4),
        typedS: (typed.get(i) ?? []).map((t) => pyRound(t, 4)), heavy: k.w >= 4 });
  }
  for (const sk of parts.skins ?? []) {                      // the photo laid on: each piece riding with its key
    const sel = selOf(sk.label);
    if (sel.length && sk.parent in at) {
      part(sk.label, sel, sk.kind === "key" ? pivots[sk.parent] : footing(sel), { laidS: pyRound(S.skin.get(sk.label), 4) }, sk.parent);
      nodes[at[sk.label]].scale = [0, 0, 0];
    }
  }
  const fx = effects(w, materials, meshes, nodes, children, parts);
  nodes.push({ name: "keyboard", children });
  const liftMm = {};
  for (const [k, v] of Object.entries(S.lift)) liftMm[k] = pyRound(v, 2);
  gltf.scenes = [{ nodes: [nodes.length - 1], extras: { assembly: {
    version: 5, order: "anatomy", internals: parts.internals ?? null, liftMm,
    footprintMm: { width: pyRound(W, 1), depth: pyRound(D, 1) },
    anatomy: parts.anatomy ?? null,
    beats: S.beats.map((b) => ({ ...b, at: pyRound(b.at, 3) })),
    durationS: pyRound(S.duration, 3) } } }];
  gltf.nodes = nodes;
  gltf.meshes = meshes;
  gltf.animations = [animation(w, nodes, parts, S, fx, at, typed, 30, 60, compact)];
  return finish(gltf, w, texturedOk ? atlasPng : null, skinPng);
}

// The accessors, the textures (the legend atlas, and the caps' print from the photo) and the buffer.
function finish(gltf, w, atlasPng, skinPng) {
  gltf.accessors = w.accessors;
  gltf.bufferViews = w.views;
  if (atlasPng) {
    gltf.images = [{ bufferView: w.view(atlasPng), mimeType: "image/png" }];
    gltf.samplers = [{ magFilter: 9729, minFilter: 9987, wrapS: 33071, wrapT: 33071 }];
    gltf.textures = [{ source: 0, sampler: 0 }];
    if (skinPng) {                                           // the caps' print, straightened from the photo
      gltf.images.push({ bufferView: w.view(skinPng), mimeType: "image/png" });
      gltf.textures.push({ source: 1, sampler: 0 });
    }
  }
  gltf.buffers = [{ byteLength: w.offset }];
  return glbBytes(gltf, w.chunks);
}

// glTF JSON and its binary chunks -> one GLB.
export function glbBytes(gltf, chunks) {
  let js = new TextEncoder().encode(JSON.stringify(gltf));
  const jsPad = (4 - (js.length % 4)) % 4;
  const binLength = chunks.reduce((n, c) => n + c.length, 0);
  const binPad = (4 - (binLength % 4)) % 4;
  const total = 12 + 8 + js.length + jsPad + 8 + binLength + binPad;
  const out = new Uint8Array(total);
  const view = new DataView(out.buffer);
  view.setUint32(0, 0x46546c67, true);
  view.setUint32(4, 2, true);
  view.setUint32(8, total, true);
  view.setUint32(12, js.length + jsPad, true);
  view.setUint32(16, 0x4e4f534a, true);
  out.set(js, 20);
  out.fill(0x20, 20 + js.length, 20 + js.length + jsPad);
  let at = 20 + js.length + jsPad;
  view.setUint32(at, binLength + binPad, true);
  view.setUint32(at + 4, 0x004e4942, true);
  at += 8;
  for (const c of chunks) { out.set(c, at); at += c.length; }
  return out;
}

// A mesh of plain lines in one of LINE_RGB's colours (lines are unlit: they read as light).
function lineMesh(w, materials, meshes, name, segs, origin) {
  if (!materials.some((m) => m.name === name)) {
    materials.push({ name, pbrMetallicRoughness: { baseColorFactor: [...LINE_RGB[name], 1.0], metallicFactor: 0.0, roughnessFactor: 1.0 } });
  }
  const mat = materials.findIndex((m) => m.name === name);
  meshes.push({ name, primitives: [w.lines(segs, origin, mat)] });
  return meshes.length - 1;
}

// The plan drawn on the mat, and per key a contact frame (its outline, a little larger) that
// flashes out as its cap lands or is typed; all start hidden (scale 0).
function effects(w, materials, meshes, nodes, children, parts) {
  const W = parts.case.widthMm, D = parts.case.depthMm;
  const centre = [W / 2, D / 2, 0.0];
  const planMesh = lineMesh(w, materials, meshes, "fx-plan", plan(parts), centre);
  nodes.push({ name: "fx-plan", mesh: planMesh, translation: toGl(centre), scale: [0, 0, 0] });
  children.push(nodes.length - 1);
  const fx = { plan: nodes.length - 1, frames: new Map() };
  const shapes = new Map();
  for (const k of parts.keys) {
    const [sx, sy] = k.sizeMm;
    const shape = `${sx},${sy}`;
    if (!shapes.has(shape)) {
      const ring = roundedRect(-sx / 2 - 0.6, -sy / 2 - 0.6, sx / 2 + 0.6, sy / 2 + 0.6, 1.6, 2);
      shapes.set(shape, lineMesh(w, materials, meshes, "fx-flash", loop(ring).map(([a, b]) => [[a[0], a[1], 0.4], [b[0], b[1], 0.4]]), [0, 0, 0]));
    }
    nodes.push({ name: `fx-frame-${k.index}`, mesh: shapes.get(shape), translation: toGl(k.pivotMm), scale: [0, 0, 0] });
    children.push(nodes.length - 1);
    fx.frames.set(k.index, nodes.length - 1);
  }
  // The power-on light: a bright strip with a soft halo, just over the caps' tops, swept across
  // the board (the keys lift as it passes).
  const band = new Float32Array([-0.5, 0, -0.5, 0.5, 0, -0.5, 0.5, 0, 0.5, -0.5, 0, -0.5, 0.5, 0, 0.5, -0.5, 0, 0.5]);
  const over = parts.keys.length ? npMean(parts.keys.map((k) => k.pivotMm[2])) + 9.0 : 25.0;
  fx.scanNodes = [];
  for (const [name, rgba, strength] of [["fx-scan-halo", [0.2, 0.75, 1.0, 0.22], 1.5], ["fx-scan", [0.6, 0.97, 1.0, 0.95], 6.0]]) {
    materials.push({ name, alphaMode: "BLEND", doubleSided: true, emissiveFactor: rgba.slice(0, 3),
      extensions: { KHR_materials_emissive_strength: { emissiveStrength: strength } },
      pbrMetallicRoughness: { baseColorFactor: rgba, metallicFactor: 0.0, roughnessFactor: 1.0 } });
    const up = new Float32Array(18).map((_, i) => (i % 3 === 1 ? 1 : 0));
    meshes.push({ name, primitives: [{ attributes: { POSITION: w.accessor(band, "VEC3", 3, 34962, true), NORMAL: w.accessor(up, "VEC3", 3, 34962) },
      material: materials.length - 1 }] });
    nodes.push({ name, mesh: meshes.length - 1, translation: toGl([0, D / 2, over]), scale: [0, 0, 0] });
    children.push(nodes.length - 1);
    fx.scanNodes.push([nodes.length - 1, name === "fx-scan-halo" ? 0.024 : 0.0035]);
  }
  fx.scanZ = over;
  return fx;
}

const sortedTimes = (ts, end) => [...new Set(ts.filter((t) => t != null))].filter((t) => t >= 0 && t <= end).sort((a, b) => a - b);

// The "build" animation: sampled keyframes (linear), dense where something drops, for the case,
// every layer, switch, stabilizer and key, the plan and the contact frames.
function animation(w, nodes, parts, S, fx, at, typed, fps = 30, fast = 60, compact = false) {
  const samplers = [], channels = [];
  const sameVec = (a, b) => a.every((v, k) => v === b[k]);
  const track = (node, path, ts, values, kind) => {
    if (compact && ts.length > 2) {
      const kt = [ts[0]], kv = [values[0]];
      for (let i = 1; i < ts.length - 1; i++) {
        if (sameVec(values[i - 1], values[i]) && sameVec(values[i], values[i + 1])) continue;
        kt.push(ts[i]);
        kv.push(values[i]);
      }
      kt.push(ts[ts.length - 1]);
      kv.push(values[values.length - 1]);
      ts = kt;
      values = kv;
    }
    const width = values[0].length;
    samplers.push({ input: w.accessor(new Float32Array(ts), "SCALAR", 1, null, true),
      output: w.accessor(new Float32Array(values.flat()), kind, width), interpolation: "LINEAR" });
    channels.push({ sampler: samplers.length - 1, target: { node, path } });
  };
  const end = S.duration;
  const span = (a, b, rate = fps) => {
    const out = [];
    const n = Math.trunc(Math.max(b - a, 0) * rate) + 1;
    for (let i = 0; i < n; i++) out.push(a + i / rate);
    out.push(b);
    return out;
  };
  const hold = S.hold;
  const grown = (t, start) => (t >= start ? [1.0, Math.max(assembly.growShare(t, start), 1e-4), 1.0] : [0.0, 0.0, 0.0]);
  const typing = assembly.TYPE_DOWN + assembly.TYPE_HOLD + assembly.TYPE_UP;
  const times = (start, land, height, extra = []) => {
    let ts = [0.0, end, start - 1e-3, start, land, ...span(start, start + assembly.EXTRUDE), ...span(...hold)];
    if (land != null) {
      const fall = assembly.fallTime(height);
      ts.push(land - fall, ...span(land - fall, land, fast), ...span(land, land + assembly.SETTLE, fast));
    }
    for (const t0 of extra) ts = ts.concat(span(t0, t0 + typing, fast));
    return sortedTimes(ts, end);
  };
  const animate = (node, start, land, height, level, seat, extra = [], scanned = null) => {
    const base = nodes[node].translation;
    let ts = times(start, land, height, extra);
    if (scanned != null) ts = [...new Set(ts.concat(span(scanned, scanned + 0.22, fast)))].sort((a, b) => a - b);
    const lift = ts.map((t) => (land != null ? assembly.drop(t, land, height, seat) : height) + assembly.breath(t, hold, level) + assembly.press(t, extra)
      + (scanned != null ? assembly.bump(t, scanned) : 0.0));
    track(node, "translation", ts, lift.map((h) => [base[0] + 0, base[1] + h / 1000, base[2] + 0]), "VEC3");
    track(node, "scale", ts, ts.map((t) => grown(t, start)), "VEC3");
  };

  const lift = S.lift;
  const g0 = S.grow.case;
  let ts = sortedTimes([0.0, end, g0 - 1e-3, ...span(g0, g0 + assembly.EXTRUDE)], end);
  track(at.case, "scale", ts, ts.map((t) => grown(t, g0)), "VEC3");
  track(at["case-footprint"], "scale", ts, ts.map((t) => { const g = t >= g0 ? assembly.growShare(t, g0) : 0.0; return [g, 1.0, g]; }), "VEC3");
  parts.layers.forEach((label, n) => animate(at[label], S.grow[label], S.land[label], lift[label], n + 1, assembly.SEAT_MM));
  const unique = (ts) => [...new Set(ts)].sort((a, b) => a - b);
  for (const sub of parts.subs ?? []) {                      // the board's parts, placed on it as it waits
    const node = at[sub.label], t0 = S.subs.get(sub.label);
    if (node === undefined || t0 === undefined) continue;
    if (sub.kind === "traces") {
      ts = unique([0.0, end, t0 - 1e-3, ...span(t0, t0 + assembly.TRACE_SWEEP)]);
      track(node, "scale", ts, ts.map((t) => (t >= t0 ? [Math.max(assembly.sweep(t, t0), 1e-4), 1.0, 1.0] : [0.0, 0.0, 0.0])), "VEC3");
    } else if (sub.kind === "row") {
      ts = unique([0.0, end, t0 - 1e-3, ...span(t0, t0 + assembly.POP, fast)]);
      track(node, "scale", ts, ts.map((t) => { const p = assembly.pop(t, t0); return [p, p, p]; }), "VEC3");
    } else {
      const base = nodes[node].translation;
      ts = unique([0.0, end, t0 - 1e-3, ...span(t0, t0 + assembly.PLACE + assembly.SETTLE, fast)]);
      track(node, "translation", ts, ts.map((t) => [base[0] + 0, base[1] + assembly.placed(t, t0) / 1000, base[2] + 0]), "VEC3");
      track(node, "scale", ts, ts.map((t) => (t >= t0 ? [1.0, 1.0, 1.0] : [0.0, 0.0, 0.0])), "VEC3");
    }
  }
  for (const [label, t0] of S.skin) {                        // the photo, piece by piece behind the light
    const node = at[label];
    if (node === undefined) continue;
    ts = unique([0.0, end, t0 - 1e-3, ...span(t0, t0 + assembly.POP, fast)]);
    track(node, "scale", ts, ts.map((t) => {
      if (t >= t0 + assembly.POP) return [1.0, 1.0, 1.0];
      if (t < t0) return [0.0, 0.0, 0.0];
      const p = assembly.easeOut((t - t0) / assembly.POP);
      return [p, 1.0, p];
    }), "VEC3");
  }
  const W = parts.case.widthMm, D = parts.case.depthMm;
  const p0 = S.power;
  let scanTimes = [0.0, end, ...span(p0 - 0.1, p0 + assembly.SCAN + 0.1, fast)];
  if (S.texture !== null) scanTimes = scanTimes.concat(span(S.texture - 0.1, S.texture + assembly.SKIN_SWEEP + 0.1, fast));
  ts = unique(scanTimes);
  const xs = ts.map((t) => assembly.scanX(t, p0, W, S.texture));
  for (const [node, width] of fx.scanNodes) {
    track(node, "translation", ts, xs.map((x) => toGl([x !== null ? x : 0, D / 2, fx.scanZ])), "VEC3");
    track(node, "scale", ts, xs.map((x) => (x !== null ? [width, 1.0, D * 1.02 / 1000] : [0.0, 0.0, 0.0])), "VEC3");
  }
  const level = parts.layers.length + 1;
  for (const [i, t0] of S.landSwitch) {
    for (const [kind, land] of [["switch", t0], ["stab", S.landStab.get(i)]]) {
      if (`${kind}:${i}` in at) animate(at[`${kind}:${i}`], S.growSwitch.get(i), land, lift.switch, level, assembly.SEAT_MM);
    }
  }
  for (const k of parts.keys) {
    const i = k.index;
    animate(at[`key:${i}`], S.growKey.get(i), S.landKey.get(i), lift.key, level + 1, assembly.TRAVEL_MM, typed.get(i) ?? [], S.scanKey.get(i) ?? null);
    const moments = [S.landKey.get(i), ...(typed.get(i) ?? [])];
    ts = sortedTimes([0.0, end, ...moments.flatMap((t0) => [t0 - 1e-3, ...span(t0, t0 + assembly.FLASH, fast), t0 + assembly.FLASH + 1e-3])], end);
    track(fx.frames.get(i), "scale", ts, ts.map((t) => { const f = Math.max(...moments.map((t0) => assembly.flash(t, t0))); return [f, 1.0, f]; }), "VEC3");
  }
  const folded = S.built;
  ts = sortedTimes([0.0, end, ...span(...assembly.PLAN), ...span(folded, folded + 0.3)], end);   // a board that types nothing ends sooner
  track(fx.plan, "scale", ts, ts.map((t) => { const p = assembly.planShare(t, folded); return p > 0 ? [p, 1.0, p] : [0.0, 0.0, 0.0]; }), "VEC3");
  return { name: "build", samplers, channels };
}

// Binary STL export in exact millimetres (Z-up, standard for 3D slicers and CAD). By default keeps the
// case, keys and rotary controls so slicers receive a clean 1:1 mm solid without internal PCB pads.
export function toStl(built, { keep = ["case", "key:", "knob"] } = {}) {
  const { p, g, count } = built.mesh;
  const keepTri = keep ? (i) => keep.some((pre) => g[i].startsWith(pre)) : () => true;
  let n = 0;
  for (let i = 0; i < count; i++) if (keepTri(i)) n++;
  const buf = new ArrayBuffer(84 + n * 50);
  const bytes = new Uint8Array(buf);
  const header = "SeeTangent 3D-tangentbord (mm)";
  for (let i = 0; i < header.length; i++) bytes[i] = header.charCodeAt(i);
  const dv = new DataView(buf);
  dv.setUint32(80, n, true);
  let off = 84;
  for (let i = 0; i < count; i++) {
    if (!keepTri(i)) continue;
    const o = i * 9;
    const ax = p[o], ay = p[o + 1], az = p[o + 2];
    const bx = p[o + 3], by = p[o + 4], bz = p[o + 5];
    const cx = p[o + 6], cy = p[o + 7], cz = p[o + 8];
    const ux = bx - ax, uy = by - ay, uz = bz - az;
    const vx = cx - ax, vy = cy - ay, vz = cz - az;
    let nx = uy * vz - uz * vy, ny = uz * vx - ux * vz, nz = ux * vy - uy * vx;
    const len = Math.hypot(nx, ny, nz) || 1;
    nx /= len; ny /= len; nz /= len;
    dv.setFloat32(off, nx, true); dv.setFloat32(off + 4, ny, true); dv.setFloat32(off + 8, nz, true);
    dv.setFloat32(off + 12, ax, true); dv.setFloat32(off + 16, ay, true); dv.setFloat32(off + 20, az, true);
    dv.setFloat32(off + 24, bx, true); dv.setFloat32(off + 28, by, true); dv.setFloat32(off + 32, bz, true);
    dv.setFloat32(off + 36, cx, true); dv.setFloat32(off + 40, cy, true); dv.setFloat32(off + 44, cz, true);
    dv.setUint16(off + 48, 0, true);
    off += 50;
  }
  return bytes;
}
