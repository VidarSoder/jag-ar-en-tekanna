// Put a keyboard into the gaming desk setting (app/scene/setting.glb) as one GLB, for a viewer that
// shows one model (model-viewer). The twin of eval/references/building/merge_setting.py, the
// reference: the keyboard's file is kept whole (its "build" animation and every node's extras),
// the setting's parts are appended after it with their indices offset, the keyboard is centred on
// the mat by its case's footprint, and its soft contact shadow is added, growing with the case's
// footprint in "build", and the words it types appear on the monitor (a terminal window opens as
// the first key goes down, each letter appears as its key does, a cursor blinks after them).
//
//   const merged = await mergeSetting(keyboardGlbBytes, settingGlbBytes, fonts);   // fonts: legends.js loadFonts

import { glbBytes } from "./glb.js";
import { encodePng } from "./png-encoding.js";

const SHADOW_LIFT = 0.0003;                                 // metres over the mat
const SHADOWS = [[0.004, 0.010, 0.95], [0.030, 0.012, 0.45]];   // (outside, inside, alpha)

export function readGlb(bytes) {
  const data = bytes instanceof Uint8Array ? bytes : new Uint8Array(bytes);
  const view = new DataView(data.buffer, data.byteOffset, data.byteLength);
  if (view.getUint32(0, true) !== 0x46546c67 || view.getUint32(4, true) !== 2) throw new Error("not a glTF 2.0 binary");
  let pos = 12, js = null, binary = new Uint8Array(0);
  while (pos < data.length) {
    const n = view.getUint32(pos, true), kind = view.getUint32(pos + 4, true);
    const chunk = data.subarray(pos + 8, pos + 8 + n);
    if (kind === 0x4e4f534a) js = JSON.parse(new TextDecoder().decode(chunk));
    else if (kind === 0x004e4942) binary = chunk;
    pos += 8 + n;
  }
  return [js, binary];
}

// The keyboard's footprint in its root's frame (glTF metres): the "case" node's mesh bounds, or
// every mesh's if there is no case node.
function caseBounds(js) {
  const nodes = js.nodes;
  let pick = nodes.filter((n) => n.name === "case" && "mesh" in n);
  if (!pick.length) pick = nodes.filter((n) => "mesh" in n);
  const lo = [Infinity, Infinity, Infinity], hi = [-Infinity, -Infinity, -Infinity];
  for (const n of pick) {
    const t = n.translation ?? [0, 0, 0];
    for (const p of js.meshes[n.mesh].primitives) {
      const a = js.accessors[p.attributes.POSITION];
      for (let i = 0; i < 3; i++) {
        lo[i] = Math.min(lo[i], a.min[i] + t[i]);
        hi[i] = Math.max(hi[i], a.max[i] + t[i]);
      }
    }
  }
  return [lo, hi];
}

// The case's shadow: per layer a 9-slice grid (4 x 4 points) over the shadow texture, in the
// case's frame (x right, -z back, y up).
function shadowMesh(lo, hi) {
  const pos = [], uv = [], col = [], idx = [];
  for (const [out, inn, alpha] of SHADOWS) {
    const xs = [lo[0] - out, lo[0] + inn, hi[0] - inn, hi[0] + out];
    const zs = [hi[2] + out, hi[2] - inn, lo[2] + inn, lo[2] - out];
    const base = pos.length / 3;
    zs.forEach((z, j) => xs.forEach((x, i) => {
      pos.push(x, SHADOW_LIFT, z);
      uv.push([0, 0.5, 0.5, 1][i], [0, 0.5, 0.5, 1][j]);
      col.push(255, 255, 255, Math.round(alpha * 255));
    }));
    for (let j = 0; j < 3; j++) {
      for (let i = 0; i < 3; i++) {
        const a = base + j * 4 + i;
        idx.push(a, a + 1, a + 5, a, a + 5, a + 4);              // counter-clockwise from above
      }
    }
  }
  return [new Float32Array(pos), new Float32Array(uv), new Uint8Array(col), new Uint16Array(idx)];
}

// The monitor's screen (make-setting.py MONITOR, in glTF metres): a 1500R curve, its middle at
// z = -0.44, its picture from y 0.15 to 0.485 and x -0.395 to 0.395.
const SCREEN_R = 1.5, SCREEN_Z = -0.44, SCREEN_MID_Y = 0.245;   // the terminal sits low on the screen

