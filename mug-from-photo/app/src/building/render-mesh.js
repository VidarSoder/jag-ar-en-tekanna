// The built solid as the viewer draws it, prepared in the worker so the page never stalls:
// one vertex per triangle corner with creased normals (smooth over the curves, sharp at
// the rim's edges), the print's texture coordinates, ambient occlusion as a light factor,
// the region; and the soft shadow the mug casts on the table.

// Towards the key light, in the solid's frame (Z up, the photo's camera on the -Y side):
// above, in front, from the left.
export const LIGHT = normalize([-0.4, -0.54, 0.74]);
export const SHADOW_SIZE = 128;
const CREASE = Math.cos((35 * Math.PI) / 180);

export function renderMesh({ positions: P, indices: I, regions, ao, report }) {
  const nt = I.length / 3, nv = P.length / 3, H = report.sizeMm.z;

  // Face normals (area-weighted and unit) and, per vertex, the faces that touch it.
  const area = new Float32Array(nt * 3), unit = new Float32Array(nt * 3);
  for (let t = 0; t < nt; t++) {
    const a = I[3 * t] * 3, b = I[3 * t + 1] * 3, c = I[3 * t + 2] * 3;
    const ux = P[b] - P[a], uy = P[b + 1] - P[a + 1], uz = P[b + 2] - P[a + 2];
    const vx = P[c] - P[a], vy = P[c + 1] - P[a + 1], vz = P[c + 2] - P[a + 2];
    const x = uy * vz - uz * vy, y = uz * vx - ux * vz, z = ux * vy - uy * vx, l = Math.hypot(x, y, z) || 1;
    area.set([x, y, z], 3 * t);
    unit.set([x / l, y / l, z / l], 3 * t);
  }
  const start = new Uint32Array(nv + 1);
  for (const v of I) start[v + 1]++;
  for (let v = 0; v < nv; v++) start[v + 1] += start[v];
  const faces = new Uint32Array(I.length), fill = start.slice(0, nv);
  for (let i = 0; i < I.length; i++) faces[fill[I[i]]++] = (i / 3) | 0;

  const n = nt * 3;
  const position = new Float32Array(n * 3), normal = new Float32Array(n * 3), uv = new Float32Array(n * 2);
  const light = new Float32Array(n), region = new Float32Array(n);
  for (let t = 0; t < nt; t++) {
    const us = [];
    for (let k = 0; k < 3; k++) {
      const v = I[3 * t + k], o = 3 * t + k;
      position.set([P[3 * v], P[3 * v + 1], P[3 * v + 2]], 3 * o);
      let x = 0, y = 0, z = 0;
      for (let j = start[v]; j < start[v + 1]; j++) {
        const f = faces[j];
        if (unit[3 * f] * unit[3 * t] + unit[3 * f + 1] * unit[3 * t + 1] + unit[3 * f + 2] * unit[3 * t + 2] < CREASE) continue;
        x += area[3 * f]; y += area[3 * f + 1]; z += area[3 * f + 2];
      }
      const l = Math.hypot(x, y, z) || 1;
      normal.set([x / l, y / l, z / l], 3 * o);
      // Ambient occlusion as a tint: strong inside the cup (that is where depth shows),
      // gentle outside so the print's whites stay white.
      const a = ao ? ao[v] : 1;
      light[o] = regions[t] === 1 ? 0.16 + 0.84 * a ** 1.15 : 1 - 0.45 * (1 - a) ** 1.3;
      region[o] = regions[t];
      us.push((Math.atan2(P[3 * v + 1], P[3 * v]) / (2 * Math.PI) + 1) % 1);
      uv[2 * o + 1] = 1 - P[3 * v + 2] / H; // the texture's first row is the top of the mug
    }
    if (Math.max(...us) - Math.min(...us) > 0.5) for (let k = 0; k < 3; k++) if (us[k] < 0.5) us[k] += 1; // across the seam
    for (let k = 0; k < 3; k++) uv[2 * (3 * t + k)] = us[k];
  }
  return { position, normal, uv, light, region, shadow: castShadow(P, I, report) };
}

// The mug's shadow on the table (z = 0) from the key light: every triangle projected along
// the light and filled into a small grid, then blurred soft. `extent` is the grid's
// half-width in millimetres, centred on the mug's axis.
function castShadow(P, I, report) {
  const N = SHADOW_SIZE, { x, y, z } = report.sizeMm;
  const extent = Math.max(x, y) * 0.5 + z * Math.hypot(LIGHT[0], LIGHT[1]) / LIGHT[2] + 8;
  const grid = new Float32Array(N * N), s = N / (2 * extent);
  const px = (i) => (P[i] - LIGHT[0] * P[i + 2] / LIGHT[2] + extent) * s;
  const py = (i) => (P[i + 1] - LIGHT[1] * P[i + 2] / LIGHT[2] + extent) * s;
  for (let t = 0; t < I.length; t += 3) {
    const a = I[t] * 3, b = I[t + 1] * 3, c = I[t + 2] * 3;
    const ax = px(a), ay = py(a), bx = px(b), by = py(b), cx = px(c), cy = py(c);
    const d = (bx - ax) * (cy - ay) - (by - ay) * (cx - ax);
    if (Math.abs(d) < 1e-9) continue;
    for (let gy = Math.max(0, Math.floor(Math.min(ay, by, cy))); gy <= Math.min(N - 1, Math.ceil(Math.max(ay, by, cy))); gy++) {
      for (let gx = Math.max(0, Math.floor(Math.min(ax, bx, cx))); gx <= Math.min(N - 1, Math.ceil(Math.max(ax, bx, cx))); gx++) {
        const qx = gx + 0.5, qy = gy + 0.5;
        const u = ((bx - qx) * (cy - qy) - (by - qy) * (cx - qx)) / d, v = ((cx - qx) * (ay - qy) - (cy - qy) * (ax - qx)) / d;
        if (u >= 0 && v >= 0 && u + v <= 1) grid[gy * N + gx] = 1;
      }
    }
  }
  const r = Math.max(2, Math.round(N * 0.035));
  for (let pass = 0; pass < 3; pass++) { blur(grid, N, r, 1, N); blur(grid, N, r, N, 1); }
  return { size: N, extent, data: Uint8Array.from(grid, (v) => Math.round(v * 255)) };
}

// A box blur along rows (step 1) or columns (step N), in place.
function blur(g, N, r, step, lineStep) {
  const line = new Float32Array(N);
  for (let l = 0; l < N; l++) {
    const o = l * lineStep;
    let acc = 0;
    for (let i = -r; i <= r; i++) acc += g[o + Math.min(Math.max(i, 0), N - 1) * step];
    for (let i = 0; i < N; i++) {
      line[i] = acc / (2 * r + 1);
      acc += g[o + Math.min(i + r + 1, N - 1) * step] - g[o + Math.max(i - r, 0) * step];
    }
    for (let i = 0; i < N; i++) g[o + i * step] = line[i];
  }
}

function normalize(v) {
  const l = Math.hypot(...v);
  return v.map((x) => x / l);
}
