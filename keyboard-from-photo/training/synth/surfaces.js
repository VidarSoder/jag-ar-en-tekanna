// What the builder's flat materials are made of in a photo (look v2): keycap plastic (PBT's dry grain,
// ABS's shine), the case's plastic (textured, matte or glossy) or aluminium (bead-blasted or brushed).
// Only roughness, metalness and a fine surface relief change: every colour stays the builder's, so the
// reader's colour labels hold. The case has no texture coordinates, so it gets them here, projected
// along each face's main axis.

import * as THREE from "three";

function random(seed) {
  let a = seed >>> 0;
  return () => { a = (a + 0x6d2b79f5) >>> 0; let t = a; t = Math.imul(t ^ (t >>> 15), t | 1); t ^= t + Math.imul(t ^ (t >>> 7), t | 61); return ((t ^ (t >>> 14)) >>> 0) / 4294967296; };
}
const between = (r, lo, hi) => lo + (hi - lo) * r();

// A tiling relief (heights 0..1) -> a normal map and a roughness map (green: roughness, as three.js reads it).
function reliefMaps(n, height, roughnessFrom) {
  const normal = new Uint8Array(n * n * 4), rough = new Uint8Array(n * n * 4);
  const at = (x, y) => height[((y + n) % n) * n + ((x + n) % n)];
  for (let y = 0; y < n; y++) for (let x = 0; x < n; x++) {
    const dx = (at(x + 1, y) - at(x - 1, y)) * 2, dy = (at(x, y + 1) - at(x, y - 1)) * 2, len = Math.hypot(dx, dy, 1);
    normal.set([(-dx / len * 0.5 + 0.5) * 255, (-dy / len * 0.5 + 0.5) * 255, (1 / len * 0.5 + 0.5) * 255, 255], (y * n + x) * 4);
    const g = Math.max(0, Math.min(255, roughnessFrom(at(x, y), x, y) * 255));
    rough.set([g, g, g, 255], (y * n + x) * 4);
  }
  const texture = (data) => {
    const t = new THREE.DataTexture(data, n, n);
    Object.assign(t, { wrapS: THREE.RepeatWrapping, wrapT: THREE.RepeatWrapping, magFilter: THREE.LinearFilter, minFilter: THREE.LinearMipmapLinearFilter, generateMipmaps: true, needsUpdate: true });
    return t;
  };
  return { normal: texture(normal), rough: texture(rough) };
}

// Value noise that tiles over n, at a given cell size.
function tiledNoise(r, n, cell) {
  const cells = n / cell, grid = Float32Array.from({ length: cells * cells }, r), out = new Float32Array(n * n);
  for (let y = 0; y < n; y++) for (let x = 0; x < n; x++) {
    const gx = x / cell, gy = y / cell, x0 = Math.floor(gx), y0 = Math.floor(gy), fx = gx - x0, fy = gy - y0;
    const g = (i, j) => grid[((j % cells) * cells) + (i % cells)];
    const sx = fx * fx * (3 - 2 * fx), sy = fy * fy * (3 - 2 * fy);
    out[y * n + x] = (g(x0, y0) * (1 - sx) + g(x0 + 1, y0) * sx) * (1 - sy) + (g(x0, y0 + 1) * (1 - sx) + g(x0 + 1, y0 + 1) * sx) * sy;
  }
  return out;
}

export function createSurfaces() {
  const r = random(20261031), n = 256;
  const fine = tiledNoise(r, n, 2), mid = tiledNoise(r, n, 8), blotch = tiledNoise(r, n, 64);
  // Grain: fine bumps (PBT, textured plastic, bead blast), roughness a little patchy (worn, handled).
  const grain = reliefMaps(n, fine.map((v, i) => 0.7 * v + 0.3 * mid[i]), (h, x, y) => 0.8 + 0.2 * blotch[y * n + x] + 0.1 * (h - 0.5));
  // Brushed: long streaks along one axis.
  const lines = Float32Array.from({ length: n }, r), streak = new Float32Array(n * n);
  for (let y = 0; y < n; y++) for (let x = 0; x < n; x++) streak[y * n + x] = 0.6 * lines[y] + 0.25 * lines[(y + 1) % n] + 0.15 * fine[y * n + x] * 0.3;
  const brushed = reliefMaps(n, streak, (h) => 0.85 + 0.3 * (h - 0.5));
  // The caps' coordinates are the legend atlas's (a cap is a small part of it): the grain repeats more there.
  const capGrain = Object.fromEntries(Object.entries(grain).map(([k, t]) => { const c = t.clone(); c.repeat.set(12, 12); c.needsUpdate = true; return [k, c]; }));

  // Texture coordinates for a mesh that has none: each vertex projected along its normal's main axis, in units of `scale` metres.
  function projectUv(geometry, scale) {
    if (geometry.attributes.uv) return;
    const p = geometry.attributes.position, nrm = geometry.attributes.normal, uv = new Float32Array(p.count * 2);
    for (let i = 0; i < p.count; i++) {
      const ax = Math.abs(nrm.getX(i)), ay = Math.abs(nrm.getY(i)), az = Math.abs(nrm.getZ(i));
      const [a, b] = ay >= ax && ay >= az ? [p.getX(i), p.getZ(i)] : ax >= az ? [p.getZ(i), p.getY(i)] : [p.getX(i), p.getY(i)];
      uv[i * 2] = a / scale; uv[i * 2 + 1] = b / scale;
    }
    geometry.setAttribute("uv", new THREE.BufferAttribute(uv, 2));
  }

  // board: { finish } from its description. rs: the draw's seeded generator. Returns what was chosen.
  function dress(keyboard, board, rs) {
    const caps = rs() < 0.6 ? "pbt" : "abs";
    const capRough = caps === "pbt" ? between(rs, 0.55, 0.85) : between(rs, 0.25, 0.5);
    const capRelief = caps === "pbt" ? between(rs, 0.03, 0.1) : between(rs, 0.0, 0.02);
    const finish = board.finish ?? "matte";
    const metal = finish === "brushed" || finish === "anodised";
    const caseRough = metal ? between(rs, 0.22, 0.5) : finish === "glossy" ? between(rs, 0.04, 0.18) : between(rs, 0.45, 0.85);
    const caseRelief = finish === "glossy" ? 0 : finish === "brushed" ? between(rs, 0.08, 0.25) : between(rs, 0.02, 0.12);
    keyboard.traverse((o) => {
      if (!o.isMesh || !o.material?.isMeshStandardMaterial) return;
      const m = o.material;
      if (m.name === "keys") {
        Object.assign(m, { roughness: capRough, roughnessMap: capGrain.rough, normalMap: capRelief > 0 ? capGrain.normal : null });
        m.normalScale.setScalar(capRelief);
      } else if (m.name === "case" || m.name === "deck") {
        projectUv(o.geometry, finish === "brushed" ? 0.08 : 0.03);
        const maps = finish === "brushed" ? brushed : grain;
        Object.assign(m, { roughness: caseRough, metalness: metal ? between(rs, 0.75, 1) : 0, roughnessMap: maps.rough, normalMap: caseRelief > 0 ? maps.normal : null });
        m.normalScale.setScalar(caseRelief);
      } else return;
      m.needsUpdate = true;
    });
    return { caps, capRough: +capRough.toFixed(2), caseRough: +caseRough.toFixed(2) };
  }
  // A plain surface's relief (paper, cloth, a laminate desk): the grain, tiled `repeat` times over a plane.
  const plain = (repeat) => { const t = grain.normal.clone(); t.repeat.set(repeat, repeat); t.needsUpdate = true; return t; };
  return { dress, plain };
}