// A point on the screen's curve at x (m), lift metres toward the viewer, and the yaw that faces it outward.
function onScreen(x, lift = 0.0) {
  const r = SCREEN_R - lift;
  const a = Math.asin(Math.max(-1.0, Math.min(1.0, x / SCREEN_R)));
  const centre = SCREEN_Z + SCREEN_R;
  return [r * Math.sin(a), centre - r * Math.cos(a), -a];
}

// A flat rectangle w x h (m) facing +z, centred on its node.
function quad(w, h, uv = null) {
  const pos = new Float32Array([-w / 2, -h / 2, 0, w / 2, -h / 2, 0, w / 2, h / 2, 0, -w / 2, -h / 2, 0, w / 2, h / 2, 0, -w / 2, h / 2, 0]);
  if (!uv) return [pos, null];
  const [u0, v0, u1, v1] = uv;
  return [pos, new Float32Array([u0, v1, u1, v1, u1, v0, u0, v1, u1, v0, u0, v0])];
}

// A strip on the screen's curve from x0 to x1 (m), y0 to y1, relative to its middle's point.
function arc(x0, x1, y0, y1, lift, n = 16) {
  const [mx, mz] = onScreen((x0 + x1) / 2, lift);
  const my = (y0 + y1) / 2;
  const pts = [];
  for (let k = 0; k < n; k++) {
    const xa = x0 + (x1 - x0) * k / n, xb = x0 + (x1 - x0) * (k + 1) / n;
    const [ax, az] = onScreen(xa, lift), [bx, bz] = onScreen(xb, lift);
    const a0 = [ax - mx, y0 - my, az - mz], a1 = [ax - mx, y1 - my, az - mz], b0 = [bx - mx, y0 - my, bz - mz], b1 = [bx - mx, y1 - my, bz - mz];
    pts.push(...a0, ...b0, ...b1, ...a0, ...b1, ...a1);
  }
  return [new Float32Array(pts), [mx, my, mz]];
}

const yaw = (a) => [0.0, Math.sin(a / 2), 0.0, Math.cos(a / 2)];

// The letters' atlas: a 96 x 128 cell per character, white on clear (Noto Sans SemiBold, as the
// Python builder's; plain clear without a canvas or fonts).
async function lettersPng(chars, fonts) {
  const cw = 96, ch = 128, width = cw * chars.length;
  const canvas = typeof OffscreenCanvas !== "undefined" ? new OffscreenCanvas(width, ch)
    : globalThis.document ? Object.assign(document.createElement("canvas"), { width, height: ch }) : null;
  if (!canvas || !fonts) return encodePng(new Uint8Array(width * ch * 4), width, ch);
  const ctx = canvas.getContext("2d");
  ctx.font = `96px "${fonts[0].family}"`;
  ctx.fillStyle = "#ffffff";
  ctx.textAlign = "center";
  ctx.textBaseline = "alphabetic";
  chars.forEach((c, k) => ctx.fillText(c, k * cw + cw / 2, ch / 2 + fonts[0].middle * 96));
  const blob = canvas.convertToBlob ? await canvas.convertToBlob({ type: "image/png" }) : await new Promise((r) => canvas.toBlob(r, "image/png"));
  return new Uint8Array(await blob.arrayBuffer());
}

