// The built keyboard as binary STL in exact millimetres (z up), for slicers: each part a closed solid. A keycap is
// drawn without its underside and the deck is one sheet (nobody sees either on the page), so caps are closed here and
// the deck is a slab; print that lies on a surface (decals, the photo's) has no thickness and is left out, as is the inside.

const DECK_MM = 1.2;                    // the slab's thickness
const SHEETS = new Set(["decal", "photo"]);

// The triangles' directed edges no triangle runs back along, as [from, to] corners.
function openEdges(tris) {
  const name = (p) => p.map((v) => Math.round(v * 1000)).join(","), edges = new Map();
  for (const t of tris) {
    t.forEach((p, i) => {
      const q = t[(i + 1) % 3], a = name(p), b = name(q);
      if (a === b) return;
      const back = edges.get(`${b} ${a}`);
      if (back?.length) back.pop();
      else if (edges.has(`${a} ${b}`)) edges.get(`${a} ${b}`).push([p, q]);
      else edges.set(`${a} ${b}`, [[p, q]]);
    });
  }
  return { name, open: [...edges.values()].flat() };
}

// The triangles that close the sheet's holes: each loop of open edges as a fan from its middle.
function closing(tris) {
  const { name, open } = openEdges(tris), from = new Map(), out = [];
  for (const e of open) { const a = name(e[0]); if (!from.has(a)) from.set(a, []); from.get(a).push(e); }
  for (const start of open) {
    if (!from.get(name(start[0]))?.includes(start)) continue;
    const loop = [];
    for (let e = start; e;) {
      const left = from.get(name(e[0]));
      left.splice(left.indexOf(e), 1);
      loop.push(e);
      if (name(e[1]) === name(start[0])) break;
      e = from.get(name(e[1]))?.[0];
    }
    if (loop.length < 3 || name(loop[loop.length - 1][1]) !== name(start[0])) continue;
    if (loop.length === 3) out.push([loop[2][0], loop[1][0], loop[0][0]]);
    else {
      const mid = [0, 1, 2].map((k) => loop.reduce((s, e) => s + e[0][k], 0) / loop.length);
      for (const [p, q] of loop) out.push([mid, q, p]);
    }
  }
  return out;
}

// A sheet as a slab: itself, its underside, and walls along its edges.
function slab(tris, thick) {
  const down = (p) => [p[0], p[1], p[2] - thick];
  const walls = openEdges(tris).open.flatMap(([p, q]) => [[p, down(p), down(q)], [p, down(q), q]]);
  return [...tris, ...tris.map(([a, b, c]) => [down(a), down(c), down(b)]), ...walls];
}

// The case, its deck, the keys and the knobs as triangles [[x, y, z] x 3], each solid closed.
export function solids({ mesh }) {
  const groups = new Map(), { p, g, m } = mesh;
  g.forEach((label, i) => {
    if (!(label === "case" || label.startsWith("key:")) || SHEETS.has(m[i])) return;
    const part = label === "case" && m[i] !== "case" ? `${label} ${m[i]}` : label;
    if (!groups.has(part)) groups.set(part, []);
    groups.get(part).push([0, 3, 6].map((k) => [p[9 * i + k], p[9 * i + k + 1], p[9 * i + k + 2]]));
  });
  return [...groups].flatMap(([part, tris]) => (part === "case deck" ? slab(tris, DECK_MM) : [...tris, ...closing(tris)]));
}

export function toStl(built) {
  const tris = solids(built);
  const buf = new ArrayBuffer(84 + tris.length * 50), bytes = new Uint8Array(buf), dv = new DataView(buf);
  bytes.set(new TextEncoder().encode("SeeTangent 3D-tangentbord (mm)"));
  dv.setUint32(80, tris.length, true);
  let off = 84;
  for (const [a, b, c] of tris) {
    const u = b.map((v, k) => v - a[k]), w = c.map((v, k) => v - a[k]);
    const n = [u[1] * w[2] - u[2] * w[1], u[2] * w[0] - u[0] * w[2], u[0] * w[1] - u[1] * w[0]], len = Math.hypot(...n) || 1;
    for (const v of [...n.map((x) => x / len), ...a, ...b, ...c]) { dv.setFloat32(off, v, true); off += 4; }
    dv.setUint16(off, 0, true);
    off += 2;
  }
  return bytes;
}
