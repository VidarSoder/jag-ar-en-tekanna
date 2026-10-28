// Ambient occlusion baked per vertex, from the mug's exact shape: how much of the sky a
// point sees. Rays go out over the hemisphere around each vertex's normal and march
// through the shape (body, cavity, handle, and the table the mug stands on); a ray that
// meets anything is blocked. This is what makes the inside of the cup dark and deep, the
// base sit on the table, and the handle meet the body.

const RAYS = 16;
const STEPS = (() => {
  const s = [];
  for (let d = 0.7; d < 140; d *= 1.42) s.push(d);
  return s;
})();

// Fixed directions, cosine-weighted over the hemisphere around +Z (a Fibonacci spiral),
// so the result is the same on every run.
const directions = (rays) => Array.from({ length: rays }, (_, i) => {
  const u = (i + 0.5) / rays, phi = i * Math.PI * (3 - Math.sqrt(5));
  const r = Math.sqrt(u), z = Math.sqrt(1 - u);
  return [r * Math.cos(phi), r * Math.sin(phi), z];
});
const DIRECTIONS = directions(RAYS);

export function bakeOcclusion(positions, indices, shape, onProgress = () => {}) {
  return occlusionAt(positions, vertexNormals(positions, indices), shape, onProgress);
}

// The same for any points with their normals (flat xyz arrays): mesh.js asks only for one
// line of the body's profile and the handle's own vertices. rays: more for a few points
// that are shared round the whole body (with few, the occlusion falls in steps down the
// inner wall, which show as rings).
export function occlusionAt(positions, normals, shape, onProgress = () => {}, rays = RAYS) {
  const dirs = rays === RAYS ? DIRECTIONS : directions(rays);
  const n = positions.length / 3;
  const occupied = occupancy(shape);
  const ao = new Float32Array(n);
  const reach = shape.H * 0.9;
  for (let v = 0; v < n; v++) {
    if (v % 1500 === 0) onProgress(v / n);
    const p = [positions[v * 3], positions[v * 3 + 1], positions[v * 3 + 2]];
    const nrm = [normals[v * 3], normals[v * 3 + 1], normals[v * 3 + 2]];
    const [t1, t2] = basis(nrm);
    let open = 0;
    for (const [dx, dy, dz] of dirs) {
      const d = [t1[0] * dx + t2[0] * dy + nrm[0] * dz, t1[1] * dx + t2[1] * dy + nrm[1] * dz, t1[2] * dx + t2[2] * dy + nrm[2] * dz];
      let blocked = false;
      for (const s of STEPS) {
        if (s > reach) break;
        if (occupied(p[0] + d[0] * s, p[1] + d[1] * s, p[2] + d[2] * s)) { blocked = true; break; }
      }
      if (!blocked) open++;
    }
    ao[v] = open / dirs.length;
  }
  return ao;
}

function occupancy({ H, R, inner, floor, handle }) {
  // Radius tables at 0.25 mm steps: the occupancy test runs millions of times.
  const step = 0.25, count = Math.ceil(H / step) + 2;
  const outerT = new Float32Array(count), innerT = new Float32Array(count);
  for (let i = 0; i < count; i++) { const z = Math.min(i * step, H); outerT[i] = R(z); innerT[i] = inner(z); }
  // The handle as a voxel grid (0.75 mm cells), filled once from its centre line, so
  // each test is one lookup instead of a distance to every segment.
  let box = null, grid = null, dims = null;
  const cell = 0.75;
  if (handle) {
    const xs = handle.centre.map((c) => c[0]), zs = handle.centre.map((c) => c[1]), m = Math.max(handle.a, handle.b);
    box = [Math.min(...xs) - m, Math.max(...xs) + m, -handle.b, handle.b, Math.min(...zs) - m, Math.max(...zs) + m];
    dims = [Math.ceil((box[1] - box[0]) / cell) + 1, Math.ceil((box[3] - box[2]) / cell) + 1, Math.ceil((box[5] - box[4]) / cell) + 1];
    grid = new Uint8Array(dims[0] * dims[1] * dims[2]);
    const segs = handle.centre.slice(1).map((c, i) => [handle.centre[i], c]);
    for (let i = 0; i < dims[0]; i++) for (let k = 0; k < dims[2]; k++) {
      const x = box[0] + i * cell, z = box[4] + k * cell;
      let best = Infinity;
      for (const [[ax, az], [bx, bz]] of segs) {
        const ex = bx - ax, ez = bz - az, t = Math.max(0, Math.min(1, ((x - ax) * ex + (z - az) * ez) / (ex * ex + ez * ez || 1)));
        best = Math.min(best, (x - ax - ex * t) ** 2 + (z - az - ez * t) ** 2);
      }
      const inPlane = best / handle.a ** 2;
      if (inPlane > 1) continue;
      for (let j = 0; j < dims[1]; j++) {
        const y = box[2] + j * cell;
        if (inPlane + (y * y) / handle.b ** 2 <= 1) grid[(i * dims[1] + j) * dims[2] + k] = 1;
      }
    }
  }
  return (x, y, z) => {
    if (z < 0) return true; // the table
    if (z <= H) {
      const i = Math.min(Math.round(z / step), count - 1), r = Math.hypot(x, y);
      if (r <= outerT[i] && (z < floor || r >= innerT[i])) return true;
    }
    if (box && x >= box[0] && x <= box[1] && y >= box[2] && y <= box[3] && z >= box[4] && z <= box[5]) {
      const i = Math.round((x - box[0]) / cell), j = Math.round((y - box[2]) / cell), k = Math.round((z - box[4]) / cell);
      return grid[(i * dims[1] + j) * dims[2] + k] === 1;
    }
    return false;
  };
}

export function vertexNormals(p, idx) {
  const n = new Float32Array(p.length);
  for (let i = 0; i < idx.length; i += 3) {
    const [a, b, c] = [idx[i] * 3, idx[i + 1] * 3, idx[i + 2] * 3];
    const ux = p[b] - p[a], uy = p[b + 1] - p[a + 1], uz = p[b + 2] - p[a + 2];
    const vx = p[c] - p[a], vy = p[c + 1] - p[a + 1], vz = p[c + 2] - p[a + 2];
    const fx = uy * vz - uz * vy, fy = uz * vx - ux * vz, fz = ux * vy - uy * vx;
    for (const v of [a, b, c]) { n[v] += fx; n[v + 1] += fy; n[v + 2] += fz; }
  }
  for (let i = 0; i < n.length; i += 3) {
    const l = Math.hypot(n[i], n[i + 1], n[i + 2]) || 1;
    n[i] /= l; n[i + 1] /= l; n[i + 2] /= l;
  }
  return n;
}

function basis([x, y, z]) {
  const t = Math.abs(x) < 0.9 ? [1, 0, 0] : [0, 1, 0];
  let a = [y * t[2] - z * t[1], z * t[0] - x * t[2], x * t[1] - y * t[0]];
  const l = Math.hypot(...a);
  a = a.map((v) => v / l);
  const b = [y * a[2] - z * a[1], z * a[0] - x * a[2], x * a[1] - y * a[0]];
  return [a, b];
}