// The terminal on the monitor: its parts (window, title bar, prompt, a quad per letter, the
// cursor), each with its tracks, and the letters' atlas (PNG).
async function terminal(typed, end, fonts, fps = 30) {
  const letters = typed.map(([, c]) => c);
  const chars = [...new Set([...letters, ">"])].sort();
  const png = await lettersPng(chars, fonts);
  const uvOf = new Map(chars.map((c, k) => [c, [k / chars.length, 0.0, (k + 1) / chars.length, 1.0]]));
  const t0 = typed[0][0] - 0.45;                             // the window opens
  const adv = 0.026, size = [0.024, 0.032];
  const width = adv * (letters.length + 3) + 0.04;
  const y = SCREEN_MID_Y, top = SCREEN_MID_Y + 0.05;
  const span = (a, b) => [...Array.from({ length: Math.trunc(Math.max(b - a, 0) * fps) + 1 }, (_, i) => a + i / fps), b];
  const unique = (ts) => [...new Set(ts)].sort((a, b) => a - b);
  const parts = [];
  let [pos, at] = arc(-width / 2, width / 2, y - 0.045, y + 0.06, 0.002);
  const ts = unique([0.0, end, t0 - 1e-3, ...span(t0, t0 + 0.35)]);
  const opening = (t) => {
    const f = Math.min(Math.max((t - t0) / 0.35, 0.0), 1.0);
    if (t < t0) return [0.0, 0.0, 0.0];
    return [Math.min(1.0, f * 2.2), f > 0.35 ? Math.max(0.02, (f - 0.35) / 0.65) : 0.02, 1.0];   // a line, then the window
  };
  parts.push({ name: "screen-terminal", material: "screen-panel", pos, uv: null, at, rotation: [0, 0, 0, 1], tracks: [["scale", ts, ts.map(opening), "VEC3"]] });
  [pos, at] = arc(-width / 2, width / 2, top + 0.002, top + 0.009, 0.0025);
  parts.push({ name: "screen-terminal-bar", material: "screen-bar", pos, uv: null, at, rotation: [0, 0, 0, 1],
    tracks: [["scale", ts, ts.map((t) => { const o = opening(t); return o[0] ? [o[0], 1.0, 1.0] : [0.0, 0.0, 0.0]; }), "VEC3"]] });
  const x0 = -width / 2 + 0.03;
  const glyph = (name, c, x, t, mat = "screen-text") => {
    const [px, pz, a] = onScreen(x, 0.003);
    const [p, uv] = quad(size[0] * 1.15, size[1] * 1.15, uvOf.get(c));
    const gts = unique([0.0, end, t - 1e-3, ...span(t, t + 0.08)]);
    const grow = (tt) => (tt < t ? 0.0 : Math.min(1.0, (tt - t) / 0.06) * (1 + 0.25 * Math.sin(Math.min(1.0, (tt - t) / 0.08) * Math.PI)));
    parts.push({ name, material: mat, pos: p, uv, at: [px, y, pz], rotation: yaw(a), tracks: [["scale", gts, gts.map((tt) => { const g = grow(tt); return [g, g, g]; }), "VEC3"]] });
  };
  glyph("screen-prompt", ">", x0, t0 + 0.3);
  typed.forEach(([t, c], k) => glyph(`screen-letter-${k}`, c, x0 + adv * (k + 2), t));
  // The cursor: after the last letter typed, blinking.
  const cts = unique([0.0, end, ...span(t0 + 0.3, end)]);
  const cursorX = (t) => x0 + adv * (typed.filter(([tt]) => tt <= t).length + 2);
  const [cpos] = quad(0.014, 0.03);
  const placed = cts.map((t) => onScreen(cursorX(t), 0.003));
  parts.push({ name: "screen-cursor", material: "screen-cursor", pos: cpos, uv: null, at: [0, y, 0], rotation: [0, 0, 0, 1], tracks: [
    ["translation", cts, placed.map(([px, pz]) => [px, y, pz]), "VEC3"],
    ["rotation", cts, placed.map(([, , a]) => yaw(a)), "VEC4"],
    ["scale", cts, cts.map((t) => (t >= t0 + 0.3 && Math.trunc((t - t0) / 0.45) % 2 === 0 ? [1.0, 1.0, 1.0] : [0.0, 0.0, 0.0])), "VEC3"]] });
  return { png, parts };
}

const copy = (o) => JSON.parse(JSON.stringify(o));
const pad4 = (n) => (4 - (n % 4)) % 4;

