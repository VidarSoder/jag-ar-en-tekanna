// Put a keyboard into the gaming desk setting (app/scene/setting.glb) as one GLB, for a viewer that
// shows one model (model-viewer). The twin of eval/references/building/merge_setting.py, the
// reference: the keyboard's file is kept whole (its "build" animation and every node's extras),
// the setting's parts are appended after it with their indices offset, the keyboard is centred on
// the mat by its case's footprint, and its soft contact shadow is added, growing with the case's
// footprint in "build".
//
//   const merged = mergeSetting(keyboardGlbBytes, settingGlbBytes);

import { glbBytes } from "./glb.js";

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

const copy = (o) => JSON.parse(JSON.stringify(o));
const pad4 = (n) => (4 - (n % 4)) % 4;

export function mergeSetting(keyboardGlb, settingGlb) {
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

  scene.nodes = [...scene.nodes, ...settingRoots];
  out.buffers = [{ byteLength: length }];
  for (const k of ["extensionsUsed", "extensionsRequired"]) {
    const names = [...new Set([...(kb[k] ?? []), ...(st[k] ?? [])])];
    if (names.length) out[k] = names;
  }
  return glbBytes(out, chunks);
}
