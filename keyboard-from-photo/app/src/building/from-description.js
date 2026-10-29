// A keyboard/1 description -> the builder's input (model.js build's `ref`). The twin of
// eval/references/building/from_description.py, which is the reference: this is the only way in,
// for the hand-made references and for the reading model's output alike, so a description alone
// builds the same keyboard, legends, colours, internals and animation.
//
//   const ref = toRef(description);
//
// What it reads, all keyboard/1 fields: keys[] (place and size in u, legend with its layout and
// worn, role and colour, state, pressed), keycaps.profile / profileGeometry, keycaps.colourway,
// case.heightMm, case.bezelMm, case.cornerRadiusMm, case.keySinkMm, case.colour, case.finish and
// internals. Where a field is missing the defaults below are used.

export const PITCH = 19.05;
export const DEFAULTS = { heightMm: { front: 18.0, back: 26.0 }, bezelMm: 8.0, cornerRadiusMm: 7.0, keySinkMm: 3.0, legend: "#e6e6e6" };

// keyboard/1's colourway fallback (key.role): these groups use the modifier colours when the set
// has none of their own, and modifier and accent use alpha's.
const FALLBACK = { function: "modifier", nav: "modifier", numpad: "modifier", macro: "modifier", media: "modifier",
  thumb: "modifier", system: "modifier", space: "modifier", modifier: "alpha", accent: "alpha" };

// A key's cap and legend colours (#rrggbb): its own (key.colour), else its role's group in the
// colourway, else down the fallback chain to alpha, else the defaults.
export function keyColours(kb, key) {
  const way = kb.keycaps?.colourway || {};
  const own = key.colour || {};
  const chain = [];
  let role = key.role ?? "alpha";
  while (role && !chain.includes(role)) {
    chain.push(role);
    role = FALLBACK[role];
  }
  if (!chain.includes("alpha")) chain.push("alpha");
  const pick = (field) => own[field] || (chain.map((g) => (way[g] || {})[field]).find((v) => v) ?? null);
  return [pick("cap") || "#e8e8e8", pick("legend") || DEFAULTS.legend];
}

// A key's slots on the grid (u): one, or two for an ISO Enter or other stepped key.
export function keyRects(key) {
  const rects = [[key.x, key.y, key.w ?? 1, key.h ?? 1]];
  if ("x2" in key) rects.push([key.x + key.x2, key.y + key.y2, key.w2, key.h2]);
  return rects;
}

// The key grid's bounds (u): left, top, right, bottom.
export function keyGrid(keys) {
  const rects = keys.flatMap(keyRects);
  return [Math.min(...rects.map((r) => r[0])), Math.min(...rects.map((r) => r[1])),
    Math.max(...rects.map((r) => r[0] + r[2])), Math.max(...rects.map((r) => r[1] + r[3]))];
}

// The builder's input from a keyboard/1 description.
export function toRef(kb, pitch = PITCH) {
  const c = kb.case ?? {};
  const [gx0, gy0, gx1, gy1] = keyGrid(kb.keys);
  const bezel = {};
  for (const side of ["left", "top", "right", "bottom"]) bezel[side] = (c.bezelMm || {})[side] ?? DEFAULTS.bezelMm;
  const height = { ...DEFAULTS.heightMm };
  for (const [k, v] of Object.entries(c.heightMm || {})) if (v != null) height[k] = v;
  const alpha = (kb.keycaps?.colourway || {}).alpha || {};
  const sink = c.keySinkMm;
  const drawing = {};
  kb.keys.forEach((key, i) => {
    const legend = key.legend || {};
    drawing[String(i)] = { style: legend.layout ?? "center", ...("worn" in legend ? { worn: legend.worn } : {}) };
  });
  return {
    keyboard: kb,
    pitchMm: pitch,
    case: {
      extentU: [gx0 - bezel.left / pitch, gy0 - bezel.top / pitch, gx1 + bezel.right / pitch, gy1 + bezel.bottom / pitch],
      frontHeightMm: height.front, backHeightMm: height.back,
      cornerRadiusMm: c.cornerRadiusMm || DEFAULTS.cornerRadiusMm,
      keySinkMm: sink == null ? DEFAULTS.keySinkMm : sink,
    },
    legendColour: alpha.legend || DEFAULTS.legend,
    legendDrawing: drawing,
  };
}