export async function mergeSetting(keyboardGlb, settingGlb, fonts = null) {
  const [kb, kbinRaw] = readGlb(keyboardGlb);
  const [st, sbin] = readGlb(settingGlb);
  const kbin = new Uint8Array(kbinRaw.length + pad4(kbinRaw.length));
  kbin.set(kbinRaw);
  const out = copy(kb);
  const KINDS = ["accessors", "bufferViews", "images", "textures", "samplers", "materials", "meshes", "nodes"];
  for (const k of KINDS) out[k] ??= [];
  const off = Object.fromEntries(KINDS.map((k) => [k, out[k].length]));

  // The setting's parts, appended with their indices offset.
  for (const v of st.bufferViews ?? []) out.bufferViews.push({ ...v, buffer: 0, byteOffset: (v.byteOffset ?? 0) + kbin.length });
  for (const a of st.accessors ?? []) out.accessors.push({ ...a, bufferView: a.bufferView + off.bufferViews });
  for (const im of st.images ?? []) out.images.push({ ...im, bufferView: im.bufferView + off.bufferViews });
  out.samplers.push(...(st.samplers ?? []));
  for (const t0 of st.textures ?? []) {
    const t = { ...t0, source: t0.source + off.images };
    if ("sampler" in t) t.sampler += off.samplers;
    out.textures.push(t);
  }
  const retex = (m0) => {
    const m = copy(m0);
    for (const s of [m.pbrMetallicRoughness ?? {}, m]) {
      for (const k of ["baseColorTexture", "metallicRoughnessTexture", "normalTexture", "occlusionTexture", "emissiveTexture"]) {
        if (k in s) s[k].index += off.textures;
      }
    }
    return m;
  };
  out.materials.push(...(st.materials ?? []).map(retex));
  for (const mesh0 of st.meshes ?? []) {
    const mesh = copy(mesh0);
    for (const p of mesh.primitives) {
      p.attributes = Object.fromEntries(Object.entries(p.attributes).map(([k, v]) => [k, v + off.accessors]));
      if ("indices" in p) p.indices += off.accessors;
      if ("material" in p) p.material += off.materials;
    }
    out.meshes.push(mesh);
  }
  for (const n0 of st.nodes ?? []) {
    const n = copy(n0);
    if ("mesh" in n) n.mesh += off.meshes;
    if ("children" in n) n.children = n.children.map((c) => c + off.nodes);
    out.nodes.push(n);
  }
  const settingRoots = st.scenes[st.scene ?? 0].nodes.map((r) => r + off.nodes);
  const chunks = [kbin, sbin];
  let length = kbin.length + sbin.length;
  if (pad4(length)) { chunks.push(new Uint8Array(pad4(length))); length += pad4(length); }

  const view = (bytes, target = null) => {
    const v = { buffer: 0, byteOffset: length, byteLength: bytes.length };
    if (target) v.target = target;
    const padded = new Uint8Array(bytes.length + pad4(bytes.length));
    padded.set(bytes);
    chunks.push(padded);
    length += padded.length;
    out.bufferViews.push(v);
    return out.bufferViews.length - 1;
  };
  const accessor = (a, comp, kind, width, target, minmax = false, normalized = false) => {
    const acc = { bufferView: view(new Uint8Array(a.buffer, a.byteOffset, a.byteLength), target), componentType: comp, count: a.length / width, type: kind };
    if (minmax) {
      acc.min = Array(width).fill(Infinity);
      acc.max = Array(width).fill(-Infinity);
      a.forEach((x, i) => { acc.min[i % width] = Math.min(acc.min[i % width], x); acc.max[i % width] = Math.max(acc.max[i % width], x); });
    }
    if (normalized) acc.normalized = true;
    out.accessors.push(acc);
    return out.accessors.length - 1;
  };

  // Centre the keyboard on the mat.
  const scene = out.scenes[out.scene ?? 0];
  const kbRoots = [...scene.nodes];
  const [lo, hi] = caseBounds(kb);
  const centre = [-(lo[0] + hi[0]) / 2, 0.0, -(lo[2] + hi[2]) / 2];
  for (const r of kbRoots) {
    const n = out.nodes[r];
    const t = n.translation ?? [0, 0, 0];
    n.translation = [t[0] + centre[0], t[1] + centre[1], t[2] + centre[2]];
  }

  // The keyboard's shadow, beside the case under the keyboard's root.
  const shadowMat = out.materials.findIndex((m) => m.name === "setting-shadow");
  if (shadowMat >= 0) {
    const caseNode = kb.nodes.findIndex((n) => n.name === "case");
    const frame = caseNode >= 0 ? kb.nodes[caseNode].translation ?? [0, 0, 0] : [0, 0, 0];
    const [pos, uv, col, idx] = shadowMesh(lo.map((v, i) => v - frame[i]), hi.map((v, i) => v - frame[i]));
    const nrm = new Float32Array(pos.length).map((_, i) => (i % 3 === 1 ? 1 : 0));
    const prim = { attributes: { POSITION: accessor(pos, 5126, "VEC3", 3, 34962, true), NORMAL: accessor(nrm, 5126, "VEC3", 3, 34962),
      TEXCOORD_0: accessor(uv, 5126, "VEC2", 2, 34962), COLOR_0: accessor(col, 5121, "VEC4", 4, 34962, false, true) },
    indices: accessor(idx, 5123, "SCALAR", 1, 34963), material: shadowMat };
    out.meshes.push({ name: "keyboard-shadow", primitives: [prim] });
    out.nodes.push({ name: "keyboard-shadow", mesh: out.meshes.length - 1, translation: [...frame] });
    const shadowNode = out.nodes.length - 1;
    const parent = kbRoots[0];
    if ("mesh" in out.nodes[parent] && !("children" in out.nodes[parent])) {
      scene.nodes.push(shadowNode);
      out.nodes[shadowNode].translation = frame.map((v, i) => v + centre[i]);
    } else {
      (out.nodes[parent].children ??= []).push(shadowNode);
    }
    // It grows with the case's footprint: the "case-footprint" node's scale, else the case's.
    const fp = kb.nodes.findIndex((n) => n.name === "case-footprint");
    const footprint = fp >= 0 ? fp : caseNode;
    for (const anim of out.animations ?? []) {
      for (const ch of [...anim.channels]) {
        if (ch.target.node === footprint && ch.target.path === "scale") anim.channels.push({ sampler: ch.sampler, target: { node: shadowNode, path: "scale" } });
      }
    }
  }

  // The words the keyboard types, on the monitor.
  const typed = kb.nodes.flatMap((n) => (n.extras?.typedS ?? []).map((t) => [t, String(n.extras?.legend || "").trim().toUpperCase()]))
    .sort((a, b) => a[0] - b[0] || (a[1] < b[1] ? -1 : a[1] > b[1] ? 1 : 0));
  if (typed.length && out.animations?.length) {
    const end = kb.scenes[kb.scene ?? 0].extras?.assembly?.durationS || typed[typed.length - 1][0] + 1;
    const screen = await terminal(typed, end, fonts);
    out.images.push({ bufferView: view(screen.png), mimeType: "image/png" });
    out.samplers.push({ magFilter: 9729, minFilter: 9729, wrapS: 33071, wrapT: 33071 });
    out.textures.push({ source: out.images.length - 1, sampler: out.samplers.length - 1 });
    const unlit = { KHR_materials_unlit: {} };
    const mats = {};
    // The window and its bar are solid, so they draw before the letters.
    for (const [name, rgba, textured, mode] of [["screen-panel", [0.006, 0.01, 0.02, 1.0], false, "OPAQUE"], ["screen-bar", [0.2, 0.85, 1.0, 1.0], false, "OPAQUE"],
      ["screen-text", [0.75, 0.97, 1.0, 1.0], true, "BLEND"], ["screen-cursor", [0.45, 0.95, 1.0, 1.0], false, "OPAQUE"]]) {
      const pbr = { baseColorFactor: rgba, metallicFactor: 0.0, roughnessFactor: 1.0 };
      if (textured) pbr.baseColorTexture = { index: out.textures.length - 1 };
      out.materials.push({ name, alphaMode: mode, doubleSided: true, pbrMetallicRoughness: pbr, extensions: unlit });
      mats[name] = out.materials.length - 1;
    }
    const anim = out.animations[0];
    const track = (node, path, ts, values, kind, width) => {
      anim.samplers.push({ input: accessor(new Float32Array(ts), 5126, "SCALAR", 1, null, true),
        output: accessor(new Float32Array(values.flat()), 5126, kind, width, null), interpolation: "LINEAR" });
      anim.channels.push({ sampler: anim.samplers.length - 1, target: { node, path } });
    };
    for (const part of screen.parts) {
      const attributes = { POSITION: accessor(part.pos, 5126, "VEC3", 3, 34962, true) };
      if (part.uv) attributes.TEXCOORD_0 = accessor(part.uv, 5126, "VEC2", 2, 34962);
      out.meshes.push({ name: part.name, primitives: [{ attributes, material: mats[part.material] }] });
      out.nodes.push({ name: part.name, mesh: out.meshes.length - 1, translation: part.at, rotation: part.rotation, scale: [0, 0, 0] });
      const node = out.nodes.length - 1;
      settingRoots.push(node);
      for (const [path, ts, values, kind] of part.tracks) track(node, path, ts, values, kind, kind === "VEC4" ? 4 : 3);
    }
    out.extensionsUsed ??= [];
    if (!out.extensionsUsed.includes("KHR_materials_unlit")) out.extensionsUsed.push("KHR_materials_unlit");
  }

  scene.nodes = [...scene.nodes, ...settingRoots];
  out.buffers = [{ byteLength: length }];
  for (const k of ["extensionsUsed", "extensionsRequired"]) {
    const names = [...new Set([...(kb[k] ?? []), ...(st[k] ?? [])])];
    if (names.length) out[k] = names;
  }
  return glbBytes(out, chunks);
}
